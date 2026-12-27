"""Rollback and pause: the two manual controls an operator has over model changes."""

import json
import sys

import pandas as pd
import pytest

from bloodcast import flows
from bloodcast.ops.controls import pause, resume, rollback
from bloodcast.ops.daily import bootstrap, catch_up, load_context, propose_challenger, run_day

from test_daily import ops_config  # noqa: F401  (pytest fixture)

CANDIDATE = {
    "kind": "gradient_boosting",
    "status": "approved",
    "params": {"max_iter": 20, "random_state": 0},
    "columns": ["lag_1", "lag_7"],
}


def _events(ctx, name):
    rows = ctx.store.query(
        "SELECT date, model_version, details FROM model_events WHERE event=? ORDER BY rowid", (name,)
    )
    return [{**row, "details": json.loads(row["details"])} for row in rows]


def _run_tags(ctx, version):
    run_id = ctx.registry.client.get_model_version(ctx.registry.name, version).run_id
    return ctx.registry.client.get_run(run_id).data.tags


@pytest.fixture
def promoted(ops_config):  # noqa: F811
    """Version 2, a different feature set, has just replaced version 1."""
    cfg, tmp = ops_config
    ctx = load_context(cfg, store_path=tmp / "c.db")
    bootstrap(ctx, "2019-01-01")
    catch_up(ctx, "2019-01-05")
    assert propose_challenger(ctx, CANDIDATE)["passed"]
    ctx.store.set_state({"shadow_scores": [[5.0, 1.0]] * 7})
    ctx.store.commit()
    run_day(ctx, "2019-01-06")
    assert ctx.store.get_state()["champion"] == "2"
    catch_up(ctx, "2019-01-10")
    yield ctx
    ctx.store.conn.close()


def test_rollback_restores_the_previous_model_and_its_settings(promoted):
    ctx = promoted
    result = rollback(ctx, reason="forecasts too low", operator="Lan")
    state = ctx.store.get_state()

    assert result["restored"] == state["champion"] == "1"
    assert result["replaced"] == "2"
    assert state["champion_spec"] == ctx.ops["model"]
    assert state["champion_trained_until"] == "2019-01-01"
    assert ctx.registry.version_of("champion") == "1"
    # Calibration belongs to version 1: its misses on every observed day since training.
    days = pd.date_range("2019-01-01", "2019-01-09")
    raw = ctx.registry.predict("1", ctx.frame.loc[days])
    y = ctx.total.loc[days].to_numpy()
    expected = [max(low - actual, actual - high) for (low, _, high), actual in zip(raw, y)]
    assert state["cal_scores"] == pytest.approx(expected)

    event = _events(ctx, "rollback")[0]
    assert (event["model_version"], event["details"]["replaced"]) == ("1", "2")
    assert (event["details"]["reason"], event["details"]["operator"]) == ("forecasts too low", "Lan")
    assert _run_tags(ctx, "2")["outcome"] == "replaced"
    assert _run_tags(ctx, "1")["outcome"] == "in service"


def test_night_after_rollback_uses_restored_model_without_mixing_calibration(promoted):
    ctx = promoted
    rollback(ctx, reason="bad", operator="Lan")
    before = ctx.store.get_state()["cal_scores"]
    run_day(ctx, "2019-01-11")
    latest = ctx.store.query("SELECT model_version FROM forecasts WHERE target_date='2019-01-11'")
    assert latest == [{"model_version": "1"}]
    # 10 January was forecast by version 2, so it must not calibrate version 1.
    assert ctx.store.get_state()["cal_scores"] == before
    assert ctx.store.query("SELECT model_version FROM monitoring WHERE date='2019-01-10'") == [
        {"model_version": "2"}
    ]


def test_rollback_stops_a_running_shadow(promoted):
    ctx = promoted
    assert propose_challenger(ctx, CANDIDATE)["passed"]
    run_day(ctx, "2019-01-11")
    run_day(ctx, "2019-01-12")
    rollback(ctx, reason="bad", operator="Lan")
    state = ctx.store.get_state()
    assert state["challenger"] is None and state["shadow_scores"] == []
    assert ctx.registry.version_of("challenger") is None
    aborted = _events(ctx, "shadow_abort")[0]
    assert (aborted["model_version"], aborted["details"]["shadow_days"]) == ("3", 1)
    tags = _run_tags(ctx, "3")
    assert tags["outcome"] == "rejected"
    run = ctx.registry.client.get_run(state["decision_runs"][tags["decision_id"]]["run"])
    assert run.data.tags["outcome"] == "stopped on 2019-01-13" and "shadow_abort" in run.data.tags["steps"]
    run_day(ctx, "2019-01-13")  # The old challenger forecast must not break the next night.


