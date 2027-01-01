"""Kho dữ liệu vận hành (tệp SQLite, hoặc PostgreSQL khi có BLOODCAST_STORE_URL; database.py): nơi hệ thống ghi dự báo, số thực tế, kết quả giám sát, cảnh báo
và lịch sử model. API và dashboard chỉ đọc từ đây.

Bảng:
- forecasts:     mỗi đêm, dự báo cho ngày mai: trung vị và khoảng dự báo [lower, upper] của model,
                 cùng khoảng phục vụ đã hiệu chỉnh [served_lower, served_upper] (ops/calibration.py; trống nếu
                 không bật hiệu chỉnh). Vai trò champion = đang dùng thật, challenger = chạy thử
                 issued_at, git_head, config_sha256, flow_run_id: giờ thật (UTC) và bản phát hành đã tạo ra dòng đó;
                 trace_id: trace MLflow của lần suy luận (trống nếu không lấy mẫu)
- actuals:       số thực tế của mỗi ngày (về sau một ngày)
- monitoring:    so sánh dự báo của champion với thực tế, từng ngày (abs_error: |trung vị − thực tế|,
                 covered: thực tế nằm trong khoảng của model; served_covered: trong khoảng phục vụ)
- alerts:        cảnh báo sinh ra bởi các quy tắc giám sát
- incident_history: trạng thái cảnh báo đang mở tại thời điểm phát hành từng dự báo
- model_events:  train, quality gate, chạy shadow, promote, reject, và can thiệp thủ công (rollback, pause, resume)
                 khi cấu hình có `policy` (ops/policies.py): thêm comparison, proposal, refit_invalid, refit_blocked
- night_runs:    (runner, runner_id, log_url: cái gì đã chạy đêm đó, mã của nó, chỗ xem nhật ký) siêu dữ liệu vận hành: mỗi lần chạy một đêm (giờ thật, số giây, ok / failed, lớp lỗi); không ảnh hưởng quyết định nào
- night_details: đầu vào của mỗi đêm (số dòng nguồn đã thấy, SHA-256 của chúng, ngày vừa nhận, có phải điền không,
                 toàn bộ đặc trưng), hiệu chỉnh, dự báo 7 và 30 ngày, số giây từng bước; ghi trong cùng giao dịch của đêm
- received_days: SHA-256 của mỗi ngày dữ liệu đã nhận, để biết ngày nào mới, đến muộn hay bị sửa
- data_versions: phiên bản dữ liệu (DVC) của mỗi đêm, công thức chạy lại đêm đó và lần chạy MLflow của nó
- state:         trạng thái vận hành giữa các đêm (champion, challenger, shadow, lần train cuối...),
                 để mỗi đêm là một lần chạy độc lập do scheduler gọi
recorded_at: giờ thật (UTC) lúc ghi dòng. Dòng có từ trước khi thêm các cột này để trống, không đoán giá trị.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import zipfile
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from . import database

# A second process (a manual control behind the nightly run, the API reading) waits this long for the lock
# instead of failing at once with "database is locked".
BUSY_TIMEOUT_SECONDS = 120
# Scored days that one snapshot may hold. The forecast page compares a year, and needs the 7 days before it and one more day for
# each day that cannot be compared because a number is missing: two years leave room for that.
SNAPSHOT_DAYS = 2 * 366

SCHEMA = """
CREATE TABLE IF NOT EXISTS forecasts (
    target_date TEXT, series TEXT, role TEXT, model_version TEXT,
    lower REAL, forecast REAL, upper REAL, served_lower REAL, served_upper REAL, created_for TEXT,
    issued_at TEXT, git_head TEXT, config_sha256 TEXT, flow_run_id TEXT, trace_id TEXT,
    PRIMARY KEY (target_date, series, role)
);
CREATE TABLE IF NOT EXISTS actuals (
    date TEXT, series TEXT, y REAL, recorded_at TEXT, PRIMARY KEY (date, series)
);
CREATE TABLE IF NOT EXISTS monitoring (
    date TEXT PRIMARY KEY, model_version TEXT, lower REAL, forecast REAL, upper REAL, actual REAL,
    abs_error REAL, score REAL, covered INTEGER,
    rolling_score REAL, rolling_coverage REAL,
    served_lower REAL, served_upper REAL, served_covered INTEGER, served_rolling_coverage REAL,
    recorded_at TEXT
);
CREATE TABLE IF NOT EXISTS alerts (
    date TEXT, rule TEXT, level TEXT, value REAL, threshold REAL, detail TEXT, recorded_at TEXT
);
CREATE TABLE IF NOT EXISTS incident_history (
    forecast_date TEXT PRIMARY KEY, incidents TEXT, psi_demand REAL, psi_checked_date TEXT, recorded_at TEXT
);
CREATE TABLE IF NOT EXISTS model_events (
    date TEXT, event TEXT, model_version TEXT, details TEXT, recorded_at TEXT
);
CREATE TABLE IF NOT EXISTS gate_evidence (
    event_row INTEGER PRIMARY KEY, files BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS state (
    key TEXT PRIMARY KEY, value TEXT
);
CREATE TABLE IF NOT EXISTS night_details (
    forecast_date TEXT PRIMARY KEY, flow_run_id TEXT,
    rows_seen INTEGER, rows_new INTEGER, observed_date TEXT, observed_value REAL, data_seen_sha256 TEXT,
    imputed INTEGER, imputed_value REAL, impute_rule TEXT, impute_reason TEXT,
    features TEXT, calibration TEXT, step_seconds TEXT, recorded_at TEXT, evidence TEXT, baseline TEXT, outlook TEXT
);
CREATE TABLE IF NOT EXISTS received_days (
    date TEXT PRIMARY KEY, sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS data_versions (
    forecast_date TEXT PRIMARY KEY, dvc_md5 TEXT, file_sha256 TEXT, last_data_date TEXT, row_count INTEGER,
    late_days TEXT, changed_days TEXT, removed_days TEXT, recipe TEXT, mlflow_run_id TEXT, evidence TEXT,
    recorded_at TEXT
);
CREATE TABLE IF NOT EXISTS night_runs (
    attempt_id TEXT PRIMARY KEY, forecast_date TEXT, started_at TEXT, finished_at TEXT, seconds REAL,
    status TEXT, error_class TEXT, error_message TEXT, flow_run_id TEXT, runner TEXT, runner_id TEXT, log_url TEXT
);
"""

# Columns added after the first release: a store made before them gets them when it is next opened for writing.
# Rows already there stay empty in these columns; nothing is guessed.
RECORDED = ("actuals", "monitoring", "alerts", "incident_history", "model_events", "night_details",
            "data_versions")
ADDED_COLUMNS = {
    "forecasts": ("issued_at", "git_head", "config_sha256", "flow_run_id", "trace_id"),
    **{table: ("recorded_at",) for table in RECORDED},
    "night_details": ("recorded_at", "evidence", "baseline", "outlook"),
    "night_runs": ("runner", "runner_id", "log_url"),
}


# What INSERT OR REPLACE replaces by, where the database has no such statement.
KEYS = {
    "forecasts": ("target_date", "series", "role"), "actuals": ("date", "series"), "monitoring": ("date",),
    "incident_history": ("forecast_date",), "gate_evidence": ("event_row",), "state": ("key",),
    "night_details": ("forecast_date",), "received_days": ("date",), "data_versions": ("forecast_date",), "night_runs": ("attempt_id",),
}


KEYS_AND_LOGS = (*KEYS, "alerts", "model_events")  # tables in the SQLite store itself
LATER_TABLES = ("received_days", "data_versions")  # a PostgreSQL store from before them gets them when a night opens it
ENTRY_TABLES = ("entries", "reads", "recoveries")  # in its companion entries.db

ENTRY_SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, action TEXT NOT NULL,
    emergency INTEGER, regular INTEGER, old_known INTEGER NOT NULL, old_emergency INTEGER, old_regular INTEGER,
    reason TEXT, confirmed INTEGER NOT NULL, entered_by TEXT NOT NULL, entered_at TEXT NOT NULL,
    dvc_md5 TEXT NOT NULL, file_sha256 TEXT NOT NULL, used_from TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reads (id INTEGER PRIMARY KEY, night TEXT NOT NULL, last_entry INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS recoveries (
    id INTEGER PRIMARY KEY, last_read INTEGER NOT NULL, night TEXT, after_entry INTEGER, last_entry INTEGER, at TEXT NOT NULL
);
"""


def _create_schema(conn) -> None:
    """A role that may use an existing schema need not be allowed to create one, and PostgreSQL asks for that right even
    with IF NOT EXISTS."""
    name = conn.schema or "public"
    if not conn.execute("SELECT 1 FROM pg_namespace WHERE nspname = ?", (name,)).fetchone():
        conn.script(f'CREATE SCHEMA IF NOT EXISTS "{name}"')


def ensure_entry_schema(conn) -> None:
    if not isinstance(conn, database.Postgres):
        conn.executescript(ENTRY_SCHEMA)
    elif not conn.has_table("recoveries"):
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.lock(database.ENTRY_LOCK)
            _create_schema(conn)
            # These tables already have a stable id, including when copied from SQLite.
            conn.script(ENTRY_SCHEMA.replace(" AUTOINCREMENT", "").replace(
                "id INTEGER PRIMARY KEY", "id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY").replace("INTEGER", "BIGINT"))
            # It names who typed what. The reader is given every new table (cloud._grant_reader), but not these.
            if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = ?", (database.READER,)).fetchone():
                conn.script(f'REVOKE ALL ON {", ".join(ENTRY_TABLES)} FROM "{database.READER}"')


def _columns(conn, table: str) -> set[str]:
    if isinstance(conn, database.Postgres):
        return conn.columns(table)
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def has_table(conn, name: str) -> bool:
    if isinstance(conn, database.Postgres):
        return conn.has_table(name)
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchall())


def _missing_columns(conn) -> list[tuple[str, str]]:
    return [
        (table, column) for table, columns in ADDED_COLUMNS.items()
        for column in columns if column not in _columns(conn, table)
    ]


def _ensure_schema(conn) -> None:
    """Create missing tables and add missing columns."""
    if isinstance(conn, database.Postgres):
        # The last tables of the first and of the later schema; the role that runs a night need not own the schema.
        if not (conn.has_table("night_runs") and conn.has_table("data_versions")):
            conn.execute("BEGIN IMMEDIATE")  # two processes may start on an empty database
            with conn:
                _create_schema(conn)
                conn.script(database.postgres_schema(SCHEMA))
        ensure_entry_schema(conn)
    else:
        conn.executescript(SCHEMA)
    if _missing_columns(conn):
        conn.execute("BEGIN IMMEDIATE")
        with conn:
            for table, column in _missing_columns(conn):  # again under the lock: another process may have done it
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path, reset: bool = False, readonly: bool = False):
        self.path = path = path if database.is_postgres(path) else Path(path)
        if readonly:
            # API và dashboard chỉ đọc: mở ở chế độ read-only, không tạo bảng, không cần quyền ghi thư mục.
            self.conn = database.connect(path, BUSY_TIMEOUT_SECONDS, readonly=True)
            return
        if database.is_postgres(path):
            self.conn = database.connect(path, BUSY_TIMEOUT_SECONDS)
            if reset:
                self.conn.execute("BEGIN IMMEDIATE")
                with self.conn:
                    # Replay starts the forecasts over. The entry log survives, as it does beside a SQLite store.
                    self.conn.script(f"DROP TABLE IF EXISTS {', '.join(KEYS_AND_LOGS)}")
            _ensure_schema(self.conn)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if reset and path.exists():
            path.unlink()
        self.conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_SECONDS)
        _ensure_schema(self.conn)

    @contextmanager
    def write(self):
        """Hold the write lock from the first read, so no other writer can act on the same state."""
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN IMMEDIATE")
        with self.conn:
            yield

    @contextmanager
    def attempt(self):
        """Part of a transaction that can fail on its own: all it wrote is taken back, and what came before stays."""
        self.conn.execute("SAVEPOINT attempt")
        try:
            yield
        except BaseException:
            self.conn.execute("ROLLBACK TO SAVEPOINT attempt")
            self.conn.execute("RELEASE SAVEPOINT attempt")
            raise
        self.conn.execute("RELEASE SAVEPOINT attempt")

    def insert(self, table: str, row: dict, replace: bool = False) -> None:
        if table in RECORDED:
            row = {**row, "recorded_at": _now()}
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        verb = "INSERT OR REPLACE" if replace else "INSERT"
        if replace and isinstance(self.conn, database.Postgres):
            verb, keys = "INSERT", KEYS[table]
            self.conn.execute(
                f"DELETE FROM {table} WHERE {' AND '.join(f'{k} = ?' for k in keys)}", [row[k] for k in keys])
        self.conn.execute(
            f"{verb} INTO {table} ({cols}) VALUES ({marks})", list(row.values())
        )

    def event(self, date, event: str, version, **details) -> None:
        self.insert(
            "model_events",
            {
                "date": str(date),
                "event": event,
                "model_version": str(version),
                "details": json.dumps(details, ensure_ascii=False, default=str),
            },
        )

    def get_state(self) -> dict:
        return {
            r["key"]: json.loads(r["value"])
            for r in self.query("SELECT key, value FROM state")
        }

    def set_state(self, state: dict) -> None:
        for k, v in state.items():
            self.insert(
                "state", {"key": k, "value": json.dumps(v, default=str)}, replace=True
            )

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        return database.query(self.conn, sql, params)

    def outlooks(self, first: str = "0001-01-01", last: str = "9999-12-31") -> dict:
        """Plans as issued, including when a read-only client opens a pre-upgrade store."""
        if "outlook" not in _columns(self.conn, "night_details"):
            return {}
        rows = self.query(
            "SELECT forecast_date, outlook FROM night_details WHERE forecast_date BETWEEN ? AND ? AND outlook IS NOT NULL",
            (first, last),
        )
        return {r["forecast_date"]: json.loads(r["outlook"]) for r in rows}

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.commit()
        self.conn.close()


