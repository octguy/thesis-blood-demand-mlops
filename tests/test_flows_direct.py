"""The same operational loop under Prefect and in a one-off container."""

import importlib.util
import json
import os
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from test_controls import promoted  # noqa: F401
from test_daily import ops_config  # noqa: F401
from test_operations import _night_context
from test_postgres_store import rows, without_clock

from bloodcast import cloud, direct, flows
from bloodcast.ops import policies
from bloodcast.ops.store import KEYS_AND_LOGS, Store


@pytest.fixture
def standalone(monkeypatch):
    """Load the decorators as in the child, without replacing the scheduler's module in this process."""
    monkeypatch.setenv("BLOODCAST_DIRECT", "1")
    spec = importlib.util.spec_from_file_location("bloodcast.direct_flows", flows.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cloud_jobs_cannot_import_prefect(promoted, ops_config, monkeypatch, capfd):  # noqa: F811
    config, tmp = ops_config
    db = tmp / "ops/t.db"
    db.parent.mkdir(exist_ok=True)
    shutil.copyfile(promoted.store.path, db)
    (tmp / "prefect.py").write_text("raise SystemExit('Prefect imported in a cloud job')\n")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(tmp), str(Path(flows.__file__).parents[1])]))
    monkeypatch.setenv("OPS_CONFIG", config)
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40)
    monkeypatch.setattr(cloud, "_who_runs", lambda: {"BLOODCAST_RUNNER": "ECS task", "BLOODCAST_RUNNER_ID": "job"})
    monkeypatch.setattr(cloud, "_prepare", lambda ops: None)
    monkeypatch.setattr(cloud, "save", lambda: None)

    assert cloud.main(["night"]) == 0
    out, err = capfd.readouterr()
    assert "NIGHT OK, last forecast 2019-01-11" in out and "RESULT " in err
    [attempt] = rows(db, "night_runs")
    assert (attempt["runner"], attempt["runner_id"], attempt["flow_run_id"]) == ("ECS task", "job", None)
    # Archive validation runs in the parent, where the child-only switch is absent.
    monkeypatch.setitem(sys.modules, "bloodcast.flows", None)
    cloud._check_source(cloud._ops(), db, tmp / "fake.csv")
    for command in ("pause", "resume", "rollback"):
        assert cloud.main(["run", command, "--reason", "test", "--by", "Lan"]) == 0
    assert [r["event"] for r in rows(db, "model_events")[-3:]] == ["pause", "resume", "rollback"]
    assert cloud._state(db)["champion"] == "1"


@pytest.mark.parametrize("killed_after_save", [False, True])
def test_retry_before_forecast_but_never_after(standalone, ops_config, monkeypatch, killed_after_save):  # noqa: F811
    config, tmp = ops_config
    db = tmp / "ops/t.db"
    monkeypatch.setenv("OPS_CONFIG", config)
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40)
    monkeypatch.setattr(cloud, "_prepare", lambda ops: None)
    monkeypatch.setattr(cloud, "save", lambda: None)
    standalone.bootstrap_flow(config)
    standalone.pause_flow(config, reason="maintenance", operator="Lan")
    paused = cloud._state(db)["automation_paused"]

    # The first container died with its claim intact. Only another tick can recover it.
    assert cloud._claim(db, datetime.now(UTC) - timedelta(minutes=16))

    def run(*args):
        standalone.nightly_flow(config)
        if killed_after_save:
            raise SystemExit(137)
        return 0

    monkeypatch.setattr(cloud, "_flows", run)
    if killed_after_save:
        with pytest.raises(SystemExit):
            cloud.main(["night"])
    else:
        assert cloud.main(["night"]) == 0
    issued = rows(db, "forecasts")
    assert len(issued) == 1 and issued[0]["target_date"] == "2019-01-01"
    assert paused and cloud._state(db)["automation_paused"] == paused
    monkeypatch.setattr(cloud, "_flows", lambda *args: pytest.fail("second night"))
    assert cloud.main(["night"]) == 0
    assert not cloud._claim(db, datetime.now(UTC) + timedelta(hours=11))
    assert rows(db, "forecasts") == issued


def test_each_attempt_is_recorded_with_the_same_retry_rule(standalone, tmp_path, monkeypatch):
    delays = []
    monkeypatch.setattr(direct, "sleep", delays.append)
    monkeypatch.setattr(flows.night, "retry_delay_seconds", 0)

    def fail(ctx, day):
        if day == "2019-01-01":
            raise ConnectionError("connection lost")
        raise policies.UnknownDays([pd.Timestamp("2019-01-01")])

    for runner in (standalone, flows):
        monkeypatch.setattr(runner, "run_day", fail)
        store = Store(tmp_path / f"{runner.__name__}.db")
        ctx = _night_context(store, tmp_path)
        try:
            with pytest.raises(ConnectionError):
                runner.night(ctx, "2019-01-01")
            with pytest.raises(policies.UnknownDays):
                runner.night(ctx, "2019-01-02")
            tried = store.query("SELECT forecast_date, status, error_class FROM night_runs ORDER BY rowid")
            assert tried == [{"forecast_date": "2019-01-01", "status": "failed", "error_class": "ConnectionError"}] * 3 + [
                {"forecast_date": "2019-01-02", "status": "failed", "error_class": "UnknownDays"}]
        finally:
            store.close()
    assert delays == [10, 10]


def test_the_same_nights_leave_the_same_rows(standalone, ops_config, monkeypatch):  # noqa: F811
    config, tmp = ops_config
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40)
    monkeypatch.setenv("BLOODCAST_RUNNER", "test")
    standalone.bootstrap_flow(config)
    db = tmp / "ops/t.db"
    shutil.copyfile(db, tmp / "start.db")

    def snapshot():
        result = {}
        for table in KEYS_AND_LOGS:
            records = rows(db, table)
            if table == "state":
                result[table] = without_clock({r["key"]: json.loads(r["value"]) for r in records})
            else:
                result[table] = without_clock([
                    {k: json.loads(v) if isinstance(v, str) and v[:1] in ("[", "{") else v for k, v in row.items()}
                    for row in records])
        return result

    flows.nightly_flow(config, until="2019-01-03")
    expected = snapshot()
    assert len(expected["forecasts"]) == len(expected["night_runs"]) == 3
    assert all(r["flow_run_id"] for r in rows(db, "night_runs"))
    shutil.copyfile(tmp / "start.db", db)
    standalone.nightly_flow(config, until="2019-01-03")
    assert all(r["flow_run_id"] is None for r in rows(db, "night_runs"))
    assert snapshot() == expected
