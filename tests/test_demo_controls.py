"""Unit tests for dual-DB API routing and interactive Dev replay controls (synthetic data only)."""

from __future__ import annotations

import hashlib
import json
import shutil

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
        for action in ("step", "reset", "propose", "next-event"):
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


def test_ledger_lifecycle_and_shadow_duel_charts():
    from bloodcast import dashboard as dash

    mon = _sample_monitoring(n=35, shift_upper=5.0)
    ledger = dash.build_operational_ledger(mon, days=14)
    assert len(ledger) == 14
    assert any("🔴 Vượt cận trên" in s for s in ledger["Đánh giá"])
    assert any("✅ Trong khoảng" in s for s in ledger["Đánh giá"])

    events = pd.DataFrame(
        [
            {
                "date": "2018-01-01",
                "event": "train",
                "model_version": "1",
                "details": '{"reason": "initial", "model_kind": "gradient_boosting"}',
            },
            {
                "date": "2018-04-01",
                "event": "gate_fail",
                "model_version": "candidate",
                "details": '{"reason": "schedule", "model_kind": "gradient_boosting", "candidate_pinball": 4.0, "champion_pinball": 3.8, "gate_days": 28}',
            },
            {
                "date": "2018-04-30",
                "event": "gate_pass",
                "model_version": "candidate",
                "details": '{"reason": "alert:upper_misses", "model_kind": "gradient_boosting", "candidate_pinball": 5.5, "champion_pinball": 5.6, "gate_days": 28}',
            },
            {
                "date": "2018-05-14",
                "event": "promote",
                "model_version": "2",
                "details": '{"shadow_days": 14, "champion_pinball": 2.4, "challenger_pinball": 2.2, "model_kind": "gradient_boosting", "replaced": "1"}',
            },
        ]
    )
    lt = dash.build_lifecycle_table(events)
    assert list(lt["Ngày"]) == ["2018-05-14", "2018-04-30", "2018-04-01", "2018-01-01"]
    assert "thay v1" in lt.iloc[0]["Version"]
    assert lt.iloc[0]["So sánh Pinball"] == "2.200 vs 2.400 (-8.3%) (14 ngày)"
    assert "Cảnh báo vượt cận trên" in lt.iloc[1]["Nguồn kích hoạt"]
    assert "Lịch định kỳ" in lt.iloc[2]["Nguồn kích hoạt"]

    champ_fc = [
        {"target_date": "2018-12-29", "forecast": 70.0, "lower": 60.0, "upper": 80.0, "served_lower": 55.0, "served_upper": 85.0},
        {"target_date": "2018-12-30", "forecast": 72.0, "lower": 61.0, "upper": 82.0, "served_lower": 56.0, "served_upper": 87.0},
    ]
    chall_fc = [
        {"target_date": "2018-12-29", "forecast": 71.0, "lower": 62.0, "upper": 81.0, "served_lower": 58.0, "served_upper": 84.0},
        {"target_date": "2018-12-30", "forecast": 73.0, "lower": 63.0, "upper": 83.0, "served_lower": 59.0, "served_upper": 86.0},
    ]
    duel = dash.build_shadow_duel_df(champ_fc, chall_fc, mon)
    assert len(duel) == 2
    assert duel["actual"].notna().all()

    c = dash.PALETTE["light"]
    latest = {
        "target_date": "2018-12-31",
        "forecast": 75.0,
        "lower": 64.0,
        "upper": 88.0,
        "served_lower": 58.0,
        "served_upper": 94.0,
    }
    prom = pd.DataFrame([{"date": pd.to_datetime("2018-12-25"), "tag": "Promote v2"}])

    # Smoke-test Altair Vega-Lite JSON serialization for every chart
    assert dash.forecast_vs_actual(mon, c, "đơn vị").to_dict()
    assert dash.forecast_vs_actual(mon, c, "đơn vị", next_forecast=latest).to_dict()
    assert dash.rolling_score(mon, 3.9, 1.5, c, "Pinball", ".2f", promotions=prom).to_dict()
    assert dash.shadow_duel_chart(duel, c, "đơn vị").to_dict()
    assert dash.coverage_comparison_chart(mon, 0.8, c, promotions=prom).to_dict()
    assert dash.upper_misses_chart(mon, 6, c, window_days=28, promotions=prom).to_dict()


