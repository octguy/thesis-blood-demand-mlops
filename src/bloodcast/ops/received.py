"""The data a night received: bring in the new day, notice changes to past days, keep each version with DVC.

With PostgreSQL the entry log and night lock live in the database. Only the local DVC cache holds the files.
With SQLite each store has its own folder next to it, `<store_name>-data/`:
- `received.csv`    the data file as it stood that night (written here when the configuration has `daily_feed: true`)
- `entries.db`      the days entered or corrected by hand, never edited (ops/entry.py)
- `night.lock`      held by the process that runs the nights (`owned`)
- `.dvc/cache/`     every version of that file, by its DVC hash
- `nights/`         one recipe per night: which data, model and calibration made its forecast (tools/restore_night.py)
The folder is a DVC repository of its own, without a remote: `dvc push` of the project cannot reach it, and nothing in
it leaves this machine. It lies in the store's folder, so private data stays under data/private_reports/.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd
import yaml

from .. import hospital, privacy, sources
from ..validate import DataValidationError
from . import database
from .store import Store, _now, ensure_entry_schema

PUBLIC_TOTALS = "public_totals"
TOTALS = ("hospital_daily", PUBLIC_TOTALS)  # the sources with one dated line and one number per day (sources.py)
CONFIRMED = "confirm"  # the action of an entry that only says: the value of this day is right


class NotAccepted(ValueError):
    """What the person who enters numbers can understand and act on. Any other error is for the log."""


class LaterRow(DataValidationError):
    """The file has rows for days that cannot have arrived yet."""

    def __init__(self, days: list[pd.Timestamp], last: pd.Timestamp):
        self.days = days
        super().__init__(f"Tệp dữ liệu có {len(days)} dòng được đọc là ngày sau {last.date()}, dòng đầu là {min(days).date()}. "
                         "Thường là một dòng đã bị ghi hai lần. Bỏ dòng thừa trong tệp nguồn rồi chạy lại")


def folder(store_path: str | Path) -> Path:
    # With a database these files are only the workspace of the machine that runs the night, which may be a new one each time:
    # the night writes its data file again from the source, and what it received before is in the store (received_days).
    if database.is_postgres(store_path):
        return Path(os.environ.get("BLOODCAST_STORE_DIR", "data/ops")) / f"{store_path.partition('#')[2] or 'public'}-data"
    store_path = Path(store_path)
    return store_path.parent / f"{store_path.stem}-data"


# --- 1. Ingest ------------------------------------------------------------------------------------------------------


def limit_rows(ops: dict, source: dict) -> None:
    """How many rows of the file are read: the smaller limit when the operations and the pipeline configuration both
    give one. Entry, receipt and the nightly run all take it from here."""
    most = ops.get("source_nrows")
    if most is not None and (source["name"] != "zenodo_platelet" or type(most) is not int or most < 1):
        raise ValueError("source_nrows requires a positive Zenodo row count")
    if limits := [n for n in (source.get("nrows"), most) if n]:
        source["nrows"] = min(limits)


def upstream(config: str | Path) -> tuple[dict, dict, Path | str]:
    """The operations settings, the source they read and the path of their store."""
    ops = yaml.safe_load(Path(config).read_text(encoding="utf-8"))
    source = yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8"))["source"]
    limit_rows(ops, source)
    store = database.configured(ops)
    if database.is_postgres(store):
        privacy.check_store_url(store, source, config, ops["pipeline_config"])
    else:
        privacy.check_output_dir(store.resolve().parent, source, config, ops["pipeline_config"])
    return ops, source, store


@contextlib.contextmanager
def owned(store_path: str | Path):
    """Try to own the night until this connection closes, even if the process dies."""
    if database.is_postgres(store_path):
        with contextlib.closing(database.connect(store_path, timeout=10)) as con:
            yield bool(con.execute("SELECT pg_try_advisory_lock(?, hashtext(?))", (database.NIGHT_LOCK, con.schema)).fetchone()[0])
        return
    home = folder(store_path)
    home.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(home / "night.lock", timeout=0, isolation_level=None)
    try:
        try:
            con.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            yield False
        else:
            yield True
    finally:
        con.close()


def entry_log(home: Path | str):
    """Append-only entries, reads and recoveries in the data folder or the PostgreSQL store.
    NULL is unknown, 0 is zero. A read records the last entry visible to a night, a recovery a night with no forecast.
    """
    if database.is_postgres(home):
        con = database.connect(home, timeout=60)
        # Saves read committed store state while the night holds the store writer lock.
        con.write_lock = database.ENTRY_LOCK
    else:
        home.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(home / "entries.db", timeout=60, isolation_level=None)
        con.row_factory = sqlite3.Row
    try:
        ensure_entry_schema(con)
        return con
    except BaseException:
        con.close()
        raise


def log_for(store_path: str | Path):
    return contextlib.closing(entry_log(store_path if database.is_postgres(store_path) else folder(store_path)))


# The entries with `first_night`, the first forecast that may use each. That is `used_from` as it was saved. But if the
# night that was reading then made no forecast, what was saved for the night after it is in time for its next attempt.
ENTRIES = """(SELECT e.*, COALESCE((SELECT r.night FROM recoveries r WHERE r.night = date(e.used_from, '-1 day') AND e.day < r.night
    AND e.id > r.after_entry AND e.id <= r.last_entry LIMIT 1), e.used_from) AS first_night FROM entries e) AS eligible"""
# The reads that no recovery has settled.
OPEN_READS = "(SELECT * FROM reads WHERE id > (SELECT COALESCE(MAX(last_read), 0) FROM recoveries)) AS unsettled"


def reading(con, following: pd.Timestamp) -> pd.Timestamp | None:
    """The night that has read its data and whose forecast is not out yet. `following`: the next forecast."""
    night = con.execute(f"SELECT MAX(night) FROM {OPEN_READS}").fetchone()[0]
    return pd.Timestamp(night) if night and pd.Timestamp(night) >= following else None


def latest_entries(con, night=None) -> dict[str, tuple]:
    """{day: (emergency, regular)} from the last entry of each day that the forecast for `night` may use, or simply the
    last one; (None, None) is a day marked unknown. An entry saved after a night read its data is not for that night, also when
    the night is run again or the whole history is replayed from the start. A confirmation enters nothing: the day keeps
    coming from the upstream file, or from the entry before it."""
    rows = database.query(con, f"SELECT * FROM {ENTRIES} WHERE first_night <= ? AND action <> ? ORDER BY id",
                          ("9999" if night is None else str(pd.Timestamp(night).date()), CONFIRMED))
    return {r["day"]: (r["emergency"], r["regular"]) for r in rows}


def pending_totals(store_path, issued: str) -> list[dict]:
    """Only the latest daily totals entered since the forecast. Never open a log for writing or expose its audit fields."""
    postgres = database.is_postgres(store_path)
    path = store_path if postgres else folder(store_path) / "entries.db"
    if not postgres and not path.is_file():
        return []
    with contextlib.closing(database.connect(path, timeout=5, readonly=True)) as log:
        if postgres and not log.columns("entries"):  # the cloud reader has no access to the log
            return []
        return database.query(log, f"""
            SELECT day, emergency + regular AS total, first_night FROM {ENTRIES}
            WHERE first_night > ? AND day <= ? AND id IN
                (SELECT MAX(id) FROM entries WHERE action <> ? GROUP BY day)
            ORDER BY day DESC""", (issued, issued, CONFIRMED))


def confirmation(store_path: str | Path, day, night) -> dict | None:
    """The person's word that the value of `day` is right, if the last thing they said about that day, in time for
    `night`, was a confirmation: of the value already there (entry.confirm) or of an unusual one as it was typed."""
    if not database.is_postgres(store_path) and not (folder(store_path) / "entries.db").exists():
        return None
    with log_for(store_path) as con:
        rows = database.query(con, f"SELECT * FROM {ENTRIES} WHERE day = ? AND first_night <= ? ORDER BY id DESC LIMIT 1",
                              (str(pd.Timestamp(day).date()), str(pd.Timestamp(night).date())))
    return rows[0] if rows and rows[0]["confirmed"] else None


def allowed_gaps(ops: dict, pcfg: dict) -> int | None:
    """Policies have no number of days that may be missing: they fill every gap (A) or ask about each one (B, C)."""
    return None if ops.get("policy") else pcfg.get("validation", {}).get("max_missing_days", 0)


def asks(ops: dict) -> bool:
    """Do the nights of this configuration stop to ask a person about their data (ops/policies.py)?"""
    policy = ops.get("policy") or {}
    return policy.get("kind") in ("checked", "adjusted", "scheduled", "pool") or policy.get("level") in ("S1", "S2", "B", "C")


def marked_unknown(store_path: str | Path, night) -> dict[str, dict]:
    """{day: entry} for every day whose last entry, in time for `night`, says that its number is unknown."""
    if not database.is_postgres(store_path) and not (folder(store_path) / "entries.db").exists():
        return {}
    with log_for(store_path) as con:
        rows = database.query(con, f"SELECT * FROM {ENTRIES} WHERE first_night <= ? AND action <> ? ORDER BY id",
                              (str(pd.Timestamp(night).date()), CONFIRMED))
        last = {r["day"]: r for r in rows}
    return {day: row for day, row in last.items() if row["emergency"] is None}


class MissingWeeks(DataValidationError):
    """Weekday reconstruction cannot identify these missing rows."""


def check_weeks(latest, last) -> None:
    """A whole week lost anywhere leaves the weekday sequence intact."""
    short = (pd.Timestamp(last) - latest).days
    if short >= 7:
        raise MissingWeeks(f"Tệp Zenodo thiếu {short} dòng so với lịch dựng từ thứ trong tuần. "
                           "Tệp không có cột ngày nên không xác định được vị trí thiếu. "
                           "Kiểm tra số dòng từng tháng và đối chiếu với sổ gốc có ngày trước khi chạy lại.")


def refuse_later(source: dict, last, store_path=None) -> None:
    """The file has no dates. The loader counts them from the weekdays, so a row entered twice is read as the same weekday
    of the next week, and every row after it moves too. `last`: the newest day that can have arrived by now."""
    try:
        _, rows = merged(source, {})
    except sources.ZenodoCalendarError as exc:
        check_weeks(exc.last, last)
        raise
    if source["name"] == "zenodo_platelet" and (pd.Timestamp(last) - max(rows)).days >= 7:
        latest = max(rows)
        if store_path is not None:  # A static upstream file may be continued entirely by hand.
            with log_for(store_path) as log:
                entries = latest_entries(log, pd.Timestamp(last) + pd.Timedelta(days=1))
            latest = max(latest, max(map(pd.Timestamp, entries), default=latest))
        check_weeks(latest, last)
    if later := [day for day in rows if day > pd.Timestamp(last)]:
        raise LaterRow(later, pd.Timestamp(last))


def merged(source: dict, entries: dict[str, tuple]) -> tuple[bytes, dict[pd.Timestamp, bytes]]:
    """The header and {day: line} of the upstream file with the entered days in place. The upstream file is only read.
    The last entry of a day stands, also when the upstream file has another value for it."""
    if source["name"] not in ("zenodo_platelet", *TOTALS):
        raise ValueError(f"daily_feed needs a source with one line per day (zenodo_platelet, {', '.join(TOTALS)})")
    header, *lines = Path(source["path"]).read_bytes().splitlines(keepends=True)
    if source["name"] in TOTALS:
        return header, _merged_totals(source, header, lines, entries)
    rows = dict(zip(sources.load(source).exog.index, lines))  # one entry per line, in file order
    names = header.decode("utf-8-sig").strip().split(",")
    end = b"\r\n" if header.endswith(b"\r\n") else b"\n"
    for text, (emergency, regular) in entries.items():
        day = pd.Timestamp(text)
        if emergency is None:
            rows.pop(day, None)
            continue
        if day in rows:
            cells = rows[day].rstrip(b"\r\n").decode().split(",")
        else:  # the weather is not known here and stays empty; a model that uses it gets that of the last day that has it
            marks = {sources.WEEKDAYS[(day.day_of_week + 1) % 7], sources.MONTHS[day.month - 1], f"Y{day.year}"}
            if missing := marks.difference(names):
                raise ValueError(f"Tệp thiếu cột {', '.join(sorted(missing))} để ghi ngày {day:%d/%m/%Y}.")
            cells = ["" if n in ("MaxTemp", "MinTemp", "rainy") else str(int(n in marks)) for n in names]
        cells[names.index("D1")], cells[names.index("D2")] = str(emergency), str(regular)
        rows[day] = ",".join(cells).encode() + end
    return header, dict(sorted(rows.items()))


def _merged_totals(source: dict, header: bytes, lines: list[bytes], entries: dict[str, tuple]) -> dict[pd.Timestamp, bytes]:
    """`merged` for a table of daily totals. An entry has two numbers; this table knows only their sum, so the first is 0."""
    names = [n.strip() for n in header.decode("utf-8-sig").strip().split(",")]
    rows = dict(zip(sources.load(source).demand["date"], lines))
    end = b"\r\n" if header.endswith(b"\r\n") else b"\n"
    for text, (emergency, total) in entries.items():
        day = pd.Timestamp(text)
        if emergency is None:
            rows.pop(day, None)
            continue
        if emergency:
            raise NotAccepted("Ở đây chỉ ghi tổng số mỗi ngày: nhập tổng vào ô thường, và 0 vào ô cấp cứu.")
        cells = rows[day].rstrip(b"\r\n").decode().split(",") if day in rows else [""] * len(names)
        cells[names.index("date")], cells[names.index(total_column(source))] = str(day.date()), str(total)
        rows[day] = ",".join(cells).encode() + end
    return dict(sorted(rows.items()))


def total_column(source: dict) -> str:
    """The column of the file that holds the total of the day."""
    return source["column"] if source["name"] == PUBLIC_TOTALS else hospital.daily_column(source)


def both_numbers(source: dict, demand: pd.DataFrame) -> pd.DataFrame:
    """The two numbers of an entry, as the columns `emergency` and `regular`, for every day of the source."""
    units = demand.pivot(index="date", columns="series", values="y")
    if source["name"] in TOTALS:
        total = units[source["column"] if source["name"] == PUBLIC_TOTALS else f"{source['product']}_ALL"]
        return pd.DataFrame({"emergency": total * 0, "regular": total})
    return units[["platelet_emergency", "platelet_regular"]].set_axis(["emergency", "regular"], axis=1)


def read(source: dict, content: bytes) -> sources.SourceData:
    """What the loader of the nightly run makes of this content."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "received.csv"
        path.write_bytes(content)
        return sources.load({**source, "path": str(path)})


