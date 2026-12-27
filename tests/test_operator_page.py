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
from bloodcast import run_tags
from bloodcast.ops.daily import bootstrap, load_context, run_day
from bloodcast.ops import database, decisions
from bloodcast.ops.store import Store, copy_to_postgres, night_finished, night_started

sys.path.insert(0, str(Path(__file__).parent))
from test_daily import _fake_zenodo  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GRAFANA = ROOT / "docker" / "grafana"
def _load(name):
    board = json.loads((GRAFANA / "dashboards" / name).read_text(encoding="utf-8"))
    board["rows"] = [p for p in board["panels"] if p["type"] == "row"]
    board["texts"] = [p for p in board["panels"] if p["type"] == "text"]
    board["trial"] = [p for q in board["panels"] for p in q.get("panels", []) if p["type"] != "text"]  # its text is a variable, `shadow_note`
    board["panels"] = [p for p in board["panels"] if p["type"] not in ("row", "text")]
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


CHAMPION = "Champion (version in service)"


def sql_of(title):
    panel = next(p for p in OPS["panels"] if p["title"] == title)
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


def refreshed(db):
    """What a night writes after it is committed (ops/decisions.py)."""
    store_ = Store(db)
    records = decisions.store_records(store_)
    store_.close()
    return records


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
    got = run(store, sql_of("Pinball loss, last ${window} at each date"))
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


def test_mae_is_the_mean_absolute_error_of_the_window(store):
    got = run(store, sql_of("Average error, last ${window} at each date"))
    mon = monitoring(store)
    error = (mon["actual"] - mon["forecast"]).abs()
    assert list(got["time"]) == [stamp(d) for d in mon["date"].dt.date.astype(str)]
    np.testing.assert_allclose(got["daily"], error)
    assert got["rolling"].iloc[:WINDOW - 1].isna().all()
    np.testing.assert_allclose(got["rolling"].iloc[WINDOW - 1:], error.rolling(WINDOW).mean().iloc[WINDOW - 1:])


def test_coverage_shows_served_and_raw_with_target_and_limits_from_the_state(store):
    got = run(store, sql_of("Inside the range, last ${window} at each date"))
    mon = monitoring(store)
    pd.testing.assert_series_equal(got["served"], mon["served_rolling_coverage"].rename("served"), check_names=False)
    pd.testing.assert_series_equal(got["raw"], mon["rolling_coverage"].rename("raw"), check_names=False)
    st_ = state_of(store)
    assert got["target"].iloc[0] == pytest.approx(st_["nominal_coverage"])
    assert got["warning (raw)"].iloc[0] == pytest.approx(st_["reference_coverage"] - st_["rule_thresholds"]["coverage_drop"])
    assert got["critical (raw)"].iloc[0] == pytest.approx(st_["reference_coverage"] - st_["rule_thresholds"]["coverage_drop_critical"])


@pytest.mark.parametrize("critical", [0.1, 0.05, None])
def test_coverage_has_no_warning_when_only_critical_can_fire(store, tmp_path, critical):
    db = edited(store, tmp_path, reference_coverage=0.8, rule_thresholds={"coverage_drop": 0.1, "coverage_drop_critical": critical})
    got = run(db, sql_of("Inside the range, last ${window} at each date"))
    assert got["warning (raw)"].isna().all() and got["critical (raw)"].iloc[0] == pytest.approx(0.8 - (critical or 0.1))


def test_misses_count_rows_of_the_window_and_stay_empty_until_it_is_full(store):
    got = run(store, sql_of("Nights outside the range, in the last ${window} at each date"))
    mon = monitoring(store)
    above = (mon["actual"] > mon["served_upper"].fillna(mon["upper"])).astype(float)
    below = (mon["actual"] < mon["served_lower"].fillna(mon["lower"])).astype(float)
    np.testing.assert_allclose(got["above"].iloc[WINDOW - 1:], above.rolling(WINDOW).sum().iloc[WINDOW - 1:])
    np.testing.assert_allclose(got["below"].iloc[WINDOW - 1:], below.rolling(WINDOW).sum().iloc[WINDOW - 1:])
    assert got["above"].iloc[:WINDOW - 1].isna().all() and got["below"].iloc[:WINDOW - 1].isna().all()
    assert got["limit above"].iloc[0] == 3 and got["limit below"].isna().all()  # the same limit: one line, not two on each other
    assert variable(store, "limit_above") == "alert from 3 nights, above or below"


def test_a_day_without_a_scored_night_is_a_gap_not_a_zero(store, tmp_path):
    copy = edited(store, tmp_path)
    with sqlite3.connect(copy) as conn:
        conn.execute("DELETE FROM monitoring WHERE date = '2019-02-05'")
    got = run(copy, sql_of("Pinball loss, last ${window} at each date"))
    assert stamp("2019-02-05") not in set(got["time"])  # no row, so no point; the line breaks over the gap
    panel = next(p for p in OPS["panels"] if p["title"].startswith("Pinball"))
    assert 86400000 < panel["fieldConfig"]["defaults"]["custom"]["spanNulls"] < 172800000