def test_snapshot_replay_bundle_and_smooth_player(dual_env, monkeypatch):
    from bloodcast.replay_player import render_smooth_replay_html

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

    # Replay bundle on prod + HTML player escaping & zero external CDN check
    bundle = client.get("/replay/bundle", params={"env": "prod"}).json()
    assert "meta" in bundle and len(bundle["forecasts"]) >= 3
    bundle["alerts"].append(
        {"d": "2019-01-02", "r": "upper_misses", "lvl": "WARNING", "val": 6, "th": 6, "txt": "</script><img src=x>"}
    )
    html_light = render_smooth_replay_html(bundle, dark=False)
    html_dark = render_smooth_replay_html(bundle, dark=True)
    assert "class=\"light\"" in html_light
    assert "class=\"dark\"" in html_dark
    for needle in (
        "Dự báo ngày",
        "Giám sát mô hình",
        'id="btnRewind"',
        'id="btnPrev"',
        'id="btnPlay"',
        'id="btnNext"',
        'id="btnForward"',
        'aria-label="Ngày phát lại"',
        "id=\"mainCanvas\"",
        "id=\"shadowCanvas\"",
        "id=\"pinballCanvas\"",
        "id=\"covCanvas\"",
        "id=\"missCanvas\"",
    ):
        assert needle in html_light
    assert "Mô phỏng ngày" not in html_light
    assert "Thực tế đến" in html_light
    assert "bc-transport" in html_light
    assert "</script><img" not in html_light
    assert "<\\/script>" in html_light
    assert "<script src=\"http" not in html_light
    assert "fetch(" not in html_light and "/demo/" not in html_light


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


def test_audit_planner_framing_and_replay_player_fixes():
    from pathlib import Path

    from bloodcast.replay_player import render_smooth_replay_html

    dash_src = Path("src/bloodcast/dashboard.py").read_text(encoding="utf-8")
    player_src = Path("src/bloodcast/replay_player.py").read_text(encoding="utf-8")

    for forbidden in ("rủi ro thiếu", "Mức dự trữ an toàn", "đệm an toàn", "Dự báo ngày mai"):
        assert forbidden not in dash_src, f"Unsafe/stale string left in dashboard.py: {forbidden}"
        assert forbidden not in player_src, f"Unsafe/stale string left in replay_player.py: {forbidden}"

    assert "không phải số lượng cần đặt hàng" in dash_src
    assert "không phải số lượng cần đặt hàng" in player_src

    html = render_smooth_replay_html({"meta": {}, "forecasts": [], "monitoring": [], "alerts": [], "events": []})
    # Decision day ends active shadow status (strict <) and shows closed shadow summary
    assert "ds < w.end" in html
    assert "closedShadowOn(ds)" in html
    assert "Kết quả Shadow vừa chốt (đã đóng)" in html
    # True even-length median averaging matching pandas
    assert "(aeArr[n28 / 2 - 1] + aeArr[n28 / 2]) / 2" in html