def test_rollback_pauses_automatic_changes_until_resumed(promoted):
    ctx = promoted
    rollback(ctx, reason="bad", operator="Lan")
    catch_up(ctx, "2019-02-05")  # Scheduled retraining was due on 21 January.
    assert ctx.store.get_state()["champion"] == "1"
    assert _events(ctx, "gate_pass")[1:] == [] and _events(ctx, "gate_fail") == []
    resume(ctx, operator="Lan")
    run_day(ctx, "2019-02-06")
    assert len(_events(ctx, "gate_pass") + _events(ctx, "gate_fail")) == 2
    assert [e["details"]["operator"] for e in _events(ctx, "resume")] == ["Lan"]


def test_pause_keeps_shadow_evidence_but_defers_the_decision(promoted):
    ctx = promoted
    assert propose_challenger(ctx, CANDIDATE)["passed"]
    pause(ctx, reason="holiday", operator="Lan")
    catch_up(ctx, "2019-01-20")
    state = ctx.store.get_state()
    assert state["challenger"] == "3" and len(state["shadow_scores"]) == 9
    assert ctx.store.query("SELECT COUNT(*) n FROM forecasts WHERE role='challenger'")[0]["n"] == 10
    resume(ctx, operator="Lan")
    run_day(ctx, "2019-01-21")
    assert ctx.store.get_state()["challenger"] != "3"


def test_controls_reject_impossible_requests_without_changes(ops_config):  # noqa: F811
    cfg, tmp = ops_config
    ctx = load_context(cfg, store_path=tmp / "c.db")
    with pytest.raises(RuntimeError, match="bootstrap"):
        pause(ctx, reason="x", operator="Lan")
    bootstrap(ctx, "2019-01-01")
    before = ctx.store.query("SELECT * FROM model_events"), ctx.store.get_state()
    with pytest.raises(ValueError, match="phiên bản trước"):
        rollback(ctx, reason="x", operator="Lan")
    with pytest.raises(ValueError, match="lý do"):
        pause(ctx, reason=" ", operator="Lan")
    with pytest.raises(ValueError, match="không tạm dừng"):
        resume(ctx, operator="Lan")
    assert (ctx.store.query("SELECT * FROM model_events"), ctx.store.get_state()) == before
    assert not ctx.store.conn.in_transaction
    ctx.store.conn.close()


def test_failed_model_load_leaves_the_current_champion(promoted, monkeypatch):
    ctx = promoted

    def missing(*args):
        raise OSError("artifact missing")

    monkeypatch.setattr(ctx.registry, "predict", missing)
    with pytest.raises(OSError, match="artifact missing"):
        rollback(ctx, reason="bad", operator="Lan")
    assert ctx.store.get_state()["champion"] == "2"
    assert _events(ctx, "rollback") == []


def test_command_line_rollback(ops_config, monkeypatch):  # noqa: F811
    called = {}
    monkeypatch.setattr(flows, "rollback_flow", lambda **kwargs: called.update(kwargs))
    monkeypatch.setattr(sys, "argv", ["flows", "rollback", "--config", "x.yaml", "--reason", "bad", "--by", "Lan"])
    flows.main()
    assert called == {"config": "x.yaml", "reason": "bad", "operator": "Lan"}


def test_control_flow_updates_the_store(ops_config, monkeypatch):  # noqa: F811
    cfg, tmp = ops_config
    ctx = load_context(cfg)
    bootstrap(ctx, "2019-01-01")
    ctx.store.close()
    monkeypatch.setattr(flows, "get_run_logger", lambda: __import__("logging").getLogger("t"))
    monkeypatch.setattr(flows, "_load", load_context)
    flows.pause_flow.fn(cfg, reason="holiday", operator="Lan")
    ctx = load_context(cfg)
    assert ctx.store.get_state()["automation_paused"]["reason"] == "holiday"
    ctx.store.close()
    flows.resume_flow.fn(cfg, operator="Lan")
    ctx = load_context(cfg)
    assert ctx.store.get_state()["automation_paused"] is None
    ctx.store.close()


def test_operations_default_to_the_development_year(monkeypatch):
    """The 2019 holdout must be requested by name, never by omitting --config."""
    import inspect

    import yaml

    from bloodcast import flows

    seen = {}
    monkeypatch.setattr(flows, "nightly_flow", lambda **kwargs: seen.update(kwargs))
    monkeypatch.setattr(sys, "argv", ["flows", "night"])
    flows.main()
    defaults = {seen["config"]} | {
        inspect.signature(f.fn).parameters["config"].default
        for f in (flows.bootstrap_flow, flows.retention_flow)
    }
    # A candidate has no default configuration at all.
    assert inspect.signature(flows.challenger_flow.fn).parameters["config"].default is inspect.Parameter.empty
    for path in defaults:
        with open(path, encoding="utf-8") as stream:
            assert yaml.safe_load(stream)["simulation"]["end"] == "2018-12-31"