def test_psi_is_the_weekly_check_with_limits_from_the_policy(store):
    got = run(store, sql_of("Shift of demand (PSI), last ${psi_window} at each date"))
    with connect(store) as conn:
        rows = pd.read_sql("SELECT psi_checked_date, psi_demand FROM incident_history WHERE psi_demand IS NOT NULL", conn)
    expected = rows.drop_duplicates("psi_checked_date")
    assert list(got["time"]) == [stamp(d) for d in expected["psi_checked_date"]]
    np.testing.assert_allclose(got["psi"], expected["psi_demand"])
    assert (got["warning"].iloc[0], got["critical"].iloc[0]) == (0.1, 0.25)
    assert len(got) >= 3


def test_single_days_show_one_reading_and_full_width_limits(store):
    mon = monitoring(store).dropna(subset=["rolling_coverage"])
    day = mon.iloc[-1]["date"].strftime("%Y-%m-%d")
    rows = run(store, sql_of("Inside the range, last ${window} at each date"), first=day, last=day)
    assert list(rows["time"]) == [stamp(day) + offset for offset in (0, 43200, 86399)]
    assert rows["raw"].dropna().tolist() == [mon.iloc[-1]["rolling_coverage"]]
    assert rows["target"].notna().all() and rows["critical (raw)"].notna().all()
    status = next(v for v in OPS["templating"]["list"] if v["name"] == "availability")["query"]
    assert "Waiting for actual demand" in run(store, status, first="2019-02-14", last="2019-02-14").iloc[0, 0]
    early = run(store, status, last="2019-01-05").iloc[0, 0]
    assert "7 scored nights" in early and "14 days of demand" in early


def test_night_duration_marks_failed_and_interrupted_attempts(store):
    got = run(store, sql_of("Night duration (s)"))
    assert got["failed"].notna().sum() == 1 and got["interrupted"].notna().sum() == 1
    assert got.loc[got["interrupted"].notna(), "time"].iloc[0] == stamp("2019-02-20")
    assert got.loc[got["failed"].notna(), "time"].iloc[0] == stamp("2019-02-11")
    assert got["ok"].notna().sum() == 4


# ---------------------------------------------------------------- alert regions start where the plotted value crosses

def annotation(name):
    return next(a for a in OPS["annotations"]["list"] if a["name"] == name)["target"]["rawQueryText"]


def test_shaded_days_are_exactly_the_days_the_alert_was_open(store):
    """A night for day D reviews the day before: that is the day drawn. Each night of each rule and level is covered once, and
    nothing lies after the last night."""
    with connect(store) as conn:
        history = pd.read_sql("SELECT forecast_date, incidents FROM incident_history", conn)
    wanted, seen = {}, set()
    for _, night in history.iterrows():
        for i in json.loads(night["incidents"]):
            wanted.setdefault((i["rule"], i["level"]), set()).add(stamp(pd.Timestamp(night["forecast_date"]) - pd.Timedelta(days=1)))
    for a in OPS["annotations"]["list"]:
        if not a["name"].startswith("Alert: "):
            continue
        regions, drawn = run(store, a["target"]["rawQueryText"]), []
        for _, r in regions.iterrows():
            drawn += list(range(int(r["time"]), int(r["timeEnd"]), 86400))
            assert re.match(r"(Critical|Warning) alert open \d{4}-\d\d-\d\d to \d{4}-\d\d-\d\d: ", r["text"]) and r["timeEnd"] <= stamp(history["forecast_date"].max())
            assert "tags" not in r and int(r["timeEnd"]) % 86400 == 86399
            seen.add(r["text"])
        rule = {"pinball": "error_too_high", "coverage": "coverage_too_low", "PSI": "demand_drift", "misses above": "upper_misses", "misses below": "lower_misses"}[a["name"][7:].split(",")[0]]
        levels = [a["name"].split(", ")[1].upper()] if ", " in a["name"] else ["WARNING", "CRITICAL"]
        assert sorted(drawn) == sorted(d for level in levels for d in wanted.get((rule, level), ())), a["name"]
    assert seen, "the synthetic shift must open at least one alert"


def test_every_limit_is_explained_from_the_stored_policy(store):
    st_ = state_of(store)
    assert f"Reference {st_['reference_score']:.2f}" in st_["notes"]["pinball"] and "10 %, 50 % and 90 %" in st_["notes"]["pinball"]
    assert "Alert from 3 nights above in the last 7 nights" in st_["notes"]["misses"] and "Warning above 0.1, critical above 0.25" in st_["notes"]["psi"]
    alerts = run(store, sql_of("Forecast quality alerts (not job failures)"))
    assert alerts["what it measures"].str.contains(r" · chart .+$").all() and not alerts["what it measures"].str.contains(" · rule ").any()


# ---------------------------------------------------------------- status row and tables

def test_pipeline_state(store, tmp_path):
    assert value(store, "Pipeline") == "ok"
    failing = edited(store, tmp_path, replay_completed=True)
    assert value(failing, "Pipeline") == "ok"
    attempt = night_started(failing, "2019-03-01")
    assert value(failing, "Pipeline") == "running"
    night_finished(failing, attempt, RuntimeError("boom"))
    assert value(failing, "Pipeline") == "failed"


def variable(db, name):
    return run(db, next(v for v in OPS["templating"]["list"] if v["name"] == name)["query"]).iloc[0, 0]


