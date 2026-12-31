"""Enter demand by hand: a new day, a missing day, a correction, or several days from a CSV table.

    python -m bloodcast.ops.entry add --config CONFIG --day 2018-01-12 --emergency 3 --regular 64 --by NAME
    python -m bloodcast.ops.entry add --config CONFIG --day 2018-01-12 --unknown --by NAME
    python -m bloodcast.ops.entry confirm --config CONFIG --day 2018-01-12 --by NAME
    python -m bloodcast.ops.entry history --config CONFIG
    python -m bloodcast.ops.entry password NAME        # a line for BLOODCAST_ENTRY_USERS (entry_page.py)

`save` (one day: this command and the web page) and `save_csv` (several days: the web page) are the only ways in, with
the same checks. They add rows to the store's entry log and a DVC version of the data file with them.
`confirm` changes no number: it adds a row that says who looked at a value and found it right, for the night that
stopped on it (ops/policies.py). The nightly run reads the same log (ops/received.py).
Nothing here changes the upstream file or a forecast.

A value is unusual by the check of the nights (policies.beyond), and typing one is asked about under every configuration.
Only the nights of the policies that look at the data first (received.asks) stop on it. An unusual value is shown with a key.
The key stands for one user, those numbers and the log as it was then: after any other save the question is asked again.

Exit status: 0 saved, 1 refused, 3 unusual value that needs --confirm KEY.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import getpass
import hashlib
import io
import logging
import math
import os
import re
import secrets
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import yaml

from .. import development, hospital
from . import database, received
from .store import Store

# A fixed list: a free text field would sooner or later hold something about a patient.
REASONS = {
    "typing": "Nhập nhầm số",
    "late_paper": "Có thêm phiếu của ngày đó",
    "double": "Đã đếm trùng",
    "source": "Nguồn số liệu đã đính chính",
    "unreliable": "Số cũ không đáng tin (chưa có số đúng)",
}
COLUMNS = ("ngay", "cap_cuu", "thuong", "chua_biet", "ly_do")  # the fields of the one-day form; the last two are optional
# Where the numbers of that check are defined, for a configuration that has none of its own: the comparison that chose
# the ratio, and the usual level it was compared with.
RATIO, LEVEL = Path("reports/thesis_study/basis/verdicts.yaml"), Path("configs/public/thesis_study.yaml")
MAX_CSV = 32 * 1024  # bytes: a year of rows with the longest reason is about 28 KB


class Refused(Exception):
    """The entry was not saved. The text is for the person who typed it."""


def _by_line(rows: list[tuple[int | None, str]]) -> str:
    return " ".join(f"Dòng {line}: {why}" if line else why for line, why in rows)


class BadRows(Refused):
    """Rows of a table that cannot be saved, as (line, reason). Nothing of the table was saved."""

    def __init__(self, rows: list[tuple[int, str]]):
        super().__init__(_by_line(rows))
        self.rows = rows


class NeedsConfirmation(Refused):
    """Unusual values, as (line or None, what is unusual). The same entry is saved once it comes back with `key`."""

    def __init__(self, rows: list[tuple[int | None, str]], key: str):
        super().__init__(_by_line(rows))
        self.rows, self.key = rows, key


def _vn(day) -> str:
    return pd.Timestamp(day).strftime("%d/%m/%Y")


def _said(value: tuple) -> str:
    if value[0] is None and value[1] is None:
        return "chưa biết"
    parts = "cấp cứu {}, thường {}".format(*("chưa biết" if v is None else v for v in value))
    return f"chưa đủ ({parts})" if None in value else f"{sum(value)} ({parts})"


def _comma(number: str) -> str:
    return number.replace(".", ",")


def _trouble(what: str) -> Refused:
    """An error only an engineer can repair: the log says what, the person who enters numbers says that it happened."""
    logging.getLogger(__name__).exception("nothing was saved: %s", what)
    return Refused("Hệ thống gặp lỗi nên chưa lưu gì. Hãy thử lại sau ít phút; nếu vẫn lỗi, báo người phụ trách hệ thống.")


def _units(cell: str) -> int | None:
    try:
        return int(float(cell))
    except ValueError:  # empty, or text that the loader reads as empty
        return None


def _number(text, name: str) -> int:
    text = str(text if text is not None else "").strip()
    if not text:
        raise Refused(f"Chưa nhập số {name}. Nhập 0 nếu không có túi nào; chọn “Chưa biết” nếu chưa có số liệu.")
    if re.fullmatch(r"-\s*[0-9]+([.,][0-9]+)?", text):
        raise Refused(f"Số {name} không được âm.")
    if re.fullmatch(r"[0-9]{7,}", text):
        raise Refused(f"Số {name} chỉ được có tối đa 6 chữ số (0 đến 999999).")
    if not re.fullmatch(r"[0-9]{1,6}", text):
        raise Refused(f"Số {name} phải là số nguyên, chỉ gồm chữ số.")
    return int(text)


# The same refusals for somebody who writes a table: there is nothing to choose there, only columns to fill in.
IN_A_TABLE = {
    "Nếu muốn sửa, hãy chọn lý do sửa.": f"Nếu muốn sửa, ghi lý do vào cột ly_do, ví dụ: {REASONS['typing']}.",
    "Bỏ chọn lý do rồi lưu lại.": "Để trống cột ly_do.",
    'chọn “Chưa biết” nếu chưa có số liệu.': "ghi x vào cột chua_biet nếu chưa có số liệu.",
    'Đã chọn “Chưa biết” thì để trống các ô số.': "Đã ghi x ở cột chua_biet thì để trống hai ô số.",
    "Lý do không có trong danh sách.": "Cột ly_do chỉ nhận: " + "; ".join(REASONS.values()) + ".",
    "chỉ dùng khi chọn “Chưa biết”. Đã có số đúng thì chọn lý do khác.": "chỉ dùng khi cột chua_biet ghi x. Đã có số đúng thì ghi lý do khác.",
}


def _in_a_table(why: str) -> str:
    for form, table in IN_A_TABLE.items():
        why = why.replace(form, table)
    return why


class Desk:
    """What is known now: the store's clock and the data file with every entry in place."""

    def __init__(self, config: str | Path):
        ops, self.source, self.store = received.upstream(config)
        self.ops = ops
        if not ops.get("daily_feed"):
            raise Refused("Hệ thống này không nhận số liệu nhập từng ngày. Hãy báo người phụ trách hệ thống.")
        if not database.exists(self.store):
            raise Refused("Hệ thống chưa chạy lần đầu nên chưa nhận số liệu. Hãy báo người phụ trách hệ thống.")
        store = Store(self.store, readonly=True)
        try:
            state = store.get_state()
            self.used = {r["date"]: r["sha256"] for r in store.query("SELECT date, sha256 FROM received_days")}
        finally:
            store.conn.close()
        if not state:
            raise Refused("Hệ thống chưa chạy lần đầu nên chưa nhận số liệu. Hãy báo người phụ trách hệ thống.")
        self.start = pd.Timestamp(state["ops_start"])
        self.issued = pd.Timestamp(state["last_run_day"]) if state.get("last_run_day") else None  # last forecast day
        self.next = self.start if self.issued is None else self.issued + pd.Timedelta(days=1)
        self.live = live = (state.get("run_mode") or os.environ.get("OPS_MODE")) == "live"
        # In a replay the clock is the evening before the next forecast, not the real date.
        self.today = pd.Timestamp(date.today()) if live else self.next - pd.Timedelta(days=1)
        self.home = received.folder(self.store)
        self.pipeline = yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8"))
        self.first = pd.Timestamp(self.source["start_date"])  # also when the source has lost that day
        self.asks = received.asks(ops)
        self.allowed_gaps = received.allowed_gaps(ops, self.pipeline)
        self.schedule = state.get("schedule") or {}
        self.release = state.get("release") or {}
        self.releases = state.get("releases") or [{}]
        self.accepted = self.releases[-1].get("accepted") or {}
        self.accepted_now = state.get("last_run_day")

    def entries(self, log) -> tuple[dict, pd.Timestamp | None]:
        """The last entry of every day, and the night that has already read its data, if its forecast is not out yet."""
        return received.latest_entries(log), received.reading(log, self.next)

    def usable(self, reading: pd.Timestamp | None) -> pd.Timestamp:
        """The first forecast that can use what is saved now."""
        return self.next if reading is None else reading + pd.Timedelta(days=1)

    def file(self, entries: dict) -> bytes:
        try:
            return received.file_until(self.source, entries, self.today + pd.Timedelta(days=1))
        except received.NotAccepted as exc:
            raise Refused(str(exc)) from exc
        except ValueError as exc:
            raise _trouble("the data file cannot take the entries") from exc

    def unusual(self, content: bytes, days: list, typed: bool = False) -> dict[pd.Timestamp, str]:
        """{day: why} for the values of `days` that are unusual by the check of the nights. This includes corrections to older days.
        `typed`: somebody is typing them now, so also ask about a value below or above every day of the window before it. The
        nights never stop on that: it only catches slips of the hand. On the public data that is about eleven questions a year."""
        if not days:
            return {}
        from ..pipeline import _resolve_config  # these bring in MLflow, which nothing else here needs
        from . import daily, policies

        pcfg, policy = _resolve_config(self.pipeline), self.ops.get("policy") or {}
        try:
            ratio = policy.get("extreme_value_ratio") or yaml.safe_load(RATIO.read_text(encoding="utf-8"))["values"]["extreme_value_ratio"]["chosen"]
            if not pcfg["features"].get("level_window"):
                usual = yaml.safe_load(LEVEL.read_text(encoding="utf-8"))["features"]
                pcfg["features"] = {**pcfg["features"], **{k: usual[k] for k in ("level_window", "level_min_periods")}}
            if type(ratio) not in (int, float) or not 0 < ratio < math.inf:
                raise ValueError(f"extreme_value_ratio: {ratio}")
            if any(type(n) is not int or n < 1 for k in ("level_window", "level_min_periods") if (n := pcfg["features"].get(k)) is not None):
                raise ValueError("level_window, level_min_periods")
        except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
            raise _trouble("the level of an unusual value cannot be read") from exc
        data = received.read(self.source, content)
        total, _, frame = daily._demand_frame(data, self.ops["target_series"], pcfg["features"])
        # The first days of the data have no usual level: there only 0 is unusual.
        seen = SimpleNamespace(ops={"policy": {"extreme_value_ratio": ratio}}, pcfg=pcfg, total=total, frame=frame)
        units = received.both_numbers(self.source, data.demand)
        found = {}
        for day in days:
            before = total[total.index < day].iloc[-pcfg["features"]["level_window"]:]
            if odd := policies.beyond(seen, day):
                value = tuple(int(units.at[day, k]) for k in ("emergency", "regular"))
                why = policies.unusual_reason(*odd, ratio)
                if math.isfinite(odd[1]):
                    window = min(pcfg["features"]["level_window"], (day - total.index[0]).days)
                    why += f" Trung bình {window} ngày trước đó: {_comma(f'{odd[1]:.1f}')} túi/ngày."
                else:
                    why += " Chưa đủ ngày để tính mức trung bình."
                found[day] = f"{_vn(day)}: {_said(value)}. {why}"
            elif typed and len(before) >= pcfg["features"]["level_min_periods"] and not before.min() <= total[day] <= before.max():
                value = tuple(int(units.at[day, k]) for k in ("emergency", "regular"))
                side = "Thấp hơn" if total[day] < before.min() else "Cao hơn"
                found[day] = f"{_vn(day)}: {_said(value)}. {side} mọi ngày trong {len(before)} ngày trước đó ({before.min():.0f} đến {before.max():.0f} túi)."
        return found

    def waiting(self, log, by: str) -> list[tuple[pd.Timestamp, str, str]]:
        """(day, why, key) of every value already there on which a coming night will stop until somebody confirms it."""
        if not self.asks:
            return []
        entries, reading = self.entries(log)
        known, usable = self.values(entries), self.usable(reading)
        try:
            content = self.file(entries)
            now = received.day_digests(received.read(self.source, content)) if self.used else {}
            found = self.unusual(content, [d for d in known.index if d + pd.Timedelta(days=1) >= usable
                                           or now.get(str(d.date())) != self.used.get(str(d.date()))])
        except Refused:  # the file has to be repaired first
            return []
        out = []
        for day, why in found.items():
            value = tuple(int(v) for v in known.loc[day])
            last = log.execute("SELECT confirmed, emergency, regular FROM entries WHERE day = ? ORDER BY id DESC LIMIT 1",
                               (str(day.date()),)).fetchone()
            if not (last and last[0] and last[1:] == value):
                out.append((day, why, _key(log, by, [(day, value, received.CONFIRMED, value)], [why])))
        return out

    def differing(self, log) -> list[tuple[pd.Timestamp, tuple, tuple]]:
        """(day, what was entered, what the source says now) where the source has a number that nobody has seen beside the entry: it
        came, or was changed, after somebody entered the day or marked it unknown. The entry stands until a person chooses."""
        source, entries, out = self.cells({}), received.latest_entries(log), []
        for text, entered in entries.items():
            now = source.get(day := pd.Timestamp(text), (None, None))
            if None in now or now == entered:
                continue
            seen = log.execute("SELECT old_emergency, old_regular FROM entries WHERE day = ?", (text,)).fetchall()
            if now not in {tuple(pair) for pair in seen}:
                out.append((day, entered, now))
        return sorted(out)

    def cells(self, entries: dict) -> dict[pd.Timestamp, tuple]:
        """Emergency and regular units of every row up to today, None where the row has no number."""
        header, rows = received.merged(self.source, entries)
        names = [n.strip() for n in header.decode("utf-8-sig").strip().split(",")]
        if self.source["name"] == received.TOTALS:
            totals = {d: _units(line.decode().strip("\r\n").split(",")[names.index(hospital.daily_column(self.source))]) for d, line in rows.items() if d <= self.today}
            return {d: (None if n is None else 0, n) for d, n in totals.items()}
        at = names.index("D1"), names.index("D2")
        return {d: tuple(_units(line.decode().strip().split(",")[i]) for i in at) for d, line in rows.items() if d <= self.today}

    def values(self, entries: dict) -> pd.DataFrame:
        """The days known today. A day with only one of its two numbers is not known."""
        known = {d: pair for d, pair in self.cells(entries).items() if None not in pair}
        return pd.DataFrame.from_dict(known, orient="index", columns=["emergency", "regular"])

    def gaps(self, entries: dict, cells: dict) -> tuple[list, list, str]:
        """Days needing numbers, days already marked unknown, and what still blocks a night."""
        absent = [d for d in pd.date_range(self.first, self.today) if d not in cells or None in cells[d]]
        marked = [d for d in absent if entries.get(str(d.date())) == (None, None)]
        left = [d for d in absent if d not in marked]
        if self.asks and left:
            if self.source["name"] == "zenodo_platelet" and cells:
                try:
                    received.check_weeks(max(cells), self.today)
                except received.MissingWeeks as exc:
                    return [], [], str(exc)
            return left, marked, f"Còn {len(left)} ngày chưa nhập. Nhập số hoặc chọn “Chưa biết” cho từng ngày."
        if self.allowed_gaps is not None:
            # validate() starts at the first row in the file, including a row with a blank number.
            first = min(cells, default=self.first)
            count = sum(d >= first for d in absent)
            if count > self.allowed_gaps:
                return left, marked, (f"Còn thiếu {count} ngày, chỉ được thiếu {self.allowed_gaps}. "
                                      f"Cần nhập số cho ít nhất {count - self.allowed_gaps} ngày. “Chưa biết” vẫn tính là thiếu.")
        return left, marked, ""

    def awaiting_release(self, entries: dict, content: bytes | None = None) -> list[str]:
        """A past day still differs from the received version and has not been released (flows._release_gate)."""
        past = self.used.keys() & entries.keys()
        note = os.environ.get("BLOODCAST_RELEASE_NOTE", "").strip()
        if not past or not self.release or development.enabled() or (note and not received.note_spent(self.releases, note, self.accepted_now)):
            return []
        content = content or self.file(entries)
        if (self.accepted.get("past") and self.accepted.get("last_run_day") == (str(self.issued.date()) if self.issued is not None else None)
                and self.release["data_sha256"] == hashlib.sha256(content).hexdigest()):
            return []
        now = received.day_digests(received.read(self.source, content))
        return sorted(day for day in past if self.used[day] != now.get(day))


