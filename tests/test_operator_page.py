"""The forecast page and the Grafana operations dashboard.

The dashboard's SQL is run exactly as written in docker/grafana/dashboards/operations.json against a store made by the
real nightly rules on synthetic demand (Production year 2019 dates, no real data), and compared with a calculation done
in pandas from the stored rows.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import zipfile
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml
from fastapi.testclient import TestClient

from bloodcast import api as api_mod
from bloodcast.ops.daily import bootstrap, load_context, run_day
from bloodcast.ops import database
from bloodcast.ops.store import Store, copy_to_postgres, night_finished, night_started

sys.path.insert(0, str(Path(__file__).parent))
from test_daily import _fake_zenodo  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GRAFANA = ROOT / "docker" / "grafana"
def _load(name):
    board = json.loads((GRAFANA / "dashboards" / name).read_text(encoding="utf-8"))
    board["rows"] = [p for p in board["panels"] if p["type"] == "row"]
    board["panels"] = [p for p in board["panels"] if p["type"] != "row"]
    return board


OPS = _load("operations.json")
WINDOW = 7
NIGHTS = 45


# ---------------------------------------------------------------- a store made by the real nightly rules

@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """45 real nights on synthetic demand that shifts upward on night 18: alerts, a gate, a shadow and decisions arise on
    their own. Then one failed and one interrupted attempt are written the way the nightly flow writes them."""
    tmp = tmp_path_factory.mktemp("real")
    if os.environ.get("BLOODCAST_TEST_STORE"):  # a store made earlier by this same fixture; saves the four minutes
        shutil.copy(os.environ["BLOODCAST_TEST_STORE"], tmp / "t.db")
        return _with_attempts(tmp / "t.db")
    _fake_zenodo(tmp / "fake.csv", end="2019-12-31")
    raw = pd.read_csv(tmp / "fake.csv")
    day = pd.date_range("2017-01-01", periods=len(raw))
    shifted = day >= pd.Timestamp("2019-01-01") + pd.Timedelta(days=18)
    for col in ("D1", "D2"):
        raw.loc[shifted, col] = (raw.loc[shifted, col] * 1.8).round().astype(int)
    raw.to_csv(tmp / "fake.csv", index=False)
    (tmp / "pipe.yaml").write_text(yaml.safe_dump({
        "models": [], "source": {"name": "zenodo_platelet", "path": str(tmp / "fake.csv"), "start_date": "2017-01-01"},
        "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], "same_day_exogenous": False}}), encoding="utf-8")
    ops = {
        "pipeline_config": str(tmp / "pipe.yaml"), "target_series": "platelet_total", "quantiles": [0.1, 0.5, 0.9],
        "experiment": "grafana-test", "store_name": "t",
        "model": {"kind": "gradient_boosting", "params": {"max_iter": 20, "random_state": 0}},
        "initial_validation": {"start": "2018-12-01", "end": "2018-12-31"},
        "simulation": {"start": "2019-01-01", "end": "2019-12-31"},
        "monitoring": {"window_days": WINDOW, "psi_window_days": 14, "psi_bins": 5, "psi_reference_days": 90, "psi_every_days": 7,
                       "rules": {"score_ratio_warning": 1.3, "score_ratio_critical": 1.8, "coverage_drop": 0.1, "coverage_drop_critical": 0.25,
                                 "upper_misses": 3, "lower_misses": 3, "psi_warning": 0.1, "psi_critical": 0.25}},
        "retraining": {"schedule_days": 14, "min_days_between": 7, "trigger_rules": ["error_too_high", "upper_misses"],
                       "retry_while_open": True, "gate": {"days": 7, "refit_days": 7, "tolerance": 0.5}, "shadow_days": 5},
        "calibration": {"window_days": 7, "gamma": 0.01},
        "registered_model": "t_forecast", "store_dir": str(tmp / "ops"),
        "mlflow_tracking_uri": f"sqlite:///{tmp / 'mlflow.db'}",
    }
    (tmp / "ops.yaml").write_text(yaml.safe_dump(ops), encoding="utf-8")
    old = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
    mlflow.create_experiment("grafana-test", artifact_location=str(tmp / "artifacts"))
    ctx = load_context(str(tmp / "ops.yaml"))
    try:
        bootstrap(ctx, "2019-01-01")
        for n in range(NIGHTS):
            run_day(ctx, str((pd.Timestamp("2019-01-01") + pd.Timedelta(days=n)).date()))
    finally:
        ctx.store.close()
        mlflow.set_tracking_uri(old)
    return _with_attempts(tmp / "ops" / "t.db")


def _with_attempts(db):
    for n, error in enumerate([None, RuntimeError("source unreachable"), None, None]):
        night_finished(db, night_started(db, f"2019-02-{10 + n:02d}"), error)
    night_started(db, "2019-02-20")  # killed: a later attempt exists, so it is interrupted
    night_finished(db, night_started(db, "2019-02-20"), None)
    return db


def connect(db):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


LATEST = " · latest"


def sql_of(title):
    panel = next(p for p in OPS["panels"] if p["title"].removesuffix(LATEST) == title)
    return panel["targets"][0]["rawQueryText"]


def run(db, sql, first="2019-01-01", last="2019-12-31", mlflow="http://mlflow.test", env="bloodcast-prod", prefect="http://prefect.test"):
    ms = lambda d: int(pd.Timestamp(d, tz="UTC").timestamp() * 1000)
    fill = lambda text: (text.replace("$__from", str(ms(first))).replace("$__to", str(ms(last) + 86399999)).replace("__MLFLOW_URL__", mlflow)
                         .replace("__PREFECT_URL__", prefect).replace("${env}", env))
    original, sql = sql, fill(sql)
    with connect(db) as conn:
        rows = [dict(r) for r in conn.execute(sql)]
    if os.environ.get("BLOODCAST_TEST_POSTGRES"):
        same_on_postgres(db, original, fill, rows)
    return pd.DataFrame(rows)


def same_on_postgres(db, original, fill, rows):
    """The translated query on a copy of the store in PostgreSQL returns the same rows (test_postgres_store.py)."""
    sys.path.insert(0, str(GRAFANA))
    from generate_operations import TO_POSTGRES

    schema = "copy_" + hashlib.sha256(Path(db).read_bytes()).hexdigest()[:20]
    place = f"{os.environ['BLOODCAST_TEST_POSTGRES']}#{schema}"
    if not database.exists(place):
        copy_to_postgres(Path(db), place)
    reader = Store(place, readonly=True)
    try:
        got = reader.query(fill(TO_POSTGRES[original]))
    finally:
        reader.conn.close()
    assert [list(r) for r in got] == [list(r) for r in rows]
    for a, b in zip(got, rows, strict=True):
        for key in a:
            assert a[key] == (pytest.approx(b[key], rel=1e-9, abs=1e-12) if isinstance(b[key], float) else b[key]), (key, a, b)


def edited(db, tmp_path, **state):
    """A copy of the store with some state values replaced."""
    copy = tmp_path / "copy.db"
    shutil.copy(db, copy)
    with sqlite3.connect(copy) as conn:
        for key, value in state.items():
            conn.execute("INSERT OR REPLACE INTO state VALUES (?, ?)", (key, json.dumps(value)))
        if "incidents" in state:  # the open alerts of the last night are also the last row of the history
            conn.execute("UPDATE incident_history SET incidents = ? WHERE forecast_date = (SELECT MAX(forecast_date) FROM incident_history)",
                         (json.dumps(state["incidents"]),))
    return copy


def value(db, title, **kw):
    return run(db, sql_of(title), **kw).iloc[0]["value"]


def monitoring(db):
    with connect(db) as conn:
        return pd.read_sql("SELECT * FROM monitoring ORDER BY date", conn).assign(date=lambda d: pd.to_datetime(d["date"]))


def state_of(db):
    with connect(db) as conn:
        return {r["key"]: json.loads(r["value"]) for r in conn.execute("SELECT key, value FROM state")}


def stamp(day):
    return int(pd.Timestamp(day, tz="UTC").timestamp())


# ---------------------------------------------------------------- the store the test runs on

def test_the_real_nights_produced_what_the_dashboard_must_show(store):
    st_ = state_of(store)
    assert len(monitoring(store)) > 2 * WINDOW and st_["incidents"], "the synthetic shift must open an alert"
    with connect(store) as conn:
        events = [r["event"] for r in conn.execute("SELECT event FROM model_events")]
    assert {"train", "gate_pass"} <= set(events) or "gate_fail" in events


# ---------------------------------------------------------------- time series, against pandas

def test_pinball_is_the_stored_rolling_mean_with_gaps_before_the_window_is_full(store):
    got = run(store, sql_of("Pinball loss${window}"))
    mon = monitoring(store)
    expected = mon["score"].rolling(WINDOW, min_periods=WINDOW).mean()
    assert list(got["time"]) == [stamp(d) for d in mon["date"].dt.date.astype(str)]
    assert got["rolling"].isna().sum() == WINDOW - 1 and got["rolling"].iloc[:WINDOW - 1].isna().all()
    np.testing.assert_allclose(got["rolling"].iloc[WINDOW - 1:], expected.iloc[WINDOW - 1:], rtol=1e-9)
    np.testing.assert_allclose(got["daily"], mon["score"])
    st_ = state_of(store)
    ratios = st_["rule_thresholds"]
    assert got["reference"].iloc[0] == pytest.approx(st_["reference_score"])
    assert got["warning"].iloc[0] == pytest.approx(st_["reference_score"] * ratios["score_ratio_warning"])
    assert got["critical"].iloc[0] == pytest.approx(st_["reference_score"] * ratios["score_ratio_critical"])


def test_coverage_shows_served_and_raw_with_target_and_limits_from_the_state(store):
    got = run(store, sql_of("Coverage${window}"))
    mon = monitoring(store)
    pd.testing.assert_series_equal(got["served"], mon["served_rolling_coverage"].rename("served"), check_names=False)
    pd.testing.assert_series_equal(got["raw"], mon["rolling_coverage"].rename("raw"), check_names=False)
    st_ = state_of(store)
    assert got["target"].iloc[0] == pytest.approx(st_["nominal_coverage"])
    assert got["warning (raw)"].iloc[0] == pytest.approx(st_["reference_coverage"] - st_["rule_thresholds"]["coverage_drop"])
    assert got["critical (raw)"].iloc[0] == pytest.approx(st_["reference_coverage"] - st_["rule_thresholds"]["coverage_drop_critical"])


def test_misses_count_rows_of_the_window_and_stay_empty_until_it_is_full(store):
    got = run(store, sql_of("Miss above / below${window}"))
    mon = monitoring(store)
    above = (mon["actual"] > mon["served_upper"].fillna(mon["upper"])).astype(float)
    below = (mon["actual"] < mon["served_lower"].fillna(mon["lower"])).astype(float)
    np.testing.assert_allclose(got["above"].iloc[WINDOW - 1:], above.rolling(WINDOW).sum().iloc[WINDOW - 1:])
    np.testing.assert_allclose(got["below"].iloc[WINDOW - 1:], below.rolling(WINDOW).sum().iloc[WINDOW - 1:])
    assert got["above"].iloc[:WINDOW - 1].isna().all() and got["below"].iloc[:WINDOW - 1].isna().all()
    assert got["limit above"].iloc[0] == 3 and got["limit below"].iloc[0] == 3


def test_a_day_without_a_scored_night_is_a_gap_not_a_zero(store, tmp_path):
    copy = edited(store, tmp_path)
    with sqlite3.connect(copy) as conn:
        conn.execute("DELETE FROM monitoring WHERE date = '2019-02-05'")
    got = run(copy, sql_of("Pinball loss${window}"))
    assert stamp("2019-02-05") not in set(got["time"])  # no row, so no point; the line breaks over the gap
    panel = next(p for p in OPS["panels"] if p["title"].startswith("Pinball"))
    assert 86400000 < panel["fieldConfig"]["defaults"]["custom"]["spanNulls"] < 172800000


def test_psi_is_the_weekly_check_with_limits_from_the_policy(store):
    got = run(store, sql_of("PSI demand${psi_window}"))
    with connect(store) as conn:
        rows = pd.read_sql("SELECT psi_checked_date, psi_demand FROM incident_history WHERE psi_demand IS NOT NULL", conn)
    expected = rows.drop_duplicates("psi_checked_date")
    assert list(got["time"]) == [stamp(d) for d in expected["psi_checked_date"]]
    np.testing.assert_allclose(got["psi"], expected["psi_demand"])
    assert (got["warning"].iloc[0], got["critical"].iloc[0]) == (0.1, 0.25)
    assert len(got) >= 3


def test_night_duration_marks_failed_and_interrupted_attempts(store):
    got = run(store, sql_of("Night duration (s)"))
    assert got["failed"].notna().sum() == 1 and got["interrupted"].notna().sum() == 1
    assert got.loc[got["interrupted"].notna(), "time"].iloc[0] == stamp("2019-02-20")
    assert got.loc[got["failed"].notna(), "time"].iloc[0] == stamp("2019-02-11")
    assert got["ok"].notna().sum() == 4


# ---------------------------------------------------------------- alert regions start where the plotted value crosses

def annotation(name):
    return next(a for a in OPS["annotations"]["list"] if a["name"] == name)["target"]["rawQueryText"]


def test_shading_starts_on_the_day_the_plotted_value_crosses_the_plotted_limit(store):
    plotted = {
        "error_too_high": (run(store, sql_of("Pinball loss${window}")), "rolling", ["warning", "critical"], lambda v, l: v > l),
        "coverage_too_low": (run(store, sql_of("Coverage${window}")), "raw", ["warning (raw)", "critical (raw)"], lambda v, l: v < l),
        "upper_misses": (run(store, sql_of("Miss above / below${window}")), "above", ["limit above"], lambda v, l: v >= l),
    }
    seen = set()
    for name, family in (("Alert: pinball", "error_too_high"), ("Alert: coverage", "coverage_too_low"), ("Alert: misses", "upper_misses")):
        regions = run(store, annotation(name))
        if regions.empty:
            continue
        frame, column, limits, crosses = plotted[family]
        for _, region in regions[regions["text"] == family].iterrows():
            seen.add(family)
            at = frame[frame["time"] == region["time"]]
            assert len(at) == 1, f"{family}: a region starts on a day that is not plotted"
            assert any(crosses(at.iloc[0][column], at.iloc[0][limit]) for limit in limits), family
            before = frame[frame["time"] < region["time"]].tail(1)
            if len(before) and not before.iloc[0][column] != before.iloc[0][column]:
                assert not any(crosses(before.iloc[0][column], before.iloc[0][limit]) for limit in limits), family
    assert seen, "the synthetic shift must open at least one alert"


def test_alert_regions_cover_the_open_days_and_say_which_rule(store):
    regions = run(store, annotation("Alert: PSI"))
    with connect(store) as conn:
        spans = pd.read_sql("SELECT forecast_date, incidents FROM incident_history", conn)
    for _, region in regions.iterrows():
        assert region["text"] == "demand_drift" and region["timeEnd"] > region["time"]
    opened = {i["first_seen"] for incidents in spans["incidents"] for i in json.loads(incidents) if i["rule"] == "demand_drift"}
    assert {pd.Timestamp(stamp_, unit="s").strftime("%Y-%m-%d") for stamp_ in regions["time"]} == opened


# ---------------------------------------------------------------- status row and tables

def test_pipeline_state_follows_the_clock_the_schedule_and_the_last_attempt(store, tmp_path):
    now = pd.Timestamp.now(tz="UTC")
    with sqlite3.connect(store) as conn:  # the fixture ends with an ok attempt
        assert conn.execute("SELECT status FROM night_runs ORDER BY rowid DESC LIMIT 1").fetchone()[0] == "ok"
    assert value(store, "Pipeline") == "unknown"  # nothing stored about a schedule: nothing guessed
    cases = {
        "on time": dict(schedule={"every_seconds": 86400}, last_run_at=now.isoformat()),
        "late": dict(schedule={"every_seconds": 86400}, last_run_at=(now - pd.Timedelta(days=4)).isoformat()),
        "late ": dict(schedule={"cron": "0 2 * * *"}, last_run_at=(now - pd.Timedelta(hours=27)).isoformat()),
        "on time ": dict(schedule={"cron": "0 2 * * *"}, last_run_at=(now - pd.Timedelta(hours=25)).isoformat()),
        "finished": dict(schedule={"every_seconds": 86400}, last_run_at=(now - pd.Timedelta(days=40)).isoformat(), replay_completed=True),
    }
    for want, state in cases.items():
        assert value(edited(store, tmp_path, **state), "Pipeline") == want.strip(), want
    failing = edited(store, tmp_path, schedule={"every_seconds": 86400}, last_run_at=now.isoformat())
    night_finished(failing, night_started(failing, "2019-03-01"), RuntimeError("boom"))
    assert value(failing, "Pipeline") == "failed"


def test_champion_forecast_date_and_last_run(store):
    st_ = state_of(store)
    assert value(store, "Champion").startswith(f"v{st_['champion']}")
    with connect(store) as conn:
        newest = conn.execute("SELECT MAX(target_date) FROM forecasts WHERE role = 'champion'").fetchone()[0]
    assert value(store, "Environment") == f"Prod · {newest}"  # the range ends later: the tile names the last forecast day


def test_challenger_shows_day_count_and_both_running_pinballs(store, tmp_path):
    copy = edited(store, tmp_path, challenger="9", shadow_days=14, shadow_scores=[[4.0, 3.0], [5.0, 4.0], [3.0, 2.0]])
    assert value(copy, "Challenger") == "v9 · day 3/14 · 3.000 / 4.000"
    idle = edited(store, tmp_path, challenger=None, shadow_scores=[])
    assert value(idle, "Challenger") == "—"
    started = edited(store, tmp_path, challenger="9", shadow_days=14, shadow_scores=[])
    assert value(started, "Challenger").startswith("v9 · day 0/14")


def test_next_review_is_not_a_date_while_paused_or_in_shadow(store, tmp_path):
    paused = {"since": "2019-03-01", "reason": "x", "operator": "Lan"}
    assert value(edited(store, tmp_path, automation_paused=paused, challenger=None), "Next review") == "paused"
    assert value(edited(store, tmp_path, automation_paused=None, challenger="9"), "Next review") == "shadow"
    plain = edited(store, tmp_path, automation_paused=None, challenger=None, incidents=[], last_train="2019-03-01",
                   last_run_day="2019-03-05", policy={**state_of(store)["policy"], "schedule_days": 30, "min_days_between": 7})
    assert value(plain, "Next review") == "2019-03-31 · alert: 2019-03-08"
    retry = edited(store, tmp_path, automation_paused=None, challenger=None, last_train="2019-03-01", last_run_day="2019-03-05",
                   incidents=[{"rule": "upper_misses", "level": "WARNING", "value": 3, "threshold": 3, "first_seen": "2019-03-04", "last_checked": "2019-03-05"}],
                   policy={**state_of(store)["policy"], "schedule_days": 30, "min_days_between": 7, "retry_while_open": True})
    assert value(retry, "Next review") == "2019-03-08 · retry"


def test_automation_says_who_paused_and_since_when(store, tmp_path):
    assert value(edited(store, tmp_path, automation_paused=None), "Auto") == "on"
    paused = edited(store, tmp_path, automation_paused={"since": "2019-03-01", "reason": "check", "operator": "Lan"})
    assert value(paused, "Auto") == "paused · Lan · since 2019-03-01"


def test_open_alerts_table_has_value_limit_since_and_the_next_action(store, tmp_path):
    incidents = [
        {"rule": "upper_misses", "level": "WARNING", "value": 4, "threshold": 3, "first_seen": "2019-03-02", "last_checked": "2019-03-05"},
        {"rule": "demand_drift", "level": "CRITICAL", "value": 0.31, "threshold": 0.25, "first_seen": "2019-03-01", "last_checked": "2019-03-05"},
        {"rule": "coverage_too_low", "level": "WARNING", "value": 0.5, "threshold": 0.6, "first_seen": "2019-03-03", "last_checked": "2019-03-05"},
    ]
    policy = {**state_of(store)["policy"], "trigger_rules": ["upper_misses"], "schedule_days": 30, "min_days_between": 7, "retry_while_open": False}
    base = dict(incidents=incidents, policy=policy, last_train="2019-03-01", last_run_day="2019-03-05", automation_paused=None, challenger=None)
    rows = run(edited(store, tmp_path, **base), sql_of("Open alerts"))
    assert list(rows.columns)[:3] == ["rule", "value / limit", "action"]  # what matters most comes first
    assert list(rows["rule"]) == ["demand_drift", "upper_misses", "coverage_too_low"]  # critical first
    assert list(rows["severity"]) == ["critical", "warning", "warning"]
    assert list(rows["value / limit"]) == ["0.310 > 0.250", "4 >= 3", "50.0% < 60.0%"]
    assert list(rows["since"]) == ["2019-03-01", "2019-03-02", "2019-03-03"]
    assert list(rows["action"]) == ["Monitor only", "Retrain 2019-03-31", "Monitor only"]
    assert list(run(edited(store, tmp_path, **{**base, "challenger": "9"}), sql_of("Open alerts"))["action"])[1] == "Blocked: shadow"
    held = edited(store, tmp_path, **{**base, "automation_paused": {"since": "2019-03-01", "reason": "x", "operator": "Lan"}})
    assert list(run(held, sql_of("Open alerts"))["action"])[1] == "Blocked: paused"
    assert run(edited(store, tmp_path, **{**base, "incidents": []}), sql_of("Open alerts")).empty


def test_decision_log_is_newest_first_with_numbers_trigger_and_operator(store, tmp_path):
    got = run(store, sql_of("Decisions"))
    assert list(got.columns)[:3] == ["date", "event", "version"] and "delta" in got.columns
    assert list(got["date"]) == sorted(got["date"], reverse=True)
    assert "Train" not in set(got["event"])
    assert not got.isna().any().any() or set(got.columns[got.isna().any()]) <= {"candidate", "champion", "delta", "days"}
    gated = got[got["event"] == "Gate pass"]
    if len(gated):
        row = gated.iloc[0]
        assert row["version"].startswith("v") and row["link"].startswith("http://mlflow.test/#/models/t_forecast/versions/")
        assert run(store, sql_of("Decisions"), mlflow="")["link"].eq("").all()  # no address: nothing to link to
        assert row["delta"] == pytest.approx(row["candidate"] / row["champion"] - 1)
    manual = edited(store, tmp_path)
    with sqlite3.connect(manual) as conn:
        conn.execute("INSERT INTO model_events (date, event, model_version, details) VALUES ('2019-12-30', 'rollback', '1', ?)",
                     (json.dumps({"replaced": "3", "reason": "bad data", "operator": "Minh"}),))
        conn.execute("INSERT INTO model_events (date, event, model_version, details) VALUES ('2019-12-31', 'gate_fail', 'candidate', ?)",
                     (json.dumps({"reason": "alert:upper_misses", "retry": True, "candidate_pinball": 4.2, "champion_pinball": 4.0, "gate_days": 28}),))
    log = run(manual, sql_of("Decisions"))
    fail, rollback = log.iloc[0], log.iloc[1]
    assert (fail["event"], fail["version"], fail["trigger"], fail["days"]) == ("Gate fail", "—", "retry · upper_misses", 28)
    assert fail["delta"] == pytest.approx(0.05)
    assert (rollback["event"], rollback["version"], rollback["trigger"], rollback["operator"]) == (
        "Rollback", "v1 ← v3", "manual · bad data", "Minh")


# ---------------------------------------------------------------- which store, which date

def test_one_tile_says_which_environment_and_which_day(store):
    assert "Target" not in {p["title"] for p in OPS["panels"]}  # it repeated the date of this tile
    assert value(store, "Environment", env="bloodcast-dev", last="2019-01-03") == "Dev · 2019-01-03"
    assert value(store, "Environment", env="bloodcast-other").startswith("bloodcast-other")  # an unknown store is named, never called Prod


def test_the_current_status_has_its_own_row_apart_from_the_days_viewed():
    now, viewed = sorted(OPS["rows"], key=lambda r: r["gridPos"]["y"])
    assert now["title"].startswith("Now") and viewed["title"].startswith("Days in the time range")
    for panel in OPS["panels"]:
        assert (panel["gridPos"]["y"] < viewed["gridPos"]["y"]) == panel["title"].endswith(LATEST), panel["title"]


def test_dev_has_its_own_dashboard_without_the_panels_it_cannot_fill():
    dev = _load("operations-dev.json")
    prod_titles, dev_titles = [{p["title"] for p in d["panels"]} for d in (OPS, dev)]
    assert prod_titles - dev_titles == {"Pipeline" + LATEST, "Last run" + LATEST, "Night duration (s)", "Flow runs"} and dev_titles < prod_titles
    env = next(v for v in dev["templating"]["list"] if v["name"] == "env")
    assert env["current"]["value"] == "bloodcast-dev" and re.fullmatch(env["regex"].strip("/"), "Development store")
    decisions = next(p for p in dev["panels"] if p["title"] == "Decisions")
    assert any(o["matcher"]["options"] == "mlflow" and {"id": "custom.hidden", "value": True} in o["properties"] for o in decisions["fieldConfig"]["overrides"])
    cells = [(x, y) for p in dev["panels"] + dev["rows"] for g in [p["gridPos"]]
             for x in range(g["x"], g["x"] + g["w"]) for y in range(g["y"], g["y"] + g["h"])]
    assert len(cells) == len(set(cells)) and max(x for x, _ in cells) == 23
    ids = {p["id"] for p in dev["panels"]}
    assert all(set(a["filter"]["ids"]) <= ids for a in dev["annotations"]["list"])


def test_dev_dashboard_opens_on_the_days_its_own_store_holds():
    """The Production period would show Dev's charts empty: Dev replays another year."""
    period = yaml.safe_load(Path("configs/public/ops_zenodo_dev2018.yaml").read_text(encoding="utf-8"))["simulation"]
    assert _load("operations-dev.json")["time"] == {"from": f"{period['start']}T00:00:00.000Z", "to": f"{period['end']}T23:59:59.000Z"}


