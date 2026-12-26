"""Test cho phần vận hành (v3): PSI, quy tắc cảnh báo, kho vận hành, API."""

from datetime import UTC

import numpy as np
from fastapi.testclient import TestClient

from bloodcast.ops.monitor import evaluate_rules, psi
from bloodcast.ops.store import Store

RULES = {
    "reference_score": 100.0,
    "score_ratio_warning": 1.5,
    "reference_coverage": 0.7,
    "coverage_drop": 0.15,
    "psi_warning": 0.1,
    "psi_critical": 0.25,
}


def test_psi_small_for_same_distribution_large_for_shift():
    rng = np.random.default_rng(0)
    ref = rng.normal(70, 15, 2000)
    assert psi(ref, rng.normal(70, 15, 2000)) < 0.1
    assert psi(ref, rng.normal(100, 15, 2000)) > 0.25


def test_rules_fire_only_when_threshold_crossed():
    ok = {"rolling_score": 120, "rolling_coverage": 0.65, "psi_demand": 0.05}
    assert evaluate_rules("2019-01-01", ok, RULES) == []
    bad = {"rolling_score": 200, "rolling_coverage": 0.4, "psi_demand": 0.3}
    rules = {(a["rule"], a["level"]) for a in evaluate_rules("2019-01-01", bad, RULES)}
    assert rules == {
        ("error_too_high", "CRITICAL"),
        ("coverage_too_low", "CRITICAL"),
        ("demand_drift", "CRITICAL"),
    }
    tighter = {**RULES, "score_ratio_warning": 1.2}
    fired = evaluate_rules(
        "2019-01-01",
        {"rolling_score": 125, "rolling_coverage": None, "psi_demand": None},
        tighter,
    )
    assert [(a["rule"], a["threshold"]) for a in fired] == [("error_too_high", 120.0)]


def test_upper_miss_threshold_is_inclusive_and_requires_a_full_window():
    rules = {**RULES, "upper_misses": 4}
    for misses in (None, 3, 4, 5):
        fired = evaluate_rules("2018-01-28", {"upper_misses": misses}, rules)
        assert [a["rule"] for a in fired] == (
            ["upper_misses"] if misses in (4, 5) else []
        )


def test_two_level_rules_warn_then_escalate():
    """Có ngưỡng critical: vượt ngưỡng thường → WARNING (kích hoạt train lại), vượt ngưỡng critical → CRITICAL."""
    two = {**RULES, "score_ratio_critical": 1.8, "coverage_drop_critical": 0.3}
    lvl = lambda st: {
        (a["rule"], a["level"]) for a in evaluate_rules("2019-01-01", st, two)
    }  # noqa: E731
    assert lvl({"rolling_score": 160, "rolling_coverage": 0.5, "psi_demand": None}) == {
        ("error_too_high", "WARNING"),
        ("coverage_too_low", "WARNING"),
    }
    assert lvl({"rolling_score": 190, "rolling_coverage": 0.3, "psi_demand": None}) == {
        ("error_too_high", "CRITICAL"),
        ("coverage_too_low", "CRITICAL"),
    }


def _seed(path):
    s = Store(path, reset=True)
    s.insert(
        "forecasts",
        {
            "target_date": "2019-01-02",
            "series": "platelet_total",
            "role": "champion",
            "model_version": "1",
            "lower": 60.0,
            "forecast": 72.0,
            "upper": 85.0,
            "created_for": "2019-01-02",
        },
    )
    # A scored day has its forecast and its actual, as every night writes them.
    s.insert("forecasts", {"target_date": "2019-01-01", "series": "platelet_total", "role": "champion",
                           "model_version": "1", "lower": 58.0, "forecast": 71.0, "upper": 83.0})
    s.insert("actuals", {"date": "2019-01-01", "series": "platelet_total", "y": 70.0})
    s.insert(
        "monitoring",
        {
            "date": "2019-01-01",
            "model_version": "1",
            "lower": 58.0,
            "forecast": 71.0,
            "upper": 83.0,
            "actual": 70.0,
            "abs_error": 1.0,
            "score": 2.5,
            "covered": 1,
            "rolling_score": None,
            "rolling_coverage": None,
        },
    )
    s.event("2019-01-01", "promote", "1", reason="initial champion")
    s.close()


def test_api_reads_store(tmp_path, monkeypatch):
    db = tmp_path / "ops.db"
    _seed(db)
    monkeypatch.setenv("BLOODCAST_DB", str(db))
    from bloodcast.api import app

    c = TestClient(app)
    assert c.get("/health").json()["latest_forecast_date"] == "2019-01-02"
    latest = c.get("/forecasts/latest").json()
    assert (latest["lower"], latest["forecast"], latest["upper"]) == (60.0, 72.0, 85.0)
    assert (
        len(
            c.get(
                "/forecasts", params={"start": "2019-01-01", "end": "2019-01-31"}
            ).json()
        )
        == 2
    )
    assert c.get("/monitoring").json()[0]["covered"] == 1
    assert c.get("/models/events").json()[0]["event"] == "promote"