def test_the_screens_behave_as_if_the_simulated_day_were_today(store, tmp_path):
    past = edited(store, tmp_path, run_mode="replay", last_run_at="2026-12-23T09:13:30+00:00")
    assert re.fullmatch(r"night of 2019-02-20 · \d+\.\d s", value(past, "Last run")) and variable(past, "real_clock") == "2026-12-23 09:13 UTC"
    when = "started – ended (UTC)"  # the times always, a date only where it is the real one
    assert run(past, sql_of("Flow runs"))[when].str.fullmatch(r"\d\d:\d\d:\d\d( – \d\d:\d\d:\d\d|, end not recorded)").all()
    assert not re.search(r"\b(replay|demo|simulated)\b", " ".join(p["title"] + p["description"] for p in OPS["panels"] + OPS["trial"]), re.I)
    live = edited(store, tmp_path, run_mode="live", last_run_at="2026-12-23T09:13:30+00:00")
    assert value(live, "Last run") == value(past, "Last run") and run(live, sql_of("Flow runs"))[when].str.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d").all()


def test_champion_forecast_date_and_last_run(store):
    st_ = state_of(store)
    assert value(store, CHAMPION).startswith(f"v{st_['champion']}")
    with connect(store) as conn:
        newest = conn.execute("SELECT MAX(target_date) FROM forecasts WHERE role = 'champion'").fetchone()[0]
    assert value(store, "Environment") == f"Prod · {newest}"  # the range ends later: the tile names the last forecast day