def _key(log, by: str, rows: list[tuple], whys: list[str]) -> str:
    """Stands for one user, these rows (day, value, reason, old value), what they were told, and the log as it is now."""
    last = log.execute("SELECT MAX(id) FROM entries").fetchone()[0]
    return hashlib.sha256(repr((by, last, [(str(day), *row) for day, *row in rows], whys)).encode()).hexdigest()[:16]


def iso(text: str) -> str:
    """dd/mm/yyyy as typed. A browser's own date box shows mm/dd to some users, and the wrong day would be saved."""
    match = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*", text)
    return f"{match[3]}-{int(match[2]):02}-{int(match[1]):02}" if match else ""


def _name(by: str) -> str:
    by = by.strip()
    if not re.fullmatch(r"[\w.-]{1,40}", by):
        raise Refused("Tên người nhập chỉ gồm chữ, số, dấu chấm và gạch nối.")
    return by


def _fields(day, emergency, regular, unknown: bool, reason: str) -> tuple[pd.Timestamp, tuple, str]:
    """The checks that need nothing but the entry itself."""
    try:
        day = pd.Timestamp(datetime.strptime(str(day).strip(), "%Y-%m-%d"))
    except ValueError:
        raise Refused("Ngày không hợp lệ. Nhập theo dạng ngày/tháng/năm, ví dụ 09/01/2018.") from None
    if unknown and (str(emergency or "").strip() or str(regular or "").strip()):
        raise Refused("Đã chọn “Chưa biết” thì để trống các ô số.")
    value = (None, None) if unknown else (_number(emergency, "cấp cứu"), _number(regular, "thường"))
    if reason and reason not in REASONS:
        raise Refused("Lý do không có trong danh sách.")
    if reason == "unreliable" and not unknown:
        raise Refused('Lý do “Số cũ không đáng tin (chưa có số đúng)” chỉ dùng khi chọn “Chưa biết”. Đã có số đúng thì chọn lý do khác.')
    return day, value, reason


