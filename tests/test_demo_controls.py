"""Unit tests for dual-DB API routing and interactive Dev replay controls (synthetic data only)."""

from __future__ import annotations

import hashlib
import json
import runpy
import shutil
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml
from fastapi.testclient import TestClient

from bloodcast import api as api_mod
from bloodcast.ops.daily import bootstrap, load_context, run_day
from bloodcast.sources import MONTHS, WEEKDAYS


def _fake_zenodo(path, start="2017-01-01", end="2019-03-31", seed=7):
    rng = np.random.default_rng(seed)
    d = pd.date_range(start, end, freq="D")
    base = 30 + 6 * np.sin(2 * np.pi * d.day_of_year / 365) - 8 * (d.day_of_week >= 5)
    raw = pd.DataFrame(
        {
            **{
                w: ((d.day_of_week + 1) % 7 == i).astype(int)
                for i, w in enumerate(WEEKDAYS)
            },
            **{m: (d.month == i + 1).astype(int) for i, m in enumerate(MONTHS)},
            **{
                f"Y{y}": (d.year == y).astype(int)
                for y in range(d.year.min(), d.year.max() + 1)
            },
            "MaxTemp": 25 + rng.normal(0, 3, len(d)),
            "MinTemp": 18 + rng.normal(0, 3, len(d)),
            "rainy": rng.integers(0, 2, len(d)),
            "D1": rng.poisson(0.3 * base),
            "D2": rng.poisson(0.7 * base),
        }
    )
    raw.to_csv(path, index=False)


def _sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def dual_env(tmp_path, monkeypatch):
    monkeypatch.setenv("BLOODCAST_PRESENTER_KEY", "test-presenter")
    _fake_zenodo(tmp_path / "fake.csv")
    pipe = {
        "models": [],
        "source": {
            "name": "zenodo_platelet",
            "path": str(tmp_path / "fake.csv"),
            "start_date": "2017-01-01",
        },
        "features": {
            "lags": [1, 7],
            "rolling_windows": [7],
            "weekday_indicators": True,
            "exogenous": [],
            "same_day_exogenous": False,
        },
    }
    (tmp_path / "pipe.yaml").write_text(yaml.safe_dump(pipe), encoding="utf-8")

    mlflow_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    ops = {
        "pipeline_config": str(tmp_path / "pipe.yaml"),
        "target_series": "platelet_total",
        "quantiles": [0.1, 0.5, 0.9],
        "experiment": "demo-ctrl-test",
        "store_name": "dev",
        "model": {
            "kind": "gradient_boosting",
            "params": {"max_iter": 15, "random_state": 0},
        },
        "initial_validation": {"start": "2018-12-01", "end": "2018-12-31"},
        "simulation": {"start": "2019-01-01", "end": "2019-02-28"},
        "monitoring": {
            "window_days": 14,
            "psi_window_days": 28,
            "psi_bins": 5,
            "psi_reference_days": 180,
            "psi_every_days": 7,
            "rules": {
                "score_ratio_warning": 1.5,
                "coverage_drop": 0.15,
                "psi_warning": 0.1,
                "psi_critical": 0.25,
            },
        },
        "retraining": {
            "schedule_days": 25,
            "min_days_between": 7,
            "trigger_rules": ["error_too_high"],
            "gate": {"days": 14, "refit_days": 7, "tolerance": 0.5},
            "shadow_days": 7,
        },
        "calibration": {"window_days": 14, "gamma": 0.01},
        "registered_model": "demo_ctrl_forecast",
        "store_dir": str(tmp_path / "ops"),
        "mlflow_tracking_uri": mlflow_uri,
    }
    cfg_path = tmp_path / "ops.yaml"
    cfg_path.write_text(yaml.safe_dump(ops), encoding="utf-8")

    old_uri = mlflow.get_tracking_uri()
    monkeypatch.setenv("MLFLOW_TRACKING_URI", mlflow_uri)
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path / "ops"))
    mlflow.set_tracking_uri(mlflow_uri)

    seed_db = tmp_path / "ops" / "seed.db"
    dev_db = tmp_path / "ops" / "dev.db"
    prod_db = tmp_path / "ops" / "prod.db"

    # Bootstrap once into seed.db, clone into dev.db and prod.db (prod advanced 3 days)
    ctx = load_context(str(cfg_path), reset=True, store_path=seed_db)
    bootstrap(ctx, "2019-01-01")
    ctx.store.close()

    shutil.copy2(seed_db, dev_db)
    shutil.copy2(seed_db, prod_db)
    pctx = load_context(str(cfg_path), store_path=prod_db)
    for d in ("2019-01-01", "2019-01-02", "2019-01-03"):
        run_day(pctx, d)
    pctx.store.set_state({"run_mode": "demo", "ops_end": "2019-02-28", "replay_completed": True})
    pctx.store.close()

    api_mod._DEMO_CONTROLLERS.clear()
    try:
        yield {
            "cfg": cfg_path,
            "seed_db": seed_db,
            "dev_db": dev_db,
            "prod_db": prod_db,
        }
    finally:
        for ctrl in api_mod._DEMO_CONTROLLERS.values():
            ctrl._close_unlocked()
        api_mod._DEMO_CONTROLLERS.clear()
        mlflow.set_tracking_uri(old_uri)


def test_demo_controls_disabled_by_default(dual_env, monkeypatch):
    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["dev_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.delenv("BLOODCAST_DEMO_CONTROLS", raising=False)

    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})
    envs = client.get("/envs").json()
    assert envs["demo_controls"] is False
    assert [e["id"] for e in envs["environments"]] == ["prod", "dev"]
    assert client.post("/demo/step", json={"days": 1}).status_code == 403
    assert client.post("/demo/next-event", json={"max_days": 5}).status_code == 403
    assert client.post("/demo/reset", json={}).status_code == 403
    assert client.get("/demo/presets").status_code == 403


def test_public_cannot_control_demo(monkeypatch):
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")
    monkeypatch.delenv("BLOODCAST_PRESENTER_KEY_FILE", raising=False)
    monkeypatch.delenv("BLOODCAST_PRESENTER_KEY", raising=False)
    client = TestClient(api_mod.app)
    assert not client.get("/envs").json()["demo_controls"]
    monkeypatch.setenv("BLOODCAST_PRESENTER_KEY", "presenter-only")
    for headers in ({}, {"Authorization": "Bearer invalid"}):
        for action in ("step", "reset", "propose", "next-event", "rollback", "resume"):
            assert client.post(f"/demo/{action}", json={}, headers=headers).status_code == 403
        assert client.get("/demo/presets", headers=headers).status_code == 403
    assert "presenter-only" not in client.get("/envs").text


def test_dual_db_isolation_step_propose_and_reset(dual_env, monkeypatch):
    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["dev_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(dual_env["seed_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")

    prod_hash_before = _sha256(dual_env["prod_db"])
    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})

    # Read isolation: prod is at 2019-01-03 (completed), dev is freshly bootstrapped
    assert client.get("/state", params={"env": "prod"}).json()["last_run_day"] == "2019-01-03"
    assert client.get("/state", params={"env": "dev"}).json()["last_run_day"] is None
    assert client.get("/state", params={"env": "unknown"}).status_code == 400

    # Step dev forward by 3 days
    r_step = client.post("/demo/step", json={"days": 3})
    assert r_step.status_code == 200
    assert r_step.json()["days_stepped"] == 3
    assert r_step.json()["to_date"] == "2019-01-03"
    assert client.get("/state", params={"env": "dev"}).json()["last_run_day"] == "2019-01-03"

    # Next-event fast-forwards cleanly until an alert or lifecycle event
    r_ev = client.post("/demo/next-event", json={"max_days": 40})
    assert r_ev.status_code == 200
    assert r_ev.json()["days_stepped"] >= 1
    assert r_ev.json()["alerts"] or r_ev.json()["events"]

    # Reset dev to 2019-01-10 using fast seed clone
    r_reset = client.post("/demo/reset", json={"fast_forward_to": "2019-01-10"})
    assert r_reset.status_code == 200
    assert r_reset.json()["last_run_day"] == "2019-01-10"
    assert client.get("/state", params={"env": "dev"}).json()["challenger"] is None

    # Propose a valid cross-family candidate (ridge_resq) on dev
    r_prop = client.post(
        "/demo/propose",
        json={
            "candidate_model": {
                "kind": "ridge_resq",
                "status": "approved",
                "lookback_days": 365,
                "params": {"cv_splits": 3, "n_alphas": 7, "alpha_min": 0.01, "alpha_max": 10.0},
                "columns": ["roll_mean_7", "lag_1"],
            },
            "reason": "test_ridge",
        },
    )
    assert r_prop.status_code == 200, r_prop.text
    assert r_prop.json()["gate_days"] >= 1

    # Production SQLite database must remain byte-for-byte untouched
    assert _sha256(dual_env["prod_db"]) == prod_hash_before


