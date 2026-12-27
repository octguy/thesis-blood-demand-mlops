"""Keep MLflow's default artifacts out of the repository's mlruns/, and let CI skip no infrastructure test."""

import contextlib
import os
import shutil
import sqlite3
import sys

# One thread per fit, as in the Docker image: with small data, several OpenMP threads are over 10x slower.
os.environ.setdefault("OMP_NUM_THREADS", "1")
# Emptying MLflow's queue of traces takes up to 3 seconds each time, and a night does it once. Here a trace is written at once;
# test_every_forecast_has_a_trace_that_can_be_read_back uses the queue, as Production does.
os.environ.setdefault("MLFLOW_ENABLE_ASYNC_TRACE_LOGGING", "false")

# Prefect gives the server it starts for a flow 20 seconds. On a cold CI machine with several test files at once that is not enough.
os.environ.setdefault("PREFECT_SERVER_EPHEMERAL_STARTUP_TIMEOUT_SECONDS", "120")

import pytest  # noqa: E402


@pytest.fixture(autouse=True, scope="session")
def _no_work_that_tests_nothing(tmp_path_factory):
    """Three things took most of the time and tell nothing about this project:

    - SQLite waits for the disk at every commit. That protects against a power cut, not against a process that dies.
    - MLflow builds each new database through all its migrations. The first one is built that way, the next are copies.
    - MLflow starts a process per saved model to find its packages. The first model of each flavor still does that.
    """
    connect, patch = sqlite3.connect, pytest.MonkeyPatch()

    def connect_without_waiting(*args, **kwargs):
        connection = connect(*args, **kwargs)
        with contextlib.suppress(sqlite3.Error):
            connection.execute("PRAGMA synchronous = OFF").close()
        return connection

    for module in (sqlite3, sqlite3.dbapi2):
        patch.setattr(module, "connect", connect_without_waiting)
    if "mlflow" in sys.modules:  # a test file that uses it has imported it by now; the others need not load it
        _mlflow_shortcuts(patch, connect, tmp_path_factory.mktemp("mlflow") / "empty.db")
    yield
    patch.undo()


def _mlflow_shortcuts(patch, connect, empty):
    import mlflow.store.db.utils as databases
    import mlflow.utils.environment as environment

    build, find_packages, packages = databases._initialize_tables, environment.infer_pip_requirements, {}

    def build_once(engine):
        path = engine.url.database
        new = engine.dialect.name == "sqlite" and path and path != ":memory:" and not (os.path.exists(path) and os.path.getsize(path))
        if new and empty.exists():
            engine.dispose()
            shutil.copyfile(empty, path)
            return
        build(engine)
        if new:
            engine.dispose()
            with contextlib.closing(connect(path)) as made:
                made.execute("VACUUM INTO ?", (str(empty),))

    def find_once(model_uri, flavor, *args, **kwargs):
        if flavor not in packages:
            packages[flavor] = find_packages(model_uri, flavor, *args, **kwargs)
        return list(packages[flavor])

    patch.setattr(databases, "_initialize_tables", build_once)
    for module in [m for m in sys.modules.values() if getattr(m, "infer_pip_requirements", None) is find_packages]:
        patch.setattr(module, "infer_pip_requirements", find_once)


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