def test_live_run_with_simulation_cutoff_still_checks_freshness():
    from bloodcast.dashboard import describe_run_status

    state = {"last_run_day": "2018-12-31", "ops_end": "2018-12-31"}
    assert describe_run_status({**state, "run_mode": "live"})[0] == "live"
    assert describe_run_status({**state, "run_mode": "demo"})[0] == "completed"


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

    from bloodcast import dashboard

    requests = []

    def get(path, *, env, **kwargs):
        requests.append((path, env))
        if path == "/snapshot":
            return {"latest": None}
        assert path == "/replay/bundle"
        return {
            "forecasts": [{"d": "2018-01-01", "v": "1"}],
            "meta": {"runs": {"1": {"experiment_id": env, "run_id": "run"}}},
        }

    info = {"environments": [{"id": "prod"}], "demo_controls": False}
    monkeypatch.setattr(dashboard, "_fetch_envs", lambda: info)
    monkeypatch.setattr(dashboard, "get", get)
    monkeypatch.setattr(dashboard, "post", lambda *a, **kw: pytest.fail("Unexpected write"))
    app = AppTest.from_string("from bloodcast.dashboard import page\npage()").run()
    assert not app.exception and not app.radio
    info["environments"].append({"id": "dev"})
    info["demo_controls"] = True
    app.run()
    assert [r.value for r in app.radio] == ["prod", "live"]
    assert [r.options for r in app.radio] == [["Prod", "Dev"], ["Mới nhất", "Phát lại"]]
    assert not app.sidebar.radio and not app.sidebar.button and not app.text_input
    assert requests == [("/snapshot", "prod")] * 2
    app.radio(key="bc_view").set_value("replay").run()
    assert not app.exception and len(app.get("iframe")) == 1
    assert requests[2:] == [("/replay/bundle", "prod")]
    assert "/experiments/prod/runs" in app.session_state["mlflow_runs_url"]
    assert not app.sidebar.selectbox and not app.sidebar.button
    assert [b.label for b in app.button] == ["Tải lại"]

    app.radio(key="bc_env").set_value("dev").run()
    assert requests[3:] == [("/replay/bundle", "dev")]
    assert "/experiments/dev/runs" in app.session_state["mlflow_runs_url"]
    assert any(c.value.startswith("Dev · Phát lại") for c in app.caption)
    assert not app.text_input
    app.radio(key="bc_view").set_value("live").run()
    assert not app.exception and not app.get("iframe")
    assert requests[4:] == [("/snapshot", "dev")]
    assert "mlflow_runs_url" not in app.session_state
    assert [t.label for t in app.text_input] == ["Khóa điều khiển"]

    # Changing either selector must drop Dev credentials and transient messages.
    for key, value in [("bc_view", "replay"), ("bc_env", "prod")]:
        app.session_state["presenter"] = "test"
        app.session_state["demo_notice"] = "Dev only"
        app.radio(key=key).set_value(value).run()
        assert not app.exception and not app.text_input
        assert "presenter" not in app.session_state and "demo_notice" not in app.session_state
        if key == "bc_view":
            app.radio(key=key).set_value("live").run()
            assert app.text_input
    assert requests[5:] == [("/replay/bundle", "dev"), ("/snapshot", "dev"), ("/snapshot", "prod")]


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

    with pytest.raises(FileExistsError, match="MLflow registered model"):
        init_mod.init_demo_env(
            dual_env["cfg"], fresh_out, dev_milestone="2019-01-02", force=False
        )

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
    bundle = client.get("/replay/bundle", params={"env": "prod"}).json()
    assert injected["done"] is True
    # Because BEGIN holds one read snapshot, replay/bundle sees all-old 2019-01-04/v77 (not mixed with 2019-01-05/v88).
    assert bundle["forecasts"][-1]["d"] == "2019-01-04"
    assert bundle["forecasts"][-1]["v"] == "77"
    assert all(f["d"] != "2019-01-05" for f in bundle["forecasts"])