def test_presenter_can_roll_back_and_resume_dev_only(dual_env, monkeypatch):
    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["dev_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(dual_env["seed_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")
    before = _sha256(dual_env["prod_db"])
    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})

    refused = client.post("/demo/rollback")
    assert refused.status_code == 400 and "phiên bản trước" in refused.json()["detail"]
    client.post("/demo/step", json={"days": 2})
    candidate = {
        "kind": "gradient_boosting", "status": "approved",
        "params": {"max_iter": 15, "random_state": 0}, "columns": ["lag_1", "lag_7"],
    }
    assert client.post("/demo/propose", json={"candidate_model": candidate}).json()["passed"]
    store = api_mod._demo_controller().dev_db_path
    with sqlite3.connect(store) as conn:
        conn.execute("UPDATE state SET value=? WHERE key='shadow_scores'", (json.dumps([[5, 1]] * 7),))
    assert client.post("/demo/step", json={"days": 1}).json()["champion"] == "2"

    assert client.post("/demo/rollback").json()["restored"] == "1"
    state = client.get("/state", params={"env": "dev"}).json()
    assert state["champion"] == "1" and state["automation_paused"]
    assert client.post("/demo/resume").status_code == 200
    assert client.get("/state", params={"env": "dev"}).json()["automation_paused"] is None
    assert _sha256(dual_env["prod_db"]) == before


# ---------------------------------------------------------------------------
# Pure dashboard helper & chart serialization unit tests
# ---------------------------------------------------------------------------


def _sample_monitoring(n: int = 35, shift_upper: float = 0.0) -> pd.DataFrame:
    dates = pd.date_range("2018-11-26", periods=n, freq="D")
    rows = []
    for i, dt in enumerate(dates):
        actual = 70.0 + (20.0 if i % 4 == 0 else 0.0) + shift_upper
        fc = 68.0
        lo, hi = 58.0, 78.0
        slo, shi = 52.0, 84.0
        rows.append(
            {
                "date": dt.strftime("%Y-%m-%d"),
                "model_version": "2",
                "lower": lo,
                "forecast": fc,
                "upper": hi,
                "actual": actual,
                "abs_error": abs(actual - fc),
                "score": 3.5 + 0.05 * i,
                "covered": int(lo <= actual <= hi),
                "rolling_score": 4.2 + 0.04 * i if i >= 27 else None,
                "rolling_coverage": 0.65 if i >= 27 else None,
                "served_lower": slo,
                "served_upper": shi,
                "served_covered": int(slo <= actual <= shi),
                "served_rolling_coverage": 0.78 if i >= 27 else None,
            }
        )
    return pd.DataFrame(rows)


def test_operational_summary_and_cold_start():
    from bloodcast import dashboard as dash

    latest = {
        "target_date": "2018-12-31",
        "created_for": "2018-12-31",
        "lower": 60.0,
        "forecast": 70.0,
        "upper": 80.0,
        "served_lower": 54.0,
        "served_upper": 86.0,
    }
    state = {"nominal_coverage": 0.8}

    # Day-1 cold start with empty monitoring DataFrame
    empty_sum = dash.compute_operational_summary(pd.DataFrame(), latest, state)
    assert empty_sum["n_days"] == 0
    assert empty_sum["calibrated"] is True
    assert empty_sum["buffer_units"] == pytest.approx(16.0)
    assert empty_sum["cqr_shift"] == pytest.approx(6.0)
    assert empty_sum["mae"] is None
    assert empty_sum["mean_7d"] is None
    assert dash.assess_operational_trust(empty_sum, state)["level"] == "info"

    # Full 28-day window with elevated demand causing upper misses
    mon = _sample_monitoring(n=35, shift_upper=5.0)
    s = dash.compute_operational_summary(mon, latest, state, window_days=28)
    assert s["n_days"] == 28
    assert s["upper_misses"] == 7  # every 4th day: actual=95 > served_upper=84
    assert s["raw_upper_misses"] == 7
    assert s["max_shortfall"] == pytest.approx(11.0)
    assert s["lower_misses"] == 0
    assert s["mae"] > 0
    assert s["mean_7d"] is not None
    assert s["same_dow_count"] >= 1


def test_assess_trust_levels_and_threshold_inference():
    from bloodcast import dashboard as dash

    alerts_df = pd.DataFrame(
        [
            {"date": "2018-12-10", "rule": "upper_misses", "threshold": 6.0},
            {"date": "2018-12-20", "rule": "demand_drift", "threshold": 0.25},
        ]
    )
    assert dash.infer_upper_miss_threshold({"rule_thresholds": {"upper_misses": 4}}, alerts_df) == 4
    assert dash.infer_upper_miss_threshold({}, alerts_df) == 6
    assert dash.infer_upper_miss_threshold({}, pd.DataFrame()) is None

    base = {"n_days": 28, "upper_misses": 2, "served_coverage": 0.82, "max_shortfall": 3.0}
    assert dash.assess_operational_trust(base, {"active_alerts": []}, 6)["level"] == "ok"
    assert (
        dash.assess_operational_trust({**base, "upper_misses": 4}, {"active_alerts": []}, 6)["level"]
        == "warning"
    )
    assert (
        dash.assess_operational_trust({**base, "upper_misses": 6}, {"active_alerts": []}, 6)["level"]
        == "critical"
    )
    assert (
        dash.assess_operational_trust(
            base, {"active_alerts": [["error_too_high", "CRITICAL"]]}, 6
        )["level"]
        == "critical"
    )


def test_trust_message_names_the_open_alert():
    from bloodcast.dashboard import assess_operational_trust

    good = {"n_days": 28, "upper_misses": 1, "served_coverage": 0.89}
    trust = assess_operational_trust(good, {"active_alerts": [["demand_drift", "WARNING"]]}, 6)
    assert trust["level"] == "warning"
    assert "Cảnh báo đang mở: PSI drift nhu cầu" in trust["message"]
    assert "Cảnh báo" not in assess_operational_trust(good, {"active_alerts": []}, 6)["message"]


def test_ledger_and_forecast_chart():
    from bloodcast import dashboard as dash

    mon = _sample_monitoring(n=35, shift_upper=5.0)
    ledger = dash.build_operational_ledger(mon, days=14)
    assert len(ledger) == 14
    assert any("🔴 Vượt cận trên" in s for s in ledger["Đánh giá"])
    assert any("✅ Trong khoảng" in s for s in ledger["Đánh giá"])

    c = dash.PALETTE["light"]
    latest = {
        "target_date": "2018-12-31",
        "forecast": 75.0,
        "lower": 64.0,
        "upper": 88.0,
        "served_lower": 58.0,
        "served_upper": 94.0,
    }
    assert dash.forecast_vs_actual(mon, c, "đơn vị").to_dict()
    assert dash.forecast_vs_actual(mon, c, "đơn vị", next_forecast=latest).to_dict()


def test_snapshot_replay_bundle_keeps_only_known_observations(dual_env, monkeypatch):
    from bloodcast.replay_player import recorded_snapshot

    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")

    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["dev_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(dual_env["seed_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")

    api_mod._SNAPSHOT_CACHE.clear()
    api_mod._BUNDLE_CACHE.clear()
    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})

    # Snapshot structure + caching on prod
    s1 = client.get("/snapshot", params={"env": "prod", "days": 30})
    assert s1.status_code == 200
    d1 = s1.json()
    for key in (
        "env",
        "state",
        "latest",
        "monitoring",
        "alerts",
        "events",
        "shadow_champion",
        "shadow_challenger",
    ):
        assert key in d1
    assert d1["state"]["last_run_day"] == "2019-01-03"
    s2 = client.get("/snapshot", params={"env": "prod", "days": 30})
    assert s2.status_code == 200
    assert s2.json()["state"]["last_run_day"] == "2019-01-03"

    # Dev cache auto-invalidates immediately after POST /demo/step
    dev_snap_before = client.get("/snapshot", params={"env": "dev"}).json()
    assert dev_snap_before["state"]["last_run_day"] is None
    dev_bundle_before = client.get("/replay/bundle", params={"env": "dev"}).json()
    assert len(dev_bundle_before["monitoring"]) == 0

    r_step = client.post("/demo/step", json={"days": 2})
    assert r_step.status_code == 200
    dev_snap_after = client.get("/snapshot", params={"env": "dev"}).json()
    assert dev_snap_after["state"]["last_run_day"] == "2019-01-02"
    dev_bundle_after = client.get("/replay/bundle", params={"env": "dev"}).json()
    assert len(dev_bundle_after["monitoring"]) == 1  # day 1 actual observed on day 2
    assert len(dev_bundle_after["forecasts"]) >= 2
    assert dev_bundle_after["incidents"]["2019-01-02"] == []
    state = dev_snap_after["state"]
    assert state["policy"]["gate"]["tolerance"] == 0.5
    assert state["outcomes_pending"] == []
    run = mlflow.get_run(state["runs"]["1"]["run_id"]).data
    assert run.tags["outcome_as_of"] == "2019-01-02"
    assert run.metrics["replay_champion_days"] == 1

    bundle = client.get("/replay/bundle", params={"env": "prod"}).json()
    assert len(bundle["forecasts"]) >= 3
    bundle["alerts"].append(
        {"d": "2019-01-02", "r": "upper_misses", "lvl": "WARNING", "val": 6, "th": 6}
    )
    first = recorded_snapshot(bundle, 0)
    assert not first["monitoring"] and not first["alerts"]
    second = recorded_snapshot(bundle, 1)
    assert second["latest"]["target_date"] == "2019-01-02"
    assert [r["date"] for r in second["monitoring"]] == ["2019-01-01"]
    assert not second["alerts"]
    latest = recorded_snapshot(bundle, 2)
    assert latest["last_scored_date"] == "2019-01-02"
    assert latest["alerts"][0]["date"] == "2019-01-02"
    for key in ("target_date", "forecast", "lower", "upper", "served_lower", "served_upper"):
        assert latest["latest"][key] == d1["latest"][key]