# --- Nhật ký các lần chạy đêm (night_runs) --------------------------------------------------------------------
# Mỗi lần thử chạy một đêm có một dòng, ghi bằng kết nối riêng ngoài giao dịch của đêm: dòng "started" được ghi
# trước khi chạy, rồi cập nhật thành "ok" hoặc "failed" sau khi đêm đã commit hoặc rollback. Riêng "ok" còn được ghi
# ngay trong giao dịch của đêm (`night_committed`): bị hủy sau khi commit thì lần đó vẫn là "ok". Tiến trình bị giết đột
# ngột để lại dòng "started" không bao giờ hoàn tất; `close_stale_attempts` đóng nó trước đêm kế tiếp, không bịa giờ
# kết thúc. Mỗi ngày dự báo có đúng một dòng "ok". Ghi nhật ký lỗi không bao giờ che lỗi gốc hay làm hỏng đêm tốt.

NIGHT_LOG_TIMEOUT_SECONDS = 10  # the start row must not hold a night back
NIGHT_LOG_END_TIMEOUT_SECONDS = BUSY_TIMEOUT_SECONDS  # the end row may wait: the night is already over


def _close_stale(conn) -> int:
    """Close every row still "started". The night was committed if its champion forecast exists: the newest such
    attempt is the one that issued it, unless another attempt already counts as the successful one."""
    rows = conn.execute(
        "SELECT rowid, forecast_date FROM night_runs WHERE status = 'started' ORDER BY rowid DESC"
    ).fetchall()
    for rowid, day in rows:
        issued = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM forecasts WHERE target_date = :day AND role = 'champion')"
            " AND NOT EXISTS (SELECT 1 FROM night_runs WHERE forecast_date = :day AND status = 'ok')", {"day": day},
        ).fetchone()[0]
        conn.execute(
            "UPDATE night_runs SET status = ?, error_class = ?, error_message = ? WHERE rowid = ?",
            ("ok", None, "forecast committed; end not recorded", rowid) if issued
            else ("interrupted", "ProcessEnded", "the process ended before the night finished", rowid),
        )
    return len(rows)