def test_the_dev_dashboard_exists_only_where_the_dev_store_is_shown(tmp_path):
    render(tmp_path)
    assert not (tmp_path / "out" / "operations-dev.json").exists()
    render(tmp_path / "d", BLOODCAST_DEV_DASHBOARD="1")
    assert (tmp_path / "d" / "out" / "operations-dev.json").exists()
    demo = yaml.safe_load((ROOT / "docker-compose.demo.yml").read_text())["services"]["grafana"]["environment"]
    assert demo["BLOODCAST_DEV_DASHBOARD"] == "1"


def test_tiles_that_know_only_the_last_night_say_so_and_the_others_follow_the_range_end():
    titles = {p["title"] for p in OPS["panels"] if p["type"] == "stat"}
    assert {"Pipeline" + LATEST, "Last run" + LATEST, "Challenger" + LATEST, "Next review" + LATEST, "Auto" + LATEST} <= titles
    assert {"Environment", "Champion"} <= titles
    for title in titles:
        assert ("$__to" in sql_of(title.removesuffix(LATEST))) == (not title.endswith(LATEST)), title  # exactly the tiles not marked latest follow the range


def test_day_champion_alerts_and_decisions_follow_the_day_viewed(store):
    mon = monitoring(store)
    day = mon["date"].iloc[12].strftime("%Y-%m-%d")
    with connect(store) as conn:
        served = conn.execute("SELECT model_version FROM forecasts WHERE role = 'champion' AND target_date = ?", (day,)).fetchone()[0]
        seen = conn.execute("SELECT incidents FROM incident_history WHERE forecast_date = ?", (day,)).fetchone()[0]
        newest_decision = conn.execute("SELECT MAX(date) FROM model_events WHERE event != 'train' AND date <= ?", (day,)).fetchone()[0]
    assert value(store, "Environment", last=day) == f"Prod · {day}" and value(store, "Environment") > f"Prod · {day}"
    assert value(store, "Champion", last=day).startswith(f"v{served}")
    alerts = run(store, sql_of("Open alerts"), last=day)
    assert list(alerts["rule"]) == [i["rule"] for i in sorted(json.loads(seen), key=lambda i: (i["level"] != "CRITICAL", i["first_seen"]))]
    log = run(store, sql_of("Decisions"), last=day)
    assert log["date"].max() == newest_decision and (log["date"] <= day).all()
    assert len(run(store, sql_of("Decisions"))) > len(log)