def test_audit_path_isolation_and_forced_alias_reset(dual_env, monkeypatch):
    from bloodcast.ops import demo_controller as dc_mod

    # Direct DemoController path-overlap checks
    with pytest.raises(ValueError, match="prod_db_path"):
        dc_mod.DemoController(
            dual_env["cfg"], dual_env["prod_db"], dual_env["seed_db"], prod_db_path=dual_env["prod_db"]
        )
    with pytest.raises(ValueError, match="prod_db_path"):
        dc_mod.DemoController(
            dual_env["cfg"], dual_env["dev_db"], dual_env["prod_db"], prod_db_path=dual_env["prod_db"]
        )
    with pytest.raises(ValueError, match="dev_db_path"):
        dc_mod.DemoController(
            dual_env["cfg"], dual_env["dev_db"], dual_env["dev_db"], prod_db_path=dual_env["prod_db"]
        )

    # API rejects overlapping BLOODCAST_DEV_DB == BLOODCAST_DB
    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(dual_env["seed_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")
    api_mod._DEMO_CONTROLLERS.clear()
    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})
    r_bad = client.post("/demo/reset", json={})
    assert r_bad.status_code == 400
    assert "must not resolve to the same file" in r_bad.json()["detail"]

    # Reset from clean seed with aliases_pending=False MUST force MLflow alias reconciliation
    from bloodcast.ops.store import Store

    seed_store = Store(dual_env["seed_db"])
    try:
        seed_store.set_state({"aliases_pending": False})
        seed_store.commit()
    finally:
        seed_store.close()

    ctrl = dc_mod.DemoController(
        dual_env["cfg"],
        dual_env["dev_db"],
        dual_env["seed_db"],
        prod_db_path=dual_env["prod_db"],
    )
    spy_calls: list[tuple[str, str]] = []
    orig_load = dc_mod.load_context

    def _wrapped_load(cfg_path, reset=False, store_path=None, sync_aliases=True):
        ctx = orig_load(
            cfg_path, reset=reset, store_path=store_path, sync_aliases=sync_aliases
        )
        orig_set = ctx.registry.set_alias

        def _spy_set(alias, version):
            spy_calls.append((alias, str(version)))
            return orig_set(alias, version)

        monkeypatch.setattr(ctx.registry, "set_alias", _spy_set)
        return ctx

    monkeypatch.setattr(dc_mod, "load_context", _wrapped_load)
    res = ctrl.reset()
    assert res["reset"] is True
    assert any(alias == "champion" for alias, _ in spy_calls), (
        f"Expected forced alias reconciliation on seed reset, got {spy_calls}"
    )
    assert not dual_env["dev_db"].with_name(f".{dual_env['dev_db'].name}.stage.tmp").exists()


def test_planner_keeps_forecast_framing():
    from pathlib import Path

    dash_src = Path("src/bloodcast/dashboard.py").read_text(encoding="utf-8")
    for forbidden in ("rủi ro thiếu", "Mức dự trữ an toàn", "đệm an toàn", "Dự báo ngày mai"):
        assert forbidden not in dash_src
    assert "không phải số lượng cần đặt hàng" in dash_src


def test_live_run_with_simulation_cutoff_still_checks_freshness():
    from bloodcast.dashboard import follows_calendar

    state = {"last_run_day": "2018-12-31", "ops_end": "2018-12-31"}
    assert follows_calendar({**state, "run_mode": "live"})
    assert not follows_calendar({**state, "run_mode": "demo"})


def _page_text(app):
    return " ".join(
        str(e.value) for kind in ("header", "caption", "info", "warning", "markdown", "subheader")
        for e in getattr(app, kind)
    )


def test_replay_wording_exists_only_in_the_overlay(monkeypatch):
    from streamlit.testing.v1 import AppTest

    from bloodcast import dashboard, replay_player

    forecast = {"target_date": "2018-10-01", "forecast": 70, "lower": 60, "upper": 80}
    state = {
        "target_series": "platelet_total", "run_mode": "demo", "ops_end": "2018-12-31",
        "last_run_day": "2018-10-01", "last_run_at": "2026-12-22T07:05:00+00:00",
        "champion": "2", "registered_model": "platelets",
    }
    monkeypatch.setattr(
        dashboard, "get",
        lambda path, **kw: state if path == "/state" else {"state": state, "latest": forecast},
    )
    monkeypatch.setattr(replay_player, "_fetch_envs", lambda get: {
        "environments": [{"id": "prod"}, {"id": "dev"}], "demo_controls": True,
    })
    monkeypatch.delenv("BLOODCAST_DEMO_OVERLAY", raising=False)
    app = AppTest.from_string("from bloodcast.dashboard import page\npage()").run()
    product = _page_text(app)
    assert not app.exception and not app.radio
    for word in ("Prod", "Dev", "Phát lại", "phát lại", "Bản ghi", "Demo", "demo"):
        assert word not in product
    assert "Dự báo" in product  # the forecast page itself is still there

    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    monkeypatch.setenv("DEMO_SECONDS_PER_DAY", "300")
    app.run()
    assert not app.exception
    assert "5 phút" in _page_text(app)
    app.radio(key="bc_env").set_value("dev").run()
    assert "Dev" in " ".join(i.value for i in app.info)


def test_live_poll_only_redraws_when_snapshot_changes(monkeypatch):
    from unittest.mock import Mock

    import httpx

    from bloodcast import dashboard

    timers = []

    def register(fn):
        timers.append(fn)
        return fn

    snap = {"latest": {"target_date": "2018-01-01"}, "alerts": []}
    fetch = Mock(side_effect=[snap, dict(snap), {**snap, "alerts": [{"level": "WARNING"}]}])
    render, rerun = Mock(), Mock()
    monkeypatch.setattr(dashboard.st, "fragment", lambda run_every: register)
    monkeypatch.setattr(dashboard.st, "rerun", rerun)
    monkeypatch.setattr(dashboard, "get", fetch)
    monkeypatch.setattr(dashboard, "_render_dashboard_body", render)
    dashboard._render_live("prod")
    poll, = timers
    poll()
    render.assert_called_once_with("prod", snap)
    rerun.assert_not_called()
    poll()
    rerun.assert_called_once()

    warning = Mock()
    monkeypatch.setattr(dashboard.st, "warning", warning)
    fetch.side_effect = [httpx.ConnectError("offline"), snap]
    dashboard._render_live("prod")
    warning.assert_called_once()
    timers[-1]()
    assert rerun.call_count == 2


def test_dashboard_defaults_to_live_and_isolates_recorded_demo(monkeypatch):
    from streamlit.testing.v1 import AppTest

    from bloodcast import dashboard, replay_player

    requests = []
    renders = []
    bundle = {
        "forecasts": [{"d": "2018-01-01", "v": "1"}],
        "meta": {},
        "monitoring": [],
        "alerts": [],
    }

    def get(path, *, env, **kwargs):
        requests.append((path, env))
        return bundle if path == "/replay/bundle" else {"latest": None}

    info = {"environments": [{"id": "prod"}, {"id": "dev"}], "demo_controls": True}
    monkeypatch.setattr(replay_player, "_fetch_envs", lambda get: info)
    monkeypatch.setattr(dashboard, "get", get)
    monkeypatch.setattr(dashboard, "_render_dashboard_body", lambda *args: renders.append(args))
    monkeypatch.setattr(replay_player, "post", lambda *a, **kw: pytest.fail("Unexpected write"))
    monkeypatch.delenv("BLOODCAST_DEMO_OVERLAY", raising=False)
    app = AppTest.from_string("from bloodcast.dashboard import page\npage()")
    app.query_params["view"] = "research"
    app.run()
    assert not app.exception and not app.radio
    assert requests == [("/snapshot", "prod")]

    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    app.run()
    assert app.radio(key="bc_env").value == "prod"
    assert not app.text_input
    next(b for b in app.button if b.label == "Phát lại").click().run()
    assert not app.exception and not app.get("iframe")
    assert requests[-1] == ("/replay/bundle", "prod")
    assert renders[-1][0] == "prod" and renders[-1][1]["latest"]["target_date"] == "2018-01-01"

    app.radio(key="bc_env").set_value("dev").run()
    assert requests[-1] == ("/snapshot", "dev")
    assert [t.label for t in app.text_input] == ["Khóa điều khiển"]
    app.session_state["presenter"] = "test"
    next(b for b in app.button if b.label == "Phát lại").click().run()
    assert "presenter" not in app.session_state
    assert requests[-1] == ("/replay/bundle", "dev")
    next(b for b in app.button if b.label == "Mới nhất").click().run()
    assert requests[-1] == ("/snapshot", "dev")
    assert not app.exception


