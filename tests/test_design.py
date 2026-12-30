"""A history that another design made: the nights refuse it before anything is written, the pages go on showing it, and a new history
takes its place. SQLite here; the same on PostgreSQL, with `load`, is in tests/test_postgres_store.py. Synthetic data only."""

import contextlib
import hashlib
import json
import logging
import sqlite3
from pathlib import Path

import mlflow
import pytest
import yaml
from fastapi.testclient import TestClient
from test_policies import FIRST, POOL, START, day, demand, empty_mlflow, make  # noqa: F401  (fixtures)

from bloodcast import api, flows
from bloodcast.ops import controls, design, entry, policies, received
from bloodcast.ops.daily import load_context
from bloodcast.ops.store import Store

ROOT = Path(__file__).resolve().parents[1]
OLD = {"schedule_days": 30, "min_days_between": 7, "trigger_rules": ["error_too_high"], "gate": {"days": 14, "refit_days": 7, "tolerance": 0.05}, "shadow_days": 7}
USUAL = {"score_ratio_warning": 1.5, "coverage_drop": 0.15, "psi_warning": 0.1, "psi_critical": 0.25}
PSI = {"psi_window_days": 28, "psi_bins": 5, "psi_reference_days": 90, "psi_every_days": 7}


@pytest.fixture
def flow(monkeypatch):
    monkeypatch.setattr(flows, "get_run_logger", lambda: logging.getLogger("test"))
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **_: None)
    monkeypatch.setattr(received, "add_version", lambda home, path, sha256, cache=None: {"dvc_md5": sha256[:32], "size": 1, "sha256": sha256, "file": "f"})
    for name in ("BLOODCAST_RELEASE_NOTE", "BLOODCAST_STORE_DIR", "BLOODCAST_STORE_URL", "MLFLOW_TRACKING_URI"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40)


def everything(folder: Path) -> dict:
    """What the store, its data folder and MLflow hold, by content: opening a database may touch its file."""
    found = {}
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        if path.suffix == ".db":
            with contextlib.closing(sqlite3.connect(path)) as con:
                found[str(path)] = hashlib.sha256("\n".join(con.iterdump()).encode()).hexdigest()
        elif path.name != "night.lock":
            found[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def test_what_sets_two_designs_apart():
    ops = yaml.safe_load((ROOT / "configs/public/ops_zenodo_prod2019.yaml").read_text(encoding="utf-8"))
    same = {"policy": {**ops["policy"], "trigger_rules": ["upper_misses"]}, "registered_model": "platelet-demand"}
    assert design.differences(same, ops) == design.differences({}, ops) == design.differences({"ops_start": "2019-01-01"}, ops) == []
    assert design.differences({**same, "policy": {**same["policy"], "cadence_days": 30}}, ops) == []  # another number is a release, not a design
    before = {"policy": {"schedule_days": 90, "trigger_rules": ["upper_misses"]}, "registered_model": "platelet_total_forecast_prod2019"}
    kind, name = design.differences(before, ops)
    tuned = {**ops, "policy": {**ops["policy"], "finetune": {"lightgbm": 10}}}
    assert "fine-tunes no model, the configuration lightgbm" in design.differences(same, tuned)[0]
    assert "one kind of model" in kind and "'pool' with 7 kinds of model (ridge, lasso," in kind and "platelet_total_forecast_prod2019" in name
    fewer = {**same["policy"], "models": {k: v for k, v in ops["policy"]["models"].items() if k != "xgboost"}}
    assert "with 6 kinds" in design.differences({**same, "policy": fewer}, ops)[0]
    assert design.differences(same, {**ops, "policy": None, "registered_model": "platelet-demand"})


@pytest.fixture
def old_store(make, flow):  # noqa: F811
    """Three nights of the usual loop, then the configuration of a pool of models over the same store and MLflow."""
    path = Path(make.config("pool", 9, name="t"))
    new = {**yaml.safe_load(path.read_text()), "daily_feed": True}
    old = {k: v for k, v in new.items() if k != "policy"} | {"retraining": OLD, "monitoring": {"window_days": 10, **PSI, "rules": USUAL}, "registered_model": "older-name"}
    path.write_text(yaml.safe_dump(old, sort_keys=False))
    flows.bootstrap_flow.fn(str(path))
    for _ in range(3):
        flows.nightly_flow.fn(str(path), "replay")
    path.write_text(yaml.safe_dump(new, sort_keys=False))
    return path


def test_an_old_store_is_shown_and_not_continued_until_a_new_history_takes_its_place(old_store, monkeypatch, caplog):
    config, home = str(old_store), old_store.parent
    db, before = home / "t.db", everything(home)
    tries = {"night": lambda: flows.nightly_flow.fn(config, "replay"), "control": lambda: flows.pause_flow.fn(config, "why", "lan"), "context": lambda: load_context(config)}
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "a reason does not make two designs one")
    for name, attempt in tries.items():
        with pytest.raises(design.OtherDesign, match="Load a history of this design first") as said:
            attempt()
        assert "'pool' with 3 kinds of model" in str(said.value) and "older-name" in str(said.value) and "--replace" in str(said.value) and "./demo reset" in str(said.value), name
    assert everything(home) == before  # no attempt in the log of the nights, no experiment, nothing received

    with caplog.at_level("ERROR"):
        assert flows.bootstrap_flow.fn(config, if_empty=True) == {}  # the services start, so that the pages can show it
    assert "Nothing was changed" in caplog.text and everything(home) == before

    monkeypatch.setenv("BLOODCAST_DB", str(db))
    client = TestClient(api.app)
    snapshot = client.get("/snapshot").json()
    assert snapshot["latest"]["target_date"] == "2018-06-03" and client.get("/operations").status_code == 200
    assert client.get("/export.zip").status_code == 200 and everything(home) == before

    flows.bootstrap_flow.fn(config)  # as on an empty store: ./demo reset, then up
    [night] = flows.nightly_flow.fn(config, "replay")
    assert night["date"] == "2018-06-01"
    store = Store(db, readonly=True)
    state = store.get_state()
    store.conn.close()
    assert (state["policy"]["kind"], state["registered_model"], state["last_run_day"]) == ("pool", "t", "2018-06-01")


