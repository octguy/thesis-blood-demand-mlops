"""Enter one day's demand by hand: a new day, a missing day, or a correction.

    python -m bloodcast.ops.entry add --config CONFIG --day 2018-01-12 --emergency 3 --regular 64 --by NAME
    python -m bloodcast.ops.entry add --config CONFIG --day 2018-01-12 --unknown --by NAME
    python -m bloodcast.ops.entry confirm --config CONFIG --day 2018-01-12 --by NAME   # the value is unusual, and right
    python -m bloodcast.ops.entry history --config CONFIG
    python -m bloodcast.ops.entry password NAME        # a line for BLOODCAST_ENTRY_USERS (entry_page.py)

`save` is the only way in; this command and the web page both call it. `confirm` changes no number: it adds a row that
says who looked at a value and found it right, for the night that stopped on it (ops/policies.py). `save` adds a row to the log of the store's data
folder and a DVC version of the data file with that entry. The nightly run reads the same log (ops/received.py).
Nothing here changes the upstream file, the operational store or a forecast.

Exit status: 0 saved, 1 refused, 3 unusual value that needs --confirm.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import hashlib
import os
import re
import secrets
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import yaml

from .. import development, sources
from . import received
from .store import Store

# A fixed list: a free text field would sooner or later hold something about a patient.
REASONS = {
    "typing": "Nhập nhầm số",
    "late_paper": "Có thêm phiếu của ngày đó",
    "double": "Đã đếm trùng",
    "source": "Nguồn số liệu đã đính chính",
    "unreliable": "Số cũ không đáng tin, chưa có số đúng",
}
USUAL_DAYS = 365


class Refused(Exception):
    """The entry was not saved. The text is for the person who typed it."""


class NeedsConfirmation(Refused):
    """An unusual value: the same entry is saved once it is confirmed."""


def _vn(day) -> str:
    return pd.Timestamp(day).strftime("%d/%m/%Y")


def _said(value: tuple) -> str:
    return "chưa biết" if value[0] is None else f"{sum(value)} (cấp cứu {value[0]}, thường {value[1]})"


def _number(text, name: str) -> int:
    text = str(text if text is not None else "").strip()
    if not text:
        raise Refused(f"Chưa nhập số {name}. Nhập 0 nếu không có đơn vị nào; chọn \"Chưa biết\" nếu chưa có số liệu.")
    if re.fullmatch(r"-\s*[0-9]+([.,][0-9]+)?", text):
        raise Refused(f"Số {name} không được âm.")
    if not re.fullmatch(r"[0-9]{1,6}", text):
        raise Refused(f"Số {name} phải là số nguyên, chỉ gồm chữ số.")
    return int(text)


class Desk:
    """What is known now: the store's clock and the data file with every entry in place."""

    def __init__(self, config: str | Path):
        ops, self.source, self.store = received.upstream(config)
        if not ops.get("daily_feed"):
            raise Refused("Cấu hình này không nhận dữ liệu từng ngày (daily_feed).")
        if not self.store.exists():
            raise Refused("Kho vận hành chưa được khởi tạo.")
        store = Store(self.store, readonly=True)
        try:
            state = store.get_state()
            self.used = {r["date"] for r in store.query("SELECT date FROM received_days")}
        finally:
            store.conn.close()
        if not state:
            raise Refused("Kho vận hành chưa được khởi tạo.")
        self.start = pd.Timestamp(state["ops_start"])
        self.issued = pd.Timestamp(state["last_run_day"]) if state.get("last_run_day") else None  # last forecast day
        self.next = self.start if self.issued is None else self.issued + pd.Timedelta(days=1)
        live = (state.get("run_mode") or os.environ.get("OPS_MODE")) == "live"
        # In a replay the clock is the evening before the next forecast, not the real date.
        self.today = pd.Timestamp(date.today()) if live else self.next - pd.Timedelta(days=1)
        self.home = received.folder(self.store)
        pipeline = yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8"))
        self.asks, self.fills = received.asks(ops), bool(ops.get("policy"))
        self.allowed_gaps = (pipeline.get("validation") or {}).get("max_missing_days", 0)

    def entries(self, log) -> tuple[dict, pd.Timestamp | None]:
        """The entries that count now, and the night that has already read its data, if its forecast is not out yet."""
        night = log.execute("SELECT MAX(night) FROM reads").fetchone()[0]
        reading = pd.Timestamp(night) if night and pd.Timestamp(night) >= self.next else None
        until = self.next if reading is None else reading + pd.Timedelta(days=1)
        return received.latest_entries(log, max(until, self.today + pd.Timedelta(days=1))), reading  # nights can be behind

    def values(self, entries: dict) -> pd.DataFrame:
        """Emergency and regular units of every day known today."""
        header, rows = received.merged(self.source, entries)
        names = header.decode("utf-8-sig").strip().split(",")
        at = names.index("D1"), names.index("D2")
        known = {d: [int(float(line.decode().strip().split(",")[i])) for i in at] for d, line in rows.items() if d <= self.today}
        return pd.DataFrame.from_dict(known, orient="index", columns=["emergency", "regular"])

    def missing(self, entries: dict, back: int = 60) -> list[str]:
        known = self.values(entries).index
        first = max(known.min(), self.today - pd.Timedelta(days=back))
        return [str(d.date()) for d in pd.date_range(first, self.today) if d not in known]