def test_replay_shows_date_play_and_latest_and_tucks_the_rest_away(monkeypatch):
    from streamlit.testing.v1 import AppTest

    from bloodcast import dashboard, replay_player

    bundle = {"forecasts": [{"d": f"2018-01-0{i}", "v": "1"} for i in range(1, 6)], "meta": {}, "monitoring": [], "alerts": []}
    info = {"environments": [{"id": "prod"}, {"id": "dev"}], "demo_controls": True}
    monkeypatch.setattr(replay_player, "_fetch_envs", lambda get: info)
    monkeypatch.setattr(dashboard, "get", lambda path, *, env, **kw: bundle if path == "/replay/bundle" else {"latest": None})
    monkeypatch.setattr(dashboard, "_render_dashboard_body", lambda *args: None)
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")

    def controls(app):
        shown, tucked = [], []

        def walk(node, inside):
            for child in getattr(node, "children", {}).values():
                if child.type in ("button", "select_slider", "selectbox", "radio"):
                    (tucked if inside else shown).append(child.label)
                walk(child, inside or child.type == "expander")

        walk(app.main, False)
        return shown, tucked

    app = AppTest.from_string("from bloodcast.dashboard import page\npage()").run()
    next(b for b in app.button if b.label == "Phát lại").click().run()
    assert not app.exception
    shown, tucked = controls(app)
    assert shown == ["Môi trường", "Mới nhất", "Ngày phát lại", "Phát"]  # environment, Latest, Date, Play
    assert tucked == ["Tốc độ", "Sự kiện kế"]  # the timeline already goes to any day
    assert "Hướng dẫn phát lại" not in [e.label for e in app.expander]  # no tutorial text
    next(b for b in app.button if b.label == "Phát").click().run()
    assert controls(app)[0][-1] == "Tạm dừng"
    app.selectbox[0].set_value(5).run()  # changing the speed while playing takes effect at once
    assert app.session_state["bc_transport"][2] == 5
    assert not app.exception


def test_running_timeline_leaves_seek_widget_stable():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string(
        "import streamlit as st\n"
        "from bloodcast.replay_player import _transport_controls\n"
        "bundle = {'forecasts': [{'d': f'2018-01-0{i}'} for i in range(1, 5)]}\n"
        "_transport_controls(bundle, st.session_state['frame'], 15)\n"
    )
    app.session_state["bc_seek_origin"] = 0
    for frame in (1, 2):
        app.session_state["frame"] = frame
        app.run()
        assert not app.exception
        assert app.select_slider[0].value == "2018-01-01"


# ---------------------------------------------------------------------------
# Post-audit acceptance tests (P1 blockers + P2 concurrency & fidelity)
# ---------------------------------------------------------------------------


def test_p1_base_compose_profile_routing_and_stale_sibling(tmp_path, monkeypatch):
    # Profile mapping check when BLOODCAST_DB is unset/blank
    monkeypatch.delenv("BLOODCAST_DB", raising=False)
    monkeypatch.setenv("BLOODCAST_STORE_DIR", "/ops")
    monkeypatch.setenv("OPS_CONFIG", "configs/public/ops_zenodo_dev2018.yaml")
    assert api_mod._db_path("prod") == api_mod.Path("/ops/public_zenodo_dev2018.db")
    monkeypatch.setenv("OPS_CONFIG", "configs/public/ops_zenodo_daily.yaml")
    assert api_mod._db_path("prod") == api_mod.Path("/ops/public_zenodo.db")

    # End-to-end writer/API routing with a stale sibling under public_zenodo.db
    store_dir = tmp_path / "ops"
    store_dir.mkdir()
    _fake_zenodo(tmp_path / "fake.csv")
    pipe = {
        "models": [],
        "source": {"name": "zenodo_platelet", "path": str(tmp_path / "fake.csv"), "start_date": "2017-01-01"},
        "features": {"lags": [1, 7], "rolling_windows": [7], "weekday_indicators": True, "exogenous": [], "same_day_exogenous": False},
    }
    (tmp_path / "pipe.yaml").write_text(yaml.safe_dump(pipe), encoding="utf-8")
    mlflow_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    ops = {
        "pipeline_config": str(tmp_path / "pipe.yaml"),
        "target_series": "platelet_total",
        "quantiles": [0.1, 0.5, 0.9],
        "experiment": "routing-test",
        "store_name": "public_zenodo_dev2018",
        "model": {"kind": "gradient_boosting", "params": {"max_iter": 10, "random_state": 0}},
        "initial_validation": {"start": "2018-12-01", "end": "2018-12-31"},
        "simulation": {"start": "2019-01-01", "end": "2019-01-31"},
        "monitoring": {"window_days": 14, "psi_window_days": 28, "psi_bins": 5, "psi_reference_days": 180, "psi_every_days": 7, "rules": {"score_ratio_warning": 1.5, "coverage_drop": 0.15, "psi_warning": 0.1, "psi_critical": 0.25}},
        "retraining": {"schedule_days": 25, "min_days_between": 7, "trigger_rules": ["error_too_high"], "gate": {"days": 14, "refit_days": 7, "tolerance": 0.5}, "shadow_days": 7},
        "calibration": {"window_days": 14, "gamma": 0.01},
        "registered_model": "routing_test_model",
        "store_dir": str(store_dir),
        "mlflow_tracking_uri": mlflow_uri,
    }
    cfg_path = tmp_path / "ops.yaml"
    cfg_path.write_text(yaml.safe_dump(ops), encoding="utf-8")

    # Seed a stale sibling DB at public_zenodo.db with a bogus old date
    from bloodcast.ops.store import Store

    stale = Store(store_dir / "public_zenodo.db")
    stale.set_state({"champion": "999", "last_run_day": "2017-01-01"})
    stale.insert(
        "forecasts",
        {"target_date": "2017-01-01", "series": "platelet_total", "role": "champion", "model_version": "999", "lower": 1.0, "forecast": 2.0, "upper": 3.0, "served_lower": None, "served_upper": None, "created_for": "2017-01-01"},
        replace=True,
    )
    stale.close()

    old_uri = mlflow.get_tracking_uri()
    monkeypatch.setenv("MLFLOW_TRACKING_URI", mlflow_uri)
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(store_dir))
    monkeypatch.setenv("OPS_CONFIG", str(cfg_path))
    monkeypatch.setenv("BLOODCAST_DB", "")
    mlflow.set_tracking_uri(mlflow_uri)
    api_mod._SNAPSHOT_CACHE.clear()
    api_mod._BUNDLE_CACHE.clear()
    try:
        ctx = load_context(str(cfg_path), reset=True)
        bootstrap(ctx, "2019-01-01")
        run_day(ctx, "2019-01-01")
        ctx.store.close()

        client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})
        h = client.get("/health")
        s = client.get("/snapshot")
        assert client.get("/replay/bundle").status_code == 404
        monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
        b = client.get("/replay/bundle")
        assert h.status_code == 200 and s.status_code == 200 and b.status_code == 200
        assert h.json()["latest_forecast_date"] == "2019-01-01"
        assert s.json()["state"]["champion"] == "1"
        assert s.json()["latest"]["target_date"] == "2019-01-01"
        assert b.json()["forecasts"][-1]["d"] == "2019-01-01"
    finally:
        mlflow.set_tracking_uri(old_uri)


