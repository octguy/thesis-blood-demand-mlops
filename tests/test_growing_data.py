"""A data file that grows by one day per night: missing, late and corrected days, a DVC version per night, bringing a
night back from its MLflow run, and the development setting. Synthetic data in the format of the Zenodo file."""

import hashlib
import importlib.util
import json
import logging
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import mlflow
import pandas as pd
import pytest
import yaml

from test_daily import _dump, ops_config  # noqa: F401  (fixture)

from bloodcast import development, flows
from bloodcast.ops import entry, evidence, received
from bloodcast.ops.daily import bootstrap, catch_up, load_context
from bloodcast.ops.readiness import missing_evidence
from bloodcast.ops.store import Store, export_zip, reported_days
from bloodcast.validate import DataValidationError

ROOT = Path(__file__).resolve().parents[1]
FIRST = pd.Timestamp("2017-01-01")  # first line of the synthetic file


def tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Feed:
    """The hospital side: a file that grows, with days that can be missing or changed."""

    def __init__(self, cfg, tmp):
        self.cfg, self.path = cfg, tmp / "fake.csv"
        self.lines = self.path.read_bytes().splitlines(keepends=True)
        self.db = tmp / "ops" / "t.db"

    def until(self, day, missing=(), changed=None):
        lines = list(self.lines)
        for when, plus in (changed or {}).items():
            i = (pd.Timestamp(when) - FIRST).days + 1
            cells = lines[i].rstrip().split(b",")
            lines[i] = b",".join([*cells[:-1], str(int(cells[-1]) + plus).encode()]) + b"\n"
        gone = {(pd.Timestamp(m) - FIRST).days + 1 for m in missing}
        self.path.write_bytes(b"".join(
            line for i, line in enumerate(lines[: (pd.Timestamp(day) - FIRST).days + 2]) if i not in gone))

    def night(self, day):
        """The scheduler's evening before `day`."""
        return flows.nightly_flow.fn(self.cfg, "live", until=str(pd.Timestamp(day).date()))

    def rows(self, sql, *args):
        store = Store(self.db, readonly=True)
        try:
            return store.query(sql, args)
        finally:
            store.conn.close()

    def state(self):
        return {r["key"]: json.loads(r["value"]) for r in self.rows("SELECT * FROM state")}


@pytest.fixture
def feed(ops_config, monkeypatch):  # noqa: F811
    """Safeguards on; one missing day allowed. The store has its own copy of the data (`daily_feed`)."""
    cfg, tmp = ops_config
    monkeypatch.delenv(development.SETTING, raising=False)
    monkeypatch.delenv("BLOODCAST_RELEASE_NOTE", raising=False)
    monkeypatch.delenv("BLOODCAST_STORE_DIR", raising=False)
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40)
    monkeypatch.setattr(flows, "get_run_logger", lambda: logging.getLogger("test"))
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **kwargs: None)
    pipe = yaml.safe_load((tmp / "pipe.yaml").read_text())
    pipe["validation"] = {"max_missing_days": 1}
    (tmp / "pipe.yaml").write_text(yaml.safe_dump(pipe))
    ops = yaml.safe_load(Path(cfg).read_text())
    ops["daily_feed"] = True
    Path(cfg).write_text(yaml.safe_dump(ops))
    return Feed(cfg, tmp)


# --- Growing file ---------------------------------------------------------------------------------------------------


def test_nights_fed_day_by_day_equal_the_replay_of_the_whole_file(feed, tmp_path):
    """2019-01-10 never arrives. A night must not see more than the replay lets it see, and not less."""
    nights = pd.date_range("2019-01-01", "2019-01-14")
    feed.until("2019-06-30", missing=["2019-01-10"])
    ctx = load_context(feed.cfg, store_path=tmp_path / "ops" / "whole.db")
    bootstrap(ctx, "2019-01-01")
    catch_up(ctx, nights[-1])
    details = "SELECT * FROM night_details ORDER BY forecast_date"
    whole, whole_details = _dump(ctx.store), ctx.store.query(details)
    ctx.store.close()

    feed.until("2018-12-31")
    flows.bootstrap_flow.fn(feed.cfg)
    for T in nights:
        feed.until(T - pd.Timedelta(days=1), missing=["2019-01-10"])
        feed.night(T)
    store = Store(feed.db, readonly=True)
    fed, fed_details = _dump(store), store.query(details)
    store.conn.close()
    assert len(feed.state()["releases"]) == 1  # growing is not another release
    for table in ("forecasts", "monitoring", "actuals", "alerts"):
        drop = {"model_version", "git_head", "git_dirty"}
        a, b = ([{k: v for k, v in r.items() if k not in drop} for r in t[table]] for t in (whole, fed))
        assert a == b, table
    same = ("forecast_date", "rows_seen", "rows_new", "data_seen_sha256", "imputed", "imputed_value", "features", "outlook")
    assert [[r[k] for k in same] for r in whole_details] == [[r[k] for k in same] for r in fed_details]
    for row in fed_details:
        plan = json.loads(row["outlook"])
        assert plan["first"] == row["forecast_date"] and len(plan["daily"]) == 30
    assert [r["forecast_date"] for r in fed_details if r["imputed"]] == ["2019-01-11"]


