"""Independent replay of a short, synthetic history with three forecast periods."""

import copy
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from test_config_driven import NEW, NUMBERS, USED, demand
from test_policies import day, empty_mlflow, make  # noqa: F401
from test_verify_pool import MODELS, changed, check, details, verify

from bloodcast import flows
from bloodcast.models import finetuned, make_model, quantile_model_spec
from bloodcast.ops import received
from bloodcast.ops.store import Store, export_zip
from bloodcast.pipeline import _git_head


@pytest.fixture
def history(make, monkeypatch, tmp_path, request):  # noqa: F811
    # Exercise the real load and night functions without starting a Prefect server for every test run.
    monkeypatch.setattr(flows, "_load", flows._load.fn)
    monkeypatch.setattr(flows, "night", flows.night.fn)
    monkeypatch.setattr(flows, "get_run_logger", lambda: logging.getLogger("test"))
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **_: None)
    monkeypatch.setattr(received, "add_version", lambda home, path, sha, cache=None: {"dvc_md5": sha[:32], "size": 1, "sha256": sha, "file": "f"})
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", _git_head() or "a" * 40)
    monkeypatch.setattr("bloodcast.pipeline._git", lambda *args: None)
    # Leave 180 days to learn from even at the first 30-day comparison.
    level = getattr(request, "param", "C")
    memory = 120
    if level in ("once", "both"):
        memory = {"any_of": ["all", 365], "changes_after": "never" if level == "once" else 30}
        level = "C"
    public = level == "public"
    if public:
        level = "S2"
    shift, nights = 133, {"C": 48, "B": 18}.get(level, 3)
    y = demand(shift + nights, busy_from=shift + 10)
    # The weekly pattern changes and then returns just before a deferred calendar gate.
    y.loc[day(shift + 33):] = demand(shift + nights).loc[day(shift + 33):]
    config = Path(make.config("pool", nights, y=y,
                              models=copy.deepcopy(USED), cadence_days=17 if level == "B" else 34))
    ops = yaml.safe_load(config.read_text())
    del ops["model"]
    for block in ("simulation", "initial_validation"):
        for key in ("start", "end"):
            ops[block][key] = str((pd.Timestamp(ops[block][key]) + pd.Timedelta(days=shift)).date())
    ops["daily_feed"] = True
    ops["policy"].update(NEW, level=level, training_window=memory)
    for key in ("kind", *NUMBERS):
        del ops["policy"][key]
    ops["monitoring"]["rules"]["score_ratio_critical"] = "validation_max"
    ops["policy"]["models"]["lightgbm"]["params"]["min_child_samples"] = 2
    ops["horizons"] = {"week": {"days": 7, "model": "auto"}, "month": {"days": 30, "model": "auto"}}
    pipeline = Path(ops["pipeline_config"])
    pipe = yaml.safe_load(pipeline.read_text())
    pipe["features"]["weekday_indicators"] = True
    if public:
        ops["target_series"] = "trips"
        pipe["source"].update(name="public_totals", column="trips", published_at="https://example.org/trips")
        y = y / 1.3  # non-binary fractions expose rolling sums started after the lag rows
        y.loc[day(shift)] = 0
        y.loc[day(shift + 1)] = 3.625
        y.rename("trips").to_csv(pipe["source"]["path"], index_label="date")
    config.write_text(yaml.safe_dump(ops, sort_keys=False))
    pipeline.write_text(yaml.safe_dump(pipe))
    flows.bootstrap_flow.fn(str(config))
    if public:
        from run_levels import in_one_session

        in_one_session(str(config), ops["simulation"]["end"], [])
    else:
        for _ in range(nights):
            flows.nightly_flow.fn(str(config), "replay")
    export = tmp_path / "export.zip"
    export.write_bytes(export_zip(config.parent / "t.db"))
    return export, config, config.parent / "data.csv"


@pytest.mark.parametrize("history", ["A", "S1", "S2", "B"], indirect=True)
def test_lower_levels(history, monkeypatch, capsys):
    status, told = check(history, monkeypatch, capsys, "--refit")
    assert {k: v for k, v in told.items() if v[0] == "FAIL"} == {}
    assert status == 3 and [k for k, v in told.items() if v[0] == "SKIP"] == [verify.CHECKS[16]]