@contextlib.contextmanager
def _saving(config: str | Path):
    """The desk and its log, locked: one save at a time, none while a night reads the data, all of it or nothing."""
    desk = Desk(config)
    with received.log_for(desk.store) as log:
        log.execute("BEGIN IMMEDIATE")
        try:
            yield Desk(config), log  # a night may have ended while this waited
            log.execute("COMMIT")
        except BaseException:
            log.execute("ROLLBACK")
            raise


def save(config: str | Path, day, emergency=None, regular=None, *, by: str, unknown: bool = False, reason: str = "",
         confirmed: str = "") -> dict:
    """Check and save one entry. Returns what was saved and which forecast uses it first; raises Refused otherwise.
    `confirmed`: the key of the NeedsConfirmation that the user has seen and accepted."""
    return _save(config, [(None, *_fields(day, emergency, regular, unknown, reason))], [], _name(by), confirmed)


def save_csv(config: str | Path, table: str | bytes, *, by: str, confirmed: str = "") -> dict:
    """Check and save a table with the columns COLUMNS: every row, or none. Each row passes the checks of `save`."""
    good, bad, seen = [], [], {}
    for line, cells in _table(table):
        try:
            if isinstance(cells, str):
                raise Refused(cells)
            if (mark := cells["chua_biet"].lower()) not in ("", "x"):
                raise Refused("Cột chua_biet chỉ nhận x hoặc để trống.")
            said = cells["ly_do"]
            reason = next((k for k, v in REASONS.items() if said == v), said)
            row = _fields(iso(cells["ngay"]), cells["cap_cuu"], cells["thuong"], mark == "x", reason)
            if (first := seen.setdefault(row[0], line)) != line:
                raise Refused(f"{_vn(row[0])} đã có ở dòng {first}.")
            good.append((line, *row))
        except Refused as exc:
            bad.append((line, _in_a_table(str(exc))))
    return _save(config, good, bad, _name(by), confirmed)