def close_stale_attempts(path: str | Path) -> int:
    """Settle attempts whose process died, before a new night starts. Returns how many rows were changed.

    An attempt that is in fact still running corrects its own row when it ends (`night_finished`).
    """
    import logging

    try:
        conn = database.connect(path, NIGHT_LOG_TIMEOUT_SECONDS)
        try:
            _ensure_schema(conn)
            with conn:
                return _close_stale(conn)
        finally:
            conn.close()
    except Exception:
        logging.getLogger(__name__).warning("Could not close stale attempts in %s", path, exc_info=True)
        return 0


def started_by(attempt: str, flow_run_id: str | None) -> tuple[str, str, str | None]:
    """(what started this attempt, its own id there, where its log is). A deployment without Prefect says it in the environment
    (cloud._who_runs); a command by hand has only the id of the attempt. The address of a Prefect belongs to the reader, not to
    the store, so the dashboard adds it."""
    if runner := os.environ.get("BLOODCAST_RUNNER"):
        return runner, os.environ.get("BLOODCAST_RUNNER_ID") or attempt, os.environ.get("BLOODCAST_RUNNER_LOG") or None
    return ("Prefect", flow_run_id, None) if flow_run_id else ("command", attempt, None)


def night_started(path: str | Path, forecast_date: str, flow_run_id: str | None = None) -> tuple:
    """Record the start and return what `night_finished` needs. If the store is locked by another writer the start
    row cannot be written; the finishing call then writes the whole row, so a night that fails on the lock is seen."""
    import logging
    import time
    import uuid

    attempt, began = uuid.uuid4().hex, _now()
    try:
        conn = database.connect(path, NIGHT_LOG_TIMEOUT_SECONDS)
        try:
            _ensure_schema(conn)  # also upgrades a store from before this table
            with conn:
                _close_stale(conn)
                conn.execute(
                    "INSERT INTO night_runs (attempt_id, forecast_date, started_at, status, flow_run_id, runner, runner_id, log_url)"
                    " VALUES (?, ?, ?, 'started', ?, ?, ?, ?)",
                    (attempt, str(forecast_date), began, flow_run_id, *started_by(attempt, flow_run_id)),
                )
        finally:
            conn.close()
    except Exception:
        logging.getLogger(__name__).warning("Could not record the start of night %s", forecast_date, exc_info=True)
    return attempt, began, str(forecast_date), flow_run_id, time.monotonic()