def test_the_next_action_of_an_alert_is_shown_only_for_the_latest_night(store):
    day = monitoring(store)["date"].iloc[12].strftime("%Y-%m-%d")
    past = run(store, sql_of("Open alerts"), last=day)
    assert len(past) and set(past["action"]) == {"—"}
    assert "—" not in set(run(store, sql_of("Open alerts"))["action"])


# ---------------------------------------------------------------- reasons and links

def test_a_promotion_states_the_trigger_that_started_the_candidate(store, tmp_path):
    db = edited(store, tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM model_events WHERE date >= '2019-12-01'")
        for day, event, version, details in (
            ("2019-12-01", "gate_pass", "candidate", {"reason": "alert:upper_misses", "retry": True, "candidate_pinball": 4.0, "champion_pinball": 4.2, "gate_days": 28}),
            ("2019-12-01", "train", "7", {"reason": "alert:upper_misses", "role": "challenger (shadow)"}),
            ("2019-12-15", "promote", "7", {"replaced": "6", "shadow_days": 14, "challenger_pinball": 3.9, "champion_pinball": 4.1}),
            ("2019-12-20", "train", "8", {"reason": "schedule", "role": "challenger (shadow)"}),
            ("2019-12-31", "reject", "8", {"shadow_days": 14, "challenger_pinball": 4.5, "champion_pinball": 4.1}),
        ):
            conn.execute("INSERT INTO model_events (date, event, model_version, details) VALUES (?, ?, ?, ?)", (day, event, version, json.dumps(details)))
    log = run(db, sql_of("Decisions"))
    promote = log[log["version"] == "v7 ← v6"].iloc[0]
    assert (promote["event"], promote["trigger"], promote["days"]) == ("Promote", "upper_misses", 14)
    assert log[log["event"] == "Reject"].iloc[0]["trigger"] == "schedule"
    assert log[log["event"] == "Gate pass"].iloc[0]["trigger"] == "retry · upper_misses"
    initial = run(store, sql_of("Decisions")).query("event == 'Promote'").iloc[-1]
    assert initial["trigger"] == "initial"


def test_decision_reasons_are_the_last_visible_column_and_take_the_remaining_width():
    panel = next(p for p in OPS["panels"] if p["title"] == "Decisions")
    names = re.findall(r'\bAS ("?[a-z /]+"?)(?:,|\s+FROM)', panel["targets"][0]["rawQueryText"].split("LEFT JOIN")[0])
    assert [n.strip('"') for n in names][-2:] == ["trigger", "link"], names
    widths = {o["matcher"]["options"] for o in panel["fieldConfig"]["overrides"] if any(p["id"] == "custom.width" for p in o["properties"])}
    assert "trigger" not in widths  # no fixed width: it takes what is left of the row


def test_decisions_link_to_production_mlflow_only_from_the_production_store(store):
    log = run(store, sql_of("Decisions"))
    assert log["link"].str.startswith("http://mlflow.test/#/models/").any()
    assert run(store, sql_of("Decisions"), env="bloodcast-dev")["link"].eq("").all()  # the Dev model is not in Production MLflow
    shown = run(store, sql_of("Decisions"))
    assert set(shown.loc[shown["link"] == "", "mlflow"].dropna()) == set() and set(shown.loc[shown["link"] != "", "mlflow"]) == {"open"}
    version = next(o for o in next(p for p in OPS["panels"] if p["title"] == "Decisions")["fieldConfig"]["overrides"] if o["matcher"]["options"] == "version")
    assert not any(p["id"] in ("links", "@@LINKS@@") or p == "@@LINKS@@" for p in version["properties"])  # the version text is never a link


def test_flow_runs_open_the_prefect_run_only_when_there_is_one(store, tmp_path):
    db = edited(store, tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE night_runs SET flow_run_id = 'run-' || status WHERE status IN ('failed', 'ok') AND rowid % 2 = 0")
    panel = next(p for p in OPS["panels"] if p["title"] == "Flow runs")
    assert "night_runs" in panel["targets"][0]["rawQueryText"] and panel["type"] == "table"
    assert "Night" not in panel["title"] and "Pinball" not in panel["title"]  # the annotation filters pick panels by title
    rows = run(db, panel["targets"][0]["rawQueryText"], first="2019-02-01", last="2019-02-28")
    assert list(rows.columns)[:4] == ["date", "status", "seconds", "error"]
    assert rows.iloc[0]["status"] == "failed" and "source unreachable" in rows.iloc[0]["error"]  # failures first
    got = rows[rows["link"] != ""]
    assert len(got) and got["link"].str.fullmatch(r"http://prefect\.test/runs/flow-run/run-(failed|ok)\?tab=Logs").all()
    assert (rows["link"] == "").any()  # a night without a flow run id has no link
    assert rows.loc[rows["link"] == "", "prefect"].isna().all() and (rows.loc[rows["link"] != "", "prefect"] == "logs").all()
    assert run(db, panel["targets"][0]["rawQueryText"], env="bloodcast-dev", first="2019-02-01", last="2019-02-28")["link"].eq("").all()
    assert run(db, panel["targets"][0]["rawQueryText"], prefect="", first="2019-02-01", last="2019-02-28")["link"].eq("").all()
    assert any(p.get("id") == "links" and p["value"][0]["title"] == "Prefect" for o in panel["fieldConfig"]["overrides"]
               if o["matcher"]["options"] == "prefect" for p in o["properties"] if isinstance(p, dict))


def test_flow_runs_say_what_produced_the_forecast(store, tmp_path):
    db = edited(store, tmp_path, releases=[
        {"at": "2020-01-01T00:00:00+00:00", "data_sha256": "d" * 64}, {"at": "2020-06-01T00:00:00+00:00", "data_sha256": "e" * 64}])
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE night_runs SET flow_run_id = '0123456789ab-' || rowid")
        ok = {d: i for d, i in conn.execute("SELECT forecast_date, flow_run_id FROM night_runs WHERE status = 'ok'")}
        for day, issued in (("2019-02-10", "2020-02-01T00:00:00+00:00"), ("2019-02-12", "2020-07-01T00:00:00+00:00")):
            conn.execute("UPDATE forecasts SET flow_run_id = ?, git_head = ?, config_sha256 = ?, issued_at = ? WHERE target_date = ?",
                         (ok[day], "a" * 40, "c" * 64, issued, day))
    rows = run(db, sql_of("Flow runs"), first="2019-02-01", last="2019-02-28").set_index("date")
    assert rows.loc["2019-02-10", ["run", "commit", "config", "data"]].tolist() == ["01234567", "a" * 7, "c" * 8, "d" * 8]
    assert rows.loc["2019-02-12", "data"] == "e" * 8  # the data of the release that was running then
    failed = rows[rows["status"] == "failed"].iloc[0]
    assert failed["run"] == "01234567" and failed[["commit", "config", "data"]].isna().all()  # it made no forecast


# ---------------------------------------------------------------- the dashboard cannot write or read the wrong store

def test_every_query_reads_only_and_leaves_the_store_directory_untouched(store):
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in store.parent.iterdir()}
    queries = [p["targets"][0]["rawQueryText"] for p in OPS["panels"]] + [a["target"]["rawQueryText"] for a in OPS["annotations"]["list"]]
    queries += [v["query"] for v in OPS["templating"]["list"] if v["type"] == "query"]
    for sql in queries:
        run(store, sql)
        assert not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|CREATE|ATTACH|PRAGMA)\b", sql, re.I)
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in store.parent.iterdir()} == before