def test_champion_since_a_refit_uses_the_first_served_forecast(store, tmp_path):
    db = edited(store, tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE forecasts SET model_version = '99' WHERE role = 'champion' AND target_date >= '2019-02-01'")
    assert value(db, CHAMPION, last="2019-02-03") == "v99 since 2019-02-01"


def test_the_shadow_flag_says_yes_or_no_and_why(store, tmp_path):
    assert re.match(r"(yes · v\d+ against v\d+, night \d+ of 5|no · no candidate on trial; last trial v\d+, .+)$", value(store, "Shadow active"))
    copy = edited(store, tmp_path, shadow_days=None, challenger=None)
    with sqlite3.connect(copy) as conn:
        conn.execute("DELETE FROM model_events WHERE event != 'train' OR model_version != '1'")
    refreshed(copy)
    assert value(copy, "Shadow active") == "no · this system does not use shadow trials"


def test_a_trial_is_shown_whole_by_date_and_the_others_are_named(store, tmp_path):
    def trial(version, first, last):
        days = [str(d.date()) for d in pd.date_range(first, last)]
        return {"id": version, "from": first, "to": last, "running": False, "version": version, "against": "1", "title": f"v{version} beside v1", "axis": [{"day": d, "running": n} for n, d in enumerate(days)]}

    copy = edited(store, tmp_path, shadow_trials=[trial("2", "2019-01-05", "2019-01-09"), trial("3", "2019-02-01", "2019-02-05")])
    note = next(v for v in OPS["templating"]["list"] if v["name"] == "shadow_note")["query"]
    chart = next(p["targets"][0]["rawQueryText"] for p in OPS["trial"] if p["title"].startswith("Shadow · running difference"))
    whole, others = "Always one whole trial, also when the time range covers only a part of it.", "rials, shown when you choose their dates as the time range: "
    said = lambda *dates: run(copy, note, *dates).iloc[0, 0]  # noqa: E731
    assert said() == whole + " Other t" + others + "v2 beside v1 (2019-01-05 to 2019-01-09)."
    assert said("2019-01-05", "2019-01-09") == whole + " Other t" + others + "v3 beside v1 (2019-02-01 to 2019-02-05)."
    assert said("2019-01-15", "2019-01-20") == "T" + others + "v2 beside v1 (2019-01-05 to 2019-01-09); v3 beside v1 (2019-02-01 to 2019-02-05)."
    # Two days of the trial in the range, all five in the chart; each tick is noon of its day, so a label never names the day before.
    seen = run(copy, chart, "2019-01-06", "2019-01-07")
    assert [str(pd.Timestamp(int(x), unit="ms")) for x in seen["night"]] == [f"{d} 12:00:00" for d in seen["day"]] and list(seen["day"]) == [f"2019-01-0{n}" for n in range(5, 10)]
    assert run(edited(store, tmp_path, shadow_trials=[]), note).iloc[0, 0] == ""


def test_next_review_is_not_a_date_while_paused_or_in_shadow(store, tmp_path):
    paused = {"since": "2019-03-01", "reason": "x", "operator": "Lan"}
    assert value(edited(store, tmp_path, automation_paused=paused, challenger=None), "Next step") == "paused"
    assert value(edited(store, tmp_path, automation_paused=None, challenger="9"), "Next step").endswith("trial of v9 ends")
    plain = edited(store, tmp_path, automation_paused=None, challenger=None, incidents=[], last_train="2019-03-01",
                   last_run_day="2019-03-05", policy={**state_of(store)["policy"], "schedule_days": 30, "min_days_between": 7})
    assert value(plain, "Next step") == "2019-03-31 · alert: 2019-03-08"
    retry = edited(store, tmp_path, automation_paused=None, challenger=None, last_train="2019-03-01", last_run_day="2019-03-05",
                   incidents=[{"rule": "upper_misses", "level": "WARNING", "value": 3, "threshold": 3, "first_seen": "2019-03-04", "last_checked": "2019-03-05"}],
                   policy={**state_of(store)["policy"], "schedule_days": 30, "min_days_between": 7, "retry_while_open": True})
    assert value(retry, "Next step") == "2019-03-08 · retry"


def test_automation_says_who_paused_and_since_when(store, tmp_path):
    assert value(edited(store, tmp_path, automation_paused=None), "Model changes") == "automatic"
    paused = edited(store, tmp_path, automation_paused={"since": "2019-03-01", "reason": "check", "operator": "Lan"})
    assert value(paused, "Model changes") == "paused · Lan · since 2019-03-01"


def test_open_alerts_table_has_value_limit_since_and_the_next_action(store, tmp_path):
    incidents = [
        {"rule": "upper_misses", "level": "WARNING", "value": 4, "threshold": 3, "first_seen": "2019-03-02", "last_checked": "2019-03-05"},
        {"rule": "demand_drift", "level": "CRITICAL", "value": 0.31, "threshold": 0.25, "first_seen": "2019-03-01", "last_checked": "2019-03-05"},
        {"rule": "coverage_too_low", "level": "WARNING", "value": 0.5, "threshold": 0.6, "first_seen": "2019-03-03", "last_checked": "2019-03-05"},
    ]
    policy = {**state_of(store)["policy"], "trigger_rules": ["upper_misses"], "schedule_days": 30, "min_days_between": 7, "retry_while_open": False}
    base = dict(incidents=incidents, policy=policy, last_train="2019-03-01", last_run_day="2019-03-05", automation_paused=None, challenger=None)
    rows = run(edited(store, tmp_path, **base), sql_of("Forecast quality alerts (not job failures)"))
    assert list(rows.columns)[:3] == ["alert", "value / limit", "action"]  # what matters most comes first
    assert list(rows["alert"]) == ["demand has shifted", "demand often above the range", "too few nights inside the range"]  # critical first
    assert list(rows["severity"]) == ["critical", "warning", "warning"]
    assert list(rows["value / limit"]) == ["0.310 > 0.250", "4 >= 3", "50.0% < 60.0%"]
    assert list(rows["open since"]) == ["2019-03-01", "2019-03-02", "2019-03-03"]
    assert list(rows["action"]) == ["Monitor only", "Retrain 2019-03-31", "Monitor only"]
    assert list(run(edited(store, tmp_path, **{**base, "challenger": "9"}), sql_of("Forecast quality alerts (not job failures)"))["action"])[1] == "Blocked: shadow"
    held = edited(store, tmp_path, **{**base, "automation_paused": {"since": "2019-03-01", "reason": "x", "operator": "Lan"}})
    assert list(run(held, sql_of("Forecast quality alerts (not job failures)"))["action"])[1] == "Blocked: paused"
    assert run(edited(store, tmp_path, **{**base, "incidents": []}), sql_of("Forecast quality alerts (not job failures)"))["alert"].tolist() == ["No alert is open"]


# ---------------------------------------------------------------- which store, which date

def test_one_tile_says_which_environment_and_which_day(store):
    assert "Target" not in {p["title"] for p in OPS["panels"]}  # it repeated the date of this tile
    assert value(store, "Environment", env="bloodcast-dev", last="2019-01-03") == "Dev · 2019-01-03"
    assert value(store, "Environment", env="bloodcast-other").startswith("bloodcast-other")  # an unknown store is named, never called Prod


def test_the_current_status_has_its_own_row_apart_from_the_days_viewed():
    now, viewed, trial, history = sorted(OPS["rows"], key=lambda r: r["gridPos"]["y"])
    assert history["title"].startswith("Full history")
    assert now["title"].startswith("Now") and viewed["title"].startswith("Days in the time range") and trial["title"].startswith("Shadow model: ") and trial["collapsed"]
    for panel in OPS["panels"]:
        assert (panel["gridPos"]["y"] < viewed["gridPos"]["y"]) == ("$__to" not in panel["targets"][0]["queryText"] and panel["type"] == "stat"), panel["title"]


def test_dev_has_its_own_dashboard_without_the_panels_it_cannot_fill():
    dev = _load("operations-dev.json")
    prod_titles, dev_titles = [{p["title"] for p in d["panels"]} for d in (OPS, dev)]
    assert prod_titles - dev_titles == {"Pipeline", "Last run", "Night duration (s)", "Flow runs"} and dev_titles < prod_titles
    env = next(v for v in dev["templating"]["list"] if v["name"] == "env")
    assert env["current"]["value"] == "bloodcast-dev" and re.fullmatch(env["regex"].strip("/"), "Development store")
    assert '"title": "MLflow"' not in (GRAFANA / "dashboards/operations-dev.json").read_text(encoding="utf-8")  # Dev models are not there
    cells = [(x, y) for p in dev["panels"] + dev["rows"] + dev["texts"] for g in [p["gridPos"]]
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
    assert {"Pipeline", "Last run", "Shadow active", "Next step", "Model changes"} <= titles
    assert {"Environment", CHAMPION} <= titles
    for title in titles:
        assert ("$__to" in sql_of(title)) == (title in {"Environment", CHAMPION}), title


def test_champion_and_alerts_follow_the_day_but_decisions_show_the_whole_history(store):
    mon = monitoring(store)
    day = mon["date"].iloc[12].strftime("%Y-%m-%d")
    with connect(store) as conn:
        served = conn.execute("SELECT model_version FROM forecasts WHERE role = 'champion' AND target_date = ?", (day,)).fetchone()[0]
        seen = conn.execute("SELECT incidents FROM incident_history WHERE forecast_date = date(?, '+1 day')", (day,)).fetchone()[0]
    assert value(store, "Environment", last=day) == f"Prod · {day}" and value(store, "Environment") > f"Prod · {day}"
    assert run(store, sql_of(CHAMPION), last=day).iloc[0]["value_link"].endswith(f"/versions/{served}?workflowType=machine_learning")
    assert value(store, CHAMPION, last=day).startswith(f"v{served}")
    alerts = run(store, sql_of("Forecast quality alerts (not job failures)"), last=day)
    assert list(alerts["alert"]) == [run_tags.RULES[i["rule"]][0] for i in sorted(json.loads(seen), key=lambda i: (i["level"] != "CRITICAL", i["first_seen"]))]
    log = run(store, sql_of("Decisions"), last=day)
    assert log["started"].max() > day and log.equals(run(store, sql_of("Decisions")))
    assert log["compared with"].iloc[-1] == "none, first model"
    assert not log["shadow trial"].str.contains("too few").any()


def test_past_alerts_show_the_recorded_action_or_monitor_only(store):
    day = monitoring(store)["date"].iloc[12].strftime("%Y-%m-%d")
    past = run(store, sql_of("Forecast quality alerts (not job failures)"), last=day)
    assert len(past) and set(past["action"]) <= {"Monitor only", "No new check", "Check passed", "Check failed", "Compared models"}
    assert "—" not in set(run(store, sql_of("Forecast quality alerts (not job failures)"))["action"])


# ---------------------------------------------------------------- reasons and links

def test_decisions_link_to_production_mlflow_only_from_the_production_store(store, tmp_path):
    runs = {r["decision"]: {"run": f"run{i}"} for i, r in enumerate(state_of(store)["decision_records"])}
    store = edited(store, tmp_path, decision_runs=runs)
    log = run(store, sql_of("Decisions"))
    assert list(log["started_link"]) == [f"http://mlflow.test/#/runs/run{i}?workflowType=machine_learning&startTimeLabel=ALL" for i in range(len(runs))]
    assert log["candidate_link"].str.startswith("http://mlflow.test/#/models/").any()
    for other in ({"env": "bloodcast-dev"}, {"mlflow": ""}):  # the Dev model is not in Production MLflow; no address, nothing to link to
        assert run(store, sql_of("Decisions"), **other)["candidate_link"].eq("").all()


FLOWS = dict(first="2019-02-01", last="2019-02-28")


def test_flow_runs_offer_a_log_only_where_there_is_one(store, tmp_path):
    db = edited(store, tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE night_runs SET flow_run_id = 'run-' || status, runner = 'Prefect', runner_id = 'run-' || status WHERE status IN ('failed', 'ok') AND rowid % 2 = 0")
    rows = run(db, sql_of("Flow runs"), **FLOWS)
    assert list(rows.columns)[:6] == ["day", "status", "model", "dataset", "configuration", "commit"]
    assert rows.iloc[0]["status"] == "failed · RuntimeError: source unreachable"  # failures first
    assert "log" not in rows.columns  # a column of its own said "not recorded" on every row of a history without logs
    # A night that a later attempt repaired is no news: it stands at its own day and says so. One that nobody repaired is on top.
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM night_runs WHERE forecast_date > '2019-02-14'")
    night_finished(db, night_started(db, "2019-02-11"), None)
    later = run(db, sql_of("Flow runs"), **FLOWS)
    assert later["day"].is_monotonic_decreasing and later["status"].iloc[0] == "ok"
    assert later[later["day"] == "2019-02-11"]["status"].tolist() == ["ok", "repaired later · failed · RuntimeError: source unreachable"]
    got = rows[rows["status_link"] != ""]
    assert len(got) and got["status_link"].str.fullmatch(r"http://prefect\.test/runs/flow-run/run-(failed|ok)\?tab=Logs").all() and got["status"].str.startswith("failed").any()
    assert (rows["status_link"] == "").any() and (rows["status"] != "").all()
    for other in ({"env": "bloodcast-dev"}, {"prefect": ""}):
        assert run(db, sql_of("Flow runs"), **other, **FLOWS)["status_link"].eq("").all()
    assert not rows["run"].str.contains("None").any() and rows["run"].str.contains(" …").all()  # never blank


def test_flow_runs_say_what_produced_the_forecast(store, tmp_path):
    db = edited(store, tmp_path, nights_experiment="6", configurations=[{"sha256": "c" * 64, "name": "ops.yaml"}])
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE forecasts SET git_head = ?, config_sha256 = ?", ("a" * 40, "c" * 64))
        for day, last in (("2019-02-10", "2019-02-09"), ("2019-02-12", "2019-12-31")):  # a night fed day by day, and one whose file holds the year
            conn.execute("INSERT INTO data_versions (forecast_date, dvc_md5, last_data_date, mlflow_run_id) VALUES (?, ?, ?, ?)", (day, day[-2:] * 16, last, "abcdefgh12345678"))
        seen = conn.execute("SELECT data_seen_sha256 FROM night_details WHERE forecast_date = '2019-02-13'").fetchone()
        served = dict(conn.execute("SELECT target_date, model_version FROM forecasts WHERE role = 'champion'"))
    rows = run(db, sql_of("Flow runs"), **FLOWS).query("status == 'ok'").set_index("day")
    assert rows.loc["2019-02-10", ["model", "dataset", "configuration", "commit"]].tolist() == [f"v{served['2019-02-10']}", "10101010 · to 2019-02-09", "ops.yaml · cccccccc", "a" * 7]
    assert rows.loc["2019-02-12", "dataset"] == "12121212 · to 2019-02-11"  # never a day the night did not know
    assert rows.loc["2019-02-13", "dataset"] == f"{seen[0][:8]} · to 2019-02-12"  # no version kept: the hash of the rows it knew
    assert rows.loc["2019-02-10", "model_link"].endswith(f"/versions/{served['2019-02-10']}?workflowType=machine_learning")
    assert rows.loc["2019-02-10", "configuration_link"].endswith("/#/experiments/6/runs/abcdefgh12345678/artifacts/config.yaml")
    assert rows.loc["2019-02-10", "run"] == "night …12345678" and rows.loc["2019-02-10", "run_link"].endswith("/#/experiments/6/runs/abcdefgh12345678?workflowType=machine_learning&startTimeLabel=ALL")
    failed = run(db, sql_of("Flow runs"), **FLOWS).iloc[0]
    assert failed[["model", "dataset", "configuration", "commit"]].tolist() == ["none"] + ["no forecast"] * 3  # it made no forecast
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM data_versions")
        conn.execute("UPDATE night_details SET data_seen_sha256 = NULL")
        conn.execute("UPDATE forecasts SET git_head = NULL, config_sha256 = NULL")
    rows = run(db, sql_of("Flow runs"), first="2019-02-01", last="2019-02-14").query("status == 'ok'")
    assert set(rows["dataset"]) == set(rows["configuration"]) == set(rows["commit"]) == {"not recorded"}


PLANNED = {"last_run_day": "2019-02-01", "challenger": "9", "shadow_start": "2019-02-02", "shadow_scores": [], "shadow_days": 14}


@pytest.mark.parametrize("change, shown", [
    ({}, "2019-02-16 · trial of v9 ends"),  # proposed for the night to come: as Shadow · progress says
    ({"last_run_day": "2019-02-02"}, "2019-02-16 · trial of v9 ends"), ({"last_run_day": "2019-02-05", "shadow_scores": [[1, 2]] * 3}, "2019-02-16 · trial of v9 ends"),
    ({"shadow_days": 28}, "2019-03-02 · trial of v9 ends"), ({"last_run_day": "2019-02-20", "shadow_scores": [[1, 2]] * 14}, "2019-02-21 · trial of v9 ends"),
    ({"shadow_days": None}, "trial of v9 ends"), ({"shadow_start": None}, "2019-02-15 · trial of v9 ends")])
def test_the_next_step_names_the_day_a_trial_ends(store, tmp_path, change, shown):
    for policy in ({"schedule_days": 90}, {"kind": "pool", "cadence_days": 90, "comparison_days": 28, "recheck_days": 28}):
        said = value(edited(store, tmp_path, automation_paused=None, policy=policy, **{**PLANNED, **change}), "Next step")
        assert said == shown if "kind" not in policy else said.startswith("refit ") and said.endswith(f" · {shown}")


def test_every_date_of_the_next_step_is_the_same_on_both_databases(store, tmp_path):
    """The expressions alone, so that a CASE around them hides no difference. Without a value both say nothing."""
    if not os.environ.get("BLOODCAST_TEST_POSTGRES"):
        pytest.skip("BLOODCAST_TEST_POSTGRES is not set")
    sys.path.insert(0, str(GRAFANA))
    import generate_operations as lite
    import operations_postgres as post

    pool = {"kind": "pool", "cadence_days": 90, "comparison_days": 28, "recheck_days": 28}
    cases = [{}, {"policy": None}, {"policy": {}}, {"last_run_day": None}, {"last_comparison": "2019-01-20"}, {"last_comparison": None}, {"shadow_days": None}, {"shadow_start": None},
             {"shadow_scores": None}, {"challenger": None}, {"shadow_days": 28}, {"policy": {**pool, "cadence_days": None}}, {"policy": {**pool, "comparison_days": None}}]
    for n, change in enumerate(cases):
        db = edited(store, tmp_path, **{"policy": pool, **PLANNED, **change})
        place = f"{os.environ['BLOODCAST_TEST_POSTGRES']}#next_{n}_{hashlib.sha256(Path(db).read_bytes()).hexdigest()[:12]}"
        if not database.exists(place):
            copy_to_postgres(Path(db), place)
        reader = Store(place, readonly=True)
        try:
            for name in ("NEXT_REFIT", "NEXT_COMPARISON", "TRIAL_ENDS"):
                with connect(db) as conn:
                    expected = conn.execute(f"SELECT {getattr(lite, name)} AS value").fetchone()["value"]
                assert reader.query(f"SELECT {getattr(post, name)} AS value")[0]["value"] == expected, (name, change)
            run(db, sql_of("Next step"))
        finally:
            reader.conn.close()


def test_a_night_on_aws_names_its_task_and_its_log(store, tmp_path, monkeypatch):
    """No Prefect there: the ECS task is what runs the night, and CloudWatch keeps its log."""
    import urllib.request

    from bloodcast import cloud

    about = {"Labels": {"com.amazonaws.ecs.task-arn": "arn:aws:ecs:x:1:task/bloodcast/0123456789abcdef"},
             "LogOptions": {"awslogs-group": "/ecs/bloodcast", "awslogs-region": "ap-southeast-1", "awslogs-stream": "nightly/nightly/0123456789abcdef"}}
    monkeypatch.setenv("ECS_CONTAINER_METADATA_URI_V4", "http://169.254.170.2/v4/x")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(about).encode()))
    for name, text in cloud._who_runs().items():
        monkeypatch.setenv(name, text)
    db = edited(store, tmp_path)
    night_finished(db, night_started(db, "2019-02-25", "prefect-inside-the-task"), None)
    row = run(db, sql_of("Flow runs"), prefect="", first="2019-02-25", last="2019-02-25").iloc[0]
    assert row["run"].startswith("attempt …")  # no scheduler named: the record of the night
    assert row["status_link"] == ("https://ap-southeast-1.console.aws.amazon.com/cloudwatch/home?region=ap-southeast-1#logsV2:log-groups/log-group/"
                               "$252Fecs$252Fbloodcast/log-events/nightly$252Fnightly$252F0123456789abcdef")

    def silent(*a, **k):
        raise OSError("no answer")

    monkeypatch.setattr(urllib.request, "urlopen", silent)
    assert cloud._who_runs() == {}  # the night goes on


# ---------------------------------------------------------------- the dashboard cannot write or read the wrong store

def test_every_query_reads_only_and_leaves_the_store_directory_untouched(store):
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in store.parent.iterdir()}
    queries = [p["targets"][0]["rawQueryText"] for p in OPS["panels"] + OPS["trial"]] + [a["target"]["rawQueryText"] for a in OPS["annotations"]["list"]]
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
    assert OPS["refresh"] == "__REFRESH__" and OPS["graphTooltip"] == 1
    assert OPS["time"] == {"from": "__TIME_FROM__", "to": "__TIME_TO__"}
    assert not re.search(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
                         (GRAFANA / "dashboards" / "operations.json").read_text(encoding="utf-8"), re.I)
    assert [a["name"] for a in OPS["annotations"]["list"] if not a["hide"]] == ["Blue · version changes", "Grey · discarded candidates"]
    assert all(a["enable"] for a in OPS["annotations"]["list"])