def night_committed(store: Store, started: tuple) -> None:
    """Mark this attempt successful inside the night's own transaction, so the outcome and the forecast it issued are
    committed or rolled back together. A process stopped after the commit leaves an "ok" row without an end."""
    attempt, began, forecast_date, flow_run_id, _ = started
    note = "forecast committed; end not recorded"  # `night_finished` clears it
    done = store.conn.execute(
        "UPDATE night_runs SET status = 'ok', error_class = NULL, error_message = ? WHERE attempt_id = ?",
        (note, attempt),
    )
    if done.rowcount == 0:  # the start row could not be written
        store.conn.execute(
            "INSERT INTO night_runs (attempt_id, forecast_date, started_at, status, error_message, flow_run_id, runner, runner_id, log_url)"
            " VALUES (?, ?, ?, 'ok', ?, ?, ?, ?, ?)", (attempt, forecast_date, began, note, flow_run_id, *started_by(attempt, flow_run_id)),
        )


def night_finished(path: str | Path, started: tuple | None, error: BaseException | None = None) -> None:
    import logging
    import time

    if started is None:
        return
    attempt, began, forecast_date, flow_run_id, t0 = started
    message = ""
    if error is not None:
        message = (str(error).strip().splitlines() or [""])[0][:200]
    values = (
        _now(), round(time.monotonic() - t0, 3), "ok" if error is None else "failed",
        None if error is None else type(error).__name__, message or None,
    )
    try:
        conn = database.connect(path, NIGHT_LOG_END_TIMEOUT_SECONDS)
        try:
            with conn:
                if error is not None and conn.execute(
                    "SELECT 1 FROM night_runs WHERE attempt_id = ? AND status = 'ok'", (attempt,)
                ).fetchone():  # stopped after its forecast was committed: the night itself succeeded
                    values = (*values[:2], "ok", None, f"forecast committed; then {type(error).__name__}")
                done = conn.execute(
                    "UPDATE night_runs SET finished_at=?, seconds=?, status=?, error_class=?, error_message=?"
                    " WHERE attempt_id=?", (*values, attempt),
                )
                if done.rowcount == 0:  # the start row could not be written
                    conn.execute(
                        "INSERT INTO night_runs (attempt_id, forecast_date, started_at, finished_at, seconds, status,"
                        " error_class, error_message, flow_run_id, runner, runner_id, log_url) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (attempt, forecast_date, began, *values, flow_run_id, *started_by(attempt, flow_run_id)),
                    )
        finally:
            conn.close()
    except Exception:
        logging.getLogger(__name__).warning("Could not record the end of attempt %s", attempt, exc_info=True)


