"""Independent replay of a short, synthetic history with three forecast periods."""

import copy
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from test_config_driven import NEW, USED, WATCH, demand
from test_policies import empty_mlflow, make  # noqa: F401
from test_verify_pool import MODELS, changed, check, details, verify

from bloodcast import flows
from bloodcast.models import finetuned, make_model, quantile_model_spec
from bloodcast.ops import received
from bloodcast.ops.store import Store, export_zip
from bloodcast.pipeline import _git_head


@pytest.fixture
def history(make, monkeypatch, tmp_path):  # noqa: F811
    # Exercise the real load and night functions without starting a Prefect server for every test run.
    monkeypatch.setattr(flows, "_load", flows._load.fn)
    monkeypatch.setattr(flows, "night", flows.night.fn)
    monkeypatch.setattr(flows, "get_run_logger", lambda: logging.getLogger("test"))
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **_: None)
    monkeypatch.setattr(received, "add_version", lambda home, path, sha, cache=None: {"dvc_md5": sha[:32], "size": 1, "sha256": sha, "file": "f"})
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", _git_head() or "a" * 40)
    monkeypatch.setattr("bloodcast.pipeline._git", lambda *args: None)
    # Leave 180 days to learn from even at the first 30-day comparison.
    shift, nights = 133, 40
    config = Path(make.config("pool", nights, y=demand(shift + nights, busy_from=shift + 10),
                              models=copy.deepcopy(USED), cadence_days=34))
    ops = yaml.safe_load(config.read_text())
    del ops["model"]
    for block in ("simulation", "initial_validation"):
        for key in ("start", "end"):
            ops[block][key] = str((pd.Timestamp(ops[block][key]) + pd.Timedelta(days=shift)).date())
    ops["daily_feed"] = True
    ops["policy"].update(NEW, training_window=120)
    ops["policy"]["models"]["lightgbm"]["params"]["min_child_samples"] = 2
    ops["horizons"] = {"week": {"days": 7, "model": "auto"}, "month": {"days": 30, "model": "auto"}}
    ops["horizon_rules"] = WATCH
    config.write_text(yaml.safe_dump(ops, sort_keys=False))
    pipeline = Path(ops["pipeline_config"])
    pipe = yaml.safe_load(pipeline.read_text())
    pipe["features"]["weekday_indicators"] = True
    pipeline.write_text(yaml.safe_dump(pipe))
    flows.bootstrap_flow.fn(str(config))
    for _ in range(nights):
        flows.nightly_flow.fn(str(config), "replay")
    export = tmp_path / "export.zip"
    export.write_bytes(export_zip(config.parent / "t.db"))
    return export, config, config.parent / "data.csv"


def test_configured_history(history, monkeypatch, capsys, tmp_path):
    data, state, *_ = verify.read_export(history[0])
    events = data["model_events"]
    assert {"feature_change", "update_refused", "comparison"} <= set(events.event)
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

    for table, edit, index in (
        ("model_events", details("feature_change", group="weather"), 20),
        ("model_events", details("update_refused", why="too late"), 21),
        ("model_events", details("train", new_loss=100), 21),
        ("model_events", details("comparison", compared_on="raw"), 8),
        ("night_details", outlook, 22),
    ):
        status, told = check(changed(history, tmp_path, table, edit), monkeypatch, capsys)
        assert status == 1 and told[verify.CHECKS[index]][0] == "FAIL", told

    # Edit the disposable synthetic store, so even the altered export has authentic manifest hashes.
    week = state["horizons_in_use"]["week"]
    accepted = next(d for d in week["decisions"] if d["event"] == "updated")
    assert accepted["new_loss"] < accepted["loss_in_use"]
    db, altered = history[1].parent / "t.db", tmp_path / "altered.zip"
    for row, key, value, index, args in (
        (state["starting_models"]["month"], "model", "unknown", 19, []),
        (accepted, "new_loss", 100, 23, ["--refit"]),
        (week["issued"][-1], "raw", [1, 2, 3], 23, ["--refit"]),
    ):
        before, row[key] = row[key], value
        store = Store(db)
        store.set_state({k: state[k] for k in ("starting_models", "horizons_in_use")})
        store.commit()
        store.close()
        altered.write_bytes(export_zip(db))
        status, told = check((altered, *history[1:]), monkeypatch, capsys, *args)
        assert status == 1 and told[verify.CHECKS[index]][0] == "FAIL", told
        row[key] = before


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
