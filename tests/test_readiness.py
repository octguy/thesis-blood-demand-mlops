"""`flows ready`: the history may be sealed only when nothing is missing, and what is missing is named."""

import json
import shutil
import sqlite3
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
import yaml

from test_production_2019 import history  # noqa: F401  (module fixture: one synthetic Production history)

from bloodcast import flows
from bloodcast.ops import readiness


@pytest.fixture
def finished(history, tmp_path, monkeypatch, capsys):  # noqa: F811
    """The synthetic year as a finished release leaves it. The traces themselves are checked in test_tracking."""
    ops = yaml.safe_load(open(history["cfg"]))
    ops.update(store_dir=str(tmp_path), tracing={"inference_sample_rate": 1.0, "retention_days": None})
    config = tmp_path / "ops.yaml"
    config.write_text(yaml.safe_dump(ops))
    db = tmp_path / "t.db"
    shutil.copy(history["tmp"] / "ops" / "t.db", db)
    mlflow_db = tmp_path / "mlflow.db"
    shutil.copy(history["tmp"] / "mlflow.db", mlflow_db)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{mlflow_db}")
    monkeypatch.delenv("BLOODCAST_STORE_DIR", raising=False)

    def edit(sql, *args):
        with sqlite3.connect(db) as con:
            assert con.execute(sql, args).rowcount
        con.close()

    def state(**values):
        for key, value in values.items():
            edit("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", key, json.dumps(value))

    edit("UPDATE forecasts SET trace_id = 'trace', flow_run_id = 'flow-' || target_date")
    edit("INSERT INTO night_runs (attempt_id, forecast_date, status, flow_run_id)"
         " SELECT DISTINCT 'a-' || target_date, target_date, 'ok', flow_run_id FROM forecasts")
    release = {"commit": "c", "dirty": False}
    state(replay_completed=True, release=release, releases=[{"at": "x", **release}])
    asked = []

    def gaps(client, rows):
        asked.extend(rows)
        return [(r["target_date"], r["role"]) for r in rows if not r["trace_id"]]

    monkeypatch.setattr(readiness, "trace_gaps", gaps)
    nightly = SimpleNamespace(paused=True, id="n")
    busy = []
    monkeypatch.setattr(flows, "_client", lambda: nullcontext(None))
    monkeypatch.setattr(flows, "_nightly", lambda client, mode: nightly)
    monkeypatch.setattr(flows, "_busy_runs", lambda client: busy)

    def ready():
        status = flows.ready(str(config), "replay")
        out = json.loads(capsys.readouterr().out.splitlines()[-1])
        assert out["ready"] == (status == 0) == (not out["missing"])
        return out["missing"]

    return SimpleNamespace(ready=ready, edit=edit, state=state, nightly=nightly, busy=busy, asked=asked, mlflow_db=mlflow_db)


def test_a_finished_history_is_ready(finished):
    assert finished.ready() == []
    assert finished.asked and all(r["attempt_id"] == f"a-{r['target_date']}" for r in finished.asked)


@pytest.mark.parametrize("change, says", [
    (lambda f: f.state(outcomes_pending=["3"]), "outcomes_pending"),
    (lambda f: f.state(aliases_pending=True), "aliases_pending"),
    (lambda f: f.state(last_run_day="2019-03-14"), "2019-03-14"),
    (lambda f: f.edit("UPDATE forecasts SET trace_id = NULL WHERE target_date = '2019-02-03'"), "trace: 2019-02-03 champion"),
    (lambda f: f.edit("DELETE FROM night_details WHERE forecast_date = '2019-02-04'"), "night_details: 2019-02-04"),
    (lambda f: f.edit("UPDATE night_runs SET status = 'failed' WHERE forecast_date = '2019-02-05'"), "successful night: 2019-02-05"),
    (lambda f: f.state(releases=[{"commit": "c"}, {"commit": "d"}]), "2 releases"),
    (lambda f: setattr(f.nightly, "paused", False), "schedule"),
    (lambda f: f.busy.append(SimpleNamespace(name="x", state=SimpleNamespace(type=SimpleNamespace(name="RUNNING")))), "still running: x"),
])
def test_what_is_missing_is_named(finished, change, says):
    change(finished)
    missing = finished.ready()
    assert len(missing) == 1 and says in missing[0], missing


def test_only_another_code_image_or_input_is_another_release(finished):
    """A host that comes back with a new kernel runs the same release: same commit, image, configuration and data."""
    release = {"commit": "c", "dirty": False, "image_id": "i", "config_bundle_sha256": "f", "data_sha256": "d"}
    finished.state(releases=[{**release, "at": "x", "environment_sha256": "1"}, {**release, "at": "y", "environment_sha256": "2"}])
    assert finished.ready() == []
    finished.state(releases=[release, {**release, "image_id": "j"}])
    (missing,) = finished.ready()
    assert "2 releases" in missing


def test_a_scored_day_absent_from_mlflow_is_named(finished):
    with sqlite3.connect(finished.mlflow_db) as con:
        assert con.execute("DELETE FROM metrics WHERE key = 'daily_pinball' AND step = 20").rowcount
    con.close()
    (missing,) = finished.ready()
    assert "version_daily" in missing and "2019-01-21" in missing


def test_an_empty_store_is_not_ready(finished):
    finished.edit("DELETE FROM state")
    (missing,) = finished.ready()
    assert "empty" in missing