def test_the_production_dashboard_reads_only_the_production_store():
    env = next(v for v in OPS["templating"]["list"] if v["name"] == "env")
    assert env["type"] == "datasource" and env["query"] == "frser-sqlite-datasource" and env["hide"] == 2
    assert re.fullmatch(env["regex"].strip("/"), "Production store") and not re.fullmatch(env["regex"].strip("/"), "Development store")
    assert env["current"]["value"] == "bloodcast-prod"
    text = (GRAFANA / "dashboards" / "operations.json").read_text(encoding="utf-8")
    assert '"uid": "bloodcast-dev"' not in text  # no Dev source is named here: without the presenter overlay there is none to offer
    uids = {p["datasource"]["uid"] for p in OPS["panels"]} | {a["datasource"]["uid"] for a in OPS["annotations"]["list"]}
    assert uids == {"${env}"}
    assert {v["datasource"]["uid"] for v in OPS["templating"]["list"] if v["type"] == "query"} == {"${env}"}
    main = "\n".join(p.read_text() for p in (GRAFANA / "provisioning" / "datasources").iterdir())
    assert "path: /ops/$BLOODCAST_STORE_NAME.db" in main and "dev" not in main.lower().replace("device", "")
    base = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    default = re.fullmatch(r"\$\{BLOODCAST_STORE_NAME:-(.+)\}", base["grafana"]["environment"]["BLOODCAST_STORE_NAME"])[1]
    config = re.search(r"OPS_CONFIG: \$\{OPS_CONFIG:-(.+?)\}", (ROOT / "docker-compose.yml").read_text())[1]
    assert yaml.safe_load((ROOT / config).read_text())["store_name"] == default
    assert "mode=ro" in main
    dev = (GRAFANA / "presenter" / "datasources" / "bloodcast-dev.yml").read_text()
    served = re.search(r"BLOODCAST_DEV_DB: (\S+)", (ROOT / "docker-compose.demo.yml").read_text())[1]
    assert f"path: {served}\n" in dev and "uid: bloodcast-dev" in dev