def test_the_image_pins_the_plugin_by_checksum_and_downloads_nothing_at_start():
    docker = (GRAFANA / "Dockerfile").read_text()
    assert "PLUGIN_VERSION=4.1.3" in docker and re.search(r"PLUGIN_SHA256=[0-9a-f]{64}", docker)
    assert 'sha256sum -c' in docker and re.search(r"^FROM grafana/grafana:12\.4\.\d+@sha256:[0-9a-f]{64}$", docker, re.M)
    assert "GF_PLUGINS_PREINSTALL_DISABLED=true" in docker  # Grafana downloads its default apps otherwise
    assert "GF_INSTALL_PLUGINS" not in docker and "grafana-cli" not in docker


# ---------------------------------------------------------------- empty and young stores

def all_queries():
    return ([p["targets"][0]["rawQueryText"] for p in OPS["panels"] + OPS["trial"]] + [a["target"]["rawQueryText"] for a in OPS["annotations"]["list"]]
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
    assert value(empty, "Pipeline") == "no night yet" and value(empty, CHAMPION) is None
    assert value(empty, "Shadow active") == "not recorded" and value(empty, "Model changes") == "automatic" and value(empty, "Next step") == "—"
    assert run(empty, sql_of("Forecast quality alerts (not job failures)"))["alert"].tolist() == ["Nothing recorded"] and run(empty, sql_of("Decisions")).empty


def test_a_store_made_before_the_policy_recorded_its_windows_still_draws_the_window(store, tmp_path):
    old = edited(store, tmp_path)
    with sqlite3.connect(old) as conn:
        conn.execute("UPDATE state SET value = json_remove(value, '$.window_days', '$.psi_window_days', '$.psi_warning', '$.psi_critical') WHERE key = 'policy'")
    assert run(old, next(v for v in OPS["templating"]["list"] if v["name"] == "window")["query"]).iloc[0, 0] == f"{WINDOW} nights"  # counted from the stored rows
    assert "days of demand" == run(old, next(v for v in OPS["templating"]["list"] if v["name"] == "psi_window")["query"]).iloc[0, 0]
    got = run(old, sql_of("Nights outside the range, in the last ${window} at each date"))
    assert got["above"].notna().sum() == len(got) - (WINDOW - 1)
    assert got["limit above"].iloc[0] == 3 and run(old, sql_of("Shift of demand (PSI), last ${psi_window} at each date"))["warning"].isna().all()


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
    for board in (dash, _load("operations-dev.json")):
        ranges = board["timepicker"]["quick_ranges"]
        assert [r["display"] for r in ranges] == ["Whole period", "Last 90 days", "Last 28 days", "Last 7 days", "Last day"]
        assert {r["to"] for r in ranges} == {board["time"]["to"]}
        assert [(pd.Timestamp(r["to"]) - pd.Timestamp(r["from"])).days + 1 for r in ranges] == [365, 90, 28, 7, 1]
    assert "https://mlflow.example/#/models/" in text and '"title": "MLflow"' in text and not re.search(r"__(MLFLOW_URL|TIME_FROM|TIME_TO)__", text)


def test_start_up_without_settings_shows_the_last_year_and_plain_text_versions(tmp_path):
    dash, text = render(tmp_path, BLOODCAST_PERIOD_START="not a date", BLOODCAST_MLFLOW_URL="javascript:alert(1)")
    assert dash["time"] == {"from": "now-1y", "to": "now"} and dash["refresh"] == "10s"
    assert render(tmp_path / "done", BLOODCAST_DASHBOARD_REFRESH="off")[0]["refresh"] == ""
    assert '"title": "MLflow"' not in text and "__MLFLOW_URL__" not in text and "alert(1)" not in text
    assert any(p["title"] == "Decisions" for p in dash["panels"])


def test_start_up_takes_the_prefect_address_from_the_environment_and_drops_the_link_without_one(tmp_path):
    dash, text = render(tmp_path, BLOODCAST_PREFECT_URL="https://prefect.example/")
    assert "https://prefect.example/runs/flow-run/" in text and not re.search(r"__PREFECT_URL__", text)
    assert text.count('"title": "Log"') == 1
    dash, text = render(tmp_path / "b", BLOODCAST_PREFECT_URL="javascript:alert(1)")
    assert '"title": "Log"' not in text and "__PREFECT_URL__" not in text and "alert(1)" not in text
    assert '"title": "MLflow"' not in text  # the MLflow switch is independent of this one
    dash, text = render(tmp_path / "c", BLOODCAST_MLFLOW_URL="https://mlflow.example/")
    assert '"title": "MLflow"' in text and '"title": "Log"' not in text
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
    assert colours["limit above"] == "orange" and colours["limit below"] == "yellow" and colours["critical"] == "red"
    severity = next(o for o in next(p for p in OPS["panels"] if p["title"] == "Forecast quality alerts (not job failures)")["fieldConfig"]["overrides"] if o["matcher"]["options"] == "severity" and len(o["properties"]) > 1)["properties"]
    assert {"critical": "red", "warning": "orange"} == {k: v["color"] for k, v in severity[1]["value"][0]["options"].items()}


# ---------------------------------------------------------------- forecast page

def test_page_has_no_tab_bar_and_no_operations_section():
    from streamlit.testing.v1 import AppTest

    def page():
        from bloodcast import dashboard
        dashboard._render_dashboard_body("prod", {"state": {}, "latest": None})

    assert not AppTest.from_function(page).run().tabs


def test_product_page_has_no_replay_or_environment_wording():
    src = (ROOT / "src" / "bloodcast" / "dashboard.py").read_text(encoding="utf-8")
    src = re.sub(r'^"""(.*?)"""', "", src, flags=re.S)
    ui = "\n".join(re.findall(r'"([^"\n]*)"', src))
    assert not re.search(r"\b(demo|replay|Prod|Dev|Phát lại)\b", ui)
    assert "Vận hành" not in ui and "Grafana" not in ui and "Zenodo" not in ui


def test_nothing_of_the_old_operations_tab_is_left():
    for name in ("dashboard.py", "api.py", "replay_player.py"):
        text = (ROOT / "src" / "bloodcast" / name).read_text(encoding="utf-8")
        assert not re.search(r"_trends|NIGHT_RUNS|operator_view|TAB_OPS|_trend_section", text), name
    assert not (ROOT / "src" / "bloodcast" / "operator_view.py").exists()


def test_toolbar_is_hidden_for_viewers():
    config = ROOT / ".streamlit" / "config.toml"
    assert 'toolbarMode = "minimal"' in config.read_text()


def test_monthly_table_is_collapsed_by_default():
    """The monthly details should not load until requested."""
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string("""
from bloodcast.dashboard import _render_dashboard_body
_render_dashboard_body("prod", {"state": {"run_mode": "demo"}, "latest": {"target_date": "2019-03-02", "forecast": 30, "lower": 20, "upper": 40}, "monitoring": [], "alerts": []})
""").run(timeout=60)
    assert not app.exception
    blocks = []

    def walk(node):
        for child in getattr(node, "children", {}).values():
            blocks.append(child.type)
            walk(child)

    walk(app.main)
    assert blocks.count("html") == 1 and set(blocks) <= {"subheader", "caption", "html", "markdown", "expander", "flex_container", "bidi_component"}
    assert "Xem theo tháng" in [e.label for e in app.expander]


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
        "model_events.csv", "night_runs.csv", "night_details.csv", "data_versions.csv", "state.json", "manifest.json",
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

@pytest.mark.parametrize("critical", [1.41, 1.5, None])
def test_pinball_has_no_warning_when_only_critical_can_fire(store, tmp_path, critical):
    db = edited(store, tmp_path, reference_score=4, rule_thresholds={"score_ratio_warning": 1.5, "score_ratio_critical": critical})
    got = run(db, sql_of("Pinball loss, last ${window} at each date"))
    assert got["warning"].isna().all()
    assert got["critical"].iloc[0] == pytest.approx(4 * (critical or 1.5))


def test_run_history_and_explanations():
    panels = {p["title"]: p for p in OPS["panels"]}
    alerts, runs = (panels[k]["gridPos"] for k in ("Forecast quality alerts (not job failures)", "Flow runs"))
    for title, panel in panels.items():  # a bare "28d" was read as a period
        assert not re.search(r"\$\{(psi_)?window\}(?! at each date)", title), title
    assert alerts["y"] + alerts["h"] == runs["y"] < panels["Average error, last ${window} at each date"]["gridPos"]["y"]
    for title, text in [("Forecast quality alerts (not job failures)", "before it became critical"), ("Decisions", "${note_check}"),
                        ("Pinball loss, last ${window} at each date", "both ends of the range"), ("Inside the range, last ${window} at each date", "before the adjustment"),
                        ("Shift of demand (PSI), last ${psi_window} at each date", "bigger shift")]:
        assert text in panels[title]["description"]