def test_p2_replay_bundle_version_kinds_and_causal_next_event(dual_env, monkeypatch):
    from bloodcast.ops.store import Store
    from bloodcast.replay_player import render_smooth_replay_html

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

    html = render_smooth_replay_html(bundle)
    assert "meta.version_kinds[curFc.v]" in html
    assert "fc.findIndex(f => f.d > a.d)" in html
    assert "Mốc thời gian và sự kiện" in html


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
    prod = "init_failure_prod_adaptive6"
    failure_cfg = _make_cfg("init_failure", "cfg_failure")
    ops = yaml.safe_load(failure_cfg.read_text())
    ops["pipeline_config"] = str(tmp_path / "missing-pipeline.yaml")
    failure_cfg.write_text(yaml.safe_dump(ops))
    original_load = init_mod.load_context

    def on_failure(*args, **kwargs):
        publish_external("init_failure")
        return original_load(*args, **kwargs)

    def late_delete(self, name):
        if name == prod:
            publish_external(name)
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
    for name, suffix in [("late_prod", "_prod_adaptive6"), ("late_dev", "")]:
        target = name + suffix
        cfg = _make_cfg(name, f"cfg_{name}")
        out = tmp_path / name

        def race_bootstrap(ctx, start, suffix=suffix, target=target):
            if ctx.ops["experiment"].endswith("-prod-adaptive6") == bool(suffix):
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
        assert published == {"published_prod_adaptive6": "2"}
        published["published"] = "1"
        paths = {}
    else:
        paths = init_mod.init_demo_env(cfg, out, dev_milestone="2019-01-02")
        assert published == {"published": "2", "published_prod_adaptive6": "2"}
    for name, version in published.items():
        assert str(writer.get_model_version_by_alias(name, "champion").version) == version
        assert writer.get_model_version(name, version).run_id == source.run_id
    for key, path in paths.items():
        store = Store(path, readonly=True)
        try:
            state = store.get_state()
            assert state["registered_model"] == ("published_prod_adaptive6" if key == "prod_db" else "published")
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
                comparison = json.loads(view["mlflow.sharedViewState.bloodcast"])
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
    from bloodcast.operator_view import incident_rows, next_gate, reading
    from bloodcast.ops.daily import refresh_incidents

    psi = {"rule": "demand_drift", "level": "WARNING", "value": 0.15, "threshold": 0.1}
    opened = refresh_incidents([], [psi], {"demand_drift"}, "2018-12-16")
    critical = dict(psi, level="CRITICAL", value=0.258, threshold=0.25)
    escalated = refresh_incidents(opened, [critical], {"demand_drift"}, "2018-12-23")
    still_open = refresh_incidents(escalated, [], {"error_too_high"}, "2018-12-24")
    row, = incident_rows(still_open, {"trigger_rules": ["upper_misses"]})
    assert row["Mở từ"] == "2018-12-16" and row["Đo gần nhất"] == "2018-12-23"
    assert row["Đo / ngưỡng"] == "0.258 > 0.250" and row["Tự động"] == "Theo dõi"
    assert refresh_incidents(still_open, [], {"demand_drift"}, "2018-12-30") == []
    assert reading("coverage_too_low", 0.5, 0.50205) == "50.0% < 50.2%"
    policy = {"schedule_days": 90, "min_days_between": 14, "trigger_rules": ["upper_misses"]}
    upcoming = next_gate(policy, "2018-04-30", "2018-05-14")
    assert "15/05/2018" in upcoming and "29/07/2018" in upcoming


def test_public_research_page_keeps_operational_endpoints_out(monkeypatch):
    from streamlit.testing.v1 import AppTest

    from bloodcast import dashboard

    monkeypatch.setattr(dashboard, "_fetch_envs", lambda: pytest.fail("Unexpected operations fetch"))
    monkeypatch.setattr(dashboard, "_experiment_overview", lambda: [])
    app = AppTest.from_string("from bloodcast.dashboard import page\npage()")
    app.query_params["view"] = "research"
    app.run()
    assert not app.exception
    assert not app.radio
    assert [tab.label for tab in app.tabs] == ["Chính sách", "Lựa chọn mô hình", "Thí nghiệm MLflow"]
    assert [len(df.value) for df in app.dataframe] == [4, 9]
