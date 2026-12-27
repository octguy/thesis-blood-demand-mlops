"""The operational store in a real PostgreSQL: the same nights give the same rows as in SQLite.

Needs an empty throwaway database: BLOODCAST_TEST_POSTGRES=postgresql://postgres@127.0.0.1:5432/postgres. With that
variable set, tests/test_operator_page.py also runs every dashboard query on both databases and compares the rows.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import mlflow
import pandas as pd
import pytest
import yaml
from fastapi.testclient import TestClient

from bloodcast import api as api_mod
from bloodcast.ops import database, entry, received
from bloodcast.ops.daily import bootstrap, load_context, run_day
from bloodcast.ops.store import (
    ENTRY_TABLES,
    KEYS_AND_LOGS,
    BackupError,
    Store,
    close_stale_attempts,
    copy_from_postgres,
    copy_to_postgres,
    export_zip,
    night_finished,
    night_started,
    verify_backup,
)
from bloodcast.privacy import PrivacyError, check_store_url

sys.path.insert(0, str(Path(__file__).parent))
from test_daily import _fake_zenodo  # noqa: E402

URL = os.environ.get("BLOODCAST_TEST_POSTGRES", "")
needs_postgres = pytest.mark.skipif(not URL, reason="BLOODCAST_TEST_POSTGRES is not set")
NIGHTS = 24
CLOCK = {"recorded_at", "issued_at", "started_at", "finished_at", "seconds", "attempt_id", "trace_id", "flow_run_id", "run_id", "step_seconds", "decision_runs", "configurations", "runner_id"}


@pytest.fixture
def place():
    schema = f"t_{uuid.uuid4().hex}"
    yield f"{URL}#{schema}"
    if not URL:  # the SQLite half of a test runs without a PostgreSQL server, and then there is no schema to drop
        return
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
        # The last three are written by the nightly flow, not by run_day: test_the_daily_feed_goes_on_from_a_new_machine_every_night.
        assert a or table in ("night_runs", "received_days", "data_versions"), f"{table} is empty, so nothing was compared"
    a, b = ({r["key"]: without_clock(json.loads(r["value"])) for r in rows(both[k][0], "state") if not r["key"].endswith("_at") and r["key"] not in CLOCK} for k in ("sqlite", "postgres"))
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
        every = [p for p, methods in client.get("/openapi.json").json()["paths"].items() if "get" in methods and "{" not in p]
        assert "/monitoring" in every
        assert {p: s for p in every if (s := client.get(p, params={"start": "2019-01-01", "end": "2019-01-31"} if p == "/forecasts" else {}).status_code) != 200} == {}
        scored = [{k: v for k, v in r.items() if k not in CLOCK} for r in client.get("/monitoring").json()]
        assert scored
        answers.append(scored + [line for line in pages["/metrics"].text.splitlines()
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


# ---------------------------------------------------------------- the AWS jobs (bloodcast.cloud), with a folder as S3

class FolderS3:
    """The four calls bloodcast.cloud makes. Object names stay plain text, as in S3."""

    def __init__(self, root):
        self.root = root

    def _path(self, bucket, key):
        return self.root / bucket / key

    def download_file(self, bucket, key, target):
        Path(target).write_bytes(self._path(bucket, key).read_bytes())

    def upload_file(self, source, bucket, key):
        self._path(bucket, key).parent.mkdir(parents=True, exist_ok=True)
        self._path(bucket, key).write_bytes(Path(source).read_bytes())

    def keys(self, bucket, prefix=""):
        root = self.root / bucket
        return [k for p in sorted(root.rglob("*")) if p.is_file() and (k := p.relative_to(root).as_posix()).startswith(prefix)]

    def get_paginator(self, _):
        folder = self

        class Pages:
            def paginate(self, Bucket, Prefix):  # noqa: N803 - the names boto3 uses
                yield {}
                yield {"Contents": [{"Key": k} for k in folder.keys(Bucket, Prefix)]}

        return Pages()


@pytest.fixture
def aws(both, tmp_path, monkeypatch):
    """An empty database and bucket, and the history of the SQLite nights as an archive."""
    from bloodcast import cloud
    from bloodcast.ops.store import create_backup

    path, config = both["sqlite"]
    home = path.parents[1]
    mlflow_part, source = tmp_path / "mlflow", tmp_path / "source"
    for folder in (mlflow_part, source):
        folder.mkdir()
    (mlflow_part / "mlflow.db").write_bytes((home / "mlflow.db").read_bytes())
    (mlflow_part / "artifacts").symlink_to(home / "artifacts")
    (source / "fake.csv").write_bytes((home / "fake.csv").read_bytes())
    parts = {"ops": path.parent, "mlflow": tmp_path / "whole", "source": source}
    shutil.copytree(mlflow_part, parts["mlflow"])
    create_backup(parts, tmp_path / "backup")
    archive = tmp_path / "history.tar"
    with tarfile.open(archive, "w") as tar:
        tar.add(tmp_path / "backup", arcname=".")

    name = f"aws_{uuid.uuid4().hex[:12]}"
    admin = database.connect(URL, 10)
    admin.script(f'CREATE DATABASE "{name}"')
    url = f"{URL.rpartition('/')[0]}/{name}"
    s3 = FolderS3(tmp_path / "s3")
    monkeypatch.setattr(cloud, "_s3", lambda: s3)
    monkeypatch.setattr(cloud, "_wait_for_mlflow", lambda: None)
    for key, value in {"OPS_CONFIG": str(config), "BLOODCAST_STORE_URL": url, "BLOODCAST_FILES": "s3://files",
                       "MLFLOW_BACKEND_STORE_URI": url.replace("postgresql:", "postgresql+psycopg:"),
                       "MLFLOW_TRACKING_URI": url.replace("postgresql:", "postgresql+psycopg:")}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(database, "READER", f"reader_{name}")
    yield cloud, s3, archive, f"{url}#{path.stem}", path
    admin.script(f'DROP DATABASE "{name}" WITH (FORCE)')
    admin.script(f'DROP ROLE IF EXISTS "{database.READER}"')
    admin.close()


@needs_postgres
def test_a_history_loads_and_comes_back_as_a_backup(aws, tmp_path, capsys):
    cloud, s3, archive, place, original = aws
    assert cloud.main(["night"]) == 1 and "load a history first" in capsys.readouterr().out
    assert cloud.main(["load", str(archive)]) == 0
    assert cloud.main(["load", str(archive)]) == 1  # never over an existing history
    assert "already has a history" in capsys.readouterr().out

    address = cloud.save()
    work = tmp_path / "again"
    with tarfile.open(s3.root / "files" / address.removeprefix("s3://files/")) as tar:
        tar.extractall(work, filter="data")
    verify_backup(work)
    for table in KEYS_AND_LOGS:
        assert rows(original, table) == rows(place, table) == rows(work / "ops" / original.name, table), table
    before, after = (sqlite3.connect(p) for p in (tmp_path / "whole/mlflow.db", work / "mlflow/mlflow.db"))
    names = [r[0] for r in before.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    filled = 0
    for name in names:
        pair = [sorted(map(repr, c.execute(f'SELECT * FROM "{name}"'))) for c in (before, after)]
        assert pair[0] == pair[1], name
        filled += bool(pair[0])
    assert filled > 10
    files = lambda root: {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert files(tmp_path / "whole/artifacts") == files(work / "mlflow/artifacts") != {}


@needs_postgres
def test_going_back_to_a_backup_saves_the_present_first(aws, capsys):
    cloud, s3, archive, place, original = aws
    assert cloud.main(["load", str(archive)]) == 0
    store = Store(place)
    store.event("2019-12-01", "pause", 1)
    store.commit()
    store.close()
    assert cloud.main(["load", str(archive), "--replace"]) == 0, capsys.readouterr().out
    assert rows(place, "model_events") == rows(original, "model_events")
    assert len(s3.keys("files", "backups/")) == 1
    s3.root.joinpath("files", s3.keys("files", "backups/")[0]).rename(archive)
    assert cloud.main(["load", str(archive), "--replace"]) == 0
    assert rows(place, "model_events")[-1]["event"] == "pause"


@needs_postgres
def test_the_server_can_add_runs_after_a_load(aws):
    """The sequences continue after the copied rows; otherwise the first new experiment would fail."""
    cloud, _, archive, _, _ = aws
    assert cloud.main(["load", str(archive)]) == 0
    client = mlflow.MlflowClient(os.environ["MLFLOW_BACKEND_STORE_URI"])
    known = {e.experiment_id for e in client.search_experiments()}
    assert client.create_experiment("new", artifact_location="/tmp/none") not in known


@needs_postgres
def test_only_one_tick_can_retry_a_killed_night(place):
    from bloodcast import cloud

    now = datetime.now(UTC).replace(microsecond=0)
    store = Store(place)
    store.set_state({"last_run_day": None})
    store.close()
    assert cloud._claim(place, now)
    assert not cloud._claim(place, now + timedelta(minutes=14))
    retry = now + timedelta(minutes=15)
    with received.owned(place) as mine:
        assert mine and not cloud._claim(place, retry)
        assert not cloud._claim(place, now + timedelta(hours=13))
    # The worker died without saving its first forecast or releasing its claim.
    together = threading.Barrier(2)

    def tick(_):
        together.wait(timeout=10)
        return cloud._claim(place, retry)

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(tick, range(2))) == [False, True]
    cloud._release_claim(place, now)  # a late exit must not clear the winner's claim
    assert not cloud._claim(place, retry + timedelta(minutes=1))


@needs_postgres
def test_old_and_new_schedulers_share_the_timestamp(place):
    from bloodcast import cloud

    now = datetime.now(UTC).replace(microsecond=0)
    store = Store(place)
    try:
        store.set_state({cloud.CLAIM: now.isoformat(), "last_run_day": None})
        store.commit()
        assert not cloud._claim(place, now + timedelta(hours=11))
        later = now + timedelta(hours=12)
        assert cloud._claim(place, later)
        # On rollback the old scheduler reads and writes only this timestamp.
        assert datetime.fromisoformat(store.get_state()[cloud.CLAIM]) == later
        store.set_state({cloud.CLAIM: (later + timedelta(days=1)).isoformat()})
        store.commit()
        assert not cloud._claim(place, later + timedelta(days=1, hours=1))
    finally:
        store.close()


@needs_postgres
def test_one_tick_is_one_night(aws, monkeypatch, capsys):
    cloud, s3, archive, place, _ = aws
    assert cloud.main(["load", str(archive)]) == 0
    calls = []
    monkeypatch.setattr(cloud, "_flows", lambda *a: calls.append(a) or (1 if len(calls) == 1 else 0))
    assert cloud.main(["night"]) == 1 and "NIGHT FAILED" in capsys.readouterr().out and not s3.keys("files", "backups/")
    assert cloud.main(["night"]) == 0  # a failed night can be started again at once
    assert "NIGHT OK" in capsys.readouterr().out and len(s3.keys("files", "backups/")) == 1
    assert cloud.main(["night"]) == 0  # the same tick delivered twice
    assert len(calls) == 2 and "does nothing" in capsys.readouterr().out
    assert calls[0] == ("night", "--mode", "replay", "--cron", "0 20 * * *", "--store-schedule")
    assert cloud.main(["run", "rollback", "--reason", "x y", "--by", "me"]) == 0
    assert calls[-1] == ("rollback", "--reason", "x y", "--by", "me") and len(s3.keys("files", "backups/")) == 2


@needs_postgres
def test_a_night_that_fails_after_its_forecast_is_not_started_again_the_same_evening(aws, monkeypatch, capsys):
    cloud, s3, archive, place, _ = aws
    assert cloud.main(["load", str(archive)]) == 0
    calls = []

    def flows(*arguments):
        calls.append(arguments)
        store = Store(place)
        store.set_state({"last_run_day": "2019-01-25"})
        store.close()
        return 1  # the report could not be stored, for example

    monkeypatch.setattr(cloud, "_flows", flows)
    assert cloud.main(["night"]) == 1
    said = capsys.readouterr().out
    assert "NIGHT FAILED after the forecast of 2019-01-25 was saved" in said and "NIGHT OK" not in said
    assert len(s3.keys("files", "backups/")) == 1  # the new forecast is in a backup all the same
    assert cloud.main(["night"]) == 0 and "does nothing" in capsys.readouterr().out and len(calls) == 1


@needs_postgres
def test_every_backup_holds_the_data_versions_of_all_nights(aws, tmp_path, monkeypatch):
    """Each night runs on a machine of its own. The versions of all of them come together in S3 and in the backup."""
    cloud, s3, archive, place, original = aws
    from bloodcast.ops import received

    assert cloud.main(["load", str(archive)]) == 0
    for n in (1, 2):
        monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path / f"machine{n}"))
        home = received.folder(place)
        for name in (f".dvc/cache/files/md5/aa/{n}", f"nights/{n}.json", "received.csv", "night.lock", ".dvc/tmp/lock"):
            (home / name).parent.mkdir(parents=True, exist_ok=True)
            (home / name).write_text(str(n))
        address = cloud.save()
    wanted = {".dvc/cache/files/md5/aa/1": "1", ".dvc/cache/files/md5/aa/2": "2", "nights/1.json": "1", "nights/2.json": "2", "received.csv": "2"}
    work = tmp_path / "again"
    with tarfile.open(s3.root / "files" / address.removeprefix("s3://files/")) as tar:
        tar.extractall(work, filter="data")
    home = received.folder(work / "ops" / original.name)  # where a laptop looks for them
    assert {p.relative_to(home).as_posix(): p.read_text() for p in home.rglob("*") if p.is_file()} == wanted
    shutil.rmtree(s3.root / "files/versions")
    with tarfile.open(tmp_path / "again.tar", "w") as tar:
        tar.add(work, arcname=".")
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path / "machine3"))
    assert cloud.main(["load", str(tmp_path / "again.tar"), "--replace"]) == 0
    assert s3.keys("files", "versions/") == sorted(f"versions/{name}" for name in wanted)


@needs_postgres
def test_a_store_from_before_the_later_tables_can_be_saved_upgraded_and_read(aws, monkeypatch):
    from bloodcast.ops.store import LATER_TABLES

    cloud, s3, archive, place, _ = aws
    monkeypatch.setenv("BLOODCAST_READER_PASSWORD", "x")
    assert cloud.main(["load", str(archive)]) == 0
    old = database.connect(place, 10)
    for table in LATER_TABLES:
        old.script(f"DROP TABLE {table}")
    old.script("ALTER TABLE night_details DROP COLUMN evidence")
    old.close()
    assert cloud.main(["save"]) == 0 and len(s3.keys("files", "backups/")) == 1
    Store(place).close()  # as the first night of the new version does
    reader = place.replace("postgres@", f"{database.READER}@")
    assert [rows(reader, table) for table in LATER_TABLES] == [[], []]
    assert len(export_zip(reader)) > 1000


@needs_postgres
def test_the_reader_reads_the_store_and_nothing_else(aws, monkeypatch):
    cloud, _, archive, place, _ = aws
    monkeypatch.setenv("BLOODCAST_READER_PASSWORD", "it's %s a \"test\"")
    assert cloud.main(["load", str(archive)]) == 0
    reader = place.replace("postgres@", f"{database.READER}@")
    store = Store(reader, readonly=True)
    assert store.get_state()["champion"] and database.exists(reader)
    with pytest.raises(sqlite3.OperationalError, match="permission denied"):
        store.conn.execute("SELECT * FROM public.runs")
    with pytest.raises(sqlite3.OperationalError, match="permission denied"):
        store.conn.execute("SELECT * FROM entries")
    store.conn.close()
    owner = database.connect(place, 10)
    owner.script(f"DROP TABLE {', '.join(ENTRY_TABLES)}")
    owner.close()
    Store(place).close()  # made again by a later version: the reader is given new tables, but never the entry log
    store = Store(reader, readonly=True)
    for table in ENTRY_TABLES:
        with pytest.raises(sqlite3.OperationalError, match="permission denied"):
            store.conn.execute(f"SELECT * FROM {table}")
    store.conn.close()
    writer = database.connect(reader, 5)
    writer.script("SET default_transaction_read_only = off")
    with pytest.raises(sqlite3.OperationalError, match="permission denied"):
        writer.execute("DELETE FROM alerts")
    writer.close()


def _enter(place, day="2018-12-31", used_from="2019-01-01"):
    with received.log_for(place) as log:
        log.execute("INSERT INTO entries (day, action, emergency, regular, old_known, confirmed, entered_by, entered_at, dvc_md5, file_sha256, used_from) "
                    "VALUES (?, 'sửa', 4, 21, 1, 0, 'lan', '2026-01-01', 'a', 'b', ?)", (day, used_from))
        log.commit()


@needs_postgres
def test_entries_beside_an_empty_state_are_a_history_too(aws, tmp_path, capsys):
    """A replay that started over and stopped leaves them. Nothing in S3 may change before they are saved."""
    cloud, s3, archive, place, _ = aws
    assert cloud.main(["load", str(archive)]) == 0
    _enter(place)
    Store(place, reset=True).close()
    before = {key: (s3.root / "files" / key).read_bytes() for key in s3.keys("files", "")}
    assert cloud.main(["load", str(archive)]) == 1 and "already has a history" in capsys.readouterr().out
    assert {key: (s3.root / "files" / key).read_bytes() for key in s3.keys("files", "")} == before
    assert cloud.main(["load", str(archive), "--replace"]) == 0, capsys.readouterr().out
    with received.log_for(place) as log:
        assert log.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 0
    assert len(s3.keys("files", "backups/")) == 1
    with tarfile.open(s3.root / "files" / s3.keys("files", "backups/")[0]) as tar:
        tar.extractall(tmp_path / "saved", filter="data")
    logs = list((tmp_path / "saved").rglob("entries.db"))
    assert len(logs) == 1 and [r[0] for r in sqlite3.connect(logs[0]).execute("SELECT entered_by FROM entries")] == ["lan"]


@needs_postgres
def test_an_old_entry_log_never_replaces_the_one_of_a_backup(aws, tmp_path, monkeypatch):
    """The data folder of a laptop has its log as a file; on AWS the log is in the store."""
    cloud, s3, archive, place, _ = aws
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path / "machine"))
    assert cloud.main(["load", str(archive)]) == 0
    home = received.folder(place)
    home.mkdir(parents=True, exist_ok=True)
    (home / "entries.db").write_bytes(b"older")
    (home / "received.csv").write_text("1")
    _enter(place)
    with tarfile.open(s3.root / "files" / cloud.save().removeprefix("s3://files/")) as tar:
        tar.extractall(tmp_path / "saved", filter="data")
    assert s3.keys("files", "versions/") == ["versions/received.csv"]
    log = next((tmp_path / "saved").rglob("entries.db"))
    assert sqlite3.connect(log).execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 1


@needs_postgres
def test_a_role_that_does_not_own_the_store(place, tmp_path):
    """It may use a schema made for it. And a table it may not read stops a backup; it is not left out of it."""
    name = place.split("#")[1]
    role, theirs = f"night_{name}", place.replace("postgres@", f"night_{name}@")
    admin = database.connect(place, 10)
    try:
        admin.script(f'CREATE SCHEMA "{name}"; CREATE ROLE "{role}" LOGIN; GRANT USAGE, CREATE ON SCHEMA "{name}" TO "{role}"')
        with received.log_for(theirs):
            pass
        Store(theirs).close()
        _enter(place)
        admin.script("ALTER TABLE entries OWNER TO postgres")
        with pytest.raises(sqlite3.OperationalError, match="permission denied"):
            copy_from_postgres(theirs, tmp_path / "copy.db")
    finally:
        admin.script(f'DROP SCHEMA "{name}" CASCADE; DROP ROLE "{role}"')
        admin.close()


@needs_postgres
def test_source_data_that_does_not_belong_to_the_history_is_refused(aws, tmp_path, monkeypatch, capsys):
    cloud, s3, archive, place, _ = aws
    monkeypatch.setattr(cloud, "_state", lambda p: {"release": {"data_sha256": "0" * 64}})
    assert cloud.main(["load", str(archive)]) == 1
    assert "not the data this history was made from" in capsys.readouterr().out and not s3.root.exists()


def test_every_table_of_the_schema_is_copied_and_can_be_replaced_by_key():
    from bloodcast.ops.store import KEYS, SCHEMA

    tables = {line.split()[5] for line in SCHEMA.splitlines() if line.startswith("CREATE TABLE")}
    assert tables == set(KEYS_AND_LOGS)
    assert {"received_days", "data_versions"} <= set(KEYS)


def test_the_files_of_a_night_never_take_the_address_of_the_database_for_a_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path))
    assert received.folder("postgresql://host:5432/bloodcast#prod_2019") == tmp_path / "prod_2019-data"


def _feed_config(tmp, name):
    """A configuration like the one on AWS: a daily feed and the usual gate, on invented data."""
    _fake_zenodo(tmp / "fake.csv", end="2019-03-31")
    (tmp / "pipe.yaml").write_text(yaml.safe_dump({
        "models": [], "source": {"name": "zenodo_platelet", "path": str(tmp / "fake.csv"), "start_date": "2017-01-01"},
        "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], "same_day_exogenous": False}}))
    ops = {
        "pipeline_config": str(tmp / "pipe.yaml"), "target_series": "platelet_total", "quantiles": [0.1, 0.5, 0.9], "experiment": "feed", "store_name": name, "daily_feed": True,
        "model": {"kind": "gradient_boosting", "params": {"max_iter": 5, "random_state": 0}},
        "initial_validation": {"start": "2018-12-25", "end": "2018-12-31"}, "simulation": {"start": "2019-01-01", "end": "2019-03-31"},
        "monitoring": {"window_days": 7, "psi_window_days": 14, "psi_bins": 5, "psi_reference_days": 90, "psi_every_days": 7,
                       "rules": {"score_ratio_warning": 1.3, "coverage_drop": 0.1, "psi_warning": 0.1, "psi_critical": 0.25}},
        "retraining": {"schedule_days": 100, "min_days_between": 7, "trigger_rules": [], "gate": {"days": 7, "refit_days": 7, "tolerance": 0.5}, "shadow_days": 4},
        "calibration": {"window_days": 7, "gamma": 0.01}, "registered_model": "feed", "store_dir": str(tmp / "ops"), "mlflow_tracking_uri": f"sqlite:///{tmp / 'mlflow.db'}",
    }
    (tmp / "ops.yaml").write_text(yaml.safe_dump(ops))
    return str(tmp / "ops.yaml"), ops


@needs_postgres
def test_the_daily_feed_goes_on_from_a_new_machine_every_night(tmp_path, monkeypatch):
    """On AWS each night starts on an empty machine and only the database remembers. The forecasts are those of a SQLite store
    on one machine, and the history still fits its source data, unless a past day was changed."""
    from bloodcast import cloud, flows

    monkeypatch.setenv("BLOODCAST_ALLOW_DIRTY", "1")
    old, seen, name = mlflow.get_tracking_uri(), {}, f"f_{uuid.uuid4().hex[:12]}"
    try:
        for kind in ("sqlite", "postgres"):
            home = tmp_path / kind
            home.mkdir()
            config, ops = _feed_config(home, name)
            monkeypatch.setenv("BLOODCAST_STORE_URL", URL if kind == "postgres" else "")
            mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
            mlflow.create_experiment("feed", artifact_location=str(home / "artifacts"))
            for n in range(-1, 4):
                monkeypatch.setenv("BLOODCAST_STORE_DIR", str(home / (f"machine{n}" if kind == "postgres" else "ops")))
                day = pd.Timestamp("2019-01-01") + pd.Timedelta(days=max(n, 0))
                ctx = flows._load.fn(config, reset=n < 0, before=day)
                try:
                    if n < 0:
                        bootstrap(ctx, day)
                    flows._release_gate(ctx, ctx.store.get_state(), config, bootstrapping=n < 0)
                    if n >= 0:
                        flows.night.fn(ctx, str(day.date()))
                finally:
                    ctx.store.close()
                if n == 1:
                    saved = entry.save(config, "2019-01-02", 8, 23, reason="typing", by="lan")
                    if kind == "postgres":
                        shutil.rmtree(received.folder(database.configured(ops)))
            store = Store(database.configured(ops), readonly=True)
            [version] = store.query("SELECT dvc_md5, file_sha256 FROM data_versions WHERE forecast_date = '2019-01-03'")
            assert version == {key: saved[key] for key in version}
            assert not store.get_state().get("outcomes_pending"), kind  # the results of each model reached MLflow
            seen[kind] = [store.query(q) for q in (
                "SELECT target_date, role, forecast, lower, upper, served_lower, served_upper FROM forecasts ORDER BY target_date, role",
                "SELECT date, sha256 FROM received_days ORDER BY date", "SELECT forecast_date, dvc_md5, last_data_date FROM data_versions ORDER BY forecast_date")]
            store.conn.close()
        assert seen["postgres"] == seen["sqlite"] and [len(rows) for rows in seen["sqlite"]] == [4, 733, 4]
        assert entry.history(config)[0]["entered_by"] == "lan"
        assert not list((tmp_path / "postgres").rglob("entries.db"))
        full = tmp_path / "sqlite/fake.csv"
        cloud._check_source(ops, tmp_path / f"sqlite/ops/{name}.db", full)
        lines = full.read_text().splitlines()
        lines[100] = lines[100].rsplit(",", 1)[0] + ",999"
        full.write_text("\n".join(lines) + "\n")
        with pytest.raises(cloud.CloudError, match="not the data"):
            cloud._check_source(ops, tmp_path / f"sqlite/ops/{name}.db", full)
    finally:
        mlflow.set_tracking_uri(old)
        conn = database.connect(f"{URL}#{name}", 10)
        conn.script(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')
        conn.close()


@pytest.fixture
def desk(tmp_path, place, monkeypatch):
    config, _ = _feed_config(tmp_path, place.split("#")[1])
    monkeypatch.setenv("BLOODCAST_STORE_URL", URL)
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path / "first"))
    store = Store(place)
    store.set_state({"ops_start": "2019-01-01", "last_run_day": "2019-01-01"})
    store.close()
    return config


@needs_postgres
def test_a_save_during_a_night_waits_only_for_the_read(desk, place, monkeypatch):
    from types import SimpleNamespace

    from test_entry import page, signed_in

    target = received.folder(place) / "received.csv"
    source = entry.Desk(desk).source
    received.receive(source, target, "2019-01-02", night=True, store_path=place)
    before = target.read_bytes()
    store = Store(place)
    try:
        with store.write():
            store.set_state({"last_run_day": "2019-01-02"})
            saved = entry.save(desk, "2019-01-01", 9, 21, by="lan", reason="typing")
            assert not saved["in_time"] and saved["used_from"] == "2019-01-03"
            client = signed_in(page(SimpleNamespace(cfg=desk), monkeypatch))
            assert "đang chạy" in client.get("/").text
    finally:
        store.close()
    received.give_up(place)
    received.receive(source, target, "2019-01-02", store_path=place)
    assert target.read_bytes() == before
    received.receive(source, target, "2019-01-03", store_path=place)
    assert b",9,21\n" in target.read_bytes().splitlines(keepends=True)[-2]
    assert entry.history(desk)[0]["first_night"] == "2019-01-03"


@needs_postgres
def test_a_dead_night_releases_ownership_and_its_late_entries(desk, place, tmp_path, monkeypatch):
    code = """
