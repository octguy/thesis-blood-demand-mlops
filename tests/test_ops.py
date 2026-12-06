"""Test cho phần vận hành (v3): PSI, quy tắc cảnh báo, kho vận hành, API."""
import numpy as np
from fastapi.testclient import TestClient

from bloodcast.ops.monitor import evaluate_rules, psi
from bloodcast.ops.store import Store

RULES = {"reference_score": 100.0, "score_ratio_warning": 1.5, "reference_coverage": 0.7,
         "coverage_drop": 0.15, "psi_warning": 0.1, "psi_critical": 0.25}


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
    assert rules == {("error_too_high", "CRITICAL"), ("coverage_too_low", "CRITICAL"), ("demand_drift", "CRITICAL")}
    tighter = {**RULES, "score_ratio_warning": 1.2}
    fired = evaluate_rules("2019-01-01", {"rolling_score": 125, "rolling_coverage": None, "psi_demand": None}, tighter)
    assert [(a["rule"], a["threshold"]) for a in fired] == [("error_too_high", 120.0)]


def test_two_level_rules_warn_then_escalate():
    """Có ngưỡng critical: vượt ngưỡng thường → WARNING (kích hoạt train lại), vượt ngưỡng critical → CRITICAL."""
    two = {**RULES, "score_ratio_critical": 1.8, "coverage_drop_critical": 0.3}
    lvl = lambda st: {(a["rule"], a["level"]) for a in evaluate_rules("2019-01-01", st, two)}  # noqa: E731
    assert lvl({"rolling_score": 160, "rolling_coverage": 0.5, "psi_demand": None}) == {
        ("error_too_high", "WARNING"), ("coverage_too_low", "WARNING")}
    assert lvl({"rolling_score": 190, "rolling_coverage": 0.3, "psi_demand": None}) == {
        ("error_too_high", "CRITICAL"), ("coverage_too_low", "CRITICAL")}


def _seed(path):
    s = Store(path, reset=True)
    s.insert("forecasts", {"target_date": "2019-01-02", "series": "platelet_total", "role": "champion",
                           "model_version": "1", "lower": 60.0, "forecast": 72.0, "upper": 85.0,
                           "created_for": "2019-01-02"})
    s.insert("monitoring", {"date": "2019-01-01", "model_version": "1", "lower": 58.0, "forecast": 71.0, "upper": 83.0,
                            "actual": 70.0, "abs_error": 1.0, "score": 2.5, "covered": 1,
                            "rolling_score": None, "rolling_coverage": None})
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
    assert len(c.get("/forecasts", params={"start": "2019-01-01", "end": "2019-01-31"}).json()) == 1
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
    assert 'bloodcast_http_requests_total{path="/forecasts/latest",status="200"}' in text


def test_metrics_report_store_down(tmp_path, monkeypatch):
    monkeypatch.setenv("BLOODCAST_DB", str(tmp_path / "missing.db"))
    from bloodcast.api import app
    assert "bloodcast_store_up 0.0" in TestClient(app).get("/metrics").text