def test_dashboard_defaults_and_english_text():
    assert OPS["refresh"] == "10s" and OPS["graphTooltip"] == 1
    assert OPS["time"] == {"from": "__TIME_FROM__", "to": "__TIME_TO__"}
    assert not re.search(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
                         (GRAFANA / "dashboards" / "operations.json").read_text(encoding="utf-8"), re.I)
    assert [a["name"] for a in OPS["annotations"]["list"]][-1] == "Model decisions"
    assert all(a["enable"] for a in OPS["annotations"]["list"])


def test_the_image_pins_the_plugin_by_checksum_and_downloads_nothing_at_start():
    docker = (GRAFANA / "Dockerfile").read_text()
    assert "PLUGIN_VERSION=4.1.3" in docker and re.search(r"PLUGIN_SHA256=[0-9a-f]{64}", docker)
    assert 'sha256sum -c' in docker and re.search(r"^FROM grafana/grafana:12\.4\.\d+@sha256:[0-9a-f]{64}$", docker, re.M)
    assert "GF_PLUGINS_PREINSTALL_DISABLED=true" in docker  # Grafana downloads its default apps otherwise
    assert "GF_INSTALL_PLUGINS" not in docker and "grafana-cli" not in docker


# ---------------------------------------------------------------- empty and young stores

