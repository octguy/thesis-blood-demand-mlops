"""Models trained by the scheduler must be loadable anywhere, so the scheduler must run the installed package.

By default Prefect re-imports flows.py from its path as a package named `flows`; a model pickled there refers to
`flows.ops.registry` and cannot be loaded outside a Prefect run.
"""

from contextlib import nullcontext
from types import SimpleNamespace

import pandas as pd
import yaml
import pytest

from bloodcast import flows
from bloodcast.ops import registry


def test_every_deployment_runs_the_installed_package():
    from prefect.flows import load_flow_from_entrypoint

    made = flows.deployments("configs/public/ops_zenodo_prod2019.yaml", "replay", {"every_seconds": 60})
    assert {d.name for d in made} == {"nightly-replay", "challenger", "rollback", "pause", "resume", "trace-retention"}
    for deployment in made:
        assert deployment.entrypoint.startswith("bloodcast.flows."), deployment.entrypoint
        loaded = load_flow_from_entrypoint(deployment.entrypoint)
        assert loaded.fn.__module__ == "bloodcast.flows"
        assert loaded.fn.__globals__["run_day"].__module__ == "bloodcast.ops.daily"


def test_a_model_from_a_misnamed_package_is_refused(monkeypatch):
    monkeypatch.setattr(registry.FeatureModel, "__module__", "flows.ops.registry")
    with pytest.raises(RuntimeError, match="flows.ops.registry"):
        registry.Registry.train_and_register(SimpleNamespace(), pd.DataFrame(), {}, "2019-01-01", {})


class _Prefect:
    """The few client calls the scheduler makes, against one server's worth of state."""

    def __init__(self, deployments=(), held=False):
        self.deployments, self.held, self.deleted = dict(deployments), held, []

    def read_deployment_by_name(self, name):
        from prefect.exceptions import ObjectNotFound

        if name not in self.deployments:
            raise ObjectNotFound(http_exc=RuntimeError(name))
        return self.deployments[name]

    def delete_deployment(self, id):
        self.deleted.append(id)
        self.deployments = {k: v for k, v in self.deployments.items() if v.id != id}

    def read_variable_by_name(self, name):
        return SimpleNamespace(value=True) if self.held else None


def test_the_old_nightly_deployment_is_removed_once_before_serving(monkeypatch):
    client = _Prefect({"nightly/nightly-demo": SimpleNamespace(id="old"), "nightly/nightly-replay": SimpleNamespace(id="new")})
    monkeypatch.setattr(flows, "_client", lambda: nullcontext(client))
    assert flows._before_serving() is False
    assert flows._before_serving() is False  # nothing left to remove: no error
    assert client.deleted == ["old"]


def test_a_deliberate_pause_survives_a_scheduler_restart(monkeypatch):
    """serve() registers a deployment as active again, so a pause has to be on record somewhere it reads first."""
    monkeypatch.setattr(flows, "_client", lambda: nullcontext(_Prefect(held=True)))
    assert flows._before_serving() is True
    made = flows.deployments("c.yaml", "replay", {"every_seconds": 60}, paused=True)
    assert {d.name: d.paused for d in made}["nightly-replay"] is True


@pytest.fixture
def finished_year(tmp_path, monkeypatch):
    """A replay whose last night is committed, with MLflow work left over."""
    log, calls = [], []
    state = {"last_run_day": "2019-12-31", "ops_start": "2019-01-01", "ops_end": "2019-12-31", "champion": "1",
             "champion_spec": {}, "available_features": [], "shadow_days": 28, "run_mode": "demo", "replay_completed": True,
             "outcomes_pending": ["1"], "retired_runs_pending": ["r"], "aliases_pending": True}
    store = SimpleNamespace(path=tmp_path / "s.db", get_state=lambda: dict(state), set_state=state.update,
                            commit=lambda: None, close=lambda: None)
    ctx = SimpleNamespace(store=store, ops={"simulation": {"end": "2019-12-31"}})
    mlflow_up = SimpleNamespace(value=True)

    def flush(_):
        calls.append("sync")
        if mlflow_up.value:
            state.update(outcomes_pending=[], retired_runs_pending=[])

    def aliases(_):
        if mlflow_up.value:
            state.update(aliases_pending=False)

    monkeypatch.setattr(flows, "get_run_logger", lambda: SimpleNamespace(
        info=lambda *a: None, warning=lambda *a: log.append(a[0] % a[1:])))
    monkeypatch.setattr(flows, "_only_one", lambda config: nullcontext())
    monkeypatch.setattr(flows, "_load", lambda config, recover: ctx)
    monkeypatch.setattr(flows, "_release_gate", lambda *a: None)
    monkeypatch.setattr(flows, "night", lambda *a: calls.append("night"))
    monkeypatch.setattr(flows, "flush_run_outcomes", flush)
    monkeypatch.setattr(flows, "publish_aliases", aliases)
    monkeypatch.setattr(flows, "_own_deployment", lambda: "nightly-id")
    client = SimpleNamespace(pause_deployment=lambda id: calls.append(("pause", id)))
    monkeypatch.setattr(flows, "_client", lambda: nullcontext(client))
    return SimpleNamespace(state=state, calls=calls, log=log, mlflow_up=mlflow_up, client=client)


def test_the_schedule_stops_once_the_last_night_is_in_mlflow(finished_year):
    assert flows.nightly_flow.fn("c.yaml", "replay") == []
    assert finished_year.calls == ["sync", ("pause", "nightly-id")]
    assert finished_year.state["run_mode"] == "replay" and not finished_year.state["outcomes_pending"]


def test_the_schedule_goes_on_until_mlflow_has_everything(finished_year):
    finished_year.mlflow_up.value = False
    flows.nightly_flow.fn("c.yaml", "demo")
    assert finished_year.calls == ["sync"]
    finished_year.mlflow_up.value = True
    flows.nightly_flow.fn("c.yaml", "demo")
    assert finished_year.calls == ["sync", "sync", ("pause", "nightly-id")]


def test_a_failure_to_stop_the_schedule_is_one_warning_not_a_failed_night(finished_year):
    def down(_):
        raise ConnectionError("prefect is down")

    finished_year.client.pause_deployment = down
    assert flows.nightly_flow.fn("c.yaml", "replay") == []
    assert len(finished_year.log) == 1 and "prefect is down" in finished_year.log[0]


def test_a_live_deployment_never_stops_its_own_schedule(finished_year):
    flows.nightly_flow.fn("c.yaml", "live", until="2019-12-31")
    assert finished_year.calls == []


def test_every_part_names_the_simulated_year_the_same_way():
    base = yaml.safe_load(open("docker-compose.yml", encoding="utf-8"))["services"]["scheduler"]["environment"]
    overlay = yaml.safe_load(open("docker-compose.demo.yml", encoding="utf-8"))["services"]["scheduler"]["environment"]
    assert base["OPS_MODE"] == "${OPS_MODE:-replay}" and overlay["OPS_MODE"] == "replay"
    assert 'run_mode=~"demo|replay"' in open("docker/prometheus/alerts.yml", encoding="utf-8").read()
    for path in ("src/bloodcast/ops/demo_controller.py", "tools/init_demo_env.py"):
        assert '"run_mode": "demo"' not in open(path, encoding="utf-8").read(), path