def test_a_night_receives_nothing_from_its_own_day_or_later(feed):
    """The upstream file already holds the whole year: the night's copy must still end the day before."""
    target = feed.db.parent / "t-data" / "received.csv"
    source = yaml.safe_load(Path(yaml.safe_load(Path(feed.cfg).read_text())["pipeline_config"]).read_text())["source"]
    received.receive(source, target, "2019-01-05")
    assert target.read_bytes() == b"".join(feed.lines[: (pd.Timestamp("2019-01-04") - FIRST).days + 2])
    with pytest.raises(ValueError, match="no day before"):
        received.receive(source, target, "2017-01-01")


def test_a_silent_feed_stops_at_the_allowed_number_of_missing_days(feed):
    feed.until("2019-01-09")
    flows.bootstrap_flow.fn(feed.cfg)
    first = mlflow.MlflowClient().get_run(next(iter(feed.state()["runs"].values()))["run_id"])  # a model names its data (protocol, change 47)
    assert first.data.params["data_dvc_md5"] == hashlib.md5((feed.db.parent / "t-data" / "received.csv").read_bytes()).hexdigest()
    feed.night("2019-01-11")  # 2019-01-10 is the one missing day allowed
    with pytest.raises(DataValidationError, match="2019-01-12"):
        feed.night("2019-01-12")
    assert feed.state()["last_run_day"] == "2019-01-11"


def test_a_late_day_is_used_next_and_scored_without_touching_what_was_decided(feed):
    feed.until("2019-01-08", missing=["2019-01-08"])
    flows.bootstrap_flow.fn(feed.cfg)
    feed.night("2019-01-09")
    before = {t: feed.rows(f"SELECT * FROM {t} ORDER BY rowid") for t in ("monitoring", "alerts", "forecasts")}
    assert "2019-01-08" not in {r["date"] for r in before["monitoring"]}
    feed.until("2019-01-09")  # both days at once
    feed.night("2019-01-10")

    version = feed.rows("SELECT * FROM data_versions WHERE forecast_date = '2019-01-10'")[0]
    assert json.loads(version["late_days"]) == ["2019-01-08"] and version["last_data_date"] == "2019-01-09"
    features = json.loads(feed.rows("SELECT features FROM night_details WHERE forecast_date='2019-01-10'")[0]["features"])
    actual = {r["date"]: r["y"] for r in feed.rows("SELECT * FROM actuals")}
    assert features["roll_mean_7"] == pytest.approx(sum(actual[f"2019-01-0{d}"] for d in range(3, 10)) / 7)
    # Scored against the forecast that was issued; the nights that already ran keep their records.
    day = {r["date"]: r for r in reported_days(Store(feed.db, readonly=True))}["2019-01-08"]
    issued = next(r for r in before["forecasts"] if r["target_date"] == "2019-01-08")
    assert day["scored"] == "late" and day["first_actual"] is None and day["score"] is None
    assert day["abs_error"] == abs(issued["forecast"] - actual["2019-01-08"])
    for table, rows in before.items():
        assert feed.rows(f"SELECT * FROM {table} ORDER BY rowid")[: len(rows)] == rows, table
    # The error in MLflow counts the late day too.
    seed = feed.state()["runs"]["1"]["run_id"]
    metrics = mlflow.MlflowClient().get_run(seed).data.metrics
    reported = [r["abs_error"] for r in reported_days(Store(feed.db, readonly=True))]
    assert len(reported) == metrics["nights_with_real_number"] == 9
    assert metrics["live_mae"] == pytest.approx(sum(reported) / 9)