NIGHT_RUNS_SQL = """
SELECT n.forecast_date, n.started_at, n.finished_at, n.seconds,
       CASE WHEN n.status = 'started' AND EXISTS (SELECT 1 FROM night_runs m WHERE m.rowid > n.rowid)
            THEN 'interrupted' ELSE n.status END AS status,
       n.error_class, n.error_message, n.flow_run_id
FROM night_runs n ORDER BY n.rowid
"""



# --- Sao lưu và khôi phục -------------------------------------------------------------------------------------
# Một bản sao lưu là một thư mục (hoặc tệp tar) gồm các phần ("ops", "mlflow", "prefect"), mỗi phần là một cây tệp
# chép từ một volume, cộng MANIFEST.json ghi SHA-256 của từng tệp. Tệp SQLite được chép bằng API backup của SQLite,
# nên là một bản nhất quán dù có tệp -wal hay -journal đi kèm. Người gọi phải dừng mọi tiến trình ghi trước khi chép
# để các phần thuộc cùng một thời điểm (./demo backup làm việc này).

MANIFEST = "MANIFEST.json"
BACKUP_FORMAT = 1
SQLITE_SUFFIXES = (".db", ".sqlite", ".sqlite3")
SIDECARS = ("-wal", "-shm", "-journal")
RESTORE_NEW, RESTORE_OLD = ".restore-new", ".restore-old"


def target_coverage(state: dict) -> float | None:
    """The share of days the interval aims at, as stored; else from the stored quantiles; else unknown."""
    if state.get("nominal_coverage") is not None:
        return float(state["nominal_coverage"])
    quantiles = state.get("quantiles")
    return round(float(quantiles[-1]) - float(quantiles[0]), 4) if quantiles else None


