"""Keep MLflow's default artifacts out of the repository's mlruns/."""

import os

# One thread per fit, as in the Docker image: with small data, several OpenMP threads are over 10x slower.
os.environ.setdefault("OMP_NUM_THREADS", "1")

import pytest  # noqa: E402


@pytest.fixture(autouse=True, scope="session")
def _default_artifacts_in_tmp(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv("_MLFLOW_SERVER_ARTIFACT_ROOT", str(tmp_path_factory.mktemp("mlruns")))
    yield
    patch.undo()