def all_queries():
    return ([p["targets"][0]["rawQueryText"] for p in OPS["panels"]] + [a["target"]["rawQueryText"] for a in OPS["annotations"]["list"]]
            + [v["query"] for v in OPS["templating"]["list"] if v["type"] == "query"])


def test_no_panel_errors_on_an_empty_store_or_one_without_a_champion(tmp_path):
    empty = tmp_path / "empty.db"
    Store(empty).close()  # what the first night finds: the schema, no rows, no state
    young = tmp_path / "young.db"
    store_ = Store(young)
    store_.set_state({"last_run_day": "2019-01-01", "policy": {"trigger_rules": ["upper_misses"]}})  # bootstrap not finished
    store_.close()
    for db in (empty, young):
        for sql in all_queries():
            run(db, sql)  # raises on any SQL error
    assert value(empty, "Pipeline") == "unknown" and value(empty, "Champion") is None
    assert value(empty, "Challenger") == "—" and value(empty, "Auto") == "on" and value(empty, "Next review") == "—"
    assert run(empty, sql_of("Open alerts")).empty and run(empty, sql_of("Decisions")).empty


def test_a_store_made_before_the_policy_recorded_its_windows_still_draws_the_window(store, tmp_path):
    old = edited(store, tmp_path)
    with sqlite3.connect(old) as conn:
        conn.execute("UPDATE state SET value = json_remove(value, '$.window_days', '$.psi_window_days', '$.psi_warning', '$.psi_critical') WHERE key = 'policy'")
    assert run(old, next(v for v in OPS["templating"]["list"] if v["name"] == "window")["query"]).iloc[0, 0] == f", {WINDOW}d"  # counted from the stored rows
    assert "limits not recorded" in run(old, next(v for v in OPS["templating"]["list"] if v["name"] == "psi_window")["query"]).iloc[0, 0]
    got = run(old, sql_of("Miss above / below${window}"))
    assert got["above"].notna().sum() == len(got) - (WINDOW - 1)
    assert got["limit above"].iloc[0] == 3 and run(old, sql_of("PSI demand${psi_window}"))["warning"].isna().all()


# ---------------------------------------------------------------- image start-up

def render(tmp_path, **env):
    import subprocess

    out = tmp_path / "out"
    subprocess.run(["sh", str(GRAFANA / "entrypoint.sh")], check=True, env={
        "PATH": os.environ["PATH"], "BLOODCAST_RENDER_ONLY": "1", "BLOODCAST_DASHBOARD_SRC": str(GRAFANA / "dashboards"),
        "BLOODCAST_DASHBOARD_OUT": str(out), **env})
    return json.loads((out / "operations.json").read_text(encoding="utf-8")), (out / "operations.json").read_text(encoding="utf-8")


def test_start_up_takes_the_period_and_the_mlflow_address_from_the_environment(tmp_path):
    dash, text = render(tmp_path, BLOODCAST_PERIOD_START="2018-01-01", BLOODCAST_PERIOD_END="2018-12-31", BLOODCAST_MLFLOW_URL="https://mlflow.example/")
    assert dash["time"] == {"from": "2018-01-01T00:00:00.000Z", "to": "2018-12-31T23:59:59.000Z"}
    assert "https://mlflow.example/#/models/" in text and '"title": "MLflow"' in text and not re.search(r"__(MLFLOW_URL|TIME_FROM|TIME_TO)__", text)


def test_start_up_without_settings_shows_the_last_year_and_plain_text_versions(tmp_path):
    dash, text = render(tmp_path, BLOODCAST_PERIOD_START="not a date", BLOODCAST_MLFLOW_URL="javascript:alert(1)")
    assert dash["time"] == {"from": "now-1y", "to": "now"}
    assert '"title": "MLflow"' not in text and "__MLFLOW_URL__" not in text and "alert(1)" not in text
    assert any(p["title"] == "Decisions" for p in dash["panels"])


