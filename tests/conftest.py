"""Keep MLflow's default artifacts out of the repository's mlruns/."""

import pytest


@pytest.fixture(autouse=True, scope="session")
def _default_artifacts_in_tmp(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv("_MLFLOW_SERVER_ARTIFACT_ROOT", str(tmp_path_factory.mktemp("mlruns")))
    yield
    patch.undo()