def test_p1_init_demo_refuses_occupied_registry_and_missing_seed_fails_closed(dual_env, tmp_path, monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("init_demo_env", "tools/init_demo_env.py")
    assert spec is not None and spec.loader is not None
    init_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(init_mod)

    from mlflow.tracking import MlflowClient

    # Dual_env already populated registered model `demo_ctrl_forecast` v1.
    client = MlflowClient()
    versions_before = [v.version for v in client.search_model_versions("name='demo_ctrl_forecast'")]
    assert versions_before
    fresh_out = tmp_path / "empty_demo_out"

    capped = yaml.safe_load(dual_env["cfg"].read_text())
    capped["source_nrows"] = 789  # 2017-01-01 .. 2019-02-28
    capped_cfg = tmp_path / "capped.yaml"
    capped_cfg.write_text(yaml.safe_dump(capped))
    with pytest.raises(FileExistsError, match="MLflow registered model"):
        init_mod.init_demo_env(capped_cfg, fresh_out, dev_milestone="2019-01-02", force=False)

    assert not fresh_out.exists()
    versions_after = [v.version for v in client.search_model_versions("name='demo_ctrl_forecast'")]
    assert versions_after == versions_before

    # Missing seed fails closed in DemoController.reset without deleting MLflow models or Dev DB
    from bloodcast.ops import demo_controller as dc_mod

    missing_seed = tmp_path / "nonexistent_seed.db"
    dev_hash_before = _sha256(dual_env["dev_db"])
    ctrl = dc_mod.DemoController(
        dual_env["cfg"], dual_env["dev_db"], missing_seed, prod_db_path=dual_env["prod_db"]
    )
    with pytest.raises(FileNotFoundError, match="seed"):
        ctrl.reset()
    assert _sha256(dual_env["dev_db"]) == dev_hash_before
    assert [v.version for v in client.search_model_versions("name='demo_ctrl_forecast'")] == versions_before


def test_init_prepares_dev_only_and_production_starts_empty_on_the_nightly_flow(dual_env, tmp_path, monkeypatch):
    from bloodcast import flows
    from bloodcast.ops.store import Store
    monkeypatch.setenv("BLOODCAST_ALLOW_DIRTY", "1")  # the checkout under test may have uncommitted changes

    ops = yaml.safe_load(dual_env["cfg"].read_text())
    ops["registered_model"] = "running_dev2018"
    ops["simulation"]["end"] = "2019-01-04"
    ops["source_nrows"] = 734
    cfg = tmp_path / "running.yaml"
    cfg.write_text(yaml.safe_dump(ops))
    out = tmp_path / "running"
    init = runpy.run_path("tools/init_demo_env.py")["init_demo_env"]
    paths = init(cfg, out, dev_milestone="2019-01-02")
    assert set(paths) == {"seed_db", "dev_db"}
    assert sorted(p.name for p in out.glob("*.db")) == ["dev_replay_2018.db", "dev_replay_2018_seed.db"]
    assert not list(out.glob("*.yaml"))  # no generated Production configuration

    # Production: a separate configuration, an empty store, one Prefect nightly run per night.
    prod = {**ops, "registered_model": "running_prod", "experiment": "running-prod", "store_name": "prod_running"}
    prod.pop("source_nrows")
    prod_cfg = tmp_path / "prod.yaml"
    prod_cfg.write_text(yaml.safe_dump(prod))
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(out))
    monkeypatch.setattr(flows, "get_run_logger", lambda: SimpleNamespace(info=lambda *a: None))
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **kw: None)
    monkeypatch.setattr(flows, "_load", flows._load.fn)
    monkeypatch.setattr(flows, "night", flows.night.fn)
    assert not (out / "prod_running.db").exists()
    flows.bootstrap_flow.fn(str(prod_cfg))

    def prod_state():
        store = Store(out / "prod_running.db", readonly=True)
        try:
            return store.get_state()
        finally:
            store.conn.close()

    state = prod_state()
    assert state["last_run_day"] is None and state["registered_model"] == "running_prod"
    assert flows.nightly_flow.fn(str(prod_cfg), "demo")[0]["date"] == "2019-01-01"
    assert prod_state()["last_run_day"] == "2019-01-01" and prod_state()["last_run_at"]
    flows.nightly_flow.fn(str(prod_cfg), "demo")
    flows.nightly_flow.fn(str(prod_cfg), "demo")
    flows.nightly_flow.fn(str(prod_cfg), "demo")
    assert prod_state()["replay_completed"]


def test_init_refuses_a_dev_configuration_that_could_read_later_rows(dual_env, tmp_path):
    init = runpy.run_path("tools/init_demo_env.py")["init_demo_env"]
    ops = yaml.safe_load(dual_env["cfg"].read_text())
    for rows, message in ((None, "must cap"), (900, "after the simulation end")):
        if rows:
            ops["source_nrows"] = rows
        cfg = tmp_path / f"cap{rows}.yaml"
        cfg.write_text(yaml.safe_dump(ops))
        with pytest.raises(ValueError, match=message):
            init(cfg, tmp_path / f"out{rows}", dev_milestone=None)
        assert not (tmp_path / f"out{rows}").exists()


def test_demo_check_accepts_running_and_empty_production_and_requires_its_schedule():
    checks = runpy.run_path("tools/check_demo.py")
    verify = checks["verify_snapshot"]
    rows = [{"date": str(d.date()), "score": 4.0} for d in pd.date_range("2019-01-01", "2019-03-01")]
    snapshot = {
        "env": "prod", "monitoring": rows, "n_scored": len(rows), "n_forecasts": len(rows) + 1,
        "last_scored_date": "2019-03-01", "latest": {"target_date": "2019-03-02"},
        "state": {"aliases_pending": None, "replay_completed": False, "policy": {"upper_misses": 6}},
    }
    verify("prod", snapshot, "2019-01-01", "2019-12-31", 6)
    with pytest.raises(ValueError):
        verify("prod", snapshot, "2018-01-01", "2018-12-31", 6)  # a 2019 night in a 2018 run
    with pytest.raises(ValueError, match="upper_misses"):
        verify("prod", snapshot, "2019-01-01", "2019-12-31", 3)
    # A day the source lacks is forecast but never scored: allowed only as often as the configuration says.
    gap = {**snapshot, "n_forecasts": len(rows) + 2, "latest": {"target_date": "2019-03-03"}}
    verify("prod", gap, "2019-01-01", "2019-12-31", 6, 1)
    with pytest.raises(ValueError):
        verify("prod", gap, "2019-01-01", "2019-12-31", 6)
    with pytest.raises(ValueError):
        verify("prod", {**gap, "n_forecasts": len(rows) + 3}, "2019-01-01", "2019-12-31", 6, 1)
    production = yaml.safe_load(Path("configs/public/ops_zenodo_prod2019.yaml").read_text())
    assert checks["missing_days_allowed"](production) == 1
    # Right after the bootstrap: nothing scored yet, at most the first forecast.
    fresh = {**snapshot, "monitoring": [], "n_scored": 0, "n_forecasts": 1, "last_scored_date": None,
             "latest": {"target_date": "2019-01-01"}}
    verify("prod", fresh, "2019-01-01", "2019-12-31", 6)
    with pytest.raises(ValueError):
        verify("dev", {**fresh, "env": "dev"}, "2018-01-01", "2018-12-31")  # Dev is never empty
    active = {"name": "nightly-replay", "paused": False, "status": "READY", "schedules": [{"active": True}]}
    assert checks["nightly_is_scheduled"]([active])
    for broken in ({"paused": True}, {"status": "NOT_READY"}, {"schedules": []}, {"name": "bootstrap"}):
        assert not checks["nightly_is_scheduled"]([{**active, **broken}])


def test_the_check_accepts_a_stopped_schedule_only_once_the_replay_is_finished():
    checks = runpy.run_path("tools/check_demo.py")
    paused = [{"name": "nightly-replay", "paused": True, "status": "READY", "schedules": [{"active": True}]}]

    class Client:
        def __init__(self, finished):
            self.finished = finished

        def _reply(self, body):
            return SimpleNamespace(raise_for_status=lambda: SimpleNamespace(json=lambda: body))

        def post(self, *_, **__):
            return self._reply(paused)

        def get(self, *_, **__):
            return self._reply({"replay_completed": self.finished})

    checks["wait_for_schedule"](Client(True), "http://prefect", "http://api", attempts=1)
    with pytest.raises(ValueError, match="no active nightly schedule"):
        checks["wait_for_schedule"](Client(False), "http://prefect", "http://api", attempts=1)


def test_demo_overlay_keeps_the_product_scheduler_and_selects_production_by_prod_config():
    overlay = yaml.safe_load(Path("docker-compose.demo.yml").read_text(encoding="utf-8"))["services"]
    for name in ("bootstrap", "scheduler", "api", "dashboard"):
        assert "entrypoint" not in overlay.get(name, {})
        assert overlay[name]["environment"]["OPS_CONFIG"] == "${PROD_CONFIG:-configs/public/ops_zenodo_prod2019.yaml}"
    assert overlay["api"]["environment"]["BLOODCAST_DB"] == ""  # the API derives the store from the configuration
    assert "${DEMO_SECONDS_PER_DAY:-20}" == overlay["scheduler"]["environment"]["DEMO_SECONDS_PER_DAY"]


def test_init_demo_force_refreshes_mlflow_inventory(tmp_path, monkeypatch):
    from bloodcast.ops.store import Store

    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    monkeypatch.delenv("MLFLOW_REGISTRY_URI", raising=False)
    uri = f"sqlite:///{tmp_path / 'tracking.db'}"
    client = mlflow.MlflowClient(tracking_uri=uri)
    init = runpy.run_path("tools/init_demo_env.py")["init_demo_env"]
    exp = client.create_experiment("zenodo-2018-gates")
    config = tmp_path / "ops.yaml"
    config.write_text(yaml.safe_dump({
        "mlflow_tracking_uri": uri,
        "experiment": "synthetic-demo",
        "registered_model": "synthetic_demo",
        "simulation": {"start": "2018-03-01", "end": "2018-03-01"},
    }))

    def load_fixture(path, reset=False, store_path=None):
        ops = yaml.safe_load(Path(path).read_text())
        if client.get_experiment_by_name(ops["experiment"]) is None:
            client.create_experiment(ops["experiment"])
        return SimpleNamespace(store=Store(store_path, reset=reset), ops=ops,
                               registry=SimpleNamespace(client=client))

    monkeypatch.setitem(init.__globals__, "load_context", load_fixture)
    monkeypatch.setitem(init.__globals__, "bootstrap", lambda ctx, day: ctx.store.set_state({"seeded": day}))
    monkeypatch.setitem(init.__globals__, "run_day", lambda ctx, day: None)
    monkeypatch.setitem(init.__globals__, "flush_run_outcomes", lambda ctx, strict: None)
    out = tmp_path / "demo"
    out.mkdir()
    existing = out / "dev_replay_2018.db"
    existing.write_text("existing store")

    with pytest.raises(FileExistsError, match="Refusing to overwrite existing store"):
        init(config, out, force=False, dev_milestone=None)
    assert existing.read_text() == "existing store"
    assert "bloodcast.study_inventory" not in client.get_experiment(exp).tags

    paths = init(config, out, force=True, dev_milestone=None)
    assert paths["dev_db"] == existing
    assert set(paths) == {"seed_db", "dev_db"}
    for path in paths.values():
        store = Store(path, readonly=True)
        try:
            assert store.get_state()["seeded"] == "2018-03-01"
        finally:
            store.close()
    assert "bloodcast.study_inventory" in client.get_experiment(exp).tags