def test_start_up_takes_the_prefect_address_from_the_environment_and_drops_the_link_without_one(tmp_path):
    dash, text = render(tmp_path, BLOODCAST_PREFECT_URL="https://prefect.example/")
    assert "https://prefect.example/runs/flow-run/" in text and not re.search(r"__PREFECT_URL__", text)
    assert text.count('"title": "Prefect"') == 1
    dash, text = render(tmp_path / "b", BLOODCAST_PREFECT_URL="javascript:alert(1)")
    assert '"title": "Prefect"' not in text and "__PREFECT_URL__" not in text and "alert(1)" not in text
    assert '"title": "MLflow"' not in text  # the MLflow switch is independent of this one
    dash, text = render(tmp_path / "c", BLOODCAST_MLFLOW_URL="https://mlflow.example/")
    assert '"title": "MLflow"' in text and '"title": "Prefect"' not in text
    assert any(p["title"] == "Flow runs" for p in dash["panels"])


def test_the_prefect_address_reaches_grafana_the_way_the_mlflow_address_does():
    base = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]["grafana"]["environment"]
    assert base["BLOODCAST_PREFECT_URL"] == "${BLOODCAST_PREFECT_URL:-}"  # off unless the deployment turns it on
    demo = yaml.safe_load((ROOT / "docker-compose.demo.yml").read_text())["services"]["grafana"]["environment"]
    assert demo["BLOODCAST_PREFECT_URL"] == "http://127.0.0.1:${PREFECT_PORT:-4200}"
    assert "__PREFECT_URL__" in (GRAFANA / "entrypoint.sh").read_text()


def test_dates_read_the_same_for_everyone():
    docker = (GRAFANA / "Dockerfile").read_text()
    assert 'GF_DATE_FORMATS_INTERVAL_DAY="D MMM"' in docker and "USE_BROWSER_LOCALE=false" in docker


def test_colour_carries_meaning_only():
    colours = {}
    for panel in OPS["panels"]:
        for override in panel["fieldConfig"]["overrides"]:
            for prop in override["properties"]:
                if prop["id"] == "color":
                    colours[override["matcher"]["options"]] = prop["value"]["fixedColor"]
    assert colours["above"] not in ("red", "orange") and colours["below"] not in ("red", "orange") and colours["above"] != colours["below"]
    assert colours["limit above"] == colours["limit below"] == "orange" and colours["critical"] == "red"
    severity = next(p for p in OPS["panels"] if p["title"] == "Open alerts")["fieldConfig"]["overrides"][0]["properties"]
    assert {"critical": "red", "warning": "orange"} == {k: v["color"] for k, v in severity[1]["value"][0]["options"].items()}


# ---------------------------------------------------------------- forecast page

def test_page_has_no_tab_bar_and_no_operations_section():
    from streamlit.testing.v1 import AppTest

    def page():
        from bloodcast import dashboard
        dashboard._render_dashboard_body("prod", {"state": {}, "latest": None})

    assert not AppTest.from_function(page).run().tabs


