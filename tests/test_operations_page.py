"""GET /operations against real SQLite stores with invented rows. No Grafana, no network."""

import importlib.util
import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bloodcast import operations_page as page
from bloodcast.ops import decisions
from bloodcast.ops.store import Store, night_finished, night_started

ROOT = Path(__file__).resolve().parents[1]
LAST = date(2019, 4, 10)


def invent(path):
    store, days = Store(path), [(LAST - timedelta(days=i)).isoformat() for i in range(99, -1, -1)]
    incident = {"rule": "upper_misses", "level": "CRITICAL", "value": 7, "threshold": 6, "first_seen": days[80], "last_checked": days[-1]}
    store.set_state({"last_run_day": days[-1], "last_run_at": "2019-04-10T01:02:03+00:00", "replay_completed": True, "last_train": days[40],
                     "reference_score": 2.0, "reference_coverage": 0.8, "nominal_coverage": 0.8, "registered_model": "m", "incidents": [incident],
                     "rule_thresholds": {"score_ratio_warning": 1.5, "score_ratio_critical": 2.0, "coverage_drop": 0.1, "coverage_drop_critical": 0.2},
                     "policy": {"window_days": 28, "psi_window_days": 56, "psi_warning": 0.1, "psi_critical": 0.25, "upper_misses": 6, "lower_misses": 6,
                                "trigger_rules": ["upper_misses"], "schedule_days": 90, "min_days_between": 14}})
    for i, day in enumerate(days):
        store.conn.execute("INSERT INTO forecasts (target_date, series, role, model_version, lower, forecast, upper) VALUES (?, 's', 'champion', ?, 20, 30, 40)", (day, "1" if i < 50 else "2"))
        store.conn.execute("INSERT INTO monitoring (date, actual, lower, forecast, upper, score, rolling_score, rolling_coverage, served_rolling_coverage) VALUES (?, ?, 20, 30, 40, ?, ?, ?, ?)",
                           (day, 45 if i % 9 == 0 else 31, 1 + i % 5, *((2 + i / 100, 0.7, 0.8) if i >= 27 else (None, None, None))))
        store.conn.execute("INSERT INTO incident_history (forecast_date, incidents, psi_demand, psi_checked_date) VALUES (?, ?, ?, ?)",
                           (day, json.dumps([incident] if i >= 80 else []), i / 500, day if i % 7 == 0 else None))
    store.conn.execute("INSERT INTO model_events (date, event, model_version, details) VALUES (?, 'promote', '2', ?)",
                       (days[50], json.dumps({"replaced": "1", "champion_pinball": 2.0, "challenger_pinball": 1.8, "shadow_days": 14})))
    store.event(days[0], "train", "1", reason="initial")
    store.conn.execute("INSERT INTO model_events (rowid, date, event, model_version, details) VALUES (-1, ?, 'gate_pass', 'candidate', '{\"champion_version\": \"1\", \"reason\": \"schedule\"}')", (days[36],))
    store.conn.execute("INSERT INTO model_events (rowid, date, event, model_version, details) VALUES (0, ?, 'train', '2', '{\"reason\": \"schedule\"}')", (days[36],))
    store.set_state({"quantiles": [0.1, 0.5, 0.9], "shadow_days": 14, "ops_start": days[0]})
    for day in days[36:50]:
        store.conn.execute("INSERT INTO forecasts (target_date, series, role, model_version, lower, forecast, upper) VALUES (?, 's', 'challenger', '2', 22, 31, 41)", (day,))
    decisions.store_records(store)
    store.close()
    night_finished(path, night_started(path, days[-2]), None)
    night_finished(path, night_started(path, days[-1]), RuntimeError("<script>alert(1)</script>"))


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("PREFECT", "MLFLOW", "MLFLOW_DEV", "PROMETHEUS"):
        monkeypatch.delenv(f"BLOODCAST_{name}_URL", raising=False)
    for env in ("prod", "dev"):
        invent(tmp_path / f"{env}.db")
    app = FastAPI()

    def query(sql, params=(), env="prod"):
        store = Store(tmp_path / f"{env}.db", readonly=True)
        try:
            return store.query(sql, params)
        finally:
            store.conn.close()

    app.include_router(page.router(query))
    app.state.folder = tmp_path
    return TestClient(app)


def _section(html, title):
    return next(s for s in re.findall(r"<section.*?</section>", html, re.S) if f"<h2>{title}" in s)


