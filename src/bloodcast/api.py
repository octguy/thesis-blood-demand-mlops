"""Read-only FastAPI service for blood demand forecasts, monitoring, and Prometheus metrics.

The API does not run models. Forecasts are computed nightly (batch prediction) and stored in the
operational SQLite store, so every consumer sees consistent numbers for the same date.

Run:  BLOODCAST_DB=data/ops/public_zenodo.db .venv/bin/uvicorn bloodcast.api:app --reload
Interactive docs: http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from prometheus_client.core import GaugeMetricFamily

from .ops.store import Store

app = FastAPI(
    title="bloodcast API",
    description="Read-only blood demand forecasts (median and 80% prediction interval), monitoring, and model lifecycle state.",
)

# Prometheus metrics: HTTP technical metrics + live business/model gauges read from the operational store.
METRICS = CollectorRegistry()
REQUESTS = Counter(
    "bloodcast_http_requests_total",
    "Total HTTP requests",
    ["path", "status"],
    registry=METRICS,
)
LATENCY = Histogram(
    "bloodcast_http_request_seconds",
    "HTTP request latency in seconds",
    ["path"],
    registry=METRICS,
)


@app.middleware("http")
async def _count(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(
        route, "path", "other"
    )  # route template, avoiding high-cardinality raw URLs
    REQUESTS.labels(path, str(response.status_code)).inc()
    LATENCY.labels(path).observe(time.perf_counter() - t0)
    return response


def _db_path() -> Path:
    return Path(os.environ.get("BLOODCAST_DB", "data/ops/public_zenodo.db"))


def _query(sql: str, params: tuple = ()) -> list[dict]:
    """Open the SQLite store read-only per request so the scheduler can safely write from another container."""
    path = _db_path()
    if not path.exists():
        raise HTTPException(
            503,
            f"Operational store not found: {path}. Run bootstrap or bloodcast.ops.simulate first.",
        )
    s = Store(path, readonly=True)
    try:
        return s.query(sql, params)
    finally:
        s.conn.close()


def _spec_summary(
    spec: dict | None, available_features: list[str] | None
) -> tuple[str, int]:
    """Resolve (model_kind, n_features) truthfully from persisted state."""
    if not isinstance(spec, dict):
        return ("", 0)
    kind = str(spec.get("kind") or "")
    cols = spec.get("columns")
    if isinstance(cols, list):
        return (kind, len(cols))
    if isinstance(available_features, list):
        return (kind, len(available_features))
    return (kind, 0)


def _is_replay_completed(st: dict) -> bool:
    """True when a bounded demo replay has reached its configured simulation end date."""
    if st.get("replay_completed") is True:
        return True
    if st.get("run_mode") == "live":
        return False
    ops_end, last_run = st.get("ops_end"), st.get("last_run_day")
    return bool(ops_end and last_run and str(last_run) >= str(ops_end))


@app.get("/health")
def health() -> dict:
    """Service health and latest forecast target date."""
    last = _query("SELECT MAX(target_date) AS d FROM forecasts")[0]["d"]
    return {"status": "ok", "latest_forecast_date": last}


@app.get("/forecasts/latest")
def latest_forecast() -> dict:
    """Latest champion forecast: median (`forecast`), raw model interval [`lower`, `upper`], and calibrated
    serving interval [`served_lower`, `served_upper`] (null when calibration is disabled)."""
    rows = _query(
        "SELECT * FROM forecasts WHERE role='champion' ORDER BY target_date DESC LIMIT 1"
    )
    if not rows:
        raise HTTPException(404, "No forecasts available")
    return rows[0]


@app.get("/forecasts")
def forecasts(
    start: str = Query(..., description="YYYY-MM-DD"),
    end: str = Query(..., description="YYYY-MM-DD"),
    role: str = "champion",
) -> list[dict]:
    """Forecasts within [start, end] for a given role (`champion` or `challenger`)."""
    return _query(
        "SELECT * FROM forecasts WHERE target_date BETWEEN ? AND ? AND role=? ORDER BY target_date",
        (start, end, role),
    )


@app.get("/monitoring")
def monitoring(days: int = Query(28, ge=1, le=366)) -> list[dict]:
    """Monitoring records for the most recent `days`: forecast, actual, pinball score, and interval coverage."""
    return _query("SELECT * FROM monitoring ORDER BY date DESC LIMIT ?", (days,))


@app.get("/alerts")
def alerts(limit: int = Query(50, ge=1, le=1000)) -> list[dict]:
    """Most recent model monitoring alerts."""
    return _query("SELECT * FROM alerts ORDER BY date DESC LIMIT ?", (limit,))


@app.get("/models/events")
def model_events() -> list[dict]:
    """Model lifecycle history: train, quality gate, shadow promote, and reject events."""
    return _query("SELECT * FROM model_events ORDER BY date, rowid")


@app.get("/state")
def state() -> dict:
    """Current operational state: champion/challenger specs, shadow progress, thresholds, and replay status."""
    try:
        rows = _query("SELECT key, value FROM state")
    except sqlite3.OperationalError:  # pre-v4 stores without a state table
        rows = []
    return {r["key"]: json.loads(r["value"]) for r in rows}


def g(name: str, doc: str, value) -> GaugeMetricFamily:
    m = GaugeMetricFamily(name, doc)
    m.add_metric([], float(value))
    return m


class _OpsCollector:
    """Reads operational SQLite state on each Prometheus scrape; reports bloodcast_store_up = 0 if unavailable."""

    def collect(self):
        path = _db_path()
        up = GaugeMetricFamily(
            "bloodcast_store_up", "Operational store readable (1) or unavailable (0)"
        )

        try:
            mon = _query(
                "SELECT * FROM monitoring WHERE rolling_score IS NOT NULL ORDER BY date DESC LIMIT 1"
            )
            fc = _query(
                "SELECT lower, forecast, upper, served_lower, served_upper FROM forecasts "
                "WHERE role='champion' ORDER BY target_date DESC LIMIT 1"
            )
            al = _query("SELECT level, COUNT(*) AS n FROM alerts GROUP BY level")
            st = state()
        except Exception:
            up.add_metric([], 0)
            yield up
            return

        up.add_metric([], 1)
        yield up
        yield g(
            "bloodcast_last_run_timestamp_seconds",
            "Unix timestamp of last write to operational store",
            path.stat().st_mtime,
        )
        yield g(
            "bloodcast_replay_completed",
            "Bounded demo replay completed (1) or still active / live (0)",
            1 if _is_replay_completed(st) else 0,
        )

        if fc:
            yield g(
                "bloodcast_forecast",
                "Latest champion median forecast",
                fc[0]["forecast"],
            )
            yield g(
                "bloodcast_forecast_lower",
                "Latest champion raw lower bound",
                fc[0]["lower"],
            )
            yield g(
                "bloodcast_forecast_upper",
                "Latest champion raw upper bound",
                fc[0]["upper"],
            )
            if fc[0]["served_lower"] is not None:
                yield g(
                    "bloodcast_served_lower",
                    "Latest champion calibrated lower bound",
                    fc[0]["served_lower"],
                )
                yield g(
                    "bloodcast_served_upper",
                    "Latest champion calibrated upper bound",
                    fc[0]["served_upper"],
                )

        if mon:
            yield g(
                "bloodcast_rolling_score",
                "Rolling mean quantile pinball loss over monitoring window",
                mon[0]["rolling_score"],
            )
            yield g(
                "bloodcast_rolling_coverage",
                "Rolling raw interval coverage over monitoring window",
                mon[0]["rolling_coverage"],
            )
            if mon[0].get("served_rolling_coverage") is not None:
                yield g(
                    "bloodcast_served_rolling_coverage",
                    "Rolling calibrated serving interval coverage over monitoring window",
                    mon[0]["served_rolling_coverage"],
                )

        ref_score = st.get("reference_score")
        if ref_score:
            yield g(
                "bloodcast_reference_score",
                "Validation reference mean pinball loss",
                ref_score,
            )
            ratio = (st.get("rule_thresholds") or {}).get("score_ratio_warning")
            if ratio is not None:
                yield g(
                    "bloodcast_score_warning_threshold",
                    "Warning threshold for rolling pinball loss",
                    float(ref_score) * float(ratio),
                )

        if st.get("reference_coverage") is not None:
            yield g(
                "bloodcast_reference_coverage",
                "Validation reference raw interval coverage",
                st["reference_coverage"],
            )
        if st.get("nominal_coverage") is not None:
            yield g(
                "bloodcast_nominal_coverage",
                "Target nominal prediction interval coverage",
                st["nominal_coverage"],
            )

        avail = st.get("available_features")
        champ_kind, champ_n = _spec_summary(st.get("champion_spec"), avail)
        chall_kind, _ = (
            _spec_summary(st.get("challenger_spec"), avail)
            if st.get("challenger")
            else ("", 0)
        )
        run_mode = str(st.get("run_mode") or ("demo" if st.get("ops_end") else ""))

        info = GaugeMetricFamily(
            "bloodcast_info",
            "Operational configuration and active model identity (always 1)",
            labels=[
                "scorer",
                "target_series",
                "quantiles",
                "champion_kind",
                "champion_features",
                "challenger_kind",
                "run_mode",
            ],
        )
        info.add_metric(
            [
                str(st.get("scorer", "")),
                str(st.get("target_series", "")),
                ",".join(str(q) for q in st.get("quantiles", [])),
                champ_kind,
                str(champ_n),
                chall_kind,
                run_mode,
            ],
            1,
        )
        yield info

        if st.get("champion"):
            yield g(
                "bloodcast_champion_version",
                "Active champion model version",
                st["champion"],
            )
        if champ_n:
            yield g(
                "bloodcast_champion_features",
                "Number of input features in active champion contract",
                champ_n,
            )

        yield g(
            "bloodcast_challenger_in_shadow",
            "Challenger currently running in shadow mode (1/0)",
            1 if st.get("challenger") else 0,
        )
        yield g(
            "bloodcast_shadow_days_completed",
            "Scored shadow days completed for active challenger",
            len(st.get("shadow_scores") or []),
        )
        if st.get("shadow_days") is not None:
            yield g(
                "bloodcast_shadow_days_required",
                "Configured shadow evaluation period in days",
                st["shadow_days"],
            )

        a = GaugeMetricFamily(
            "bloodcast_alerts",
            "Cumulative model monitoring alerts by severity",
            labels=["level"],
        )
        for r in al:
            a.add_metric([r["level"]], r["n"])
        yield a


METRICS.register(_OpsCollector())


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(METRICS), media_type=CONTENT_TYPE_LATEST)