def test_a_replay_gives_the_written_answer_after_the_night_has_stopped(make, flow, monkeypatch):  # noqa: F811
    """The stop is real and stays in the log. A live system does not read the answers: there a person speaks."""
    path = Path(make.config("pool", 9, y=demand(9)))
    header, *lines = (path.parent / "data.csv").read_text().splitlines()
    gone = (day(2) - FIRST).days
    (path.parent / "data.csv").write_text("\n".join([header, *lines[:gone], *lines[gone + 1 :]]) + "\n")
    ops = {**yaml.safe_load(path.read_text()), "daily_feed": True}
    path.write_text(yaml.safe_dump(ops, sort_keys=False))
    flows.bootstrap_flow.fn(str(path))
    for _ in range(3):
        flows.nightly_flow.fn(str(path), "replay")
    for _ in range(2):
        with pytest.raises(policies.UnknownDays):
            flows.nightly_flow.fn(str(path), "replay")
    ops["simulation"]["answers"] = [{"day": "2018-06-03", "unknown": True, "by": "scripted-operator"}]
    path.write_text(yaml.safe_dump(ops, sort_keys=False))
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "the answer")
    whole = (path.parent / "data.csv").read_text()
    (path.parent / "data.csv").write_text("\n".join(whole.splitlines()[: gone + 1]) + "\n")  # as it stands on that evening
    with pytest.raises(policies.UnknownDays):
        flows.nightly_flow.fn(str(path), "live", until="2018-06-04")
    (path.parent / "data.csv").write_text(whole)
    [night] = flows.nightly_flow.fn(str(path), "replay")
    assert night["date"] == "2018-06-04" and flows.nightly_flow.fn(str(path), "replay")[0]["date"] == "2018-06-05"  # said once
    store = Store(path.parent / "t.db", readonly=True)
    tried = store.query("SELECT status, error_class FROM night_runs WHERE forecast_date = '2018-06-04' ORDER BY rowid")
    said = [json.loads(r["details"]) for r in store.query("SELECT details FROM model_events WHERE event = 'value_confirmed'")]
    store.conn.close()
    assert [t["status"] for t in tried] == ["failed"] * 4 + ["ok"] and {t["error_class"] for t in tried[:-1]} == {"UnknownDays"}
    assert [(d["day"], d["by"], d["value"]) for d in said] == [("2018-06-03", "scripted-operator", None)]
    with received.log_for(path.parent / "t.db") as log:
        assert [tuple(r) for r in log.execute("SELECT day, entered_by, emergency FROM entries")] == [("2018-06-03", "scripted-operator", None)]


def test_a_question_is_not_asked_again_by_a_retry():
    class State:
        def __init__(self, error):
            self.error = error

        def result(self):
            raise self.error

    assert flows.night.retries == 2 and flows.night.retry_condition_fn is flows._may_pass
    assert not flows._may_pass(None, None, State(policies.UnknownDays([START]))) and flows._may_pass(None, None, State(OSError("connection lost")))