@pytest.mark.parametrize("env", ["prod", "dev"])
def test_every_panel_shows_its_rows(client, env):
    r = client.get("/operations", params={"env": env})
    assert r.status_code == 200 and "Query failed" not in r.text and "$_" not in r.text and "${" not in r.text and "__" not in r.text
    assert 'name="start" value="2019-01-01"' in r.text and 'name="end" value="2019-04-10"' in r.text  # the days that exist
    assert r.text.count("<section") == len(page.BOARDS[env]["panels"]) - (0 if "<details" in r.text else -6) == (22 if env == "prod" else 18)
    assert "v2 since 2019-02-20" in _section(r.text, "Champion")
    assert "Average error (MAE), last 28 nights at each date" in r.text and "Pinball loss, last 28 nights at each date" in r.text and "last 56 days of demand at each date" in r.text
    alerts = _section(r.text, "Forecast quality alerts")
    assert "7 &gt;= 6" in alerts and "critical" in alerts and "Retrain 2019-04-11" not in alerts
    assert "−10.0 %" in _section(r.text, "Decisions") and "v2 beside v1" in r.text
    if env == "prod":
        assert r.text.index("<h2>Forecast quality alerts") < r.text.index("<h2>Flow runs") < r.text.index("<h2>Average error")
        assert "failed" in _section(r.text, "Pipeline") and "night of 2019-04-10" in _section(r.text, "Last run") and "2019-04-10 01:02 UTC" in r.text
        assert _section(r.text, "Flow runs").index("failed") < _section(r.text, "Flow runs").index(">ok<")


def test_annotations_are_on_the_charts_that_grafana_marks(client):
    html = client.get("/operations").text
    assert 'class="alert"' in _section(html, "Nights outside") and "6 or more nights above the range within 28 nights" in _section(html, "Nights outside")
    assert 'class="alert"' not in _section(html, "Inside the range")
    assert all('class="decision"' in _section(html, t) and "v2 goes into service, replaces v1" in _section(html, t) for t in ("Pinball", "Inside the range", "Nights outside", "Shift") if t != "Shift")


def test_the_page_follows_the_day_shown(client):
    html = client.get("/operations", params={"start": "2019-01-01", "end": "2019-02-01"}).text
    assert "Prod · 2019-02-01" in html and "v1" in _section(html, "Champion")
    assert "None open" in _section(html, "Forecast quality alerts") and _section(html, "Decisions").count("<tr>") == 2


@pytest.mark.parametrize("query, code", [("env=other", 422), ("env=prod'--", 422), ("end=2019-02-01'", 422), ("start=2019-03-01&end=2019-02-01", 400)])
def test_a_visitor_can_choose_only_a_store_and_dates(client, query, code):
    assert client.get(f"/operations?{query}").status_code == code


def test_nothing_runs_or_loads_in_the_browser_and_text_from_the_store_is_escaped(client, monkeypatch):
    monkeypatch.setenv("BLOODCAST_PROMETHEUS_URL", "javascript:alert(1)")
    r = client.get("/operations")
    assert "<script" not in r.text and "&lt;script&gt;" in r.text and "javascript:" not in r.text
    assert "default-src 'none'" in r.headers["content-security-policy"]


def test_links_appear_only_when_configured(client, monkeypatch):
    assert "<a href=\"http" not in client.get("/operations").text
    monkeypatch.setenv("BLOODCAST_PROMETHEUS_URL", "http://127.0.0.1:9090/")
    monkeypatch.setenv("BLOODCAST_MLFLOW_URL", "http://127.0.0.1:5000")
    html = client.get("/operations").text
    assert 'href="http://127.0.0.1:9090/alerts"' in html
    assert 'href="http://127.0.0.1:5000/#/models/m/versions/2?workflowType=machine_learning"' in html
    assert "/#/models/" not in client.get("/operations?env=dev").text  # Dev models are not in the Production MLflow


def test_a_panel_that_cannot_be_read_looks_broken(client):
    store = Store(client.app.state.folder / "prod.db")
    store.conn.execute("DROP TABLE incident_history")
    store.close()
    html = client.get("/operations").text
    assert "Query failed" in _section(html, "Forecast quality alerts") and "Query failed" not in _section(html, "Champion")


def test_an_empty_store_has_a_page(client):
    (client.app.state.folder / "prod.db").unlink()
    Store(client.app.state.folder / "prod.db").close()
    r = client.get("/operations")
    assert r.status_code == 200 and "Query failed" not in r.text and "No values in this range" in r.text


def test_the_page_changes_nothing_in_the_store(client):
    before = (client.app.state.folder / "prod.db").read_bytes()
    client.get("/operations")
    assert (client.app.state.folder / "prod.db").read_bytes() == before