import sys
from bloodcast.ops import received
_, source, place = received.upstream(sys.argv[1])
with received.owned(place) as mine:
    assert mine
    received.receive(source, received.folder(place) / 'received.csv', '2019-01-02', night=True, store_path=place)
    print('ready', flush=True)
    sys.stdin.read()
"""
    with subprocess.Popen([sys.executable, "-c", code, desk], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        try:
            assert child.stdout.readline() == "ready\n"
            monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path / "other"))
            with received.owned(place) as mine:
                assert not mine
        finally:
            child.kill()
    with received.owned(place) as mine:
        assert mine
        assert not entry.save(desk, "2019-01-01", by="lan", unknown=True, reason="typing")["in_time"]
        assert not received.marked_unknown(place, "2019-01-02")
        received.give_up(place)
        assert received.marked_unknown(place, "2019-01-02")["2019-01-01"]["entered_by"] == "lan"
        assert entry.history(desk)[0]["first_night"] == "2019-01-02"
        Store(place, reset=True).close()
        assert received.marked_unknown(place, "2019-01-02")


@needs_postgres
@pytest.mark.parametrize("day, loads", [("2018-12-31", True), ("2018-12-30", False)])
def test_a_backup_from_before_the_first_night_knows_what_was_entered_since(desk, place, tmp_path, day, loads):
    """The history began with the file as it was. A number entered since then waits for the first night; another change
    of the file is still refused."""
    from bloodcast import cloud

    ops, source, _ = received.upstream(desk)
    store = Store(place)
    with store.write():
        store.set_state({"last_run_day": None, "release": {"data_sha256": "0" * 64}})
        digests = received.day_digests(received.read(source, received.file_until(source, {}, "2019-01-01")))
        if not loads:
            digests[day] = "0" * 64
        received.remember(store, digests, None)
    store.close()
    entry.save(desk, "2018-12-31", 7, 22, by="lan", reason="typing")
    local = tmp_path / f"{place.split('#')[1]}.db"
    copy_from_postgres(place, local)
    if loads:
        cloud._check_source(ops, local, Path(source["path"]))
    else:
        with pytest.raises(cloud.CloudError, match="not the data"):
            cloud._check_source(ops, local, Path(source["path"]))


@needs_postgres
def test_two_saves_see_each_other_in_order(desk):
    from concurrent.futures import ThreadPoolExecutor

    start = threading.Barrier(2)

    def save(name):
        start.wait()
        try:
            entry.save(desk, "2019-01-01", 10, 22, by=name, reason="typing")
        except entry.Refused as exc:
            assert "đã được ghi đúng như vậy" in str(exc)
            return False
        return True

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(save, ("lan", "mai"))) == 1
    assert len(entry.history(desk)) == 1


@needs_postgres
def test_entry_log_round_trip_preserves_ids_and_cutoffs(desk, place, tmp_path, monkeypatch):
    source = entry.Desk(desk).source
    target = received.folder(place) / "received.csv"
    received.receive(source, target, "2019-01-02", night=True, store_path=place)
    entry.confirm(desk, "2019-01-01", by="lan")
    received.give_up(place)
    history = entry.history(desk)
    assert received.confirmation(place, "2019-01-01", "2019-01-02") == history[0]
    local = tmp_path / f"{place.split('#')[1]}.db"
    counts = copy_from_postgres(place, local)
    assert all(counts[name] == 1 for name in ENTRY_TABLES)
    monkeypatch.setenv("BLOODCAST_STORE_URL", "")
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path))
    assert entry.history(desk) == history
    with pytest.raises(BackupError, match="already has rows"):
        copy_to_postgres(local, place)
    with database.connect(place, 10) as conn:
        conn.script(f'DROP SCHEMA "{conn.schema}" CASCADE')
    conn.close()
    monkeypatch.setenv("BLOODCAST_STORE_URL", URL)
    assert copy_to_postgres(local, place) == counts
    assert entry.history(desk) == history
    received.receive(source, target, "2019-01-02", night=True, store_path=place)
    entry.confirm(desk, "2019-01-01", by="mai")
    received.give_up(place)
    assert [(r["id"], r["first_night"]) for r in entry.history(desk)] == [(2, "2019-01-02"), (1, "2019-01-02")]


@needs_postgres
def test_a_failed_csv_save_rolls_back_the_whole_table(desk, monkeypatch):
    add = entry._add

    def fail_after_insert(log, row):
        add(log, row)
        if row["day"] == "2019-01-01":
            raise RuntimeError("interrupted")

    monkeypatch.setattr(entry, "_add", fail_after_insert)
    table = "ngay,cap_cuu,thuong,ly_do\n31/12/2018,9,20,typing\n01/01/2019,8,23,typing"
    with pytest.raises(RuntimeError, match="interrupted"):
        entry.save_csv(desk, table, by="lan")
    assert entry.history(desk) == []


@needs_postgres
def test_a_study_never_empties_the_store_of_a_deployment(both, monkeypatch):
    path, config = both["postgres"]
    monkeypatch.setenv("BLOODCAST_STORE_URL", URL)
    before, old = rows(path, "forecasts"), mlflow.get_tracking_uri()
    try:
        with pytest.raises(RuntimeError, match="is not emptied"):
            load_context(str(config), reset=True)
        assert rows(path, "forecasts") == before != []
        assert mlflow.MlflowClient(yaml.safe_load(config.read_text())["mlflow_tracking_uri"]).get_registered_model("both")
    finally:
        mlflow.set_tracking_uri(old)


@pytest.mark.parametrize("kind", ["sqlite", pytest.param("postgres", marks=needs_postgres)])
def test_an_mlflow_error_does_not_keep_the_store_locked(kind, place, tmp_path, monkeypatch):
    """Otherwise the next night waits for its own process and cannot log its start."""
    from types import SimpleNamespace

    from bloodcast.ops import daily

    store = Store(place if kind == "postgres" else tmp_path / "a.db")
    store.set_state({"outcomes_pending": ["1"]})
    store.commit()

    def publish(ctx, versions, lineage):
        ctx.store.set_state({"reached_mlflow": True})
        raise mlflow.exceptions.MlflowException("stopped answering")

    monkeypatch.setattr(daily, "sync_run_outcomes", publish)
    monkeypatch.setattr(daily, "_unmentioned", lambda *_: [])
    daily.flush_run_outcomes(SimpleNamespace(store=store))
    assert not store.conn.in_transaction
    assert store.get_state() == {"outcomes_pending": ["1"], "reached_mlflow": True}  # still to be repeated
    monkeypatch.setattr("bloodcast.ops.store.NIGHT_LOG_TIMEOUT_SECONDS", 1)
    night_started(store.path, "2019-01-02")
    store.close()
    assert [r["status"] for r in rows(store.path, "night_runs")] == ["started"]


@pytest.mark.parametrize("kind", ["sqlite", pytest.param("postgres", marks=needs_postgres)])
def test_the_error_that_stopped_a_night_is_the_one_shown(kind, place, tmp_path, monkeypatch):
    import logging
    from types import SimpleNamespace

    from bloodcast import flows

    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path))
    store = Store(place if kind == "postgres" else tmp_path / "a.db")
    store.set_state({"ops_start": "2019-01-01", "last_run_day": "2019-01-04", "champion_spec": {}, "available_features": [], "shadow_days": 1, "ops_end": None})
    store.commit()
    ctx = SimpleNamespace(store=store, ops={"daily_feed": True, "simulation": {"end": "2019-01-31"}})

    def load(config, recover=False, **_):
        if recover:
            return ctx
        raise ValueError("line 7 of the source cannot be read")

    monkeypatch.setattr(flows, "_load", load)
    monkeypatch.setattr(flows, "get_run_logger", lambda: logging.getLogger("test"))
    with pytest.raises(ValueError, match="line 7 of the source"):
        flows._nights("ops.yaml", "replay", None, None)


@pytest.mark.parametrize("url", ["", "postgresql://db.test/bloodcast"])
def test_verify_reads_the_store_of_the_configuration(url, monkeypatch, tmp_path):
    import logging

    from bloodcast import flows

    config = Path(__file__).parents[1] / "configs/public/ops_zenodo_prod2019.yaml"
    for key, value in {"OPS_CONFIG": str(config), "BLOODCAST_STORE_URL": url, "BLOODCAST_STORE_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(config.parents[2])
    read = []
    monkeypatch.setattr(flows, "_verification_snapshot", lambda store: read.append(store) or b"")
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **_: None)
    monkeypatch.setattr(flows, "get_run_logger", lambda: logging.getLogger("test"))
    monkeypatch.setattr(flows, "VERIFIER", "/nonexistent.py")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow.test")
    with pytest.raises(RuntimeError):
        flows.verify_flow.fn()
    assert read == [f"{url}#prod_zenodo_2019" if url else tmp_path / "prod_zenodo_2019.db"]


def test_the_studies_refuse_the_address_of_a_deployment(monkeypatch, tmp_path):
    from bloodcast.ops.compare import compare

    for name in ("MLFLOW_TRACKING_URI", "MLFLOW_REGISTRY_URI", "MLFLOW_RUN_ID", "BLOODCAST_STORE_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BLOODCAST_STORE_URL", "postgresql://db.test/bloodcast")
    with pytest.raises(ValueError, match="store overrides"):
        compare(tmp_path / "out")
    assert not (tmp_path / "out").exists()


@needs_postgres
def test_an_old_design_is_shown_and_refused_until_the_new_history_is_loaded(aws, tmp_path, monkeypatch, capsys):
    """What a deployment meets on AWS when the design changed: the pages show the old history at once, the night refuses it before
    anything is written, `upgrade` completes the old store for the pages only, `load --replace` brings the new history, and
    the next night goes on with that one."""
    import json
    import logging

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "docker/grafana"))
    import operations_postgres

    from bloodcast import flows

    cloud, s3, archive, place, _ = aws
    old_config = Path(os.environ["OPS_CONFIG"])
    assert cloud.main(["load", str(archive)]) == 0
    conn = database.connect(place, 10)  # as a store from before these columns and records
    for column in ("runner", "runner_id", "log_url"):
        conn.script(f"ALTER TABLE night_runs DROP COLUMN {column}")
    conn.script("ALTER TABLE night_details DROP COLUMN baseline")
    conn.script("DELETE FROM state WHERE key IN ('decision_records', 'decision_runs', 'shadow_trials', 'shadow_flag', 'notes', 'configurations')")
    conn.script("INSERT INTO night_runs (attempt_id, forecast_date, started_at, status, flow_run_id) VALUES ('a', '2019-01-05', '2026-12-26T00:00:00+00:00', 'ok', 'flow-12345678')")
    conn.close()

    # The new design: a policy, another name of the model, the same store name.
    before = yaml.safe_load(old_config.read_text())
    models = {n: {"name": n, "kind": "residual_quantile", "base": b, "lookback_days": None} for n, b in (("weekly", "seasonal_naive"), ("average", "moving_average_7"))}
    pipe = yaml.safe_load(Path(before["pipeline_config"]).read_text())
    pipe["features"] |= {"level_window": 30, "level_min_periods": 10}
    home = tmp_path / "new"
    home.mkdir()
    (home / "pipe.yaml").write_text(yaml.safe_dump(pipe))
    ops = {k: v for k, v in before.items() if k not in ("retraining", "experiment", "registered_model")} | {
        "pipeline_config": str(home / "pipe.yaml"), "daily_feed": True, "experiment": "training", "registered_model": "platelet-demand", "model": models["weekly"],
        "policy": {"kind": "pool", "cadence_days": 7, "extreme_value_ratio": 50, "comparison_days": 7, "recheck_days": 7, "shadow_days": 3, "margin_percent": 0, "models": models},
        "initial_validation": {**before["initial_validation"], "refit_every_days": 7}, "store_dir": str(home / "ops"), "mlflow_tracking_uri": f"sqlite:///{home / 'mlflow.db'}"}
    config = home / "ops.yaml"
    config.write_text(yaml.safe_dump(ops, sort_keys=False))
    monkeypatch.setenv("OPS_CONFIG", str(config))
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "b" * 40)
    monkeypatch.setattr(flows, "get_run_logger", lambda: logging.getLogger("test"))
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **_: None)
    # Every job runs in this process, on the machine-local folder of this deployment.
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path / "machine"))
    monkeypatch.setattr(cloud, "_flows", lambda *a: 0 if flows.nightly_flow.fn(str(config), "replay") else 1)
    monkeypatch.setattr(cloud, "_prepare", lambda ops: None)

    def board(sql):
        store = Store(place, readonly=True)
        try:
            return store.query(sql.replace("$__from", "0").replace("$__to", "9999999999999").replace("${env}", "bloodcast-prod").replace("__MLFLOW_URL__", "http://m").replace("__PREFECT_URL__", ""))
        finally:
            store.conn.close()

    def tracked():
        """Every row that MLflow keeps."""
        admin = database.connect(place.partition("#")[0] + "#public", 10)
        try:
            names = [r[0] for r in admin.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name")]
            return {n: sorted(map(repr, admin.execute(f'SELECT t::text FROM public."{n}" t').fetchall())) for n in names}
        finally:
            admin.close()

    [night] = board(operations_postgres.FLOW_RUNS)
    assert (night["run"], night["status_link"]) == ("attempt …a", "") and "log" not in night and night["dataset"].endswith("2019-01-04")
    assert board(operations_postgres.DECISIONS) == [] and board(operations_postgres.CHALLENGER)[0]["value"] == "not recorded"

    kept, files = tracked(), s3.keys("files", "")
    stored = {t: rows(place, t) for t in ("forecasts", "model_events", "state", "night_runs")}
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "a reason does not make two designs one")
    for command in (["night"], ["run", "pause", "--reason", "x", "--by", "y"], ["answer", "add", "--day", "2019-01-24", "--unknown", "--by", "y"]):
        assert cloud.main(command) == 1
        said = capsys.readouterr().out
        assert "was made by another design" in said and "./job.sh load s3://BUCKET/history/2019.tar --replace" in said and "platelet-demand" in said
    assert cloud.main(["load", str(archive), "--replace"]) == 1 and "The history in the archive was made by another design" in capsys.readouterr().out
    assert tracked() == kept and s3.keys("files", "") == files and {t: rows(place, t) for t in stored} == stored
    monkeypatch.delenv("BLOODCAST_RELEASE_NOTE")

    with received.owned(place) as mine:
        assert mine and cloud.main(["upgrade"]) == 1 and "A night is running" in capsys.readouterr().out
    assert cloud.main(["upgrade"]) == 0  # for the pages: the old store gets its columns and its records, MLflow nothing
    told = board(operations_postgres.DECISIONS)
    assert told and told[-1]["why"] == "first model" and "/#/models/both/versions/1" in told[-1]["candidate_link"]
    assert tracked() == kept and rows(place, "forecasts") == stored["forecasts"]
    capsys.readouterr()

    # The new history, made elsewhere in files, as infra/ecs/make-history.sh does.
    with monkeypatch.context() as local:
        for name in ("BLOODCAST_STORE_URL", "MLFLOW_TRACKING_URI", "BLOODCAST_STORE_DIR"):
            local.delenv(name)
        mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
        for name in ("training", "evaluations", "nights"):
            mlflow.create_experiment({"nights": "nightly"}.get(name, name), artifact_location=str(home / "artifacts" / name))
        flows.bootstrap_flow.fn(str(config))
        for _ in range(12):
            flows.nightly_flow.fn(str(config), "replay")
    parts = {"ops": home / "ops", "mlflow": home / "mlflow", "source": home / "source"}
    for folder in ("mlflow", "source"):
        parts[folder].mkdir()
    shutil.copyfile(home / "mlflow.db", parts["mlflow"] / "mlflow.db")
    shutil.copytree(home / "artifacts", parts["mlflow"] / "artifacts")
    shutil.copyfile(pipe["source"]["path"], parts["source"] / "fake.csv")
    from bloodcast.ops.store import create_backup

    create_backup(parts, home / "backup")
    with tarfile.open(home / "new.tar", "w") as tar:
        tar.add(home / "backup", arcname=".")
    assert cloud.main(["load", str(home / "new.tar")]) == 1 and "already has a history" in capsys.readouterr().out
    assert cloud.main(["load", str(home / "new.tar"), "--replace"]) == 0, capsys.readouterr().out
    said = capsys.readouterr().out
    assert "BACKUP OK" in said and "LOADED, last night 2019-01-12" in said
    old = mlflow.get_tracking_uri()
    try:
        assert cloud.main(["night"]) == 0, capsys.readouterr().out
        assert "NIGHT OK, last forecast 2019-01-13" in capsys.readouterr().out
        store = Store(place, readonly=True)
        state, versions = store.get_state(), {r["model_version"] for r in store.query("SELECT DISTINCT model_version FROM forecasts")}
        store.conn.close()
        assert (state["policy"]["kind"], state["registered_model"], state["outcomes_pending"]) == ("pool", "platelet-demand", [])
        client = mlflow.MlflowClient(os.environ["MLFLOW_TRACKING_URI"])
        assert [m.name for m in client.search_registered_models()] == ["platelet-demand"] and versions <= {str(v.version) for v in client.search_model_versions("name='platelet-demand'")}
        assert not [e.name for e in client.search_experiments() if e.name.startswith("both")]
    finally:
        mlflow.set_tracking_uri(old)
    assert json.loads(json.dumps(state["decision_runs"]))


@needs_postgres
def test_upgrade_refuses_an_empty_store(aws, capsys):
    cloud, *_ = aws
    assert cloud.main(["upgrade"]) == 1 and "load a history first" in capsys.readouterr().out