def _save(config: str | Path, wanted: list[tuple], bad: list[tuple], by: str, confirmed: str) -> dict:
    """`wanted`: (line or None, day, value, reason). `bad`: the lines already found wrong."""
    with _saving(config) as (desk, log):
        entries, reading = desk.entries(log)
        known, rows, lines = desk.cells(entries), [], {}
        for line, day, value, reason in wanted:
            try:
                rows.append((day, value, reason, _check(desk, entries, known, day, value, reason)))
                lines[day] = line
            except Refused as exc:
                if line is None:
                    raise
                bad.append((line, _in_a_table(str(exc))))
        if bad:
            raise BadRows(sorted(bad))
        rows.sort(key=lambda r: r[0])
        after = {**entries, **{str(day.date()): value for day, value, *_ in rows}}
        content = desk.file(after)
        odd = desk.unusual(content, [day for day, value, *_ in rows if value[0] is not None], typed=True)
        # A key that comes back was given for something unusual. If nothing is any more, the numbers are shown once again.
        shown = odd or {day: f"{_vn(day)}: {_said(value)}. Số liệu đã đổi từ lần hỏi trước, số này không còn khác thường." for day, value, *_ in rows if confirmed}
        if shown and confirmed != (key := _key(log, by, rows, list(shown.values()))):
            raise NeedsConfirmation(sorted(((lines[day], why) for day, why in shown.items()), key=lambda r: r[0] or 0), key)
        return _write(desk, log, after, content, reading, [(*row, row[0] in odd) for row in rows], by)