def test_api_reports_missing_store(tmp_path, monkeypatch):
    monkeypatch.setenv("BLOODCAST_DB", str(tmp_path / "missing.db"))
    from bloodcast.api import app

    assert TestClient(app).get("/health").status_code == 503


def test_metrics_expose_business_and_request_counters(tmp_path, monkeypatch):
    db = tmp_path / "ops.db"
    _seed(db)
    monkeypatch.setenv("BLOODCAST_DB", str(db))
    from bloodcast.api import app

    c = TestClient(app)
    c.get("/forecasts/latest")
    text = c.get("/metrics").text
    assert "bloodcast_store_up 1.0" in text
    assert "bloodcast_forecast 72.0" in text and "bloodcast_forecast_upper 85.0" in text
    assert (
        'bloodcast_http_requests_total{path="/forecasts/latest",status="200"}' in text
    )


def test_a_failing_pipeline_goes_stale(tmp_path, monkeypatch):
    from datetime import datetime

    from bloodcast.api import app
    from bloodcast.ops.store import night_finished, night_started

    db = tmp_path / "ops.db"
    _seed(db)
    monkeypatch.setenv("BLOODCAST_DB", str(db))
    clock = iter(f"2026-01-0{day}T00:00:00+00:00" for day in range(1, 9))
    monkeypatch.setattr("bloodcast.ops.store._now", lambda: next(clock))

    def last_success():
        line = next(x for x in TestClient(app).get("/metrics").text.splitlines()
                    if x.startswith("bloodcast_last_run_timestamp_seconds"))
        return datetime.fromtimestamp(float(line.split()[1])).astimezone(UTC).day

    night_finished(db, night_started(db, "2019-01-01"), RuntimeError("boom"))
    night_finished(db, night_started(db, "2019-01-01"), RuntimeError("boom"))
    assert last_success() == 1  # never succeeded: counted from the first attempt
    night_finished(db, night_started(db, "2019-01-01"))
    assert last_success() == 6
    night_finished(db, night_started(db, "2019-01-02"), RuntimeError("boom"))
    assert last_success() == 6


def test_metrics_report_store_down(tmp_path, monkeypatch):
    monkeypatch.setenv("BLOODCAST_DB", str(tmp_path / "missing.db"))
    from bloodcast.api import app

    assert "bloodcast_store_up 0.0" in TestClient(app).get("/metrics").text


def test_metrics_expose_model_contract_shadow_and_replay_state(tmp_path, monkeypatch):
    db = tmp_path / "ops_state.db"
    _seed(db)
    s = Store(db)
    s.set_state(
        {
            "scorer": "pinball",
            "target_series": "platelet_total",
            "quantiles": [0.1, 0.5, 0.9],
            "champion": "2",
            "champion_spec": {
                "kind": "lasso_resq",
                "columns": ["lastWeek_Usage", "holiday_x_weekday"],
            },
            "challenger": "3",
            "challenger_spec": {"kind": "gradient_boosting"},
            "available_features": ["f1", "f2", "f3", "f4", "f5"],
            "shadow_days": 14,
            "shadow_scores": [[2.0, 1.8], [2.1, 1.9]],
            "reference_score": 4.0,
            "nominal_coverage": 0.8,
            "rule_thresholds": {"score_ratio_warning": 1.5, "score_ratio_critical": 2.0},
            "ops_start": "2019-01-01",
            "ops_end": "2019-12-31",
            "last_run_day": "2019-12-31",
            "run_mode": "demo",
        }
    )
    s.commit()
    s.close()

    monkeypatch.setenv("BLOODCAST_DB", str(db))
    from bloodcast.api import app

    text = TestClient(app).get("/metrics").text
    assert 'champion_kind="lasso_resq"' in text
    assert 'champion_features="2"' in text
    assert 'challenger_kind="gradient_boosting"' in text
    assert 'run_mode="demo"' in text
    assert "bloodcast_champion_features 2.0" in text
    assert "bloodcast_shadow_days_completed 2.0" in text
    assert "bloodcast_shadow_days_required 14.0" in text
    assert "bloodcast_score_warning_threshold 6.0" in text
    assert "bloodcast_score_critical_threshold 8.0" in text
    assert "bloodcast_nominal_coverage 0.8" in text
    assert "bloodcast_replay_completed 1.0" in text

    s = Store(db)
    s.set_state({"run_mode": "live", "replay_completed": False,
                 "rule_thresholds": {"score_ratio_warning": 1.5, "score_ratio_critical": 1.41}})
    s.commit()
    s.close()
    live_text = TestClient(app).get("/metrics").text
    assert "bloodcast_replay_completed 0.0" in live_text
    assert "bloodcast_score_warning_threshold" not in live_text
    assert "bloodcast_score_critical_threshold 5.64" in live_text