def test_the_panels_are_those_of_the_grafana_dashboards():
    """One source: docker/grafana/generate_operations.py. Run it again after changing a query."""
    for env, name in (("prod", "operations.json"), ("dev", "operations-dev.json")):
        board = json.loads((ROOT / "docker/grafana/dashboards" / name).read_text(encoding="utf-8"))
        grafana = [(p["title"], p["targets"][0]["queryText"]) for q in board["panels"] for p in (q, *q.get("panels", [])) if p["type"] not in ("row", "text")]
        assert [(p["title"], p["sql"]) for p in page.BOARDS[env]["panels"]] == grafana
    spec = importlib.util.spec_from_file_location("generate_operations", ROOT / "docker/grafana/generate_operations.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert page.BOARDS == json.loads(json.dumps({"prod": module.page_board(module.dashboard), "dev": module.page_board(module.dev_board())}))


def test_the_installed_package_contains_the_panels_and_the_tour():
    import tomllib

    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["package-data"]
    assert {"months.js", "operations_panels.json", "tour.js"} <= set(package["bloodcast"])


def test_grafana_is_optional_and_never_starts_with_a_default_password(tmp_path):
    import os
    import subprocess

    import yaml

    grafana = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["grafana"]
    assert grafana["profiles"] == ["grafana"] and "grafana-data:/var/lib/grafana" in grafana["volumes"]
    r = subprocess.run(["sh", str(ROOT / "docker/grafana/entrypoint.sh")], capture_output=True, text=True, env={
        "PATH": os.environ["PATH"], "GF_SECURITY_ADMIN_PASSWORD": "", "BLOODCAST_DASHBOARD_SRC": str(ROOT / "docker/grafana/dashboards"), "BLOODCAST_DASHBOARD_OUT": str(tmp_path)})
    assert r.returncode == 1 and "GRAFANA_ADMIN_PASSWORD" in r.stderr


@pytest.mark.parametrize(("kind", "extra", "next_review", "alert_action"), [
    ("scheduled", {"cadence_days": 90}, "2019-05-11", "Monitor only"),
    ("pool", {"cadence_days": 90, "recheck_days": 14, "upper_misses": 6}, "2019-04-11 · retry", "Retrain 2019-04-11"),
])
def test_policy_b_and_c_stores_show_next_review_and_alert_action(client, kind, extra, next_review, alert_action):
    from bloodcast.ops import notes

    store = Store(client.app.state.folder / "prod.db")
    store.set_state({"policy": {"kind": kind, "window_days": 28, "retry_while_open": False, **extra}})
    store.set_state({"notes": notes.build(store.get_state())})
    store.close()
    html = client.get("/operations").text
    assert next_review in _section(html, "Next review")
    assert alert_action in _section(html, "Forecast quality alerts")


def test_notes_respects_explicit_empty_trigger_rules():
    from bloodcast.ops import notes

    built = notes.build({"policy": {"window_days": 28, "upper_misses": 6, "trigger_rules": []}})
    assert "starts a check" not in built["misses"]
    built_pool = notes.build({"policy": {"kind": "pool", "window_days": 28, "upper_misses": 6}})
    assert "starts a check" in built_pool["misses"]


def test_learned_anchor_explained_baseline_and_shadow_tie():
    import numpy as np
    import pandas as pd

    from bloodcast.models import make_model
    from bloodcast.ops import baseline, explained, registry, shadow

    days = pd.date_range("2025-01-01", periods=60)
    frame = pd.DataFrame({"y": 50 + np.arange(60) * 0.2, "level_90": 50.0, "dev_lag_1": np.arange(60) * 0.1}, index=days)
    model = make_model({"name": "ridge", "kind": "ridge_resq", "params": {"n_alphas": 1, "alpha_min": 1.0, "alpha_max": 1.0, "cv_splits": 2},
                        "columns": ["dev_lag_1"], "quantiles": [0.1, 0.5, 0.9], "target_anchor": "level_90"}).fit(frame)
    known = registry.learned(model)
    assert known and known["anchor"] == "level_90"
    assert registry.in_words(known).startswith("anchor level_90 · ")

    cfg_entry = [{"sha256": "a" * 64, "name": "ops.yaml", "since": "2025-01-01",
                  "settings": {"operations": {"quantiles": [0.1, 0.5, 0.9], "monitoring": {"window_days": 28, "rules": {}},
                                              "policy": {"kind": "once"}, "model": {"kind": "ridge_resq"}}}}]
    assert "config.yaml" in explained.summary(cfg_entry, "a" * 64, stored=True)
    assert "config.yaml" not in explained.summary(cfg_entry, "a" * 64, stored=False)

    empty = baseline.forecasts(pd.Series(dtype=float), set(), [pd.Timestamp("2025-01-01")], [0.1, 0.5, 0.9])
    assert empty.isna().all().all() and list(empty.columns) == [0.1, 0.5, 0.9]

    rows = [{"actual": 10.0, "forecast": 9.0, "lower": 8.0, "upper": 12.0, "served_lower": None, "served_upper": None, "score": 0.5,
             "c_forecast": 9.0 + 1e-12, "c_lower": 8.0, "c_upper": 12.0, "c_served_lower": None, "c_served_upper": None, "c_score": 0.5}]
    closer = next(r for r in shadow._performance(rows, "bags", None) if r["measure"] == "nights it was closer")
    assert closer["candidate"] == "0" and closer["in service"] == "0"
