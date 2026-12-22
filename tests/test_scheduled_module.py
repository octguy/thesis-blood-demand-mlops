"""Models trained by the scheduler must be loadable anywhere, so the scheduler must run the installed package.

By default Prefect re-imports flows.py from its path as a package named `flows`; a model pickled there refers to
`flows.ops.registry` and cannot be loaded outside a Prefect run.
"""

from types import SimpleNamespace

import pandas as pd
import pytest

from bloodcast import flows
from bloodcast.ops import registry


def test_every_deployment_runs_the_installed_package():
    from prefect.flows import load_flow_from_entrypoint

    made = flows.deployments("configs/public/ops_zenodo_prod2019.yaml", "demo", {"every_seconds": 60})
    assert {d.name for d in made} == {"nightly-demo", "challenger", "rollback", "pause", "resume", "trace-retention"}
    for deployment in made:
        assert deployment.entrypoint.startswith("bloodcast.flows."), deployment.entrypoint
        loaded = load_flow_from_entrypoint(deployment.entrypoint)
        assert loaded.fn.__module__ == "bloodcast.flows"
        assert loaded.fn.__globals__["run_day"].__module__ == "bloodcast.ops.daily"


def test_a_model_from_a_misnamed_package_is_refused(monkeypatch):
    monkeypatch.setattr(registry.FeatureModel, "__module__", "flows.ops.registry")
    with pytest.raises(RuntimeError, match="flows.ops.registry"):
        registry.Registry.train_and_register(SimpleNamespace(), pd.DataFrame(), {}, "2019-01-01", {})