def test_a_rollback_goes_back_one_version_also_after_a_refit(make):  # noqa: F811
    from test_policies import nights

    ctx = make("pool", 60, cadence_days=34)
    nights(ctx, 36)
    state = ctx.store.get_state()
    trained = [json.loads(r["details"]) | {"version": r["model_version"]} for r in ctx.store.query("SELECT * FROM model_events WHERE event = 'train' ORDER BY rowid")]
    refit = next(t for t in trained if t["version"] == state["champion"])
    assert refit["reason"] == "calendar" and refit["replaced"]
    was = next(t for t in trained if t["version"] == refit["replaced"])
    done = controls.rollback(ctx, reason="worse", operator="lan")
    state = ctx.store.get_state()
    assert done["restored"] == refit["replaced"] == state["champion"] and state["champion_spec"] == POOL[was["model"]] and state["automation_paused"]
    nights(ctx, 38, 36)
    assert {r["model_version"] for r in ctx.store.query("SELECT model_version FROM forecasts WHERE role = 'champion' AND target_date >= ?", (str(day(36).date()),))} == {done["restored"]}
    with pytest.raises(RuntimeError, match="không nhận ứng viên từ ngoài"):
        flows.propose_challenger(ctx, POOL["last"])
    controls.resume(ctx, operator="lan")
    nights(ctx, 40, 38)
    assert str(mlflow.MlflowClient().get_model_version_by_alias(ctx.registry.name, "champion").version) == ctx.store.get_state()["champion"]


def test_only_a_missing_day_can_be_answered_in_advance(monkeypatch):
    monkeypatch.setattr(entry, "save", lambda *a, **k: pytest.fail("nothing was asked that the configuration answers"))
    ops = {"simulation": {"answers": [{"day": "2018-06-03", "unknown": True, "by": "x"}]}}
    assert not flows._answer("c", ops, policies.UnusualValue(day(2), 0.0, 60.0, 5))
    assert not flows._answer("c", ops, policies.UnknownDays([day(2), day(3)])) and not flows._answer("c", {}, policies.UnknownDays([day(2)]))


def test_replay_only_confirms_the_exact_public_file_after_a_stop(make, flow, monkeypatch):  # noqa: F811
    y = demand(9)
    y.loc[day(1)] = 6
    path = Path(make.config("pool", 9, y=y))
    ops = {**yaml.safe_load(path.read_text()), "daily_feed": True}
    path.write_text(yaml.safe_dump(ops))
    flows.bootstrap_flow.fn(str(path))
    flows.nightly_flow.fn(str(path), "replay", until=str(day(1).date()))
    with pytest.raises(policies.UnusualValue):
        flows.nightly_flow.fn(str(path), "replay")
    source = received.upstream(path)[1]
    prefix = received.file_until(source, {}, day(2))
    monkeypatch.setitem(flows.ZENODO_LOW_DAYS, str(day(1).date()), hashlib.sha256(prefix).hexdigest())
    file = Path(source["path"])
    original = file.read_bytes()
    file.write_bytes(prefix.replace(b",0,6\n", b",1,5\n"))
    with pytest.raises(policies.UnusualValue):
        flows.nightly_flow.fn(str(path), "replay")
    file.write_bytes(prefix)
    with pytest.raises(policies.UnusualValue):
        flows.nightly_flow.fn(str(path), "live", until=str(day(2).date()))
    file.write_bytes(original)
    flows.nightly_flow.fn(str(path), "replay")
    assert [(e["day"], e["entered_by"]) for e in entry.history(path)] == [("2018-06-02", "scripted-operator")]


def test_replay_checks_the_end_of_the_file_before_naming_missing_days(make, flow):  # noqa: F811
    path = Path(make.config("pool", 19, y=demand(18)))
    file = path.parent / "data.csv"
    header, *lines = file.read_text().splitlines()
    ops = {**yaml.safe_load(path.read_text()), "daily_feed": True, "source_nrows": len(lines)}
    path.write_text(yaml.safe_dump(ops))
    flows.bootstrap_flow.fn(str(path))
    start = (day(4) - FIRST).days
    file.write_text("\n".join([header, *lines[:start], *lines[start + 7:]]) + "\n")
    with pytest.raises(policies.DataValidationError, match="thiếu 7 dòng"):
        flows.nightly_flow.fn(str(path), "replay", until=str(day(18).date()))