def test_p1_failed_reset_preserves_dev_history_and_aliases(dual_env, monkeypatch):
    from mlflow.tracking import MlflowClient

    from bloodcast.ops import demo_controller as dc_mod
    from bloodcast.ops.store import Store

    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["dev_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(dual_env["seed_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")
    api_mod._DEMO_CONTROLLERS.clear()

    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})
    assert client.post("/demo/step", json={"days": 5}).status_code == 200
    assert client.get("/state", params={"env": "dev"}).json()["last_run_day"] == "2019-01-05"

    # Stamp a distinguishable sentinel alias version check
    mc = MlflowClient()
    alias_before = mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version
    dev_hash_before = _sha256(dual_env["dev_db"])
    s = Store(dual_env["dev_db"], readonly=True)
    fc_before = s.query("SELECT COUNT(*) AS n FROM forecasts")[0]["n"]
    s.conn.close()

    # (a) Malformed date + (b) out-of-range dates
    for bad in ("not-a-date", "2019/01/03", "2018-12-31", "2025-01-01"):
        r = client.post("/demo/reset", json={"fast_forward_to": bad})
        assert r.status_code == 400, f"Expected 400 for {bad!r}, got {r.status_code}"
        assert _sha256(dual_env["dev_db"]) == dev_hash_before
        assert mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version == alias_before

    # (c) Failure mid-fast-forward during staging leaves live Dev DB & aliases untouched
    orig_run_day = dc_mod.run_day
    calls = {"n": 0}

    def _boom_on_second(ctx, day):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("simulated fast-forward failure")
        return orig_run_day(ctx, day)

    monkeypatch.setattr(dc_mod, "run_day", _boom_on_second)
    r_fail = client.post("/demo/reset", json={"fast_forward_to": "2019-01-04"})
    assert r_fail.status_code == 400
    assert "simulated fast-forward failure" in r_fail.json()["detail"]
    assert _sha256(dual_env["dev_db"]) == dev_hash_before
    assert mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version == alias_before
    s = Store(dual_env["dev_db"], readonly=True)
    assert s.query("SELECT COUNT(*) AS n FROM forecasts")[0]["n"] == fc_before
    s.conn.close()
    assert not dual_env["dev_db"].with_name(f".{dual_env['dev_db'].name}.stage.tmp").exists()


def test_p2_controller_creation_serialization_and_consistent_snapshot_reads(dual_env, monkeypatch):
    import threading

    from bloodcast.ops import demo_controller as dc_mod
    from bloodcast.ops.store import Store

    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["dev_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(dual_env["seed_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")
    api_mod._DEMO_CONTROLLERS.clear()

    # Race two simultaneous first callers through _demo_controller()
    created: list[object] = []

    class _FakeCtrl:
        def __init__(self, *args, **kwargs):
            created.append(self)

        def _close_unlocked(self):
            pass

    monkeypatch.setattr(dc_mod, "DemoController", _FakeCtrl)
    barrier = threading.Barrier(2)
    results: list[object] = []

    def _get_ctrl():
        barrier.wait()
        results.append(api_mod._demo_controller())

    t1 = threading.Thread(target=_get_ctrl)
    t2 = threading.Thread(target=_get_ctrl)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert len(results) == 2 and results[0] is results[1]
    assert len(created) == 1

    # Read consistency: commit a new day on a second WAL connection right after state is read
    prod_db = dual_env["prod_db"]
    w = Store(prod_db)
    w.conn.execute("PRAGMA journal_mode=WAL")
    w.commit()
    w.conn.close()

    api_mod._SNAPSHOT_CACHE.clear()
    api_mod._BUNDLE_CACHE.clear()
    orig_store_cls = api_mod.Store
    injected = {"done": False, "target_date": "2019-01-04", "ver": "77"}

    class _InterleavingStore(orig_store_cls):
        def query(self, sql: str, params: tuple = ()) -> list[dict]:
            rows = super().query(sql, params)
            if not injected["done"] and "FROM state" in sql:
                injected["done"] = True
                td, ver = injected["target_date"], injected["ver"]
                w2 = orig_store_cls(prod_db)
                w2.set_state({"last_run_day": td, "champion": ver})
                w2.insert(
                    "forecasts",
                    {"target_date": td, "series": "platelet_total", "role": "champion", "model_version": ver, "lower": 10.0, "forecast": 20.0, "upper": 30.0, "served_lower": None, "served_upper": None, "created_for": td},
                    replace=True,
                )
                w2.commit()
                w2.conn.close()
            return rows

    monkeypatch.setattr(api_mod, "Store", _InterleavingStore)
    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})
    snap = client.get("/snapshot", params={"env": "prod"}).json()
    assert injected["done"] is True
    # Because BEGIN holds one read snapshot, state AND latest MUST both be the old commit (2019-01-03).
    assert snap["state"]["last_run_day"] == "2019-01-03"
    assert snap["latest"]["target_date"] == "2019-01-03"
    assert snap["latest"]["model_version"] == snap["state"]["champion"]

    injected["done"] = False
    injected["target_date"] = "2019-01-05"
    injected["ver"] = "88"
    api_mod._BUNDLE_CACHE.clear()
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    bundle = client.get("/replay/bundle", params={"env": "prod"}).json()
    assert injected["done"] is True
    # Because BEGIN holds one read snapshot, replay/bundle sees all-old 2019-01-04/v77 (not mixed with 2019-01-05/v88).
    assert bundle["forecasts"][-1]["d"] == "2019-01-04"
    assert bundle["forecasts"][-1]["v"] == "77"
    assert all(f["d"] != "2019-01-05" for f in bundle["forecasts"])


def test_p2_replay_bundle_version_kinds_and_causal_next_event(dual_env, monkeypatch):
    from bloodcast.ops.store import Store
    from bloodcast.replay_player import _next_event

    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")

    s = Store(dual_env["prod_db"])
    s.event("2019-01-02", "train", "2", reason="demo:ridge_resq", role="challenger (shadow)", model_kind="ridge_resq")
    s.event("2019-01-03", "promote", "2", shadow_days=1, model_kind="ridge_resq")
    s.close()

    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    api_mod._BUNDLE_CACHE.clear()
    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})
    bundle = client.get("/replay/bundle", params={"env": "prod"}).json()
    vk = bundle["meta"]["version_kinds"]
    assert vk["1"] == "gradient_boosting"
    assert vk["2"] == "ridge_resq"

    assert _next_event(bundle, 0) == 1


def test_p1_reset_post_swap_mlflow_outage_returns_committed_state_and_recovers(dual_env, monkeypatch):
    from mlflow.exceptions import MlflowException
    from mlflow.tracking import MlflowClient

    from bloodcast.ops import demo_controller as dc_mod

    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["dev_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(dual_env["seed_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")
    api_mod._DEMO_CONTROLLERS.clear()

    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})
    assert client.post("/demo/step", json={"days": 5}).status_code == 200
    assert client.get("/state", params={"env": "dev"}).json()["last_run_day"] == "2019-01-05"

    mc = MlflowClient()
    dev_hash_before = _sha256(dual_env["dev_db"])
    alias_before = mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version

    # (a) Pre-swap tracking failure returns HTTP 400 and leaves Dev DB & aliases intact
    orig_load = dc_mod.load_context

    def _fail_load(*args, **kwargs):
        raise RuntimeError("pre-swap tracking unavailable")

    monkeypatch.setattr(dc_mod, "load_context", _fail_load)
    r_pre = client.post("/demo/reset", json={"fast_forward_to": "2019-01-02"})
    assert r_pre.status_code == 400
    assert _sha256(dual_env["dev_db"]) == dev_hash_before
    assert mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version == alias_before

    # (b) Post-swap MLflow outage must NOT re-call load_context/set_experiment and must return HTTP 200
    # with committed state + explicit pending reconciliation status.
    exp_calls = {"n": 0}
    orig_set_exp = mlflow.set_experiment

    def _counting_set_exp(*args, **kwargs):
        exp_calls["n"] += 1
        if exp_calls["n"] > 1:
            raise MlflowException("post-swap set_experiment outage")
        return orig_set_exp(*args, **kwargs)

    fail_alias = {"on": True}

    def _wrapped_load(cfg_path, reset=False, store_path=None, sync_aliases=True):
        ctx = orig_load(
            cfg_path, reset=reset, store_path=store_path, sync_aliases=sync_aliases
        )
        orig_set_alias = ctx.registry.set_alias

        def _maybe_fail_alias(alias, version):
            if fail_alias["on"]:
                raise MlflowException("post-swap alias sync outage")
            return orig_set_alias(alias, version)

        ctx.registry.set_alias = _maybe_fail_alias
        return ctx

    monkeypatch.setattr(mlflow, "set_experiment", _counting_set_exp)
    monkeypatch.setattr(dc_mod, "load_context", _wrapped_load)

    r_post = client.post("/demo/reset", json={"fast_forward_to": "2019-01-02"})
    assert r_post.status_code == 200, r_post.text
    body = r_post.json()
    assert body["reset"] is True
    assert body["last_run_day"] == "2019-01-02"
    assert body["aliases_pending"] is True
    assert body["alias_sync_status"] == "pending"
    assert exp_calls["n"] == 1

    st_pending = client.get("/state", params={"env": "dev"}).json()
    assert st_pending["last_run_day"] == "2019-01-02"
    assert st_pending["aliases_pending"] is True

    # After MLflow recovers, the next Dev operation reconciles pending aliases cleanly.
    fail_alias["on"] = False
    r_recover = client.post("/demo/step", json={"days": 1})
    assert r_recover.status_code == 200
    st_recovered = client.get("/state", params={"env": "dev"}).json()
    assert st_recovered["last_run_day"] == "2019-01-03"
    assert st_recovered["aliases_pending"] is False
    assert (
        str(mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version)
        == str(st_recovered["champion"])
    )