# --- The release check ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("change", [
    {"changed": {"2018-06-01": 5}},  # before the history started
    {"changed": {"2019-01-01": 5}},  # a day that arrived later
    {"missing": ["2019-01-01"]},  # a received day is gone
])
def test_a_changed_past_day_stops_the_night_until_it_is_accepted(feed, monkeypatch, change):
    feed.until("2019-01-01")
    flows.bootstrap_flow.fn(feed.cfg)
    feed.night("2019-01-02")
    first_actual = {r["date"]: r["y"] for r in feed.rows("SELECT * FROM actuals")}
    feed.until("2019-01-02", **change)
    with pytest.raises(RuntimeError, match="differs.*past days: 201"):
        feed.night("2019-01-03")
    assert feed.state()["last_run_day"] == "2019-01-02" and len(feed.state()["releases"]) == 1

    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "correction accepted")
    feed.night("2019-01-03")
    assert feed.state()["releases"][-1]["note"] == "correction accepted"
    monkeypatch.delenv("BLOODCAST_RELEASE_NOTE")
    feed.until("2019-01-03", **change)
    feed.night("2019-01-04")  # accepted once, then known

    if change.get("changed", {}).get("2019-01-01"):
        day = reported_days(Store(feed.db, readonly=True))[0]
        assert day["scored"] == "corrected" and day["first_actual"] == first_actual["2019-01-01"]
        assert day["actual"] == first_actual["2019-01-01"] + 5
        assert day["abs_error"] == abs(day["forecast"] - day["actual"])
        assert feed.rows("SELECT actual FROM monitoring WHERE date='2019-01-01'")[0]["actual"] == day["first_actual"]


def test_a_changed_configuration_stops_the_night(feed):
    feed.until("2019-01-02")
    flows.bootstrap_flow.fn(feed.cfg)
    ops = yaml.safe_load(Path(feed.cfg).read_text())
    ops["retraining"]["schedule_days"] = 21
    Path(feed.cfg).write_text(yaml.safe_dump(ops))
    with pytest.raises(RuntimeError, match="configuration or the data differs"):
        feed.night("2019-01-01")


def test_a_history_without_a_record_of_its_days_accepts_only_the_same_file(feed):
    feed.until("2019-01-02")
    flows.bootstrap_flow.fn(feed.cfg)
    for day in ("2019-01-01", None):
        with sqlite3.connect(feed.db) as con:
            con.execute("DELETE FROM received_days")  # a store from before this table
        con.close()
        if day:
            feed.night(day)  # still the file that the history started with
    with pytest.raises(RuntimeError, match="does not know which days"):
        feed.night("2019-01-02")


# --- One version per night ------------------------------------------------------------------------------------------


@pytest.fixture
def three_nights(feed):
    feed.until("2019-01-02")
    flows.bootstrap_flow.fn(feed.cfg)
    feed.night("2019-01-03")
    return feed


def restore(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["restore_night.py", "--mlflow-uri", mlflow.get_tracking_uri(), *map(str, args)])
    return tool("restore_night").main()


def test_every_night_logs_its_data_and_can_be_brought_back(three_nights, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(three_nights.db.parent))
    rows = three_nights.rows("SELECT * FROM data_versions ORDER BY forecast_date")
    assert [r["forecast_date"] for r in rows] == ["2019-01-01", "2019-01-02", "2019-01-03"]
    client = mlflow.MlflowClient()
    for i, row in enumerate(rows):
        data = b"".join(three_nights.lines[: 731 + i])  # header, 2017 and 2018, then one more day per night
        run = client.get_run(row["mlflow_run_id"]).data
        assert run.params["data_sha256"] == hashlib.sha256(data).hexdigest()
        assert run.params["data_dvc_md5"] == hashlib.md5(data).hexdigest()
        assert run.params["data_row_count"] == str(730 + i)
        assert run.tags["data_through"] == str((pd.Timestamp("2018-12-31") + pd.Timedelta(days=i)).date())
        assert "data_folder" not in run.params and str(tmp_path) not in str(run.params)
        assert development.TAG not in run.tags
        assert restore(monkeypatch, "--run-id", row["mlflow_run_id"], "--out", tmp_path / str(i)) == 0
        assert (tmp_path / str(i) / "received.csv").read_bytes() == data
    assert capsys.readouterr().out.count("SAME FORECAST") == 3
    assert not (three_nights.db.parent / "t-data" / ".dvc" / "config").read_text().count("remote")


