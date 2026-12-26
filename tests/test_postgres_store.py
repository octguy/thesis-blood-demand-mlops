"""The operational store in a real PostgreSQL: the same nights give the same rows as in SQLite.

Needs an empty throwaway database: BLOODCAST_TEST_POSTGRES=postgresql://postgres@127.0.0.1:5432/postgres. With that
variable set, tests/test_operator_page.py also runs every dashboard query on both databases and compares the rows.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path

import mlflow
import pandas as pd
import pytest
import yaml
from fastapi.testclient import TestClient

from bloodcast import api as api_mod
from bloodcast.ops import database
from bloodcast.ops.daily import bootstrap, load_context, run_day
from bloodcast.ops.store import (
    KEYS_AND_LOGS,
    BackupError,
    Store,
    close_stale_attempts,
    copy_to_postgres,
    export_zip,
    night_finished,
    night_started,
)
from bloodcast.privacy import PrivacyError, check_store_url

sys.path.insert(0, str(Path(__file__).parent))
from test_daily import _fake_zenodo  # noqa: E402

URL = os.environ.get("BLOODCAST_TEST_POSTGRES", "")
needs_postgres = pytest.mark.skipif(not URL, reason="BLOODCAST_TEST_POSTGRES is not set")
NIGHTS = 24
CLOCK = {"recorded_at", "issued_at", "started_at", "finished_at", "seconds", "attempt_id", "trace_id", "flow_run_id", "run_id", "step_seconds"}


@pytest.fixture
def place():
    schema = f"t_{uuid.uuid4().hex}"
    yield f"{URL}#{schema}"
    conn = database.connect(f"{URL}#{schema}", 10)
    conn.script(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
    conn.close()


@pytest.fixture(scope="module")
def both(tmp_path_factory):
    """The same nights, with a retraining and a shadow, through the real rules on each database."""
    stores = {}
    old = mlflow.get_tracking_uri()
    schema = f"n_{uuid.uuid4().hex[:12]}"
    patch = pytest.MonkeyPatch()
    for kind in ("sqlite", "postgres"):
        tmp = tmp_path_factory.mktemp(kind)
        _fake_zenodo(tmp / "fake.csv", end="2019-12-31")
        raw = pd.read_csv(tmp / "fake.csv")
        shifted = pd.date_range("2017-01-01", periods=len(raw)) >= pd.Timestamp("2019-01-08")
        for col in ("D1", "D2"):
            raw.loc[shifted, col] = (raw.loc[shifted, col] * 1.8).round().astype(int)
        raw.to_csv(tmp / "fake.csv", index=False)
        (tmp / "pipe.yaml").write_text(yaml.safe_dump({
            "models": [], "source": {"name": "zenodo_platelet", "path": str(tmp / "fake.csv"), "start_date": "2017-01-01"},
            "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], "same_day_exogenous": False}}))
        ops = {
            "pipeline_config": str(tmp / "pipe.yaml"), "target_series": "platelet_total", "quantiles": [0.1, 0.5, 0.9],
            "experiment": "both", "store_name": schema,
            "model": {"kind": "gradient_boosting", "params": {"max_iter": 10, "random_state": 0}},
            "initial_validation": {"start": "2018-12-25", "end": "2018-12-31"},
            "simulation": {"start": "2019-01-01", "end": "2019-12-31"},
            "monitoring": {"window_days": 7, "psi_window_days": 14, "psi_bins": 5, "psi_reference_days": 90, "psi_every_days": 7,
                           "rules": {"score_ratio_warning": 1.3, "score_ratio_critical": 1.8, "coverage_drop": 0.1, "coverage_drop_critical": 0.25,
                                     "upper_misses": 3, "lower_misses": 3, "psi_warning": 0.1, "psi_critical": 0.25}},
            "retraining": {"schedule_days": 10, "min_days_between": 7, "trigger_rules": ["error_too_high"],
                           "gate": {"days": 7, "refit_days": 7, "tolerance": 0.5}, "shadow_days": 4},
            "calibration": {"window_days": 7, "gamma": 0.01},
            "registered_model": "both", "store_dir": str(tmp / "ops"), "mlflow_tracking_uri": f"sqlite:///{tmp / 'mlflow.db'}",
        }
        (tmp / "ops.yaml").write_text(yaml.safe_dump(ops))
        patch.setenv("BLOODCAST_STORE_URL", URL if kind == "postgres" else "")
        mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
        mlflow.create_experiment("both", artifact_location=str(tmp / "artifacts"))
        ctx = load_context(str(tmp / "ops.yaml"))
        try:
            bootstrap(ctx, "2019-01-01")
            for n in range(NIGHTS):
                run_day(ctx, str((pd.Timestamp("2019-01-01") + pd.Timedelta(days=n)).date()))
        finally:
            ctx.store.close()
        stores[kind] = (ctx.store.path, tmp / "ops.yaml")
    patch.undo()
    mlflow.set_tracking_uri(old)
    yield stores
    conn = database.connect(stores["postgres"][0], 10)
    conn.script(f'DROP SCHEMA "{schema}" CASCADE')
    conn.close()


def rows(place, table):
    store = Store(place, readonly=True)
    try:
        return store.query(f"SELECT * FROM {table} ORDER BY rowid")
    finally:
        store.conn.close()


def without_clock(value):
    if isinstance(value, dict):
        return {k: without_clock(v) for k, v in value.items() if k not in CLOCK and not k.endswith(("_run_id", "_at", "_sha256"))}
    if isinstance(value, list):
        return [without_clock(v) for v in value]
    return value


@needs_postgres
def test_the_same_nights_leave_the_same_rows(both):
    import json

    def plain(rows):
        out = []
        for row in rows:
            row = {k: (json.loads(v) if isinstance(v, str) and v[:1] in "[{" else v) for k, v in row.items()}
            out.append(without_clock(row))
        return out

    events = {r["event"] for r in rows(both["sqlite"][0], "model_events")}
    assert {"train", "gate_pass"} <= events and events & {"promote", "reject"}  # the nights did exercise the lifecycle
    for table in KEYS_AND_LOGS:
        if table in ("gate_evidence", "state"):
            continue
        a, b = (plain(rows(both[k][0], table)) for k in ("sqlite", "postgres"))
        assert a == b, table
        assert a or table == "night_runs", f"{table} is empty, so nothing was compared"
    a, b = ({r["key"]: without_clock(json.loads(r["value"])) for r in rows(both[k][0], "state") if not r["key"].endswith("_at")} for k in ("sqlite", "postgres"))
    assert a == b
    evidence = [rows(both[k][0], "gate_evidence") for k in ("sqlite", "postgres")]
    assert [r["event_row"] for r in evidence[0]] == [r["event_row"] for r in evidence[1]]


@needs_postgres
def test_the_api_answers_the_same(both, monkeypatch):
    answers = []
    for kind in ("sqlite", "postgres"):
        path, config = both[kind]
        monkeypatch.setenv("OPS_CONFIG", str(config))
        monkeypatch.setenv("BLOODCAST_STORE_URL", URL if kind == "postgres" else "")
        monkeypatch.setenv("BLOODCAST_OPS_DB", str(path) if kind == "sqlite" else "/nonexistent.db")
        client = TestClient(api_mod.app)
        pages = {p: client.get(p) for p in ("/health", "/envs", "/operations", "/metrics", "/export.zip")}
        assert {p: r.status_code for p, r in pages.items()} == dict.fromkeys(pages, 200)
        assert "Query failed" not in pages["/operations"].text and "bloodcast_store_up 1.0" in pages["/metrics"].text
        answers.append([line for line in pages["/metrics"].text.splitlines()
                        if line.startswith("bloodcast_") and "timestamp" not in line and "request" not in line])
    assert answers[0] == answers[1] and len(answers[0]) > 8


@needs_postgres
def test_a_loaded_store_is_the_same_store(both, place):
    source = both["sqlite"][0]
    counts = copy_to_postgres(source, place)
    assert counts["forecasts"] >= NIGHTS
    for table in KEYS_AND_LOGS:
        assert rows(source, table) == rows(place, table), table
    store = Store(place)
    last = store.query("SELECT MAX(rowid) AS n FROM model_events")[0]["n"]
    store.event("2019-12-01", "pause", 1)
    assert store.query("SELECT MAX(rowid) AS n FROM model_events")[0]["n"] == last + 1  # new rows continue after the copied ones
    store.commit()
    store.close()
    with pytest.raises(BackupError, match="already has rows"):
        copy_to_postgres(source, place)


@needs_postgres
def test_values_come_back_as_sqlite_gives_them(place, tmp_path):
    got = []
    for where in (tmp_path / "a.db", place):
        s = Store(where)
        s.insert("monitoring", {"date": "2019-01-01", "model_version": 3, "score": 0.1 + 0.2, "covered": True, "rolling_score": float("nan")})
        s.insert("monitoring", {"date": "2019-01-01", "model_version": 4, "score": 1 / 3, "covered": False}, replace=True)
        s.event("2019-01-01", "promote", 7, replaced="3", text="100% ? :x é")
        s.insert("gate_evidence", {"event_row": 1, "files": b"\x00\xff zip"})
        s.set_state({"a": 1})
        s.set_state({"a": [1.5, None]})
        s.commit()
        assert "rowid" not in rows(where, "monitoring")[0]
        assert rows(where, "gate_evidence") == [{"event_row": 1, "files": b"\x00\xff zip"}]
        got.append((rows(where, "monitoring")[0] | {"recorded_at": 0}, rows(where, "model_events")[0]["details"], s.get_state(),
                    s.query("SELECT COUNT(*) AS n, SUM(covered) AS s, AVG(covered) AS a, MAX(score) > 0.2 AS b FROM monitoring"),
                    s.query("SELECT rowid FROM model_events WHERE event = 'promote' AND json_extract(details, '$.replaced')=? AND model_version=?", ("3", 7))))
        s.close()
    assert got[0] == got[1]


@needs_postgres
def test_a_failed_night_leaves_nothing_but_its_attempt(place):
    store = Store(place)
    attempt = night_started(place, "2019-01-02", "run")
    with pytest.raises(RuntimeError), store.write():
        store.set_state({"a": 1})
        raise RuntimeError("source unreachable")
    night_finished(place, attempt, RuntimeError("source unreachable"))
    assert store.get_state() == {}
    store.close()
    [row] = rows(place, "night_runs")
    assert (row["status"], row["error_class"]) == ("failed", "RuntimeError")
    night_started(place, "2019-01-03", "killed")
    close_stale_attempts(place)
    assert [r["status"] for r in rows(place, "night_runs")] == ["failed", "interrupted"]


@needs_postgres
def test_two_writers_take_turns_and_a_reader_never_waits(place):
    first, second = Store(place), Store(place)
    first.set_state({"n": 1})
    first.commit()
    order = []

    def later():
        with second.write():
            order.append(second.get_state()["n"])
            second.set_state({"n": 3})

    with first.write():
        first.set_state({"n": 2})
        thread = threading.Thread(target=later)
        thread.start()
        time.sleep(0.5)
        assert order == []
        reader = Store(place, readonly=True)
        assert reader.get_state() == {"n": 1}
        with pytest.raises(sqlite3.OperationalError):
            reader.conn.execute("INSERT INTO state VALUES (99, 'x', '1')")
        reader.conn.close()
    thread.join(10)
    assert order == [2] and first.get_state() == {"n": 3}
    first.close()
    second.close()


@needs_postgres
def test_a_missing_store_and_a_missing_server_are_told_apart(place):
    assert database.exists(place) is False
    with pytest.raises(sqlite3.OperationalError):
        database.exists("postgresql://postgres@127.0.0.1:1/postgres#x")


@needs_postgres
def test_the_export_holds_every_table(both):
    import io
    import zipfile

    names = [set(zipfile.ZipFile(io.BytesIO(export_zip(both[k][0]))).namelist()) for k in ("sqlite", "postgres")]
    assert names[0] == names[1] != set()


def test_the_address_of_a_store(monkeypatch, tmp_path):
    ops = {"store_name": "Prod_2019", "store_dir": str(tmp_path)}
    monkeypatch.delenv("BLOODCAST_STORE_URL", raising=False)
    monkeypatch.delenv("BLOODCAST_STORE_DIR", raising=False)
    assert database.configured(ops) == tmp_path / "Prod_2019.db"
    monkeypatch.setenv("BLOODCAST_STORE_URL", "postgresql://db.test/bloodcast")
    assert database.configured(ops) == "postgresql://db.test/bloodcast#prod_2019"
    for bad in ("mysql://db.test/x", "postgresql://db.test/x#y"):
        with pytest.raises(ValueError):
            database.location(bad, "a")
    with pytest.raises(ValueError):
        database.location("postgresql://db.test/x", 'a"; DROP SCHEMA public')


def test_hospital_data_never_goes_to_a_database_server():
    private = {"name": "hospital_demand", "path": "data/private/x.csv"}
    with pytest.raises(PrivacyError):
        check_store_url("postgresql://db.test/x", private, "configs/hospital.yaml")
    check_store_url("", private, "configs/hospital.yaml")
