"""API chỉ đọc (FastAPI): ngân hàng máu / dashboard lấy dự báo và tình trạng hệ thống từ đây.

API không chạy model. Dự báo đã được tính sẵn mỗi đêm (batch prediction) và lưu trong kho vận hành
SQLite, nên API trả kết quả ngay và mọi người thấy cùng một con số cho cùng một ngày.

Chạy:  BLOODCAST_DB=data/ops/zenodo_normal.db .venv/bin/uvicorn bloodcast.api:app --reload
Tài liệu API tự sinh: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query

from .ops.store import Store

app = FastAPI(title="bloodcast API", description="Dự báo và đặt hàng tiểu cầu — kết quả tính sẵn mỗi đêm")


def _store() -> Store:
    path = Path(os.environ.get("BLOODCAST_DB", "data/ops/zenodo_normal.db"))
    if not path.exists():
        raise HTTPException(503, f"Chưa có kho vận hành: {path}. Hãy chạy bloodcast.ops.simulate trước.")
    return Store(path)


@app.get("/health")
def health() -> dict:
    s = _store()
    last = s.query("SELECT MAX(target_date) AS d FROM forecasts")[0]["d"]
    return {"status": "ok", "latest_forecast_date": last}


@app.get("/forecasts/latest")
def latest_forecast() -> dict:
    """Lượng đặt hàng cho ngày gần nhất mà hệ thống đã dự báo (model champion)."""
    rows = _store().query("SELECT * FROM forecasts WHERE role='champion' ORDER BY target_date DESC LIMIT 1")
    if not rows:
        raise HTTPException(404, "Chưa có dự báo")
    return rows[0]


@app.get("/forecasts")
def forecasts(start: str = Query(..., description="YYYY-MM-DD"), end: str = Query(..., description="YYYY-MM-DD"),
              role: str = "champion") -> list[dict]:
    return _store().query("SELECT * FROM forecasts WHERE target_date BETWEEN ? AND ? AND role=? ORDER BY target_date",
                          (start, end, role))


@app.get("/monitoring")
def monitoring(days: int = Query(28, ge=1, le=366)) -> list[dict]:
    """Kết quả giám sát của `days` ngày gần nhất: lượng đặt, thực tế, chi phí, đủ hàng hay không."""
    return _store().query("SELECT * FROM monitoring ORDER BY date DESC LIMIT ?", (days,))


@app.get("/alerts")
def alerts(limit: int = Query(50, ge=1, le=1000)) -> list[dict]:
    return _store().query("SELECT * FROM alerts ORDER BY date DESC LIMIT ?", (limit,))


@app.get("/models/events")
def model_events() -> list[dict]:
    """Lịch sử model: train, quality gate, shadow, promote, reject."""
    return _store().query("SELECT * FROM model_events ORDER BY date, rowid")