@pytest.mark.parametrize("history", ["public"], indirect=True)
def test_public_totals_in_one_session(history, monkeypatch, capsys, tmp_path):
    status, told = check(history, monkeypatch, capsys, "--refit")
    assert status == 3, told
    skipped = {k: reason for k, (result, reason) in told.items() if result == "SKIP"}
    assert set(skipped) == set(verify.CHECKS[16:18]) and all("--light" in reason for reason in skipped.values())

    altered = changed(history, tmp_path, "model_events", lambda f: f[f.event != "value_confirmed"])
    status, told = check(altered, monkeypatch, capsys, "--refit")
    assert status == 1 and told[verify.CHECKS[11]][0] == "FAIL", told

    # One recorded attempt rules out --light, even when other evidence is absent.
    def partial(frame):
        frame.loc[0, ["forecast_date", "status"]] = [str(day(133).date()), "success"]
        return frame

    altered = changed(history, tmp_path, "night_runs", partial)
    status, told = check(altered, monkeypatch, capsys)
    assert status == 1 and all(told[k][0] == "FAIL" for k in verify.CHECKS[16:18]), told


def test_configured_history(history, monkeypatch, capsys, tmp_path):
    data, state, *_ = verify.read_export(history[0])
    events = data["model_events"]
    assert {"signal", "update_refused", "comparison", "proposal", "reject"} <= set(events.event)
    assert any(json.loads(d).get("replaced") for d in events[events.event == "train"].details)
    assert set(state["horizons_in_use"]) == {"week", "month"}
    uri = yaml.safe_load(history[1].read_text())["mlflow_tracking_uri"]
    status, told = check(history, monkeypatch, capsys, "--refit", "--mlflow-uri", uri)
    assert {k: v for k, v in told.items() if v[0] == "FAIL"} == {}
    assert status == 0 and {v[0] for v in told.values()} == {"PASS"}

    def outlook(frame):
        plan = json.loads(frame.loc[0, "outlook"])
        plan["periods"]["7"]["total"] += 1
        frame = frame.copy()
        frame.loc[0, "outlook"] = json.dumps(plan)
        return frame

    def update(frame):
        row = frame.index[(frame.event == "train") & frame.details.str.contains("replaced")][0]
        frame = frame.copy()
        frame.loc[row, "details"] = json.dumps({**json.loads(frame.loc[row, "details"]), "holdout_days": 1})
        return frame

    def failed_step(frame):
        # A failure cannot coexist with the update from the rolled-back step.
        row = frame.index[frame.event == "signal"][0]
        frame = frame.copy()
        frame.loc[row, ["event", "details"]] = ["life_cycle_failed", json.dumps({"step": "act", "fault": "RuntimeError"})]
        return frame

    for table, edit, index in (
        ("model_events", failed_step, 8),
        ("model_events", details("signal", signals=["weather"]), 20),
        ("model_events", details("update_refused", why="too late"), 21),
        ("model_events", update, 21),
        ("model_events", details("comparison", compared_on="raw"), 8),
        ("model_events", details("comparison", opened_by="calendar"), 8),
        ("model_events", details("proposal", replaces="99"), 9),
        ("model_events", details("reject", challenger_pinball=0), 10),
        ("night_details", outlook, 22),
    ):
        status, told = check(changed(history, tmp_path, table, edit), monkeypatch, capsys)
        assert status == 1 and told[verify.CHECKS[index]][0] == "FAIL", told

    # Edit the disposable synthetic store, so even the altered export has authentic manifest hashes.
    week = state["horizons_in_use"]["week"]
    month = state["horizons_in_use"]["month"]
    assert month["trial"] and any(d["event"] == "comparison" for d in month["decisions"])
    assert "error_too_high" in set(data["alerts"].rule)
    refused = next(d for d in week["decisions"] if d["event"] == "update_refused")
    assert refused["new_loss"] >= refused["loss_in_use"]
    db, altered = history[1].parent / "t.db", tmp_path / "altered.zip"
    for row, key, value, index, args in (
        (state["starting_models"]["month"], "model", "unknown", 19, []),
        (state["life"]["looks"][-1], "open", ["weather"], 20, []),
        (state["life"]["now"], "again", "2099-01-01", 20, []),
        (state, "error_limit", 1.0, 15, ["--refit"]),
        (refused, "new_loss", 100, 23, ["--refit"]),
        (next(d for d in week["decisions"] if d["event"] == "reject"), "periods", 2, 23, ["--refit"]),
        (next(d for d in month["decisions"] if d["event"] == "comparison"), "opened_by", "still_wrong", 23, ["--refit"]),
        (week["issued"][-1], "raw", [1, 2, 3], 23, ["--refit"]),
    ):
        before, row[key] = row[key], value
        store = Store(db)
        store.set_state({k: state[k] for k in ("starting_models", "horizons_in_use", "life", "error_limit")})
        store.commit()
        store.close()
        altered.write_bytes(export_zip(db))
        status, told = check((altered, *history[1:]), monkeypatch, capsys, *args)
        assert status == 1 and told[verify.CHECKS[index]][0] == "FAIL", told
        row[key] = before