def _unusual(known: pd.DataFrame, day: pd.Timestamp, value: tuple) -> str | None:
    past = known[(known.index < day) & (known.index >= day - pd.Timedelta(days=USUAL_DAYS))]
    said = []
    for name, number, column in (("Tổng", sum(value), past.sum(axis=1)), ("Số cấp cứu", value[0], past["emergency"]),
                                 ("Số thường", value[1], past["regular"])):
        if len(column) and not column.min() <= number <= column.max():
            said.append(f"{name} {number} nằm ngoài khoảng {column.min()}–{column.max()} của {len(column)} ngày trước đó.")
    if not said and sum(value) == 0:
        said.append("Tổng bằng 0 nghĩa là cả ngày không dùng đơn vị nào.")
    return " ".join(said) or None


def save(config: str | Path, day, emergency=None, regular=None, *, by: str, unknown: bool = False, reason: str = "",
         confirmed: bool = False) -> dict:
    """Check and save one entry. Returns what was saved and which forecast uses it first; raises Refused otherwise."""
    by = by.strip()
    if not re.fullmatch(r"[\w.-]{1,40}", by):
        raise Refused("Tên người nhập chỉ gồm chữ, số, dấu chấm và gạch nối.")
    try:
        day = pd.Timestamp(datetime.strptime(str(day).strip(), "%Y-%m-%d"))
    except ValueError:
        raise Refused("Ngày không hợp lệ. Nhập theo dạng ngày/tháng/năm, ví dụ 09/01/2018 (trên dòng lệnh: 2018-01-09).") from None
    if unknown and (str(emergency or "").strip() or str(regular or "").strip()):
        raise Refused("Đã chọn \"Chưa biết\" thì để trống các ô số.")
    value = (None, None) if unknown else (_number(emergency, "cấp cứu"), _number(regular, "thường"))
    if reason and reason not in REASONS:
        raise Refused("Lý do không có trong danh sách.")

    desk = Desk(config)
    with contextlib.closing(received.entry_log(desk.home)) as log:
        log.execute("BEGIN IMMEDIATE")  # one entry at a time, and none while a night reads the data
        try:
            desk = Desk(config)  # a night may have ended while this waited
            result = _save(desk, log, day, value, by, reason, confirmed)
            log.execute("COMMIT")
        except BaseException:
            log.execute("ROLLBACK")
            raise
    return result