def test_a_night_that_cannot_be_brought_back_says_so(three_nights, monkeypatch, capsys):
    row = three_nights.rows("SELECT * FROM data_versions WHERE forecast_date = '2019-01-01'")[0]
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(three_nights.db.parent))
    night, home = row["mlflow_run_id"], three_nights.db.parent / "t-data"
    assert restore(monkeypatch, "--run-id", three_nights.state()["runs"]["1"]["run_id"]) == 2
    assert "not the run of a night" in capsys.readouterr().err

    client = mlflow.MlflowClient()
    path = received.recipe_path(home, client.get_run(night).data.params["night_recipe_sha256"])
    text = path.read_text()
    path.write_text(text + " ")
    assert restore(monkeypatch, "--run-id", night) == 2 and "edited" in capsys.readouterr().err
    path.write_text(text)

    kept = home / ".dvc" / "cache" / "files" / "md5" / row["dvc_md5"][:2] / row["dvc_md5"][2:]
    kept.chmod(0o644)
    kept.write_bytes(kept.read_bytes() + b"1\n")
    assert restore(monkeypatch, "--run-id", night) == 2 and "NOT RESTORED" in capsys.readouterr().err


def test_a_night_while_mlflow_is_down_is_logged_by_the_next_one(feed, monkeypatch):
    from bloodcast.ops import daily

    feed.until("2019-01-02")
    flows.bootstrap_flow.fn(feed.cfg)
    publish = daily._publish_nights
    monkeypatch.setattr(daily, "_publish_nights", lambda *_: (_ for _ in ()).throw(mlflow.MlflowException("down")))
    feed.night("2019-01-01")
    assert feed.rows("SELECT mlflow_run_id FROM data_versions") == [{"mlflow_run_id": None}]
    monkeypatch.setattr(daily, "_publish_nights", publish)
    feed.night("2019-01-02")
    assert all(r["mlflow_run_id"] for r in feed.rows("SELECT mlflow_run_id FROM data_versions"))


def test_a_private_night_logs_no_forecast_values(feed, monkeypatch):
    monkeypatch.setattr(evidence, "public", lambda ctx: False)
    feed.until("2018-12-31")
    flows.bootstrap_flow.fn(feed.cfg)
    feed.night("2019-01-01")
    run = mlflow.MlflowClient().get_run(feed.rows("SELECT mlflow_run_id FROM data_versions")[0]["mlflow_run_id"])
    assert run.data.metrics == {"version": 1} and "forecasts" not in json.dumps(run.data.params)
    assert "forecast.json" not in {a.path for a in mlflow.MlflowClient().list_artifacts(run.info.run_id)}


# --- The development setting ----------------------------------------------------------------------------------------


def test_development_mode_stops_nothing_and_marks_everything(feed, monkeypatch, capsys):
    monkeypatch.setenv(development.SETTING, "1")
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40 + "-dirty")
    feed.until("2019-01-01")
    flows.bootstrap_flow.fn(feed.cfg)
    feed.night("2019-01-01")
    feed.until("2019-01-02", changed={"2018-06-01": 5})
    feed.night("2019-01-02")
    assert "changed past days: 2018-06-01" in feed.state()["releases"][-1]["note"]
    assert {r["evidence"] for r in feed.rows("SELECT evidence FROM night_details")} == {development.MARK}
    client = mlflow.MlflowClient()
    runs = [r for e in client.search_experiments() for r in client.search_runs([e.experiment_id])]
    assert len(runs) >= 4 and {r.data.tags.get(development.TAG) for r in runs} == {development.MARK}
    assert flows.ready(feed.cfg, "live") == 0 and development.MARK in capsys.readouterr().out

    # Switched back on: the uncommitted code stops, and the mark stays with the history.
    monkeypatch.delenv(development.SETTING)
    with pytest.raises(RuntimeError, match="uncommitted"):
        feed.night("2019-01-03")
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40)
    feed.night("2019-01-03")
    store = Store(feed.db, readonly=True)
    assert development.MARK in missing_evidence(store, client, yaml.safe_load(Path(feed.cfg).read_text()))[0]
    store.conn.close()


@pytest.mark.parametrize("value", ["", "0", "true"])
def test_only_the_value_1_switches_the_safeguards_off(monkeypatch, value):
    monkeypatch.setenv(development.SETTING, value)
    assert not development.enabled() and development.tags() == {}


# --- The lock file --------------------------------------------------------------------------------------------------