@pytest.mark.parametrize("history", ["once", "both"], indirect=True)
def test_chosen_memory(history, monkeypatch, capsys, tmp_path):
    status, told = check(history, monkeypatch, capsys, "--refit")
    assert status == 3 and not any(v[0] == "FAIL" for v in told.values()), told
    # Less than a year of data, so both memories tie and there is no evidence to switch.
    data, state, *_ = verify.read_export(history[0])
    events = data["model_events"]
    assert state["starting_models"]["day"]["learns_from"] == "all"

    def tamper(event, key, value, index):
        def edit(frame):
            frame = frame.copy()
            row = frame.index[frame.event == event][0]
            record = json.loads(frame.loc[row, "details"])
            record[key] = value
            frame.loc[row, "details"] = json.dumps(record)
            return frame

        status, told = check(changed(history, tmp_path, "model_events", edit), monkeypatch, capsys, "--refit")
        assert status == 1 and told[verify.CHECKS[index]][0] == "FAIL", told

    tamper("train", "learns_from", 365, 19)
    if state["policy"]["training_window"]["changes_after"] != "never":
        refusal = json.loads(events[events.event == "update_refused"].iloc[0].details)
        assert refusal["memories"][0]["loss"] == refusal["memories"][1]["loss"]
        tamper("update_refused", "chosen", {"update": "fitted again", "learns_from": 365}, 21)
        tried = json.loads(events[events.event == "comparison"].iloc[0].details)["tried"]
        tried[-1]["loss"] += 1
        tamper("comparison", "tried", tried, 8)


@pytest.mark.parametrize("name", ["hist_gbdt", "lightgbm", "xgboost"])
def test_tree_updates_match_after_two_stages(name):
    rng, q = np.random.default_rng(3), [0.1, 0.5, 0.9]
    rows = pd.DataFrame({"x": rng.normal(size=240), "level": 50.0})
    rows["y"] = 50 + 5 * rows.x + rng.normal(size=len(rows))
    spec = dict(MODELS[name], columns=["x"], target_anchor="level")
    if name == "lightgbm":
        spec["params"] = {**spec["params"], "min_child_samples": 2}
    real = make_model(quantile_model_spec(spec, q)).fit(rows[:120])
    refit = verify.Refit(None, {"features": {}}, [], {"quantiles": q}, set())
    independent = refit.fit(spec, rows[:120])
    assert finetuned(real, rows[:1], 3) is verify.more_trees(spec, independent, rows[:1], 3, q) is None
    for new in (rows[120:180], rows[180:]):
        real = finetuned(real, new, 3)
        independent = verify.more_trees(spec, independent, new, 3, q)
        assert independent is not None and real is not None
        np.testing.assert_allclose(refit.predict(independent, rows), real.predict(rows), rtol=verify.REFIT_TOL)
