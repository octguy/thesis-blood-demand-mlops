"""Keep MLflow's default artifacts out of the repository's mlruns/, and let CI skip no infrastructure test."""

import os
import sys

# One thread per fit, as in the Docker image: with small data, several OpenMP threads are over 10x slower.
os.environ.setdefault("OMP_NUM_THREADS", "1")

import pytest  # noqa: E402


@pytest.fixture(autouse=True, scope="session")
def _default_artifacts_in_tmp(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv("_MLFLOW_SERVER_ARTIFACT_ROOT", str(tmp_path_factory.mktemp("mlruns")))
    yield
    patch.undo()


@pytest.fixture(autouse=True)
def _keep_main_module():
    """Streamlit's AppTest leaves its page as `__main__`, and a child process that a later test starts would run that page."""
    main = sys.modules["__main__"]
    yield
    sys.modules["__main__"] = main


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item):
    """A missing tool may skip an infrastructure test on a laptop. On GitHub Actions that would be a green check of nothing."""
    report = yield
    if report.skipped and item.path.name.startswith(("test_aws_", "test_postgres_")) and os.environ.get("GITHUB_ACTIONS") == "true":
        report.outcome = "failed"
        report.longrepr = f"skipped on CI, which counts as a failure: {report.longrepr}"
    return report