def _table(table: str | bytes) -> list[tuple[int, dict | str]]:
    """(line, cells) of each row that is not empty, or (line, what is wrong with its shape)."""
    table = table.encode("utf-8", "replace") if isinstance(table, str) else table
    if len(table) > MAX_CSV:
        raise Refused(f"Bảng lớn hơn {MAX_CSV // 1024} KB. Chia thành nhiều lần nhập.")
    try:
        text = table.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise Refused("Không đọc được chữ trong tệp. Trong Excel, lưu lại bằng Lưu dưới dạng, loại “CSV UTF-8”.") from None
    head = text.lstrip("\n").split("\n", 1)[0]
    separator = next((c for c in ";\t" if c in head), ",")  # a spreadsheet with Vietnamese settings writes ; and pastes tabs
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=separator, strict=True)
    try:
        lines = [(reader.line_num, [c.strip() for c in cells]) for cells in reader if any(c.strip() for c in cells)]
    except csv.Error as exc:
        raise Refused(f"Dòng {reader.line_num} không đọc được. Kiểm tra dấu ngoặc kép và dấu ngăn cách các ô.") from exc
    if not lines:
        raise Refused("Bảng trống.")
    names = [n.lower() for n in lines[0][1]]
    if missing := [n for n in COLUMNS[:3] if n not in names]:
        raise Refused(f"Dòng đầu thiếu cột {', '.join(missing)}.")
    if extra := [n for n in names if n not in COLUMNS]:
        raise Refused(f"Không có cột nào tên {', '.join(extra)}.")
    if len(set(names)) < len(names):
        raise Refused("Dòng đầu có cột ghi hai lần.")
    if len(lines) == 1:
        raise Refused("Bảng không có dòng số liệu nào.")
    return [(n, {**dict.fromkeys(COLUMNS, ""), **dict(zip(names, cells))} if len(cells) == len(names)
             else f"Có {len(cells)} ô, cần {len(names)} ô.") for n, cells in lines[1:]]