@pytest.mark.parametrize("fault", ["lock", "read", "close"])
def test_p1_committed_reset_survives_sqlite_failure(dual_env, monkeypatch, fault):
    import sqlite3

    from bloodcast.ops import demo_controller as dc

    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["dev_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(dual_env["seed_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")
    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})
    assert client.post("/demo/step", json={"days": 5}).status_code == 200
    dev = dual_env["dev_db"]
    replace = dc.os.replace
    lock = None
    triggered = False

    def fail():
        nonlocal triggered
        triggered = True
        raise sqlite3.OperationalError(f"post-swap {fault} failure")

    read, close = dc.Store.get_state, dc.Store.close

    def confirm(store):
        state = read(store)
        if not state["aliases_pending"]:
            fail()
        return state

    def fail_close(store):
        close(store)
        fail()

    def swap(src, dst):
        nonlocal lock, triggered
        replace(src, dst)
        if dst != dev:
            return
        if fault == "lock":
            lock = sqlite3.connect(dev, check_same_thread=False)
            lock.execute("BEGIN EXCLUSIVE")
            triggered = True
        elif fault == "read":
            patch.setattr(dc.Store, "get_state", confirm)
        else:
            patch.setattr(dc.Store, "close", fail_close)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(dc.os, "replace", swap)
            result = client.post("/demo/reset", json={"fast_forward_to": "2019-01-02"})
    finally:
        if lock is not None:
            lock.close()

    assert triggered
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["reset"] and body["days_stepped"] == 2
    assert body["last_run_day"] == "2019-01-02"
    assert body["alias_sync_status"] == "unconfirmed"
    assert body["aliases_pending"] is True
    snapshot = client.get("/snapshot", params={"env": "dev"}).json()
    assert snapshot["n_forecasts"] == 2
    assert snapshot["state"]["champion"] == body["champion"]
    assert snapshot["state"]["aliases_pending"] is (fault == "lock")
    assert client.post("/demo/step", json={"days": 1}).status_code == 200
    recovered = client.get("/state", params={"env": "dev"}).json()
    assert recovered["last_run_day"] == "2019-01-03"
    assert recovered["aliases_pending"] is False


def test_p1_init_demo_never_deletes_concurrent_registration_without_force(
    dual_env, tmp_path, monkeypatch
):
    import importlib.util

    from mlflow.tracking import MlflowClient

    spec = importlib.util.spec_from_file_location("init_demo_env", "tools/init_demo_env.py")
    assert spec is not None and spec.loader is not None
    init_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(init_mod)

    mc = MlflowClient()
    v1 = mc.get_model_version("demo_ctrl_forecast", "1")
    delete_calls: list[str] = []
    orig_delete = MlflowClient.delete_registered_model

    def _spy_delete(self, name):
        delete_calls.append(name)
        return orig_delete(self, name)

    monkeypatch.setattr(MlflowClient, "delete_registered_model", _spy_delete)

    def _make_cfg(model_name: str, subdir: str):
        ops = yaml.safe_load(dual_env["cfg"].read_text(encoding="utf-8"))
        ops["registered_model"] = model_name
        ops["experiment"] = f"exp-{model_name}"
        ops["simulation"]["end"] = "2019-01-03"
        ops["source_nrows"] = 733  # 2017-01-01 .. 2019-01-03: Dev may not read beyond its own end
        d = tmp_path / subdir
        d.mkdir(parents=True, exist_ok=True)
        cfg_p = d / "ops.yaml"
        cfg_p.write_text(yaml.safe_dump(ops), encoding="utf-8")
        return cfg_p

    # (a) Invalid CLI milestones fail before creating out_dir or touching MLflow.
    bad_cfg = _make_cfg("init_bad_milestone", "cfg_bad")
    bad_out = tmp_path / "out_bad_milestone"
    for bad in ("", "   ", "not-a-date", "2018-12-31", "2019-03-01"):
        with pytest.raises(ValueError, match="dev-milestone|calendar"):
            init_mod.init_demo_env(bad_cfg, bad_out, dev_milestone=bad, force=False)
        assert not bad_out.exists()
    assert not delete_calls

    def publish_external(name):
        writer = MlflowClient()
        if not any(m.name == name for m in writer.search_registered_models()):
            writer.create_registered_model(name)
        version = writer.create_model_version(name, source=v1.source, run_id=v1.run_id)
        writer.set_registered_model_alias(name, "champion", version.version)
        return str(version.version)

    def assert_external(name, version):
        champion = mc.get_model_version_by_alias(name, "champion")
        assert str(champion.version) == version
        assert champion.run_id == v1.run_id

    # A setup failure must never attempt even an "empty" model deletion. Simulate
    # a writer arriving between the last empty check and the destructive call.
    failure_cfg = _make_cfg("init_failure", "cfg_failure")
    ops = yaml.safe_load(failure_cfg.read_text())
    ops["pipeline_config"] = str(tmp_path / "missing-pipeline.yaml")
    failure_cfg.write_text(yaml.safe_dump(ops))
    original_load = init_mod.load_context

    def on_failure(*args, **kwargs):
        publish_external("init_failure")
        return original_load(*args, **kwargs)

    def late_delete(self, name):
        return _spy_delete(self, name)

    with monkeypatch.context() as patch:
        patch.setattr(init_mod, "load_context", on_failure)
        patch.setattr(MlflowClient, "delete_registered_model", late_delete)
        with pytest.raises(FileNotFoundError, match="missing-pipeline"):
            init_mod.init_demo_env(failure_cfg, tmp_path / "failure", dev_milestone=None)
    assert_external("init_failure", "1")
    assert not delete_calls

    # Publish after preflight, precisely when training starts. Neither production
    # nor Dev may adopt the writer's v1 or move its alias during replay.
    original_bootstrap = init_mod.bootstrap
    for name in ("late_dev",):
        target = name
        cfg = _make_cfg(name, f"cfg_{name}")
        out = tmp_path / name

        def race_bootstrap(ctx, start, target=target):
            publish_external(target)
            return original_bootstrap(ctx, start)

        with monkeypatch.context() as patch:
            patch.setattr(init_mod, "bootstrap", race_bootstrap)
            with pytest.raises(FileExistsError, match="MLflow registered model"):
                init_mod.init_demo_env(cfg, out, dev_milestone="2019-01-02")
        assert not list(out.glob("*.db"))
        assert_external(target, "1")
        assert [str(v.version) for v in mc.search_model_versions(f"name='{target}'")] == ["1"]
        assert not delete_calls