def _read_back(source: dict, content: bytes, days: list[pd.Timestamp], entries: dict[str, tuple]) -> None:
    """The public file has no dates: the loader counts them from the weekdays. Refuse a file that it reads as other days."""
    if (most := source.get("nrows")) and len(days) > most:
        raise NotAccepted(f"Hệ thống chỉ được đặt để đọc {most} ngày, nên chưa nhận thêm ngày mới. Hãy báo người phụ trách hệ thống.")  # source_nrows
    before = [pd.Timestamp(source["start_date"]) - pd.Timedelta(days=1), *days]
    if source["name"] not in TOTALS and (gap := next(((a, b) for a, b in zip(before, days) if (b - a).days > 7), None)):
        first, last = (d.strftime("%d/%m/%Y") for d in (gap[0] + pd.Timedelta(days=1), gap[1] - pd.Timedelta(days=1)))
        raise NotAccepted(f"Chưa có số từ {first} đến {last}. Thiếu từ 7 ngày liền thì hệ thống không biết chắc các số sau đó là của ngày nào. "
                          "Nhập ít nhất một ngày ở giữa trước, hoặc nhập cùng một bảng.")
    units = both_numbers(source, read(source, content).demand)
    typed = {pd.Timestamp(d): v for d, v in entries.items() if pd.Timestamp(d) in units.index}
    if list(units.index) != days or any(tuple(units.loc[d]) != v for d, v in typed.items()):
        raise ValueError("đọc lại tệp không ra đúng các ngày và số đã nhập.")