def _check(desk: Desk, entries: dict, known: dict, day: pd.Timestamp, value: tuple, reason: str) -> tuple:
    """The checks against what is known (Desk.cells). Returns what the day has now: both numbers, one or none."""
    if day > desk.today:
        raise Refused(f"{_vn(day)} là ngày trong tương lai. Hôm nay của hệ thống là {_vn(desk.today)}.")
    if day < desk.first:
        raise Refused(f"{_vn(day)} trước ngày đầu tiên của dữ liệu ({_vn(desk.first)}).")
    old = known.get(day, (None, None))
    has_value = None not in old
    if value == old and (has_value or str(day.date()) in entries):
        raise Refused(f"{_vn(day)} đã được ghi đúng như vậy: {_said(old)}. Không lưu thêm.")
    if has_value and not reason:
        raise Refused(f"{_vn(day)} đã có số liệu: {_said(old)}. Nếu muốn sửa, hãy chọn lý do sửa.")
    if reason and not has_value:
        raise Refused(f"{_vn(day)} chưa có số liệu nên không có gì để sửa. Bỏ chọn lý do rồi lưu lại.")
    return old


def _add(log, row: dict) -> None:
    log.execute(f"INSERT INTO entries ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))


def _version(desk: Desk, content: bytes) -> dict:
    """Keep this content as a DVC version among those of the nights."""
    with tempfile.TemporaryDirectory() as tmp:  # a failure leaves nothing behind that was not saved
        path = Path(tmp) / "entry.csv"
        path.write_bytes(content)
        try:
            return received.add_version(Path(tmp) / "version", path, hashlib.sha256(content).hexdigest(),
                                           cache=desk.home / ".dvc" / "cache")
        except RuntimeError as exc:
            raise _trouble("no version of the data file could be made") from exc


def _write(desk: Desk, log, after: dict, content: bytes, reading: pd.Timestamp | None, rows: list[tuple], by: str) -> dict:
    """Save checked rows (day, value, reason, old, confirmed), in day order, with one version of the data file."""
    version = _version(desk, content)
    start = desk.usable(reading)
    entered_at = datetime.now(UTC).isoformat(timespec="seconds")
    for day, value, reason, old, confirmed in rows:
        row = {
            "day": str(day.date()), "action": "correct" if None not in old else "fill" if day < desk.today else "new",
            "emergency": value[0], "regular": value[1], "old_known": int(None not in old),
            "old_emergency": old[0], "old_regular": old[1],  # one of them may be known although the day is not
            "reason": reason or None, "confirmed": int(confirmed), "entered_by": by, "entered_at": entered_at,
            "dvc_md5": version["dvc_md5"], "file_sha256": version["sha256"],
            "used_from": str(max(start, day + pd.Timedelta(days=1)).date()),
        }
        _add(log, row)

    late = [day for day, *_ in rows if reading is not None and day < reading]  # a forecast never uses its own day or later
    needs_release = any(str(day.date()) in desk.used for day, *_ in rows)
    waits = bool(desk.awaiting_release(after, content))
    left, _, warning = desk.gaps(after, desk.cells(after))
    first_day, value, _, old, _ = rows[0]
    first = max(start, first_day + pd.Timedelta(days=1))
    if len(rows) == 1:
        said = [f"Đã lưu {_vn(first_day)}: {_said(value)}." + ("" if old == (None, None) else f" Số cũ: {_said(old)}.")]
    else:
        whole = (rows[-1][0] - first_day).days == len(rows) - 1  # no day left out in between
        which = f"từ {_vn(first_day)} đến {_vn(rows[-1][0])}" if whole or len(rows) > 5 else ", ".join(_vn(day) for day, *_ in rows)
        said = [f"Đã lưu {len(rows)} ngày: {which}."]
    receipt = said[0]
    if late:
        what = "Số này" if len(rows) == 1 else f"Số của {len(late)}/{len(rows)} ngày"
        said.append(f"KHÔNG KỊP cho dự báo {_vn(reading)}: lượt dự báo đó đã đọc dữ liệu trước khi bạn lưu. "
                    f"{what} được dùng từ dự báo {_vn(first)}.")
        receipt += f" Dùng từ dự báo {_vn(first)}."
    elif not waits and not warning:
        said.append(f"KỊP cho dự báo tiếp theo ({_vn(first)}).")
        receipt += f" {'Kịp cho' if first_day >= desk.today else 'Dùng từ'} dự báo ngày {_vn(first)}."
    elif warning and not waits:
        receipt += f" Dùng từ dự báo ngày {_vn(first)}, khi đã bổ sung các ngày còn thiếu."
    if not warning and not waits and any(value[0] is None for _, value, *_ in rows):
        receipt += " Dự báo vẫn chạy, tạm lấy số của tuần trước thay cho ngày chưa biết. Khi có số, nhập lại ngày đó."
    if desk.issued is not None and first_day < desk.issued:
        since = max(first_day + pd.Timedelta(days=1), desk.start)
        receipt += f" Dự báo ngày {_vn(desk.issued)} đã phát hành, không đổi."
        said.append(f"Các dự báo đã phát hành cho {_vn(since)}" + (f" đến {_vn(desk.issued)}" if since < desk.issued else "") + " giữ nguyên.")
    if warning:
        said.append("Dự báo sẽ DỪNG. " + warning + " " + ", ".join(_vn(d) for d in left))
    if waits:
        said.append("Số cũ đã được dùng để tính các dự báo trước, nên hệ thống tạm DỪNG ra dự báo mới cho đến khi người phụ trách "
                    f"hệ thống duyệt số vừa sửa. Sau khi duyệt, số mới được dùng từ dự báo {_vn(first)}. "
                    "Bạn không cần nhập lại; hãy báo người phụ trách hệ thống.")
    # `row` is the last day saved: the only one when a single day is entered.
    return {**row, "in_time": not late, "needs_release": needs_release, "waits": waits, "receipt": receipt, "message": " ".join(said)}


def confirm(config: str | Path, day, *, by: str, confirmed: str | None = None, expected_sha256: str | None = None) -> dict:
    """Say that the value of one day is right although it is unusual. Counts only for the value that is there now: if the
    number of that day changes later, the night asks again. `confirmed` as in `save`: anything but the key of what is
    there now asks. None is for a program answering a stop. A scripted replay must still match its public file under the lock."""
    by, day = _name(by), pd.to_datetime(day, errors="coerce")
    if pd.isna(day):
        raise Refused("Ngày không hợp lệ.")
    with _saving(config) as (desk, log):
        entries, reading = desk.entries(log)
        content = desk.file(entries)
        if expected_sha256 is not None and (
            desk.source["name"] != "zenodo_platelet" or desk.ops["target_series"] != "platelet_total"
            or hashlib.sha256(content).hexdigest() != expected_sha256
        ):
            raise Refused("Tệp khác bản phát lại công khai. Hãy kiểm tra lại số liệu.")
        known = received.both_numbers(desk.source, received.read(desk.source, content).demand).dropna()
        if day not in known.index:
            raise Refused(f"{_vn(day)} chưa có số liệu nên không có gì để xác nhận.")
        value, usable = tuple(int(v) for v in known.loc[day]), desk.usable(reading)
        why = desk.unusual(content, [day]).get(day, f"{_vn(day)}: {_said(value)}.")
        key = _key(log, by, [(day, value, received.CONFIRMED, value)], [why])
        if confirmed not in (None, key):
            raise NeedsConfirmation([(None, why)], key)
        version = _version(desk, content)  # the file in which the person saw the value
        row = {
            "day": str(day.date()), "action": received.CONFIRMED, "emergency": value[0], "regular": value[1], "old_known": 1,
            "old_emergency": value[0], "old_regular": value[1], "reason": None, "confirmed": 1, "entered_by": by,
            "entered_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "dvc_md5": version["dvc_md5"], "file_sha256": version["sha256"],
            "used_from": str(usable.date()),
        }
        _add(log, row)
    return {**row, "in_time": reading is None,
            "message": f"Đã xác nhận {_vn(day)}: {_said(value)}. Có hiệu lực từ dự báo {_vn(row['used_from'])}."}


def settle(config: str | Path, day, use: str, *, by: str) -> dict:
    """Choose between what was entered for a day and what the source says now: `use` is "source" or "entered"."""
    by, day = _name(by), pd.to_datetime(day, errors="coerce")
    if pd.isna(day) or use not in ("source", "entered"):
        raise Refused("Chọn một ngày, và chọn dùng số của nguồn hay giữ số đã nhập.")
    with _saving(config) as (desk, log):
        found = next(((old, new) for d, old, new in desk.differing(log) if d == day), None)
        if found is None:
            raise Refused(f"{_vn(day)}: số của nguồn và số đã nhập không còn khác nhau, hoặc đã có người chọn.")
        entered, now = found
        entries, reading = desk.entries(log)
        value = now if use == "source" else entered
        after = {**entries, str(day.date()): value}
        return _write(desk, log, after, desk.file(after), reading, [(day, value, "source" if use == "source" and None not in entered else "", now if use == "entered" else entered, use == "source")], by)


def history(config: str | Path, limit: int = 30) -> list[dict]:
    desk = Desk(config)
    with received.log_for(desk.store) as log:
        return database.query(log, f"SELECT * FROM {received.ENTRIES} ORDER BY id DESC LIMIT ?", (limit,))


# --- Passwords of the page ------------------------------------------------------------------------------------------


def hash_password(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def password_line(name: str, password: str) -> str:
    if not re.fullmatch(r"[\w.-]{1,40}", name):
        raise Refused("Tên chỉ gồm chữ, số, dấu chấm và gạch nối.")
    if len(password) < 10:
        raise Refused("Mật khẩu cần ít nhất 10 ký tự.")
    salt = secrets.token_bytes(16)
    return f"{name}:{salt.hex()}:{hash_password(password, salt)}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bloodcast.ops.entry", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add")
    add.add_argument("--config", required=True)
    add.add_argument("--day", required=True, help="YYYY-MM-DD")
    add.add_argument("--emergency")
    add.add_argument("--regular")
    add.add_argument("--unknown", action="store_true", help="no figure for this day yet (not the same as 0)")
    add.add_argument("--by", required=True)
    add.add_argument("--reason", default="", choices=["", *REASONS], help="required to correct a day")
    add.add_argument("--confirm", default="", metavar="KEY", help="save the unusual value that was shown with this key")
    right = sub.add_parser("confirm")
    right.add_argument("--config", required=True)
    right.add_argument("--day", required=True, help="YYYY-MM-DD")
    right.add_argument("--by", required=True)
    right.add_argument("--confirm", default="", metavar="KEY", help="the key shown with the value; without it the value is shown")
    choose = sub.add_parser("settle", help="the source has another number than the one entered: choose")
    choose.add_argument("--config", required=True)
    choose.add_argument("--day", required=True, help="YYYY-MM-DD")
    choose.add_argument("--use", required=True, choices=["source", "entered"])
    choose.add_argument("--by", required=True)
    sub.add_parser("history").add_argument("--config", required=True)
    sub.add_parser("password").add_argument("name")
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            print(save(args.config, args.day, args.emergency, args.regular, by=args.by, unknown=args.unknown,
                       reason=args.reason, confirmed=args.confirm)["message"])
        elif args.command == "confirm":
            print(confirm(args.config, args.day, by=args.by, confirmed=args.confirm)["message"])
        elif args.command == "settle":
            print(settle(args.config, args.day, args.use, by=args.by)["message"])
        elif args.command == "history":
            for r in history(args.config):
                print(r)
        else:
            password = getpass.getpass("Mật khẩu: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
            print(password_line(args.name, password))
    except NeedsConfirmation as exc:
        print(f"Cần xác nhận, chưa lưu: {exc} Nếu đúng, chạy lại với --confirm {exc.key}", file=sys.stderr)
        return 3
    except Refused as exc:
        print(f"Chưa lưu: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