@pytest.mark.parametrize("conflict", [True, False])
def test_p1_init_preserves_writer_at_publication(dual_env, tmp_path, monkeypatch, conflict):
    import importlib.util

    from mlflow.tracking import MlflowClient

    from bloodcast.ops.store import Store

    spec = importlib.util.spec_from_file_location("init_demo_env", "tools/init_demo_env.py")
    assert spec is not None and spec.loader is not None
    init_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(init_mod)
    ops = yaml.safe_load(dual_env["cfg"].read_text())
    ops["simulation"]["end"] = "2019-01-03"
    ops["source_nrows"] = 733
    ops["registered_model"] = "published"
    cfg = tmp_path / "publish.yaml"
    cfg.write_text(yaml.safe_dump(ops))
    writer = MlflowClient()
    source = writer.get_model_version("demo_ctrl_forecast", "1")
    rename = MlflowClient.rename_registered_model
    published = {}

    def publish_then_race(self, name, new_name):
        if conflict and new_name == "published":
            # The second name is claimed after preflight, just before the rename.
            writer.create_registered_model(new_name)
            version = writer.create_model_version(new_name, source=source.source, run_id=source.run_id)
            writer.set_registered_model_alias(new_name, "champion", version.version)
            return rename(self, name, new_name)
        result = rename(self, name, new_name)
        assert str(writer.get_model_version_by_alias(new_name, "champion").version) == "1"
        version = writer.create_model_version(new_name, source=source.source, run_id=source.run_id)
        writer.set_registered_model_alias(new_name, "champion", version.version)
        published[new_name] = str(version.version)
        return result

    monkeypatch.setattr(MlflowClient, "rename_registered_model", publish_then_race)
    out = tmp_path / "published"
    if conflict:
        with pytest.raises(FileExistsError, match="MLflow registered model"):
            init_mod.init_demo_env(cfg, out, dev_milestone="2019-01-02")
        assert not list(out.glob("*.db"))
        assert published == {}
        published["published"] = "1"
        paths = {}
    else:
        paths = init_mod.init_demo_env(cfg, out, dev_milestone="2019-01-02")
        assert published == {"published": "2"}
    for name, version in published.items():
        assert str(writer.get_model_version_by_alias(name, "champion").version) == version
        assert writer.get_model_version(name, version).run_id == source.run_id
    for key, path in paths.items():
        store = Store(path, readonly=True)
        try:
            state = store.get_state()
            assert state["registered_model"] == "published"
            assert str(state["champion"]) == "1"
            if key != "seed_db":
                version = writer.get_model_version(state["registered_model"], "1")
                run = writer.get_run(version.run_id).data
                days = store.query("SELECT * FROM monitoring ORDER BY date")
                logged = writer.get_logged_model(version.source.removeprefix("models:/"))
                links = json.loads(logged.tags["mlflow.modelVersions"])
                assert {"name": state["registered_model"], "version": "1"} in links
                assert all(not link["name"].startswith("bloodcast_init_") for link in links)
                assert run.tags["operational_status"] == "champion"
                view = writer.get_experiment(state["runs"]["1"]["experiment_id"]).tags
                comparison = json.loads(json.loads(view["mlflow.sharedViewState.bloodcast"])["state"])
                assert "tags.`model_version`" in comparison["selectedColumns"]
                assert comparison["columnWidths"]["metrics.`shadow_champion_pinball`"] > 100
                assert run.metrics["replay_champion_days"] == len(days)
                assert run.tags["replay_champion_end"] == days[-1]["date"]
                assert "shadow_pinball" not in run.metrics
        finally:
            store.close()


def test_p2_cold_start_seed_recovery_reconciles_stale_aliases_and_preserves_pending_on_outage(
    dual_env, monkeypatch
):
    from mlflow.exceptions import MlflowException
    from mlflow.tracking import MlflowClient

    from bloodcast.ops import demo_controller as dc_mod
    from bloodcast.ops.store import Store

    # Ensure seed has aliases_pending=False while MLflow points both aliases at a newer v2.
    s = Store(dual_env["seed_db"])
    s.set_state({"aliases_pending": False})
    s.commit()
    s.close()

    mc = MlflowClient()
    v1 = mc.get_model_version("demo_ctrl_forecast", "1")
    v2 = mc.create_model_version("demo_ctrl_forecast", source=v1.source, run_id=v1.run_id)

    # (a) MLflow available: cold-start recovery restores seed, reconciles champion=v1, deletes challenger.
    mc.set_registered_model_alias("demo_ctrl_forecast", "champion", v2.version)
    mc.set_registered_model_alias("demo_ctrl_forecast", "challenger", v2.version)
    dual_env["dev_db"].unlink()

    ctrl = dc_mod.DemoController(
        dual_env["cfg"], dual_env["dev_db"], dual_env["seed_db"], prod_db_path=dual_env["prod_db"]
    )
    res = ctrl.step(1)
    assert res["to_date"] == "2019-01-01"
    assert str(mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version) == "1"
    with pytest.raises(MlflowException):
        mc.get_model_version_by_alias("demo_ctrl_forecast", "challenger")
    s = Store(dual_env["dev_db"], readonly=True)
    assert s.get_state()["aliases_pending"] is False
    s.conn.close()

    # (b) MLflow outage during cold-start: aliases_pending MUST remain True until recovery.
    mc.set_registered_model_alias("demo_ctrl_forecast", "champion", v2.version)
    mc.set_registered_model_alias("demo_ctrl_forecast", "challenger", v2.version)
    dual_env["dev_db"].unlink()

    orig_set_alias = MlflowClient.set_registered_model_alias
    outage = {"on": True}

    def _maybe_fail_alias(self, name, alias, version):
        if outage["on"]:
            raise MlflowException("cold-start tracking outage")
        return orig_set_alias(self, name, alias, version)

    monkeypatch.setattr(MlflowClient, "set_registered_model_alias", _maybe_fail_alias)

    ctrl2 = dc_mod.DemoController(
        dual_env["cfg"], dual_env["dev_db"], dual_env["seed_db"], prod_db_path=dual_env["prod_db"]
    )
    ctrl2.step(1)
    s = Store(dual_env["dev_db"], readonly=True)
    assert s.get_state()["aliases_pending"] is True
    s.conn.close()
    assert str(mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version) == str(v2.version)

    # Restore MLflow: next step clears aliases_pending and reconciles both aliases.
    outage["on"] = False
    ctrl2.step(1)
    s = Store(dual_env["dev_db"], readonly=True)
    assert s.get_state()["aliases_pending"] is False
    s.conn.close()
    assert str(mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version) == "1"
    with pytest.raises(MlflowException):
        mc.get_model_version_by_alias("demo_ctrl_forecast", "challenger")


def test_p2_reset_validates_seed_and_rejects_whitespace_target(dual_env, tmp_path, monkeypatch):
    from mlflow.tracking import MlflowClient

    from bloodcast.ops.store import Store

    monkeypatch.setenv("BLOODCAST_DB", str(dual_env["prod_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_DB", str(dual_env["dev_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(dual_env["seed_db"]))
    monkeypatch.setenv("BLOODCAST_DEV_CONFIG", str(dual_env["cfg"]))
    monkeypatch.setenv("BLOODCAST_DEMO_CONTROLS", "1")
    api_mod._DEMO_CONTROLLERS.clear()

    client = TestClient(api_mod.app, headers={"Authorization": "Bearer test-presenter"})
    assert client.post("/demo/step", json={"days": 5}).status_code == 200
    dev_hash_before = _sha256(dual_env["dev_db"])
    mc = MlflowClient()
    alias_before = mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version

    # Empty and whitespace-only strings must be rejected (only JSON null means day 1).
    for bad in ("", "   "):
        r = client.post("/demo/reset", json={"fast_forward_to": bad})
        assert r.status_code == 400, f"Expected 400 for {bad!r}, got {r.status_code}"
        assert _sha256(dual_env["dev_db"]) == dev_hash_before
        assert mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version == alias_before

    # Advanced seed (prod_db ending on day 3) must be rejected before swap.
    advanced = tmp_path / "advanced_seed.db"
    shutil.copy2(dual_env["prod_db"], advanced)
    monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(advanced))
    api_mod._DEMO_CONTROLLERS.clear()
    for target in (None, "2019-01-01"):
        r = client.post("/demo/reset", json={"fast_forward_to": target})
        assert r.status_code == 400
        assert "clean bootstrap state" in r.json()["detail"]
        assert _sha256(dual_env["dev_db"]) == dev_hash_before
        assert mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version == alias_before

    # Mismatched target_series or registered_model must be rejected.
    bad_series = tmp_path / "bad_series_seed.db"
    shutil.copy2(dual_env["seed_db"], bad_series)
    s = Store(bad_series)
    s.set_state({"target_series": "other_series"})
    s.commit()
    s.close()

    bad_model = tmp_path / "bad_model_seed.db"
    shutil.copy2(dual_env["seed_db"], bad_model)
    s = Store(bad_model)
    s.set_state({"registered_model": "other_model"})
    s.commit()
    s.close()

    for bad_seed in (bad_series, bad_model):
        monkeypatch.setenv("BLOODCAST_DEV_SEED_DB", str(bad_seed))
        api_mod._DEMO_CONTROLLERS.clear()
        r = client.post("/demo/reset", json={"fast_forward_to": "2019-01-01"})
        assert r.status_code == 400
        assert _sha256(dual_env["dev_db"]) == dev_hash_before
        assert mc.get_model_version_by_alias("demo_ctrl_forecast", "champion").version == alias_before


def test_open_incidents_keep_onset_and_last_measurement_until_checked():
    """The store keeps what Grafana and the export show: when an incident opened, its last measurement, closing."""
    from bloodcast.ops.daily import refresh_incidents

    psi = {"rule": "demand_drift", "level": "WARNING", "value": 0.15, "threshold": 0.1}
    opened = refresh_incidents([], [psi], {"demand_drift"}, "2018-12-16")
    critical = dict(psi, level="CRITICAL", value=0.258, threshold=0.25)
    escalated = refresh_incidents(opened, [critical], {"demand_drift"}, "2018-12-23")
    still_open = refresh_incidents(escalated, [], {"error_too_high"}, "2018-12-24")
    row, = still_open
    assert row["first_seen"] == "2018-12-16" and row["last_checked"] == "2018-12-23"
    assert row["level"] == "CRITICAL" and row["value"] == 0.258 and row["threshold"] == 0.25
    assert refresh_incidents(still_open, [], {"demand_drift"}, "2018-12-30") == []

def test_the_overlay_names_the_year_of_the_history_it_shows(monkeypatch):
    from bloodcast import replay_player

    monkeypatch.setenv("DEMO_SECONDS_PER_DAY", "60")
    assert "2019" in replay_player._describe_clock({"last_run_day": "2019-03-01"})
    done = replay_player._describe_clock({"last_run_day": "2019-12-31", "replay_completed": True})
    assert "2019" in done and "2018" not in done