def file_until(source: dict, entries: dict[str, tuple], before) -> bytes:
    """The data file as it stands on the evening before `before`: header and the lines of earlier days."""
    header, rows = merged(source, entries)
    lines = [line for day, line in rows.items() if day < pd.Timestamp(before)]
    if not lines:
        raise ValueError(f"The source has no day before {pd.Timestamp(before).date()}")
    end = b"\r\n" if header.endswith(b"\r\n") else b"\n"
    content = header + b"".join(line if line.endswith(b"\n") else line + end for line in lines[:-1]) + lines[-1]
    if entries:  # without them these are the first lines of a file that was read the same way
        _read_back(source, content, [day for day in rows if day < pd.Timestamp(before)], entries)
    return content


def receive(source: dict, target: Path, before, night: bool = False, restart: bool = False, *, store_path=None) -> None:
    """Write what is known on the evening before `before`: the upstream file and the days entered by hand.
    `night`: the forecast for `before` is about to be made from it; entries saved later are not in it.
    `restart`: the store starts again, so no night has read anything yet. The entries stay."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(entry_log(store_path if database.is_postgres(store_path) else target.parent)) as con:
        con.execute("BEGIN IMMEDIATE")  # an entry is either saved before this, or knows that it came after
        if restart:
            con.execute("INSERT INTO recoveries (last_read, at) SELECT id, ? FROM reads ORDER BY id DESC LIMIT 1", (_now(),))
        entries = latest_entries(con, before)
        content = file_until(source, entries, before)
        if night:
            con.execute("INSERT INTO reads (night, last_entry) SELECT ?, COALESCE(MAX(id), 0) FROM entries",
                        (str(pd.Timestamp(before).date()),))
        con.execute("COMMIT")
    partial = target.with_suffix(".part")
    partial.write_bytes(content)
    partial.replace(target)


def note_spent(releases: list[dict], note: str, last_run_day) -> bool:
    """Has this release note already let a corrected past day through, on another evening? One approval is for one correction: the note
    stays in the environment of the service, and would otherwise pass every later one unseen."""
    return any(r.get("note") == note and r.get("accepted") and r["accepted"].get("last_run_day") != last_run_day for r in releases)


def next_night(store_path: str | Path) -> pd.Timestamp | None:
    """The day of the next forecast. None before the store has been started."""
    if not database.exists(store_path):
        return None
    store = Store(store_path, readonly=True)
    try:
        state = store.get_state()
    except sqlite3.OperationalError:  # no tables yet
        state = {}
    finally:
        store.conn.close()
    if state.get("last_run_day"):
        return pd.Timestamp(state["last_run_day"]) + pd.Timedelta(days=1)
    return pd.Timestamp(state["ops_start"]) if state else None


def give_up(store_path: str | Path) -> None:
    """The nights that read their data and made no forecast, stopped or killed: they have to read again. What was entered
    since then for the night after is in time after all. Only for whoever ran these nights, or holds the store (`owned`)."""
    issued = next_night(store_path)
    with log_for(store_path) as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute(f"""INSERT INTO recoveries (last_read, night, after_entry, last_entry, at)
            SELECT (SELECT MAX(id) FROM reads), night, MIN(last_entry), (SELECT COALESCE(MAX(id), 0) FROM entries), ?
            FROM {OPEN_READS} WHERE night >= ? GROUP BY night""", (_now(), "" if issued is None else str(issued.date())))
        con.execute("COMMIT")


# --- 2. What changed since the last night ---------------------------------------------------------------------------


def day_digests(data: sources.SourceData) -> dict[str, str]:
    """SHA-256 of everything the loader read for each day, all series and outside variables included."""
    table = data.demand.pivot(index="date", columns="series", values="y")
    if not data.exog.empty:
        table = table.join(data.exog, how="outer")
    names = [str(c) for c in table.columns]
    return {
        str(day.date()): hashlib.sha256(repr([*zip(names, map(float, values))]).encode()).hexdigest()
        for day, *values in table.sort_index().itertuples(name=None)
    }


def changes(store, digests: dict[str, str], expected=None) -> dict[str, list[str]] | None:
    """Days that are new, late, changed or removed. Late: not received before, although an earlier night should have
    had it, so it is older than a day already received or than `expected`, the day this night waits for.
    None when the store has no record of what it received before."""
    known = {r["date"]: r["sha256"] for r in store.query("SELECT date, sha256 FROM received_days")}
    if not known:
        return None
    due = max(known) if expected is None else max(max(known), str(pd.Timestamp(expected).date()))
    return {
        "new": [d for d in digests if d not in known and d >= due],
        "late": [d for d in digests if d not in known and d < due],
        "changed": [d for d in digests if d in known and digests[d] != known[d]],
        "removed": sorted(set(known) - set(digests)),
    }


def remember(store, digests: dict[str, str], found: dict | None) -> None:
    """Inside the transaction that used the data."""
    write = digests if found is None else {d: digests[d] for k in ("new", "late", "changed") for d in found[k]}
    for day, sha in write.items():
        store.insert("received_days", {"date": day, "sha256": sha}, replace=True)
    for day in (found or {}).get("removed", []):
        store.conn.execute("DELETE FROM received_days WHERE date = ?", (day,))


# --- 3. DVC versions ------------------------------------------------------------------------------------------------


def _dvc(cwd: Path, *args: str) -> None:
    # Only the settings in this folder count: a remote set up for the user or the machine must not apply here.
    alone = str(cwd / ".dvc" / "tmp" / "no-config")
    env = {**os.environ, "DVC_NO_ANALYTICS": "1", "DVC_GLOBAL_CONFIG_DIR": alone, "DVC_SYSTEM_CONFIG_DIR": alone,
           "DVC_SITE_CACHE_DIR": str(cwd / ".dvc" / "tmp" / "site"),
           "LOGNAME": os.environ.get("LOGNAME") or "bloodcast"}  # DVC asks who runs it; a container user may have no name
    done = subprocess.run([sys.executable, "-m", "dvc", *args], cwd=cwd, env=env, capture_output=True, text=True)
    if done.returncode:
        said = [line for line in done.stderr.splitlines() if line.strip() and "dvc.org/support" not in line]
        raise RuntimeError(f"dvc {args[0]} failed: {' '.join(said)[-500:]}")


def _repository(home: Path, cache: Path | None = None) -> None:
    (home / ".dvc").mkdir(parents=True, exist_ok=True)
    config = "[core]\n    no_scm = True\n    analytics = false\n"
    if cache:
        config += f"[cache]\n    dir = {cache.resolve()}\n"
    if not (home / ".dvc" / "config").exists():
        (home / ".dvc" / "config").write_text(config, encoding="utf-8")


def _cached(cache: Path, md5: str) -> Path:
    return cache / "files" / "md5" / md5[:2] / md5[2:]


def add_version(home: Path, path: str | Path, sha256: str, cache: Path | None = None) -> dict:
    """Store the file a night is about to use as a DVC version. The same content is the same version.
    `cache`: keep it among the versions of another folder."""
    from ..pipeline import _file_sha256

    path, home = Path(path), Path(home)
    _repository(home, cache)
    (home / ".gitignore").write_text("*\n", encoding="utf-8")  # the project's rules let *.dvc files through
    kept = home / f"received{path.suffix}"
    if path.resolve() != kept.resolve():
        shutil.copyfile(path, kept)
    if _file_sha256(kept) != sha256:
        raise RuntimeError("The data file changed while the night was reading it. Run the night again.")
    pointer = home / f"{kept.name}.dvc"
    out = yaml.safe_load(pointer.read_text(encoding="utf-8"))["outs"][0] if pointer.exists() else {}
    if hashlib.md5(kept.read_bytes()).hexdigest() != out.get("md5") or not _cached(cache or home / ".dvc" / "cache", out["md5"]).exists():
        _dvc(home, "add", kept.name)
        out = yaml.safe_load(pointer.read_text(encoding="utf-8"))["outs"][0]
    return {"dvc_md5": out["md5"], "size": out["size"], "sha256": sha256, "file": kept.name}


def restore_version(home: Path, version: dict, target: Path) -> Path:
    """Bring one version back with `dvc checkout`, in a folder of its own, and check its SHA-256."""
    from ..pipeline import _file_sha256

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        _repository(work, cache=Path(home) / ".dvc" / "cache")
        out = {"md5": version["dvc_md5"], "size": version["size"], "hash": "md5", "path": version["file"]}
        (work / f"{version['file']}.dvc").write_text(yaml.safe_dump({"outs": [out]}), encoding="utf-8")
        _dvc(work, "checkout")
        if (found := _file_sha256(work / version["file"])) != version["sha256"]:
            raise RuntimeError(f"The restored file has SHA-256 {found}, the night recorded {version['sha256']}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(work / version["file"], target)
    return target


# --- 4. Recipes -----------------------------------------------------------------------------------------------------


def recipe_text(recipe: dict) -> str:
    return json.dumps(recipe, sort_keys=True, ensure_ascii=False, default=str)


def recipe_path(home: Path, digest: str) -> Path:
    return Path(home) / "nights" / f"{digest}.json"


def write_recipe(home: Path, text: str) -> str:
    digest = hashlib.sha256(text.encode()).hexdigest()
    path = recipe_path(home, digest)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return digest


def read_recipe(home: Path, digest: str) -> dict:
    text = recipe_path(home, digest).read_text(encoding="utf-8")
    if hashlib.sha256(text.encode()).hexdigest() != digest:
        raise RuntimeError(f"The recipe {digest[:12]} was edited after the night")
    return json.loads(text)