def test_grafana_link_appears_only_when_configured_and_carries_environment_and_day(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    from streamlit.testing.v1 import AppTest

    snap = {"state": {"target_series": "platelet_total"}, "latest": {"target_date": "2019-03-02", "forecast": 30, "lower": 20, "upper": 40,
                                                                      "role": "champion", "model_version": "1"}, "monitoring": [], "alerts": []}
    monkeypatch.setenv("T_SNAP", json.dumps(snap))

    def page(env):
        def run_page():
            import json as j
            import os
            from bloodcast import dashboard
            dashboard._render_dashboard_body(os.environ["T_ENV"], j.loads(os.environ["T_SNAP"]))
        monkeypatch.setenv("T_ENV", env)
        return AppTest.from_function(run_page).run(timeout=60)

    def links(app):
        return [m.value for m in app.markdown if "Grafana" in m.value]

    monkeypatch.delenv("BLOODCAST_GRAFANA_URL", raising=False)
    assert not links(page("prod"))
    monkeypatch.setenv("BLOODCAST_GRAFANA_URL", "https://grafana.example")
    for env in ("prod", "dev"):
        (link,) = links(page(env))
        url = re.fullmatch(r"\[Vận hành \(Grafana\)\]\((.+)\)", link)[1]
        parts = urlsplit(url)
        board = {"prod": "bloodcast-operations", "dev": "bloodcast-operations-dev"}[env]
        assert (parts.scheme, parts.netloc, parts.path) == ("https", "grafana.example", f"/d/{board}/operations")
        query = parse_qs(parts.query)
        assert query["var-env"] == [f"bloodcast-{env}"]
        assert query["to"] == [str(int(pd.Timestamp("2019-03-02 23:59:59.999", tz="UTC").timestamp() * 1000))]
        assert int(query["from"][0]) < int(query["to"][0])


def test_grafana_link_range_starts_with_the_data_and_ends_with_the_viewed_day():
    from bloodcast.dashboard import grafana_link

    ms = lambda text: str(int(pd.Timestamp(text, tz="UTC").timestamp() * 1000))
    url = grafana_link("https://g.example/", "dev", "2018-04-25", "2018-01-01")
    assert url == f"https://g.example/d/bloodcast-operations-dev/operations?orgId=1&var-env=bloodcast-dev&from={ms('2018-01-01')}&to={ms('2018-04-25 23:59:59.999')}"
    assert f"from={ms('2018-01-25')}&" in grafana_link("https://g.example", "prod", "2018-04-25", None)  # no scored night yet: 90 days back


def test_product_page_has_no_replay_or_environment_wording():
    src = (ROOT / "src" / "bloodcast" / "dashboard.py").read_text(encoding="utf-8")
    src = re.sub(r'^"""(.*?)"""', "", src, flags=re.S)
    ui = "\n".join(re.findall(r'"([^"\n]*)"', src))
    assert not re.search(r"\b(demo|replay|Prod|Dev|Phát lại)\b", ui)
    assert "Vận hành" in ui and "Grafana" in ui


def test_nothing_of_the_old_operations_tab_is_left():
    for name in ("dashboard.py", "api.py", "replay_player.py"):
        text = (ROOT / "src" / "bloodcast" / name).read_text(encoding="utf-8")
        assert not re.search(r"_trends|NIGHT_RUNS|operator_view|TAB_OPS|_trend_section", text), name
    assert not (ROOT / "src" / "bloodcast" / "operator_view.py").exists()


def test_toolbar_is_hidden_for_viewers():
    config = ROOT / ".streamlit" / "config.toml"
    assert 'toolbarMode = "minimal"' in config.read_text()


def _ledger_page():
    return """
import pandas as pd
from bloodcast.dashboard import PALETTE, _render_planning_view

rows = pd.DataFrame({"date": pd.date_range("2018-12-02", periods=29), "actual": [120] + [70] * 16 + [40] + [109] * 11, "forecast": 69.0,
                     "lower": 50.0, "upper": 90.0, "served_lower": 43.9, "served_upper": 108.6})
latest = {"target_date": "2018-12-31", "lower": 60, "forecast": 75.1, "upper": 90}
_render_planning_view("prod", {"run_mode": "demo"}, latest, rows, pd.DataFrame(), c=PALETTE["light"], unit="đv")
"""


def test_the_page_offers_the_ledger_csv_once_and_repeats_no_metric():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string(_ledger_page()).run(timeout=60)
    assert not app.exception
    # One visible button. The table's own toolbar opens the browser's save dialog, which fails in embedded browsers.
    assert [b.proto.label for b in app.get("download_button")] == ["Tải CSV"]
    assert len(app.dataframe) >= 1
    labels = [m.label for m in app.metric]
    assert labels == ["Dự báo trung vị", "Khoảng dự báo", "Sai số tuyệt đối TB (28 ngày)", "Vượt cận trên", "Dưới cận dưới"]
    text = " ".join(str(c.value) for c in app.caption)
    assert "Độ rộng" not in text and "gần nhất" in text  # the same-weekday mean is kept


def test_the_page_has_no_tour_or_tutorial_text():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string(_ledger_page().replace("_render_planning_view(", "from bloodcast.dashboard import _render_dashboard_body\n_render_planning_view(", 1)).run(timeout=60)
    assert not app.exception
    page = AppTest.from_string("""
from bloodcast.dashboard import _render_dashboard_body
_render_dashboard_body("prod", {"state": {}, "latest": {"target_date": "2019-03-02", "forecast": 30, "lower": 20, "upper": 40}, "monitoring": [], "alerts": []})
""").run(timeout=60)
    assert not page.exception
    blocks = []

    def walk(node):
        for child in getattr(node, "children", {}).values():
            blocks.append(child.type)
            walk(child)

    walk(page.main)
    assert "popover" not in blocks
    src = (ROOT / "src" / "bloodcast" / "dashboard.py").read_text(encoding="utf-8")
    assert "Hướng dẫn" not in src and "_render_tour" not in src


# ---------------------------------------------------------------- export

def _store(tmp_path):
    store = Store(tmp_path / "ops.db")
    store.insert("forecasts", dict(target_date="2019-01-02", series="s", role="champion", model_version="1",
                                   lower=1.0, forecast=2.0, upper=3.0, served_lower=None, served_upper=None,
                                   created_for="2019-01-01"))
    store.insert("actuals", dict(date="2019-01-01", series="s", y=2.5))
    store.insert("monitoring", dict(date="2019-01-01", model_version="1", forecast=2.0, actual=2.5))
    store.insert("alerts", dict(date="2019-01-01", rule="r", level="WARNING", value=1.0, threshold=0.5, detail="x, \"y\""))
    store.insert("incident_history", dict(forecast_date="2019-01-02", incidents="[]"))
    store.event("2019-01-01", "train", "1", reason="initial")
    store.insert("gate_evidence", dict(event_row=1, files=b"secret"))
    store.set_state({"last_run_day": "2019-01-01", "registered_model": "plat", "champion": "1"})
    store.close()
    return tmp_path / "ops.db"


def test_export_is_one_deterministic_read_only_zip(tmp_path, monkeypatch):
    db = _store(tmp_path)
    monkeypatch.setenv("BLOODCAST_DB", str(db))
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    client = TestClient(api_mod.app)
    first = client.get("/export.zip", params={"env": "prod"})
    second = client.get("/export.zip", params={"env": "prod"})
    assert first.status_code == 200 and first.headers["content-type"] == "application/zip"
    assert "attachment" in first.headers["content-disposition"]
    assert first.content == second.content
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before

    z = zipfile.ZipFile(io.BytesIO(first.content))
    assert z.namelist() == [
        "forecasts.csv", "actuals.csv", "monitoring.csv", "alerts.csv", "incident_history.csv",
        "model_events.csv", "night_runs.csv", "night_details.csv", "state.json", "manifest.json",
    ]
    assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in z.infolist())
    assert not any("gate_evidence" in n for n in z.namelist())
    forecasts = pd.read_csv(io.BytesIO(z.read("forecasts.csv")))
    assert list(forecasts.columns)[:3] == ["target_date", "series", "role"] and len(forecasts) == 1
    assert pd.read_csv(io.BytesIO(z.read("alerts.csv"))).detail[0] == 'x, "y"'

    manifest = json.loads(z.read("manifest.json"))
    assert manifest["last_run_day"] == "2019-01-01" and manifest["registered_model"] == "plat"
    for name in z.namelist():
        if name != "manifest.json":
            assert manifest["files"][name]["sha256"] == hashlib.sha256(z.read(name)).hexdigest()
    assert manifest["files"]["forecasts.csv"]["rows"] == 1
    assert manifest["files"]["model_events.csv"]["rows"] == 1
    assert json.loads(z.read("state.json"))["champion"] == "1"


def test_export_of_an_unknown_or_missing_store_fails_cleanly(tmp_path, monkeypatch):
    monkeypatch.setenv("BLOODCAST_DB", str(tmp_path / "none.db"))
    client = TestClient(api_mod.app)
    assert client.get("/export.zip").status_code == 503
    assert client.get("/export.zip", params={"env": "other"}).status_code == 400




def test_production_dashboard_links_straight_to_the_maintenance_jobs(tmp_path):
    dash, _ = render(tmp_path, BLOODCAST_PREFECT_URL="https://prefect.example/", BLOODCAST_DEV_DASHBOARD="1")
    assert [(x["title"], x["url"]) for x in dash["links"]] == [("Maintenance", "https://prefect.example/deployments")]
    dev = json.loads((tmp_path / "out" / "operations-dev.json").read_text(encoding="utf-8"))
    assert dev["links"] == []  # Prefect runs Production only
    dash, _ = render(tmp_path / "b")
    assert dash["links"] == []


def test_production_dashboard_links_to_the_engineers_workbench_when_there_is_one(tmp_path):
    dash, text = render(tmp_path, BLOODCAST_PREFECT_URL="https://prefect.example/", BLOODCAST_MLFLOW_DEV_URL="https://dev.example/")
    assert [(x["title"], x["url"]) for x in dash["links"]] == [
        ("Maintenance", "https://prefect.example/deployments"),
        ("Workbench", "https://dev.example/#/experiments?workflowType=machine_learning")]
    dash, _ = render(tmp_path / "b", BLOODCAST_MLFLOW_DEV_URL="https://dev.example/")
    assert [x["title"] for x in dash["links"]] == ["Workbench"]
    dash, text = render(tmp_path / "c", BLOODCAST_PREFECT_URL="https://prefect.example/", BLOODCAST_MLFLOW_DEV_URL="javascript:alert(1)")
    assert [x["title"] for x in dash["links"]] == ["Maintenance"]
    assert "__MLFLOW_DEV_URL__" not in text and "alert(1)" not in text
    base = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    assert base["grafana"]["environment"]["BLOODCAST_MLFLOW_DEV_URL"] == "${BLOODCAST_MLFLOW_DEV_URL:-}"
    demo = yaml.safe_load((ROOT / "docker-compose.demo.yml").read_text())["services"]["grafana"]["environment"]
    assert demo["BLOODCAST_MLFLOW_DEV_URL"] == "http://127.0.0.1:${MLFLOW_DEV_PORT:-5001}"


def test_prefect_opens_without_its_promotional_dialog():
    base = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]["prefect-server"]["environment"]
    assert base["PREFECT_SERVER_UI_SHOW_PROMOTIONAL_CONTENT"] == "false"