def issued_late(issued_at: str | None, target_date: str) -> bool:
    """Was this forecast made after its day had begun in the hospital (UTC+7)? Only a live system can be late: a replay makes the
    forecasts of a past year today. A row without a time says nothing."""
    if not issued_at:
        return False
    made = datetime.fromisoformat(issued_at)
    made = made if made.tzinfo else made.replace(tzinfo=UTC)
    return made.astimezone(timezone(timedelta(hours=7))).strftime("%Y-%m-%d") >= str(target_date)[:10]


def reported_days(store, days: int | None = None) -> list[dict]:
    """The error to report for each day, oldest first: the champion forecast that was issued against the latest value
    received for that day. `scored` says how the day got its value:
    - on time:   the night after it, as in `monitoring`
    - late:      the value came after that night. The forecast is scored all the same, so a day when the data feed
                 failed is not left out of the MAE. It has no pinball score or rolling value.
    - corrected: the value was changed later. `actual` is the new value, `first_actual` the one the night used.
    `monitoring` itself is never rewritten: alerts, shadow decisions and calibration used the values known then.
    """
    rows = store.query(
        """SELECT f.target_date AS date, f.model_version, f.lower, f.forecast, f.upper, a.y AS actual,
                  ABS(f.forecast - a.y) AS abs_error, m.score, m.covered, m.rolling_score, m.rolling_coverage,
                  f.served_lower, f.served_upper, m.served_covered, m.served_rolling_coverage, m.recorded_at,
                  m.actual AS first_actual, f.issued_at,
                  CASE WHEN m.date IS NULL THEN 'late' WHEN m.actual <> a.y THEN 'corrected' ELSE 'on time' END AS scored
           FROM forecasts f JOIN actuals a ON a.date = f.target_date AND a.series = f.series
           LEFT JOIN monitoring m ON m.date = f.target_date
           WHERE f.role = 'champion' ORDER BY f.target_date DESC LIMIT ?""",
        (10**9 if days is None else days,),  # all of them: a negative limit means that in SQLite only
    )
    return rows[::-1]


EXPORT_TABLES = ("forecasts", "actuals", "monitoring", "alerts", "incident_history", "model_events", "night_runs",
                 "night_details", "data_versions")


def export_zip(path: str | Path) -> bytes:
    """Every table as stored (one CSV each), the state and a manifest, read in one transaction.

    Written without timestamps, so identical store content gives identical bytes.
    """
    s = Store(path, readonly=True)
    files: dict[str, tuple[bytes, int]] = {}
    try:
        s.conn.execute("BEGIN")
        for table in EXPORT_TABLES:
            try:
                cur = s.conn.execute(f"SELECT * FROM {table} ORDER BY rowid")
            except sqlite3.OperationalError:  # older stores lack some tables
                if isinstance(s.conn, database.Postgres):  # there it means a real failure
                    raise
                continue
            out = io.StringIO()
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(d[0] for d in cur.description)
            rows = cur.fetchall()
            writer.writerows(rows)
            files[f"{table}.csv"] = (out.getvalue().encode(), len(rows))
        try:
            state = {r["key"]: json.loads(r["value"]) for r in s.query("SELECT key, value FROM state")}
        except sqlite3.OperationalError:
            state = {}
    finally:
        try:
            s.conn.rollback()
        finally:
            s.conn.close()
    files["state.json"] = (json.dumps(state, sort_keys=True, indent=2, ensure_ascii=False).encode(), len(state))
    manifest = {
        "last_run_day": state.get("last_run_day"),
        "registered_model": state.get("registered_model"),
        "files": {
            name: {"rows": rows, "sha256": hashlib.sha256(data).hexdigest()}
            for name, (data, rows) in files.items()
        },
    }
    files["manifest.json"] = (json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False).encode(), 0)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, (data, _) in files.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, data)
    return buf.getvalue()


class BackupError(Exception):
    """The backup is incomplete, altered or cannot be restored."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_sidecar(name: str) -> bool:
    return any(name.endswith(suffix) for suffix in SIDECARS)


def sqlite_snapshot(source: Path, target: Path) -> None:
    """Copy one SQLite database, committed state only, into a single file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"file:{source.resolve()}?mode=ro", uri=True, timeout=BUSY_TIMEOUT_SECONDS)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError(f"{source.name} fails SQLite integrity_check")
    finally:
        dst.close()
        src.close()


def _attach_entries(store: Store, *, create: bool) -> bool:
    """Keep the SQLite log beside its store. ATTACH lets the two files share a transaction."""
    from .received import folder

    path = folder(store.path) / "entries.db"
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise BackupError("Đã có nhật ký nhập tay ở nơi nhận. Hãy chọn thư mục trống.")
    elif not path.exists():
        return False
    store.conn.execute("ATTACH DATABASE ? AS log", (str(path),))
    if create:
        store.conn.executescript(ENTRY_SCHEMA.replace("IF NOT EXISTS ", "IF NOT EXISTS log."))
    return True