def test_grafana_prometheus_and_english_ops_ui_consistency():
    import json
    import re
    from pathlib import Path
    import yaml

    root = Path(__file__).resolve().parents[1]
    dash = json.loads(
        (root / "docker/grafana/dashboards/bloodcast.json").read_text(encoding="utf-8")
    )
    alerts = yaml.safe_load(
        (root / "docker/prometheus/alerts.yml").read_text(encoding="utf-8")
    )

    # Every byName override in Grafana must match an actual target legendFormat in the same panel.
    all_exprs = []
    for panel in dash["panels"]:
        legends = {
            t.get("legendFormat")
            for t in panel.get("targets", [])
            if t.get("legendFormat")
        }
        all_exprs.extend(t.get("expr", "") for t in panel.get("targets", []))
        for ov in panel.get("fieldConfig", {}).get("overrides", []):
            matcher = ov.get("matcher", {})
            if matcher.get("id") == "byName":
                assert matcher["options"] in legends, (
                    f"Panel {panel['id']} override {matcher['options']} not in {legends}"
                )

    joined = "\n".join(all_exprs)
    # Only what is live: the quality of the forecasts belongs to a forecast day and is on the operations board.
    assert "bloodcast_http_requests_total" in joined and "bloodcast_store_up" in joined
    assert not re.search(r"bloodcast_(rolling|served|score|forecast|champion|alerts|last_run)", joined)

    rules = {r["alert"]: r for r in alerts["groups"][0]["rules"]}
    assert "bloodcast_replay_completed == 0" in rules["NightlyRunMissing"]["expr"]

    # Non-Streamlit operational UIs/configs (Grafana, Prometheus, API, Prefect) stay English.
    vn_chars = re.compile(
        r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
        re.IGNORECASE,
    )
    for rel in [
        "docker/grafana/dashboards/bloodcast.json",
        "docker/prometheus/alerts.yml",
        "src/bloodcast/api.py",
        "src/bloodcast/flows.py",
    ]:
        text = (root / rel).read_text(encoding="utf-8")
        assert not vn_chars.search(text), (
            f"Unexpected Vietnamese text in English ops file: {rel}"
        )


def test_lower_misses_rule_is_inclusive_optional_and_needs_a_full_window():
    rules = {**RULES, "lower_misses": 6}
    assert not [a for a in evaluate_rules("2018-01-28", {"lower_misses": 5}, rules) if a["rule"] == "lower_misses"]
    (fired,) = [a for a in evaluate_rules("2018-01-28", {"lower_misses": 6}, rules) if a["rule"] == "lower_misses"]
    assert fired["level"] == "WARNING" and fired["threshold"] == 6
    assert not evaluate_rules("2018-01-28", {"lower_misses": 99}, RULES)  # absent setting: off
    assert not evaluate_rules("2018-01-28", {"lower_misses": None}, rules)  # window not full


def test_attempts_whose_process_died_are_closed_without_inventing_an_end(tmp_path):
    from bloodcast.ops.store import close_stale_attempts

    db = tmp_path / "ops.db"
    store = Store(db)
    done, lost, retried = "2019-01-01", "2019-01-02", "2019-01-03"
    for day in (done, retried):
        store.insert("forecasts", {"target_date": day, "series": "s", "role": "champion", "model_version": "1",
                                   "forecast": 1.0, "created_for": day})
    for attempt, day, status in (("a", done, "started"), ("b", lost, "started"), ("c1", retried, "started"),
                                 ("c2", retried, "ok")):
        store.insert("night_runs", {"attempt_id": attempt, "forecast_date": day, "started_at": "t", "status": status})
    store.commit()
    assert close_stale_attempts(db) == 3
    rows = {r["attempt_id"]: r for r in store.query("SELECT * FROM night_runs")}
    assert rows["a"]["status"] == "ok" and "end not recorded" in rows["a"]["error_message"]
    assert rows["b"]["status"] == "interrupted" and rows["b"]["error_class"] == "ProcessEnded"
    assert rows["c1"]["status"] == "interrupted" and rows["c2"]["status"] == "ok"  # never a second ok for a day
    assert all(rows[k]["finished_at"] is None for k in ("a", "b", "c1"))
    assert close_stale_attempts(db) == 0
    store.close()


def test_of_several_dead_attempts_at_an_issued_night_only_the_newest_counts(tmp_path):
    from bloodcast.ops.store import night_started

    db = tmp_path / "ops.db"
    store = Store(db)
    store.insert("forecasts", {"target_date": "2019-01-01", "series": "s", "role": "champion", "model_version": "1"})
    for attempt in ("a", "b"):
        store.insert("night_runs", {"attempt_id": attempt, "forecast_date": "2019-01-01", "status": "started"})
    store.commit()
    night_started(db, "2019-01-02")  # the next night closes them
    assert [r["status"] for r in store.query("SELECT status FROM night_runs ORDER BY rowid")] == [
        "interrupted", "ok", "started"]
    store.close()
