"""API chỉ đọc (FastAPI): ngân hàng máu / dashboard lấy dự báo và tình trạng hệ thống từ đây.

API không chạy model. Dự báo đã được tính sẵn mỗi đêm (batch prediction) và lưu trong kho vận hành
SQLite, nên API trả kết quả ngay và mọi người thấy cùng một con số cho cùng một ngày.

Chạy:  BLOODCAST_DB=data/ops/public_zenodo.db .venv/bin/uvicorn bloodcast.api:app --reload
Tài liệu API tự sinh: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import time

from fastapi import FastAPI, HTTPException, Query, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest
from prometheus_client.core import GaugeMetricFamily

from .ops.store import Store

app = FastAPI(title="bloodcast API", description="Dự báo nhu cầu (trung vị và khoảng dự báo 80%) — kết quả tính sẵn mỗi đêm")

# --- Prometheus: chỉ số kỹ thuật (request) + chỉ số nghiệp vụ đọc từ kho vận hành mỗi lần Prometheus hỏi ---
METRICS = CollectorRegistry()
REQUESTS = Counter("bloodcast_http_requests_total", "Số request", ["path", "status"], registry=METRICS)
LATENCY = Histogram("bloodcast_http_request_seconds", "Thời gian xử lý request", ["path"], registry=METRICS)


@app.middleware("http")
async def _count(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", "other")            # theo route, không theo URL thật (tránh bùng số nhãn)
    REQUESTS.labels(path, str(response.status_code)).inc()
    LATENCY.labels(path).observe(time.perf_counter() - t0)
    return response


def _db_path() -> Path:
    return Path(os.environ.get("BLOODCAST_DB", "data/ops/public_zenodo.db"))


def _query(sql: str, params: tuple = ()) -> list[dict]:
    """Mỗi request mở kho ở chế độ chỉ đọc rồi đóng ngay (scheduler ghi vào cùng file ở container khác)."""
    path = _db_path()
    if not path.exists():
        raise HTTPException(503, f"Chưa có kho vận hành: {path}. Hãy chạy bootstrap hoặc bloodcast.ops.simulate trước.")
    s = Store(path, readonly=True)
    try:
        return s.query(sql, params)
    finally:
        s.conn.close()


@app.get("/health")
def health() -> dict:
    last = _query("SELECT MAX(target_date) AS d FROM forecasts")[0]["d"]
    return {"status": "ok", "latest_forecast_date": last}


@app.get("/forecasts/latest")
def latest_forecast() -> dict:
    """Dự báo của champion cho ngày gần nhất: trung vị (`forecast`), khoảng của model [`lower`, `upper`] và khoảng
    phục vụ đã hiệu chỉnh [`served_lower`, `served_upper`] (null nếu không bật hiệu chỉnh)."""
    rows = _query("SELECT * FROM forecasts WHERE role='champion' ORDER BY target_date DESC LIMIT 1")
    if not rows:
        raise HTTPException(404, "Chưa có dự báo")
    return rows[0]


@app.get("/forecasts")
def forecasts(start: str = Query(..., description="YYYY-MM-DD"), end: str = Query(..., description="YYYY-MM-DD"),
              role: str = "champion") -> list[dict]:
    return _query("SELECT * FROM forecasts WHERE target_date BETWEEN ? AND ? AND role=? ORDER BY target_date",
                  (start, end, role))


@app.get("/monitoring")
def monitoring(days: int = Query(28, ge=1, le=366)) -> list[dict]:
    """Kết quả giám sát của `days` ngày gần nhất: dự báo, thực tế, điểm, thực tế có nằm trong khoảng dự báo không."""
    return _query("SELECT * FROM monitoring ORDER BY date DESC LIMIT ?", (days,))


@app.get("/alerts")
def alerts(limit: int = Query(50, ge=1, le=1000)) -> list[dict]:
    return _query("SELECT * FROM alerts ORDER BY date DESC LIMIT ?", (limit,))


@app.get("/models/events")
def model_events() -> list[dict]:
    """Lịch sử model: train, quality gate, shadow, promote, reject."""
    return _query("SELECT * FROM model_events ORDER BY date, rowid")


@app.get("/state")
def state() -> dict:
    """Trạng thái vận hành: champion, challenger đang shadow, đêm gần nhất đã chạy, mức tham chiếu."""
    try:
        rows = _query("SELECT key, value FROM state")
    except sqlite3.OperationalError:          # kho tạo bởi phiên bản trước v4 chưa có bảng state
        rows = []
    return {r["key"]: json.loads(r["value"]) for r in rows}


def g(name: str, doc: str, value) -> GaugeMetricFamily:
    m = GaugeMetricFamily(name, doc)
    m.add_metric([], float(value))
    return m


class _OpsCollector:
    """Đọc kho vận hành mỗi lần Prometheus hỏi. Kho chưa có thì chỉ báo bloodcast_store_up = 0."""

    def collect(self):
        up = GaugeMetricFamily("bloodcast_store_up", "Kho vận hành đọc được (1) hay không (0)")
        path = _db_path()
        try:
            mon = _query("SELECT * FROM monitoring WHERE rolling_score IS NOT NULL ORDER BY date DESC LIMIT 1")
            fc = _query("SELECT lower, forecast, upper, served_lower, served_upper FROM forecasts "
                        "WHERE role='champion' ORDER BY target_date DESC LIMIT 1")
            al = _query("SELECT level, COUNT(*) AS n FROM alerts GROUP BY level")
            st = state()
        except Exception:
            up.add_metric([], 0)
            yield up
            return
        up.add_metric([], 1)
        yield up
        # Thời điểm kho được ghi lần cuối = lúc đêm gần nhất chạy xong (dùng cho cảnh báo "lỡ một đêm").
        yield g("bloodcast_last_run_timestamp_seconds", "Thời điểm đêm gần nhất ghi vào kho (Unix)", path.stat().st_mtime)
        if fc:
            yield g("bloodcast_forecast", "Dự báo (trung vị) của champion cho ngày gần nhất", fc[0]["forecast"])
            yield g("bloodcast_forecast_lower", "Cận dưới khoảng dự báo", fc[0]["lower"])
            yield g("bloodcast_forecast_upper", "Cận trên khoảng dự báo", fc[0]["upper"])
            if fc[0]["served_lower"] is not None:
                yield g("bloodcast_served_lower", "Cận dưới khoảng phục vụ (đã hiệu chỉnh)", fc[0]["served_lower"])
                yield g("bloodcast_served_upper", "Cận trên khoảng phục vụ (đã hiệu chỉnh)", fc[0]["served_upper"])
        if mon:
            # Pinball TB các phân vị, cùng đơn vị với dữ liệu (xem ops/scoring.py). Nhỏ hơn là tốt hơn.
            yield g("bloodcast_rolling_score", "Điểm trung bình cửa sổ giám sát", mon[0]["rolling_score"])
            yield g("bloodcast_rolling_coverage", "Tỷ lệ ngày thực tế nằm trong khoảng dự báo (cửa sổ giám sát)",
                    mon[0]["rolling_coverage"])
            if mon[0].get("served_rolling_coverage") is not None:
                yield g("bloodcast_served_rolling_coverage", "Độ phủ của khoảng phục vụ (cửa sổ giám sát)",
                        mon[0]["served_rolling_coverage"])
        if st.get("reference_score"):
            yield g("bloodcast_reference_score", "Điểm tham chiếu (năm validation)", st["reference_score"])
        if st.get("reference_coverage") is not None:
            yield g("bloodcast_reference_coverage", "Độ phủ khoảng dự báo tham chiếu (năm validation)",
                    st["reference_coverage"])
        info = GaugeMetricFamily("bloodcast_info", "Cấu hình vận hành (giá trị luôn 1)",
                                 labels=["scorer", "target_series", "quantiles"])
        info.add_metric([str(st.get("scorer", "")), str(st.get("target_series", "")),
                         ",".join(str(q) for q in st.get("quantiles", []))], 1)
        yield info
        if st.get("champion"):
            yield g("bloodcast_champion_version", "Phiên bản model champion", st["champion"])
        yield g("bloodcast_challenger_in_shadow", "Có challenger đang chạy shadow (1/0)", 1 if st.get("challenger") else 0)
        a = GaugeMetricFamily("bloodcast_alerts", "Số cảnh báo đã sinh, theo mức", labels=["level"])
        for r in al:
            a.add_metric([r["level"]], r["n"])
        yield a


METRICS.register(_OpsCollector())


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(METRICS), media_type=CONTENT_TYPE_LATEST)
