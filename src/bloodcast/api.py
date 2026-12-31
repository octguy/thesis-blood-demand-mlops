"""Read-only FastAPI service for blood demand forecasts, monitoring, and Prometheus metrics.

The API does not run models. Forecasts are computed nightly (batch prediction) and stored in the
operational SQLite store, so every consumer sees consistent numbers for the same date.

Run:  BLOODCAST_DB=data/ops/public_zenodo.db .venv/bin/uvicorn bloodcast.api:app --reload
Interactive docs: http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import hmac
import json
import os
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from prometheus_client.core import GaugeMetricFamily

from . import operations_page
from .ops import database, received
from .ops.store import SNAPSHOT_DAYS, Store, export_zip, has_table, issued_late, reported_days, target_coverage

app = FastAPI(
    title="bloodcast API",
    description="Read-only blood demand forecasts (median and prediction interval), monitoring, and model lifecycle state.",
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


def _db_path(env: str = "prod") -> Path | str:
    """A SQLite file, or the PostgreSQL store of the Production configuration (a string)."""
    if env == "prod":
        if os.environ.get("BLOODCAST_STORE_URL", "").strip():
            return database.configured(yaml.safe_load(Path(os.environ["OPS_CONFIG"]).read_text(encoding="utf-8")))
        raw = os.environ.get("BLOODCAST_DB", "").strip()
        if raw:
            return Path(raw)
        ops_cfg = os.environ.get("OPS_CONFIG", "").strip()
        if ops_cfg:
            cfg_path = Path(ops_cfg)
            if cfg_path.is_file():
                ops = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
                store_name = ops.get("store_name")
                if store_name:
                    store_dir = Path(
                        os.environ.get(
                            "BLOODCAST_STORE_DIR", ops.get("store_dir", "data/ops")
                        )
                    )
                    return store_dir / f"{store_name}.db"
        store_dir = Path(os.environ.get("BLOODCAST_STORE_DIR", "data/ops"))
        return store_dir / "public_zenodo_dev2018.db"
    if env == "dev":
        raw = os.environ.get("BLOODCAST_DEV_DB", "").strip()
        if not raw:
            raise HTTPException(404, "Dev sandbox store is not configured.")
        return Path(raw)
    raise HTTPException(400, f"Unknown environment {env!r}; expected 'prod' or 'dev'.")


def _presenter_key() -> str:
    path = os.getenv("BLOODCAST_PRESENTER_KEY_FILE")
    if path:
        try:
            return Path(path).read_text().strip()
        except OSError:
            return ""
    return os.getenv("BLOODCAST_PRESENTER_KEY", "").strip()


def _require_presenter(request: Request) -> None:
    key = _presenter_key()
    supplied = request.headers.get("authorization", "")
    if not key or not hmac.compare_digest(supplied.encode(), f"Bearer {key}".encode()):
        raise HTTPException(403, "Presenter access required.")


def _demo_enabled() -> bool:
    return bool(_presenter_key()) and os.environ.get("BLOODCAST_DEMO_CONTROLS", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


_CTRL_LOCK = threading.Lock()
_DEMO_CONTROLLERS: dict[tuple[str, str, str, str], Any] = {}


def _demo_controller():
    if not _demo_enabled():
        raise HTTPException(
            403, "Interactive demo controls are disabled (set BLOODCAST_DEMO_CONTROLS=1)."
        )
    dev_db = os.environ.get("BLOODCAST_DEV_DB", "").strip()
    dev_cfg = os.environ.get("BLOODCAST_DEV_CONFIG", "").strip()
    seed_db = os.environ.get("BLOODCAST_DEV_SEED_DB", "").strip()
    if not dev_db or not dev_cfg:
        raise HTTPException(
            503,
            "Demo controller requires BLOODCAST_DEV_DB and BLOODCAST_DEV_CONFIG.",
        )
    prod = _db_path("prod")
    if database.is_postgres(prod):
        raise HTTPException(503, "Demo controls need the Production store to be a file on this machine.")
    prod_resolved = prod.resolve()
    dev_resolved = Path(dev_db).resolve()
    seed_resolved = Path(seed_db).resolve() if seed_db else None
    if dev_resolved == prod_resolved:
        raise HTTPException(
            400,
            "BLOODCAST_DEV_DB must not resolve to the same file as BLOODCAST_DB (prod).",
        )
    if seed_resolved is not None:
        if seed_resolved == prod_resolved:
            raise HTTPException(
                400,
                "BLOODCAST_DEV_SEED_DB must not resolve to the same file as BLOODCAST_DB (prod).",
            )
        if seed_resolved == dev_resolved:
            raise HTTPException(
                400,
                "BLOODCAST_DEV_SEED_DB must not resolve to the same file as BLOODCAST_DEV_DB.",
            )
    key = (
        dev_cfg,
        str(dev_resolved),
        str(seed_resolved) if seed_resolved else "",
        str(prod_resolved),
    )
    with _CTRL_LOCK:
        ctrl = _DEMO_CONTROLLERS.get(key)
        if ctrl is None:
            from .ops.demo_controller import DemoController

            ctrl = DemoController(
                dev_cfg,
                dev_resolved,
                seed_resolved,
                prod_db_path=prod_resolved,
            )
            _DEMO_CONTROLLERS[key] = ctrl
        return ctrl


def _existing(env: str) -> Path | str:
    path = _db_path(env)
    try:
        found = database.exists(path)
    except sqlite3.Error as exc:
        raise HTTPException(503, f"Operational store ({env}) cannot be reached.") from exc
    if not found:
        raise HTTPException(
            503,
            f"Operational store ({env}) not found: {path}. Run bootstrap or bloodcast.ops.simulate first.",
        )
    return path


def _query(sql: str, params: tuple = (), env: str = "prod") -> list[dict]:
    """Open the store read-only per request so writes from another process stay isolated."""
    s = Store(_existing(env), readonly=True)
    try:
        return s.query(sql, params)
    finally:
        s.conn.close()


app.include_router(operations_page.router(
    _query, lambda env: "postgres" if database.is_postgres(_db_path(env)) else "sql"))


def _read_state(env: str = "prod") -> dict:
    try:
        rows = _query("SELECT key, value FROM state", env=env)
    except sqlite3.OperationalError:  # pre-v4 stores without a state table
        rows = []
    return {r["key"]: json.loads(r["value"]) for r in rows}


_CACHE_LOCK = threading.Lock()
_SNAPSHOT_CACHE: dict[tuple[str, int], tuple[tuple, dict]] = {}
_BUNDLE_CACHE: dict[str, tuple[tuple, dict]] = {}


def _db_sig(env: str) -> tuple[Path | str, tuple]:
    """Return `(path, (mtime_ns, size, wal_mtime_ns, wal_size))` for cache invalidation; a content mark on PostgreSQL."""
    path = _existing(env)
    if database.is_postgres(path):  # every committed night or decision changes the state or adds one of these rows
        marks = _query(
            "SELECT (SELECT md5(string_agg(key || value, ',' ORDER BY key)) FROM state) AS state, "
            "(SELECT COUNT(*) FROM forecasts) AS forecasts, (SELECT COUNT(*) FROM monitoring) AS monitoring, "
            "(SELECT COUNT(*) FROM alerts) AS alerts, (SELECT COALESCE(MAX(rowid), 0) FROM model_events) AS events", env=env)[0]
        return path, tuple(marks.values())
    st = path.stat()
    wal = Path(f"{path}-wal")
    if wal.exists():
        wst = wal.stat()
        sig = (st.st_mtime_ns, st.st_size, wst.st_mtime_ns, wst.st_size)
    else:
        sig = (st.st_mtime_ns, st.st_size, 0, 0)
    return path, sig


def _round_opt(val: Any, nd: int = 2) -> float | None:
    if val is None:
        return None
    try:
        return round(float(val), nd)
    except (TypeError, ValueError):
        return None


def _parse_json_obj(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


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


def _available(path) -> bool:
    try:
        return database.exists(path)
    except sqlite3.Error:
        return False


@app.get("/envs")
def environments() -> dict:
    """List configured operational environments (`prod` read-only, optional `dev` interactive sandbox)."""
    prod_path = _db_path("prod")
    envs = [
        {
            "id": "prod",
            "label": "Production",
            "readonly": True,
            "available": _available(prod_path),
        }
    ]
    dev_raw = os.environ.get("BLOODCAST_DEV_DB", "").strip()
    if dev_raw:
        envs.append(
            {
                "id": "dev",
                "label": "Dev sandbox",
                "readonly": True,
                "available": Path(dev_raw).exists() or _demo_enabled(),
            }
        )
    return {"default": "prod", "demo_controls": _demo_enabled(), "environments": envs}


@app.get("/health")
def health(env: str = Query("prod", description="Environment: prod or dev")) -> dict:
    """Service health and latest forecast target date."""
    last = _query("SELECT MAX(target_date) AS d FROM forecasts", env=env)[0]["d"]
    return {"status": "ok", "env": env, "latest_forecast_date": last}


@app.get("/forecasts/latest")
def latest_forecast(
    env: str = Query("prod", description="Environment: prod or dev"),
) -> dict:
    """Latest champion forecast: median (`forecast`), raw model interval [`lower`, `upper`], and calibrated
    serving interval [`served_lower`, `served_upper`] (null when calibration is disabled)."""
    rows = _query(
        "SELECT * FROM forecasts WHERE role='champion' ORDER BY target_date DESC LIMIT 1",
        env=env,
    )
    if not rows:
        raise HTTPException(404, "No forecasts available")
    return rows[0]


@app.get("/forecasts")
def forecasts(
    start: str = Query(..., description="YYYY-MM-DD"),
    end: str = Query(..., description="YYYY-MM-DD"),
    role: str = "champion",
    env: str = Query("prod", description="Environment: prod or dev"),
) -> list[dict]:
    """Forecasts within [start, end] for a given role (`champion` or `challenger`)."""
    return _query(
        "SELECT * FROM forecasts WHERE target_date BETWEEN ? AND ? AND role=? ORDER BY target_date",
        (start, end, role),
        env=env,
    )


@app.get("/monitoring")
def monitoring(
    days: int = Query(28, ge=1, le=366),
    env: str = Query("prod", description="Environment: prod or dev"),
) -> list[dict]:
    """The most recent scored days, newest first: forecast, latest value received, error, pinball and coverage.
    `scored` marks days whose value came late or was corrected; `first_actual` is the value the night used."""
    s = Store(_existing(env), readonly=True)
    try:
        return reported_days(s, days)[::-1]
    finally:
        s.conn.close()


@app.get("/alerts")
def alerts(
    limit: int = Query(50, ge=1, le=1000),
    env: str = Query("prod", description="Environment: prod or dev"),
) -> list[dict]:
    """Most recent model monitoring alerts."""
    return _query("SELECT * FROM alerts ORDER BY date DESC LIMIT ?", (limit,), env=env)


@app.get("/models/events")
def model_events(
    env: str = Query("prod", description="Environment: prod or dev"),
) -> list[dict]:
    """Model lifecycle history: train, quality gate, shadow promote, and reject events."""
    return _query("SELECT * FROM model_events ORDER BY date, rowid", env=env)


@app.get("/state")
def state(
    env: str = Query("prod", description="Environment: prod or dev"),
) -> dict:
    """Current operational state: champion/challenger specs, shadow progress, thresholds, and replay status."""
    return _read_state(env)


@app.get("/export.zip")
def export(env: str = Query("prod", description="Environment: prod or dev")) -> Response:
    """Every table as stored (one CSV each), the state and a manifest with row counts and SHA-256.

    Read in one transaction and written without timestamps, so identical store content gives identical bytes.
    Gate evidence is left out.
    """
    path, _ = _db_sig(env)
    return Response(
        export_zip(path),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="bloodcast-{env}.zip"'},
    )


@app.get("/snapshot")
def snapshot(
    env: str = Query("prod", description="Environment: prod or dev"),
    days: int = Query(366, ge=1, le=SNAPSHOT_DAYS),
) -> dict:
    """Read-only dashboard snapshot in a single transaction.

    Optional `outlook` starts on the champion target date. Its 30 daily points include day one.
    Rolling 7/30-day totals have bounds only after enough complete periods have been observed.
    """
    path, sig_before = _db_sig(env)
    payload = _issued_snapshot(path, sig_before, env, days)
    # The entry log changes independently of the forecast database and its cache.
    if env == "prod" and payload["latest"]:
        pending = received.pending_totals(path, payload["latest"]["target_date"])
        if pending:
            return {**payload, "pending_totals": pending}
    return payload


def _issued_snapshot(path, sig_before, env: str, days: int) -> dict:
    key = (env, int(days))
    with _CACHE_LOCK:
        hit = _SNAPSHOT_CACHE.get(key)
        if hit is not None and hit[0] == sig_before:
            return hit[1]

    s = Store(path, readonly=True)
    try:
        # Hold one deferred read transaction so all tables observe the same commit snapshot.
        s.conn.execute("BEGIN")
        try:
            st_rows = s.query("SELECT key, value FROM state")
        except sqlite3.OperationalError:
            st_rows = []
        st = {r["key"]: json.loads(r["value"]) for r in st_rows}

        latest_rows = s.query(
            "SELECT * FROM forecasts WHERE role='champion' ORDER BY target_date DESC LIMIT 1"
        )
        latest = latest_rows[0] if latest_rows else None
        first = latest["target_date"] if latest else None
        outlook = s.outlooks(first, first).get(first) if first else None

        n_forecasts = int(
            s.query("SELECT COUNT(*) AS n FROM forecasts WHERE role='champion'")[0]["n"]
        )
        reported = reported_days(s)
        n_scored, mon = len(reported), reported[-days:]
        if st.get("run_mode") == "live":
            for row in mon:
                row["issued_late"] = issued_late(row["issued_at"], row["date"])
        last_scored_date = reported[-1]["date"] if reported else None

        # A day without an observation still has an issued forecast for the monthly table.
        unscored = s.query(
            """SELECT f.target_date AS date, f.forecast, f.lower, f.upper, f.served_lower, f.served_upper
               FROM forecasts f LEFT JOIN actuals a ON a.date = f.target_date AND a.series = f.series
               WHERE f.role = 'champion' AND f.target_date < ? AND f.target_date >= ? AND a.date IS NULL
               ORDER BY f.target_date DESC LIMIT ?""",
            (latest["target_date"], mon[0]["date"] if n_scored > days else "", days),
        ) if latest else []
        alerts_rows = s.query("SELECT * FROM alerts ORDER BY date DESC, rowid DESC LIMIT 200")
        events_rows = s.query("SELECT * FROM model_events ORDER BY date, rowid")

        shadow_champ: list[dict] = []
        shadow_chall: list[dict] = []
        if st.get("challenger") and latest is not None:
            s_start = str(st.get("shadow_start") or latest["target_date"])
            s_end = str(latest["target_date"])
            shadow_champ = s.query(
                "SELECT * FROM forecasts WHERE target_date BETWEEN ? AND ? AND role='champion' ORDER BY target_date",
                (s_start, s_end),
            )
            shadow_chall = s.query(
                "SELECT * FROM forecasts WHERE target_date BETWEEN ? AND ? AND role='challenger' ORDER BY target_date",
                (s_start, s_end),
            )
    finally:
        try:
            s.conn.rollback()
        finally:
            s.conn.close()

    payload = {
        "env": env,
        "state": st,
        "latest": latest,
        "outlook": outlook,
        "last_scored_date": last_scored_date,
        "n_forecasts": n_forecasts,
        "n_scored": n_scored,
        "monitoring": mon,
        "unscored": unscored,
        "alerts": alerts_rows,
        "events": events_rows,
        "shadow_champion": shadow_champ,
        "shadow_challenger": shadow_chall,
    }
    _, sig_after = _db_sig(env)
    if sig_before == sig_after:
        with _CACHE_LOCK:
            _SNAPSHOT_CACHE[key] = (sig_after, payload)
    return payload


@app.get("/replay/bundle", include_in_schema=False)
def replay_bundle(
    env: str = Query("prod", description="Environment: prod or dev"),
) -> dict:
    """Read recorded forecasts for the opt-in presenter timeline."""
    if os.getenv("BLOODCAST_DEMO_OVERLAY") != "1":
        raise HTTPException(404, "Recorded timeline is disabled.")
    path, sig_before = _db_sig(env)
    with _CACHE_LOCK:
        hit = _BUNDLE_CACHE.get(env)
        if hit is not None and hit[0] == sig_before:
            return hit[1]

    s = Store(path, readonly=True)
    try:
        # Hold one deferred read transaction so all tables observe the same commit snapshot.
        s.conn.execute("BEGIN")
        try:
            st_rows = s.query("SELECT key, value FROM state")
        except sqlite3.OperationalError:
            st_rows = []
        st = {r["key"]: json.loads(r["value"]) for r in st_rows}

        history = {}
        if has_table(s.conn, "incident_history"):
            history = {
                row["forecast_date"]: json.loads(row["incidents"])
                for row in s.query("SELECT forecast_date, incidents FROM incident_history")
            }
        outlooks = s.outlooks()
        fc_champ_rows = s.query(
            "SELECT target_date, created_for, model_version, forecast, lower, upper, served_lower, served_upper "
            "FROM forecasts WHERE role='champion' ORDER BY target_date"
        )
        fc_chall_rows = s.query(
            "SELECT target_date, model_version, forecast, lower, upper, served_lower, served_upper "
            "FROM forecasts WHERE role='challenger' ORDER BY target_date"
        )
        mon_rows = s.query(
            "SELECT date, model_version, forecast, lower, upper, served_lower, served_upper, "
            "actual, abs_error, score, covered, served_covered, "
            "rolling_score, rolling_coverage, served_rolling_coverage "
            "FROM monitoring ORDER BY date"
        )
        alerts_rows = s.query(
            "SELECT date, rule, level, value, threshold, detail FROM alerts ORDER BY date, rowid"
        )
        events_rows = s.query(
            "SELECT date, event, model_version, details FROM model_events ORDER BY date, rowid"
        )
    finally:
        try:
            s.conn.rollback()
        finally:
            s.conn.close()

    display = st.get("display") or {}
    champ_spec = st.get("champion_spec") or {}
    rules = st.get("rule_thresholds") or {}
    parsed_events = [
        {
            "d": r["date"],
            "ev": str(r["event"]),
            "v": str(r["model_version"]),
            "det": _parse_json_obj(r.get("details")),
        }
        for r in events_rows
    ]
    version_kinds: dict[str, str] = {}
    for ev in parsed_events:
        mk = ev["det"].get("model_kind")
        if mk and ev["v"] and ev["v"] != "candidate":
            version_kinds[ev["v"]] = str(mk)
    active_champ = st.get("champion")
    if active_champ is not None and champ_spec.get("kind"):
        version_kinds.setdefault(str(active_champ), str(champ_spec["kind"]))

    bundle = {
        "env": env,
        "incidents": history,
        "meta": {
            "runs": st.get("runs") or {},
            "policy": st.get("policy") or {},
            "registered_model": st.get("registered_model"),
            "replay_completed": _is_replay_completed(st),
            "run_mode": st.get("run_mode"),
            "rule_thresholds": rules,
            "latest_incidents": st.get("incidents") or [],
            "latest_active_alerts": st.get("active_alerts") or [],
            "series_label": str(display.get("series_label") or st.get("target_series") or "blood"),
            "unit": str(display.get("unit") or st.get("score_unit", "units")),
            "data_source": str(display.get("data_source") or ""),
            "target_series": str(st.get("target_series") or ""),
            "nominal_coverage": target_coverage(st),
            "reference_score": _round_opt(st.get("reference_score"), 3),
            "reference_mae": st.get("reference_mae"),
            "reference_coverage": _round_opt(st.get("reference_coverage"), 3),
            "score_ratio_warning": _round_opt(rules.get("score_ratio_warning"), 2),
            "shadow_days": int(st.get("shadow_days") or 14),
            "ops_start": str(st.get("ops_start") or ""),
            "ops_end": str(st.get("ops_end") or ""),
            "champion_kind": str(champ_spec.get("kind") or "-"),
            "version_kinds": version_kinds,
            "last_scored_date": mon_rows[-1]["date"] if mon_rows else None,
            "n_forecasts": len(fc_champ_rows),
            "n_scored": len(mon_rows),
        },
        "forecasts": [
            {
                "d": r["target_date"],
                "issued": r["created_for"],
                "outlook": outlooks.get(r["target_date"]),
                "v": str(r["model_version"]),
                "f": r["forecast"],
                "lo": r["lower"],
                "hi": r["upper"],
                "slo": r["served_lower"],
                "shi": r["served_upper"],
            }
            for r in fc_champ_rows
        ],
        "challenger_forecasts": {
            r["target_date"]: {
                "v": str(r["model_version"]),
                "f": r["forecast"],
                "lo": r["lower"],
                "hi": r["upper"],
                "slo": r["served_lower"],
                "shi": r["served_upper"],
            }
            for r in fc_chall_rows
        },
        "monitoring": [
            {
                "d": r["date"],
                "v": str(r["model_version"]),
                "f": r["forecast"],
                "lo": r["lower"],
                "hi": r["upper"],
                "slo": r["served_lower"],
                "shi": r["served_upper"],
                "a": r["actual"],
                "ae": r["abs_error"],
                "s": _round_opt(r["score"], 3),
                "c": int(r["covered"]) if r["covered"] is not None else None,
                "sc": int(r["served_covered"]) if r["served_covered"] is not None else None,
                "rs": _round_opt(r["rolling_score"], 3),
                "rc": _round_opt(r["rolling_coverage"], 3),
                "src": _round_opt(r["served_rolling_coverage"], 3),
            }
            for r in mon_rows
        ],
        "alerts": [
            {
                "d": r["date"],
                "r": str(r["rule"]),
                "lvl": str(r["level"]),
                "val": r["value"],
                "th": r["threshold"],
                "txt": str(r.get("detail") or ""),
            }
            for r in alerts_rows
        ],
        "events": parsed_events,
    }
    _, sig_after = _db_sig(env)
    if sig_before == sig_after:
        with _CACHE_LOCK:
            _BUNDLE_CACHE[env] = (sig_after, bundle)
    return bundle


class _StepBody(BaseModel):
    days: int = Field(1, ge=1, le=60)


class _NextEventBody(BaseModel):
    max_days: int = Field(120, ge=1, le=366)


class _ProposeBody(BaseModel):
    preset_id: str | None = None
    candidate_model: dict[str, Any] | None = None
    reason: str = "demo_proposal"


class _ResetBody(BaseModel):
    fast_forward_to: str | None = None


@app.get("/demo/presets", include_in_schema=False, dependencies=[Depends(_require_presenter)])
def demo_presets() -> list[dict]:
    """List pre-approved cross-family candidates available for live Dev challenger proposals."""
    return _demo_controller().presets()


@app.post("/demo/step", include_in_schema=False, dependencies=[Depends(_require_presenter)])
def demo_step(body: _StepBody | None = None) -> dict:
    """Advance the Dev interactive replay by `days` nights (never touches Production)."""
    req = body or _StepBody()
    try:
        return _demo_controller().step(req.days)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/demo/next-event", include_in_schema=False, dependencies=[Depends(_require_presenter)])
def demo_next_event(body: _NextEventBody | None = None) -> dict:
    """Fast-forward the Dev replay until the next alert or model lifecycle event."""
    req = body or _NextEventBody()
    try:
        return _demo_controller().next_event(req.max_days)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/demo/propose", include_in_schema=False, dependencies=[Depends(_require_presenter)])
def demo_propose(body: _ProposeBody) -> dict:
    """Submit a cross-family candidate through Contract Guard + 28d Quality Gate -> Shadow on Dev."""
    try:
        return _demo_controller().propose(
            preset_id=body.preset_id,
            candidate_model=body.candidate_model,
            reason=body.reason,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/demo/rollback", include_in_schema=False, dependencies=[Depends(_require_presenter)])
def demo_rollback() -> dict:
    """Restore the previous Dev champion and pause automatic model changes."""
    try:
        return _demo_controller().rollback()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/demo/resume", include_in_schema=False, dependencies=[Depends(_require_presenter)])
def demo_resume() -> dict:
    """Allow automatic Dev model changes again."""
    try:
        return _demo_controller().resume()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/demo/reset", include_in_schema=False, dependencies=[Depends(_require_presenter)])
def demo_reset(body: _ResetBody | None = None) -> dict:
    """Reset the Dev replay back to day 1 (or jump cleanly to a preset milestone date)."""
    req = body or _ResetBody()
    try:
        return _demo_controller().reset(req.fast_forward_to)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


def g(name: str, doc: str, value) -> GaugeMetricFamily:
    m = GaugeMetricFamily(name, doc)
    m.add_metric([], float(value))
    return m


def _last_success_timestamp(path) -> float:
    """When the last night succeeded. Failed attempts also write to the store, so its file time cannot tell."""
    try:
        row = _query(
            "SELECT MAX(CASE WHEN status='ok' THEN finished_at END) AS ok, MIN(started_at) AS first FROM night_runs",
            env="prod",
        )[0]
    except sqlite3.OperationalError:  # a store from before the night log
        row = {"ok": None, "first": None}
    # No success yet: count from the first attempt, so a pipeline that never succeeds goes stale too.
    since = row["ok"] or row["first"]
    if since:
        return datetime.fromisoformat(since).timestamp()
    return 0.0 if database.is_postgres(path) else path.stat().st_mtime


class _OpsCollector:
    """Reads operational state on each Prometheus scrape; reports bloodcast_store_up = 0 if unavailable."""

    def collect(self):
        path = _db_path()
        up = GaugeMetricFamily(
            "bloodcast_store_up", "Operational store readable (1) or unavailable (0)"
        )

        try:
            mon = _query(
                "SELECT * FROM monitoring WHERE rolling_score IS NOT NULL ORDER BY date DESC LIMIT 1",
                env="prod",
            )
            fc = _query(
                "SELECT lower, forecast, upper, served_lower, served_upper FROM forecasts "
                "WHERE role='champion' ORDER BY target_date DESC LIMIT 1",
                env="prod",
            )
            al = _query(
                "SELECT level, COUNT(*) AS n FROM alerts GROUP BY level ORDER BY level", env="prod"
            )
            st = _read_state("prod")
            last_success = _last_success_timestamp(path)
        except Exception:
            up.add_metric([], 0)
            yield up
            return

        up.add_metric([], 1)
        yield up
        yield g(
            "bloodcast_last_run_timestamp_seconds",
            "Unix timestamp of the last successful night",
            last_success,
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
            limits = st.get("rule_thresholds") or {}
            ratio = limits.get("score_ratio_warning")
            critical = limits.get("score_ratio_critical")
            # evaluate_rules checks critical first and treats a single limit as critical.
            if critical is not None or ratio is not None:
                yield g(
                    "bloodcast_score_critical_threshold",
                    "Critical threshold for rolling pinball loss",
                    float(ref_score) * float(critical if critical is not None else ratio),
                )
            if ratio is not None and critical is not None and float(ratio) < float(critical):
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
        run_mode = str(st.get("run_mode") or ("replay" if st.get("ops_end") else ""))
        if run_mode == "replay" and "cron" in (st.get("schedule") or {}):
            run_mode = "replay-daily"  # one simulated night per real day: late after 26 hours, not 15 minutes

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