def _save(desk: Desk, log, day: pd.Timestamp, value: tuple, by: str, reason: str, confirmed: bool) -> dict:
    text = str(day.date())
    if day > desk.today:
        raise Refused(f"{_vn(day)} là ngày trong tương lai. Hôm nay của hệ thống là {_vn(desk.today)}.")
    entries, reading = desk.entries(log)  # a night that already read its data cannot use this entry
    known = desk.values(entries)
    if day < known.index.min():
        raise Refused(f"{_vn(day)} trước ngày đầu tiên của dữ liệu ({_vn(known.index.min())}).")
    has_value = day in known.index
    old = tuple(int(v) for v in known.loc[day]) if has_value else (None, None)
    if value == old and (has_value or text in entries):
        raise Refused(f"{_vn(day)} đã được ghi đúng như vậy: {_said(old)}. Không lưu thêm.")
    if has_value and not reason:
        raise Refused(f"{_vn(day)} đã có số liệu: {_said(old)}. Nếu muốn sửa, hãy chọn lý do sửa.")
    if reason and not has_value:
        raise Refused(f"{_vn(day)} chưa có số liệu nên không có gì để sửa. Bỏ chọn lý do rồi lưu lại.")
    if value[0] is not None and not confirmed and (why := _unusual(known, day, value)):
        raise NeedsConfirmation(why)

    first = max(desk.next if reading is None else reading + pd.Timedelta(days=1), day + pd.Timedelta(days=1))
    in_time = reading is None or day >= reading  # a forecast never uses its own day or later
    needs_release = text in desk.used

    try:
        content = received.file_until(desk.source, {**entries, text: value}, desk.today + pd.Timedelta(days=1))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "received.csv"
            path.write_bytes(content)
            sources.load({**desk.source, "path": str(path)})  # the loader of the nightly run must be able to read it
            version = received.add_version(desk.home / "entry", path, hashlib.sha256(content).hexdigest(),
                                           cache=desk.home / ".dvc" / "cache")
    except ValueError as exc:
        raise Refused(f"Tệp dữ liệu không nhận được ngày này: {exc}") from exc
    row = {
        "day": text, "action": "correct" if has_value else "fill" if day < desk.today else "new",
        "emergency": value[0], "regular": value[1], "old_known": int(has_value), "old_emergency": old[0], "old_regular": old[1],
        "reason": reason or None, "confirmed": int(confirmed), "entered_by": by,
        "entered_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "dvc_md5": version["dvc_md5"], "file_sha256": version["sha256"], "used_from": str(first.date()),
    }
    log.execute(f"INSERT INTO entries ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))

    said = [f"Đã lưu {_vn(day)}: {_said(value)}." + (f" Số cũ: {_said(old)}." if has_value else "")]
    if not in_time:
        said.append(f"KHÔNG KỊP cho dự báo {_vn(reading)}: lượt dự báo đó đã đọc dữ liệu trước khi bạn lưu. "
                    f"Số này được dùng từ dự báo {_vn(first)}.")
    else:
        said.append(f"KỊP cho dự báo tiếp theo ({_vn(first)}).")
    if desk.issued is not None and day < desk.issued:
        since = max(day + pd.Timedelta(days=1), desk.start)
        said.append(f"Các dự báo đã phát hành cho {_vn(since)}" + (f" đến {_vn(desk.issued)}" if since < desk.issued else "") + " giữ nguyên.")
    now = {**entries, text: value}
    after = desk.values(now).index
    if desk.asks and (open_ := [d for d in pd.date_range(after.min(), desk.today) if d not in after and now.get(str(d.date())) != (None, None)]):
        said.append(f"Còn {len(open_)} ngày chưa có số liệu và chưa ghi \"chưa biết\": lần chạy tiếp theo sẽ DỪNG cho đến khi từng ngày được "
                    f"nhập hoặc ghi \"chưa biết\" ({', '.join(_vn(d) for d in open_)}).")
    if not desk.fills and (gaps := (desk.today - after.min()).days + 1 - len(after)) > desk.allowed_gaps:
        said.append(f"Hiện có {gaps} ngày chưa có số liệu, hệ thống chỉ cho phép {desk.allowed_gaps}: lần chạy tiếp theo "
                    "sẽ DỪNG cho đến khi điền đủ.")
    if needs_release and not development.enabled():
        said.append("Số cũ đã được dùng trong các dự báo trước, nên lần chạy tiếp theo sẽ DỪNG cho đến khi người phụ trách "
                    "chấp nhận thay đổi (./demo up --release \"lý do\").")
    return {**row, "in_time": in_time, "needs_release": needs_release, "message": " ".join(said)}


def confirm(config: str | Path, day, *, by: str) -> dict:
    """Say that the value of one day is right although it is unusual. Counts only for the value that is there now: if the
    number of that day changes later, the night asks again."""
    by, day = by.strip(), pd.Timestamp(day)
    if not re.fullmatch(r"[\w.-]{1,40}", by):
        raise Refused("Tên người nhập chỉ gồm chữ, số, dấu chấm và gạch nối.")
    with contextlib.closing(received.entry_log(received.folder(received.upstream(config)[2]))) as log:
        log.execute("BEGIN IMMEDIATE")  # as in `save`
        try:
            desk = Desk(config)
            entries, reading = desk.entries(log)
            known = desk.values(entries)
            if day not in known.index:
                raise Refused(f"{_vn(day)} chưa có số liệu nên không có gì để xác nhận.")
            value = tuple(int(v) for v in known.loc[day])
            content = received.file_until(desk.source, entries, desk.today + pd.Timedelta(days=1))
            row = {
                "day": str(day.date()), "action": received.CONFIRMED, "emergency": value[0], "regular": value[1], "old_known": 1,
                "old_emergency": value[0], "old_regular": value[1], "reason": None, "confirmed": 1, "entered_by": by,
                "entered_at": datetime.now(UTC).isoformat(timespec="seconds"),
                # The version of the file in which the person saw the value. DVC names a file by its MD5.
                "dvc_md5": hashlib.md5(content).hexdigest(), "file_sha256": hashlib.sha256(content).hexdigest(),
                "used_from": str((desk.next if reading is None else reading + pd.Timedelta(days=1)).date()),
            }
            log.execute(f"INSERT INTO entries ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
            log.execute("COMMIT")
        except BaseException:
            log.execute("ROLLBACK")
            raise
    return {**row, "message": f"Đã xác nhận {_vn(day)}: {_said(value)}. Có hiệu lực từ dự báo {_vn(row['used_from'])}."}


def history(config: str | Path, limit: int = 30) -> list[dict]:
    desk = Desk(config)
    with contextlib.closing(received.entry_log(desk.home)) as log:
        return [dict(r) for r in log.execute("SELECT * FROM entries ORDER BY id DESC LIMIT ?", (limit,))]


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
    add.add_argument("--confirm", action="store_true", help="save an unusual value")
    right = sub.add_parser("confirm")
    right.add_argument("--config", required=True)
    right.add_argument("--day", required=True, help="YYYY-MM-DD")
    right.add_argument("--by", required=True)
    sub.add_parser("history").add_argument("--config", required=True)
    sub.add_parser("password").add_argument("name")
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            print(save(args.config, args.day, args.emergency, args.regular, by=args.by, unknown=args.unknown,
                       reason=args.reason, confirmed=args.confirm)["message"])
        elif args.command == "confirm":
            print(confirm(args.config, args.day, by=args.by)["message"])
        elif args.command == "history":
            for r in history(args.config):
                print(r)
        else:
            password = getpass.getpass("Mật khẩu: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
            print(password_line(args.name, password))
    except NeedsConfirmation as exc:
        print(f"Giá trị bất thường, chưa lưu: {exc} Thêm --confirm nếu đúng.", file=sys.stderr)
        return 3
    except Refused as exc:
        print(f"Chưa lưu: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
