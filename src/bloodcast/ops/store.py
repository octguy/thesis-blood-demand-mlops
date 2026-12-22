"""Kho dữ liệu vận hành (SQLite): nơi hệ thống ghi dự báo, số thực tế, kết quả giám sát, cảnh báo
và lịch sử model. API và dashboard chỉ đọc từ đây.

Bảng:
- forecasts:     mỗi đêm, dự báo cho ngày mai: trung vị và khoảng dự báo [lower, upper] của model,
                 cùng khoảng phục vụ đã hiệu chỉnh [served_lower, served_upper] (ops/calibration.py; trống nếu
                 không bật hiệu chỉnh). Vai trò champion = đang dùng thật, challenger = chạy thử
- actuals:       số thực tế của mỗi ngày (về sau một ngày)
- monitoring:    so sánh dự báo của champion với thực tế, từng ngày (abs_error: |trung vị − thực tế|,
                 covered: thực tế nằm trong khoảng của model; served_covered: trong khoảng phục vụ)
- alerts:        cảnh báo sinh ra bởi các quy tắc giám sát
- incident_history: trạng thái cảnh báo đang mở tại thời điểm phát hành từng dự báo
- model_events:  train, quality gate, chạy shadow, promote, reject, và can thiệp thủ công (rollback, pause, resume)
- state:         trạng thái vận hành giữa các đêm (champion, challenger, shadow, lần train cuối...),
                 để mỗi đêm là một lần chạy độc lập do scheduler gọi
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS forecasts (
    target_date TEXT, series TEXT, role TEXT, model_version TEXT,
    lower REAL, forecast REAL, upper REAL, served_lower REAL, served_upper REAL, created_for TEXT,
    PRIMARY KEY (target_date, series, role)
);
CREATE TABLE IF NOT EXISTS actuals (
    date TEXT, series TEXT, y REAL, PRIMARY KEY (date, series)
);
CREATE TABLE IF NOT EXISTS monitoring (
    date TEXT PRIMARY KEY, model_version TEXT, lower REAL, forecast REAL, upper REAL, actual REAL,
    abs_error REAL, score REAL, covered INTEGER,
    rolling_score REAL, rolling_coverage REAL,
    served_lower REAL, served_upper REAL, served_covered INTEGER, served_rolling_coverage REAL
);
CREATE TABLE IF NOT EXISTS alerts (
    date TEXT, rule TEXT, level TEXT, value REAL, threshold REAL, detail TEXT
);
CREATE TABLE IF NOT EXISTS incident_history (
    forecast_date TEXT PRIMARY KEY, incidents TEXT, psi_demand REAL, psi_checked_date TEXT
);
CREATE TABLE IF NOT EXISTS model_events (
    date TEXT, event TEXT, model_version TEXT, details TEXT
);
CREATE TABLE IF NOT EXISTS gate_evidence (
    event_row INTEGER PRIMARY KEY, files BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS state (
    key TEXT PRIMARY KEY, value TEXT
);
"""


class Store:
    def __init__(self, path: str | Path, reset: bool = False, readonly: bool = False):
        path = Path(path)
        if readonly:
            # API và dashboard chỉ đọc: mở ở chế độ read-only, không tạo bảng, không cần quyền ghi thư mục.
            self.conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if reset and path.exists():
            path.unlink()
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    @contextmanager
    def write(self):
        """Hold the write lock from the first read, so no other writer can act on the same state."""
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN IMMEDIATE")
        with self.conn:
            yield

    def insert(self, table: str, row: dict, replace: bool = False) -> None:
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        verb = "INSERT OR REPLACE" if replace else "INSERT"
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
        cur = self.conn.execute(sql, params)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.commit()
        self.conn.close()