def test_only_a_pin_without_any_wheel_may_use_its_source_archive():
    lock = tool("lock_hashes")
    file = lambda kind, name, sha: {"packagetype": kind, "filename": name, "digests": {"sha256": sha}}  # noqa: E731
    source = file("sdist", "x-1.tar.gz", "s")
    assert lock.wheel_hashes("x", "1", [source], lock.supported()) == ["s"]
    with pytest.raises(SystemExit, match="no wheel"):
        lock.wheel_hashes("x", "1", [source, file("bdist_wheel", "x-1-cp312-cp312-win_amd64.whl", "w")], lock.supported())


# --- The independent verifier ---------------------------------------------------------------------------------------


@pytest.fixture
def verified(feed, tmp_path, monkeypatch):
    """Three nights fed day by day under a commit that exists, and the verifier run on their export."""
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", head)
    ops = yaml.safe_load(Path(feed.cfg).read_text())
    ops["simulation"]["end"] = "2019-01-03"
    ops["tracking_role"] = "production"  # its decisions are recorded as Production runs
    Path(feed.cfg).write_text(yaml.safe_dump(ops))
    feed.until("2018-12-31")
    flows.bootstrap_flow.fn(feed.cfg)
    for day in ("2019-01-01", "2019-01-02", "2019-01-03"):
        feed.until(pd.Timestamp(day) - pd.Timedelta(days=1))
        feed.night(day)
    feed.until("2019-01-31")  # the source given to the verifier is longer than any night saw

    def check():
        # As a clean checkout would have recorded it (the tree of whoever runs the tests may not be clean).
        _edit(mlflow.get_tracking_uri().removeprefix("sqlite:///"), "UPDATE params SET value = 'false' WHERE key = 'git_dirty'")
        (tmp_path / "export.zip").write_bytes(export_zip(feed.db))
        done = subprocess.run(
            [sys.executable, ROOT / "tools" / "verify_production.py", "--export", tmp_path / "export.zip", "--config", feed.cfg,
             "--source", feed.path, "--mlflow-uri", mlflow.get_tracking_uri()], capture_output=True, text=True, cwd=ROOT)
        lines = done.stdout.splitlines()
        i = next((i for i, line in enumerate(lines) if line[6:].startswith("release:")), None)
        assert i is not None, done.stdout + done.stderr
        return " ".join(lines[i:i + 2])

    return feed, check


def _edit(db, sql, *args):
    with sqlite3.connect(db) as con:
        assert con.execute(sql, args).rowcount
    con.close()


def test_the_verifier_accepts_a_history_fed_day_by_day(verified):
    result = verified[1]()
    assert result.startswith("PASS"), result


@pytest.mark.parametrize("edit, says", [
    ("UPDATE data_versions SET file_sha256 = 'x' WHERE forecast_date = '2019-01-02'", "2019-01-02: file_sha256"),
    ("UPDATE data_versions SET row_count = row_count + 1 WHERE forecast_date = '2019-01-02'", "2019-01-02: row_count"),
    ("DELETE FROM data_versions WHERE forecast_date = '2019-01-02'", "2019-01-02: no data version"),
    ("""UPDATE data_versions SET late_days = '["2019-01-01"]' WHERE forecast_date = '2019-01-03'""", "arrived late"),
    ("""INSERT INTO state (key, value) VALUES ('evidence', '"development, not evidence"')""", "development, not evidence"),
])
def test_the_verifier_refuses_what_the_source_cannot_confirm(verified, edit, says):
    feed, check = verified
    _edit(feed.db, edit)
    result = check()
    assert result.startswith("FAIL") and says in result, result


def test_the_verifier_refuses_a_run_that_used_a_later_day(verified, tmp_path):
    feed, check = verified
    later = hashlib.sha256(b"".join(feed.lines[:732])).hexdigest()  # holds 2019-01-01, the first forecast day
    db = mlflow.get_tracking_uri().removeprefix("sqlite:///")
    run = feed.state()["runs"]["1"]["run_id"]
    _edit(db, "UPDATE params SET value = ? WHERE key = 'data_sha256' AND run_uuid = ?", later, run)
    result = check()
    assert result.startswith("FAIL") and "not known before 2019-01-01" in result, result


def test_every_tool_and_result_the_image_copies_is_let_into_the_build():
    """.dockerignore is a list of what is allowed: a file missing from it makes the image impossible to build."""
    copied = set(re.findall(r"\btools/\w+\.py|(?<!\./)\breports/\S+\.yaml", (ROOT / "docker" / "Dockerfile").read_text(encoding="utf-8")))
    allowed = {line[1:] for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines() if line.startswith("!")}
    assert {"tools/restore_night.py", str(entry.RATIO)} <= copied
    assert copied <= allowed