def copy_to_postgres(source: Path, target: str) -> dict[str, int]:
    """Load a finished SQLite store into an empty PostgreSQL store, in one transaction. Returns the rows per table.

    `rowid` is copied too, because the state remembers some of its values.
    """
    old = Store(source, readonly=True)
    new = Store(target)
    try:
        has_log = _attach_entries(old, create=False)
        old.conn.execute("BEGIN")
        with new.write():
            new.conn.lock(database.ENTRY_LOCK)
            tables = [name for name in KEYS_AND_LOGS if has_table(old.conn, name)]
            if has_log:
                tables.extend(ENTRY_TABLES)
            filled = [name for name in (*KEYS_AND_LOGS, *ENTRY_TABLES) if new.query(f"SELECT 1 FROM {name} LIMIT 1")]
            if filled:
                raise BackupError(f"The target already has rows in {', '.join(filled)}; nothing was loaded")
            counts = {}
            for name in tables:
                key = "id" if name in ENTRY_TABLES else "rowid"
                rows = old.query(f"SELECT * FROM log.{name}" if name in ENTRY_TABLES else f"SELECT rowid AS rowid, * FROM {name}")
                for row in rows:
                    new.conn.execute(
                        f"INSERT INTO {name} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
                new.conn.execute(
                    f"SELECT setval(pg_get_serial_sequence('{name}', '{key}'), "
                    f"(SELECT COALESCE(MAX({key}), 0) + 1 FROM {name}), false)")
                counts[name] = len(rows)
                if new.query(f"SELECT COUNT(*) AS n FROM {name}")[0]["n"] != len(rows):
                    raise BackupError(f"{name}: the row count differs after loading")
        return counts
    finally:
        old.conn.close()
        new.close()


def copy_from_postgres(source: str, target: Path) -> dict[str, int]:
    """The reverse of `copy_to_postgres`: one committed state of the store as a new SQLite file."""
    old = Store(source, readonly=True)
    new = Store(target)
    counts = {}
    try:
        old.conn.execute("BEGIN")  # one snapshot for all tables
        tables = list(KEYS_AND_LOGS)
        if any(has_table(old.conn, name) and old.query(f"SELECT 1 FROM {name} LIMIT 1") for name in ENTRY_TABLES):
            _attach_entries(new, create=True)
            tables.extend(ENTRY_TABLES)
        with new.write():
            for name in tables:
                if name in LATER_TABLES and not has_table(old.conn, name):
                    continue
                if name in ENTRY_TABLES:
                    rows = old.query(f"SELECT * FROM {name} ORDER BY id")
                    dest = f"log.{name}"
                else:
                    rows = old.query(f"SELECT rowid AS rowid, * FROM {name} ORDER BY rowid")
                    dest = name
                for row in rows:
                    if name == "gate_evidence":  # its key is the rowid in SQLite
                        row.pop("rowid")
                    new.conn.execute(
                        f"INSERT INTO {dest} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
                counts[name] = len(rows)
    finally:
        old.conn.close()
        new.close()
    return counts


def _files(root: Path):
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if path.is_file() and not _is_sidecar(path.name) and not rel.parts[0].startswith(".restore-"):
            yield path, rel


def create_backup(parts: dict[str, Path], target: Path) -> dict:
    """Write every part into `target` and return the manifest. `target` must not exist yet."""
    target.mkdir(parents=True)
    files: dict[str, dict] = {}
    for part, root in parts.items():
        if not root.is_dir():
            raise BackupError(f"Part {part!r}: {root} is not a directory")
        (target / part).mkdir()  # an empty part is still a part
        for path, rel in _files(root):
            out = target / part / rel
            if path.suffix in SQLITE_SUFFIXES:
                sqlite_snapshot(path, out)
            else:
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, out)
            files[f"{part}/{rel.as_posix()}"] = {"sha256": _sha256(out), "bytes": out.stat().st_size}
    manifest = {
        "format": BACKUP_FORMAT,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "parts": sorted(parts),
        "files": files,
    }
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest


def verify_backup(source: Path) -> dict:
    """Check every file against the manifest. Missing, altered or extra files are errors."""
    try:
        manifest = json.loads((source / MANIFEST).read_text(encoding="utf-8"))
        files = manifest["files"]
    except (OSError, ValueError, KeyError) as exc:
        raise BackupError(f"No readable {MANIFEST}: {exc}") from exc
    if manifest.get("format") != BACKUP_FORMAT or not files:
        raise BackupError("Unsupported or empty backup")
    problems = []
    for name, expected in files.items():
        path = source / name
        if not path.is_file():
            problems.append(f"missing {name}")
        elif _sha256(path) != expected["sha256"]:
            problems.append(f"checksum differs {name}")
    listed = set(files) | {MANIFEST}
    for path in source.rglob("*"):
        if path.is_file() and path.relative_to(source).as_posix() not in listed:
            problems.append(f"unlisted {path.relative_to(source).as_posix()}")
    if problems:
        raise BackupError("; ".join(problems[:10]) + (f" (+{len(problems) - 10} more)" if len(problems) > 10 else ""))
    return manifest


def restore_backup(source: Path, parts: dict[str, Path]) -> list[str]:
    """Replace the content of every part, or leave all of them untouched. The backup and `parts` must name the same
    parts: restoring some of them would mix two points in time.

    Order: verify the backup, copy everything into a staging folder beside the live content and verify the copies,
    move the live content aside, move the staged content in. A failure while moving puts the old content back. Once
    everything has moved the restore is done: old content that cannot be deleted is reported, not raised.
    """
    manifest = verify_backup(source)
    missing = sorted(set(manifest["parts"]) - set(parts))
    if missing:
        raise BackupError(f"The backup has parts with no destination: {missing}")
    if extra := sorted(set(parts) - set(manifest["parts"])):
        raise BackupError(f"The backup does not contain {extra}; restoring the rest would mix two points in time")
    for part in manifest["parts"]:
        if not parts[part].is_dir():
            raise BackupError(f"Destination {parts[part]} for part {part!r} does not exist")
        for stale in (RESTORE_NEW, RESTORE_OLD):
            if (parts[part] / stale).exists():
                raise BackupError(f"{parts[part] / stale} exists from an earlier restore; check it and remove it")
    staged: list[str] = []
    try:
        for part in manifest["parts"]:
            new = parts[part] / RESTORE_NEW
            staged.append(part)
            if (source / part).is_dir():
                shutil.copytree(source / part, new)
            else:  # an empty part in a backup written before empty parts had a folder
                new.mkdir()
            for name, expected in manifest["files"].items():
                if name.startswith(part + "/") and _sha256(new / name.removeprefix(part + "/")) != expected["sha256"]:
                    raise BackupError(f"Copy of {name} differs from the backup")
    except BaseException:
        for part in staged:
            shutil.rmtree(parts[part] / RESTORE_NEW, ignore_errors=True)
        raise
    renames: list[tuple[Path, Path]] = []  # (from, to), undone in reverse order

    def move(a: Path, b: Path) -> None:
        a.rename(b)
        renames.append((a, b))

    try:
        for part in manifest["parts"]:
            root = parts[part]
            (root / RESTORE_OLD).mkdir()
            for child in sorted(root.iterdir()):
                if child.name not in (RESTORE_NEW, RESTORE_OLD):
                    move(child, root / RESTORE_OLD / child.name)
            for child in sorted((root / RESTORE_NEW).iterdir()):
                move(child, root / child.name)
    except BaseException:
        for a, b in reversed(renames):
            b.rename(a)
        for part in manifest["parts"]:
            shutil.rmtree(parts[part] / RESTORE_NEW, ignore_errors=True)
            shutil.rmtree(parts[part] / RESTORE_OLD, ignore_errors=True)
        raise
    for part in manifest["parts"]:
        for stale in (parts[part] / RESTORE_NEW, parts[part] / RESTORE_OLD):
            try:
                shutil.rmtree(stale)
            except OSError as exc:
                print(f"Restored, but {stale} was not deleted ({exc}); delete it by hand", file=sys.stderr)
    return list(manifest["parts"])


def _parts(items: list[str]) -> dict[str, Path]:
    return {name: Path(path) for name, _, path in (item.partition("=") for item in items)}


def _extract(stream, into: Path) -> Path:
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        archive.extractall(into, filter="data")
    return into


def main(argv: list[str] | None = None) -> int:
    """`python -m bloodcast.ops.store backup|verify|restore`; the tar archive goes through stdout / stdin."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("command", choices=["backup", "verify", "restore"])
    parser.add_argument("--part", action="append", default=[], metavar="NAME=DIR", help="backup, restore")
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            if args.command == "backup":
                manifest = create_backup(_parts(args.part), work / "backup")
                with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
                    archive.add(work / "backup", arcname=".")
                print(f"{len(manifest['files'])} files", file=sys.stderr)
            else:
                source = _extract(sys.stdin.buffer, work / "backup")
                if args.command == "verify":
                    manifest = verify_backup(source)
                    print(f"OK {len(manifest['files'])} files, created {manifest['created_at']}")
                else:
                    restored = restore_backup(source, _parts(args.part))
                    print("Restored: " + ", ".join(restored))
    except BackupError as exc:
        print(f"Backup error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
