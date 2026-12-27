"""Sản xuất 2019: nhật ký quyết định lên MLflow, điểm pinball theo ngày vận hành, và bộ kiểm tra độc lập.

Dữ liệu GIẢ có ngày năm 2019, không dùng dòng 2019 của file Zenodo thật.
"""

import json
import re
import sqlite3
import subprocess
import sys
import time
import zipfile
from hashlib import sha256
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml

from bloodcast.ops.daily import bootstrap, load_context, run_day
from bloodcast.pipeline import DIRTY_PATHS, source_identity
PRODUCTION_EXPERIMENT = "ops-prod-test-production"  # derived from the configuration: experiment + "-production"
from test_daily import _fake_zenodo

ROOT = Path(__file__).resolve().parents[1]
TABLES = ["forecasts", "actuals", "monitoring", "alerts", "incident_history", "model_events", "night_details"]


def _config(tmp: Path, model=None, features=None, missing_day=None) -> str:
    _fake_zenodo(tmp / "fake.csv")
    if missing_day:
        raw = pd.read_csv(tmp / "fake.csv")
        raw.drop(index=(pd.Timestamp(missing_day) - pd.Timestamp("2017-01-01")).days).to_csv(tmp / "fake.csv", index=False)
    pipe = {
        "models": [],
        "validation": {"max_missing_days": 1 if missing_day else 0},
        "source": {"name": "zenodo_platelet", "path": str(tmp / "fake.csv"), "start_date": "2017-01-01"},
        "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], "same_day_exogenous": False, **(features or {})},
    }
    (tmp / "pipe.yaml").write_text(yaml.safe_dump(pipe), encoding="utf-8")
    ops = {
        "pipeline_config": str(tmp / "pipe.yaml"), "target_series": "platelet_total", "quantiles": [0.1, 0.5, 0.9],
        "experiment": "ops-prod-test", "store_name": "t",
        "model": model or {"kind": "gradient_boosting", "params": {"max_iter": 20, "random_state": 0}},
        "initial_validation": {"start": "2018-12-01", "end": "2018-12-31"},
        "simulation": {"start": "2019-01-01", "end": "2019-03-15"},
        "monitoring": {
            "window_days": 14, "psi_window_days": 28, "psi_bins": 5, "psi_reference_days": 180, "psi_every_days": 7,
            "rules": {"score_ratio_warning": 1.5, "coverage_drop": 0.15, "psi_warning": 0.1, "psi_critical": 0.25},
        },
        "retraining": {
            "schedule_days": 20, "min_days_between": 7, "trigger_rules": ["error_too_high"],
            "gate": {"days": 14, "refit_days": 7, "tolerance": 0.5}, "shadow_days": 7,
        },
        "calibration": {"window_days": 14, "gamma": 0.0},
        "tracking_role": "production",  # the role, not the year or the model name, selects Production records
        "registered_model": "platelet_total_forecast_x",
        "store_dir": str(tmp / "ops"),
        "mlflow_tracking_uri": f"sqlite:///{tmp / 'mlflow.db'}",
    }
    path = tmp / "ops.yaml"
    path.write_text(yaml.safe_dump(ops), encoding="utf-8")
    return str(path)


def _export(db: Path, out: Path) -> None:
    conn = sqlite3.connect(db)
    files = {}
    for table in TABLES:
        files[f"{table}.csv"] = (pd.read_sql(f"SELECT * FROM {table} ORDER BY rowid", conn)
                                 .to_csv(index=False, float_format="%.17g").encode(), table)
    state = {k: json.loads(v) for k, v in conn.execute("SELECT key, value FROM state")}
    files["state.json"] = (json.dumps(state, sort_keys=True).encode(), None)
    manifest = {
        "files": {n: {"sha256": sha256(b).hexdigest(),
                      "rows": int(pd.read_sql(f"SELECT COUNT(*) AS n FROM {t}", conn).n[0]) if t else len(state)}
                  for n, (b, t) in files.items()},
        "last_run_day": state["last_run_day"], "registered_model": state["registered_model"],
    }
    with zipfile.ZipFile(out, "w") as z:
        for n, (b, _) in files.items():
            z.writestr(n, b)
        z.writestr("manifest.json", json.dumps(manifest))


def _history(tmp, then=lambda path: None, **config):
    cfg = _config(tmp, **config)
    then(cfg)
    old = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(f"sqlite:///{tmp / 'mlflow.db'}")
    mlflow.create_experiment("ops-prod-test", artifact_location=str(tmp / "artifacts"))
    started = time.time()
    ctx = load_context(cfg)
    bootstrap(ctx, "2019-01-01")
    for day in pd.date_range("2019-01-01", "2019-03-15"):
        run_day(ctx, day)
    finished = time.time()
    state = ctx.store.get_state()
    client = ctx.registry.client
    ctx.store.close()
    _export(tmp / "ops" / "t.db", tmp / "export.zip")
    mlflow.set_tracking_uri(old)
    return {"cfg": cfg, "tmp": tmp, "client": client, "state": state, "window": (started, finished)}


@pytest.fixture(scope="module")
def history(tmp_path_factory):
    made = _history(tmp_path_factory.mktemp("prod2019"))
    old = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(f"sqlite:///{made['tmp'] / 'mlflow.db'}")
    yield made
    mlflow.set_tracking_uri(old)


@pytest.fixture(scope="module")
def ridge_history(tmp_path_factory):
    """The same nights with the model Production starts from: the catalogue entry, as it is."""
    spec = yaml.safe_load((ROOT / "configs/public/zenodo_candidates.yaml").read_text(encoding="utf-8"))["candidates"]["ridge_resq"]
    spec["status"] = "approved"
    return _history(tmp_path_factory.mktemp("ridge2019"), model=spec, features={
        "rolling_sums": [7], "weekday_indicators": True, "holiday_indicators": True, "allow_holiday_window_overlap": True,
        "holidays_file": str(ROOT / "configs/holidays_cn.yaml")})


def test_2019_production_decisions_reach_mlflow_with_daily_steps(history):
    client, (started, finished) = history["client"], history["window"]
    names = {e.name for e in client.search_experiments()}
    assert PRODUCTION_EXPERIMENT in names
    assert "zenodo-2018-gates" not in names  # a Production decision is never filed in the development gates
    exp = client.get_experiment_by_name(PRODUCTION_EXPERIMENT)
    runs = client.search_runs([exp.experiment_id], max_results=500)
    assert {r.data.tags["run_type"] for r in runs} == {"monitoring"}
    periods = sorted((r.data.params["day"], r.data.tags["served_to"]) for r in runs)
    assert all(a[1] < b[0] for a, b in zip(periods, periods[1:]))
    assert all(not any(k.startswith("daily_shadow") for k in r.data.metrics) for r in runs)
    gate = _production_runs(history, "evaluation")[0]
    assert gate.data.params["compared_with"].startswith("v") and gate.data.tags["phase"] == "quality_gate"
    assert len(gate.data.params["git_head"]) in (40, 7) or gate.data.params["git_head"] == "unknown"
    version = next(r for r in runs if r.data.metrics["version"] == int(history["state"]["initial_version"]))
    points = client.get_metric_history(version.info.run_id, "daily_pinball")
    assert len(points) > 20
    start = pd.Timestamp("2019-01-01")
    steps = sorted(p.step for p in points)
    assert steps[0] >= 0 and steps == sorted(set(steps))
    assert all(pd.Timestamp(p.timestamp, unit="ms") == start + pd.Timedelta(days=p.step) for p in points)
    assert all(started * 1000 - 5000 <= r.info.start_time <= finished * 1000 + 5000 for r in runs)
    # The step is the operating day: the monitored day's index since the first night.
    monitored = sqlite3.connect(history["tmp"] / "ops" / "t.db").execute(
        "SELECT date FROM monitoring WHERE model_version = ? ORDER BY date", (history["state"]["initial_version"],)
    ).fetchall()
    assert steps == [(pd.Timestamp(d) - start).days for (d,) in monitored]
    shadow = [r for r in _production_runs(history, "decision") if client.get_metric_history(r.info.run_id, "daily_shadow_pinball_challenger")]
    assert shadow, "a shadow ran, so some version has matched shadow steps"
    one = shadow[0]
    a = client.get_metric_history(one.info.run_id, "daily_shadow_pinball_challenger")
    b = client.get_metric_history(one.info.run_id, "daily_shadow_pinball_champion")
    assert [m.step for m in a] == [m.step for m in b]


def test_identity_is_recorded_on_training_and_gate_evaluations(history):
    client = history["client"]
    train = client.search_runs([client.get_experiment_by_name("ops-prod-test").experiment_id], "tags.run_type = 'training'")
    assert train
    for run in train:
        params = run.data.params
        assert {"git_head", "git_dirty", "code_sha256", "config_sha256", "data_sha256"} <= params.keys()
        assert params["config_sha256"] == sha256(Path(history["cfg"]).read_bytes()).hexdigest()
    gate_runs = client.search_runs(
        [client.get_experiment_by_name("ops-prod-test-evaluations").experiment_id], "tags.phase = 'quality_gate'")
    assert gate_runs and all(r.data.params.get("compared_with") for r in gate_runs)


def test_decision_scores_are_stored_unrounded(history):
    """The stored gate and shadow scores are the numbers the decision was taken on, not a 3-decimal display."""
    con = sqlite3.connect(history["tmp"] / "ops" / "t.db")
    con.row_factory = sqlite3.Row
    assert history["state"]["score_precision"] == "full"
    client = history["client"]
    exp = client.get_experiment_by_name("ops-prod-test-evaluations")
    evaluated = {(r.data.params["day"], r.data.metrics["pinball"])
                 for r in client.search_runs([exp.experiment_id], max_results=500)}
    for run in client.search_runs([e.experiment_id for e in client.search_experiments()], max_results=2000):  # names a reader sees
        assert not [k for k in (*run.data.tags, *run.data.metrics, *run.data.params) if re.search("replay|demo|simulat", k)]
    gates = con.execute("SELECT date, details FROM model_events WHERE event LIKE 'gate_%'").fetchall()
    assert gates and all((g["date"], json.loads(g["details"])["candidate_pinball"]) in evaluated for g in gates)
    actual = dict(con.execute("SELECT date, y FROM actuals").fetchall())
    decisions = [(e, json.loads(e["details"])) for e in con.execute(
        "SELECT * FROM model_events WHERE event IN ('promote', 'reject')")]
    decisions = [(e, d) for e, d in decisions if d.get("shadow_days")]
    assert decisions
    for e, d in decisions:
        for role in ("champion", "challenger"):
            rows = con.execute("SELECT * FROM forecasts WHERE role = ? AND target_date BETWEEN ? AND ?",
                               (role, d["shadow_start"], d["shadow_end"])).fetchall()
            rows = [r for r in rows if actual.get(r["target_date"]) is not None]
            loss = [np.mean([max(q * (actual[r["target_date"]] - v), (q - 1) * (actual[r["target_date"]] - v))
                             for q, v in zip((0.1, 0.5, 0.9), (r["lower"], r["forecast"], r["upper"]))]) for r in rows]
            assert d[f"{role}_pinball"] == pytest.approx(np.mean(loss), abs=1e-12)


def _production_runs(history, kind):
    client = history["client"]
    exp = client.get_experiment_by_name(PRODUCTION_EXPERIMENT if kind == "monitoring" else f"ops-prod-test-{kind}s")
    query = f"tags.run_type = '{kind}'" + (" AND tags.phase = 'quality_gate'" if kind == "evaluation" else "")
    runs = client.search_runs([exp.experiment_id], query, max_results=500)
    assert runs
    return runs


def test_daily_record_of_a_version_holds_every_night_measure(history):
    client = history["client"]
    con = sqlite3.connect(history["tmp"] / "ops" / "t.db")
    con.row_factory = sqlite3.Row
    start, seen = pd.Timestamp("2019-01-01"), {k: 0 for k in ("daily_psi", "daily_open_alerts")}
    for run in _production_runs(history, "monitoring"):
        def points(name):
            return {p.step: p.value for p in client.get_metric_history(run.info.run_id, name)}

        rows = con.execute("SELECT * FROM monitoring WHERE model_version = ? AND actual IS NOT NULL",
                           (str(int(run.data.metrics["version"])),)).fetchall()
        step = {r["date"]: (pd.Timestamp(r["date"]) - start).days for r in rows}
        for metric, column in (("daily_pinball", "score"), ("daily_abs_error", "abs_error"),
                               ("daily_covered", "covered"), ("daily_served_covered", "served_covered")):
            assert points(metric) == {step[r["date"]]: r[column] for r in rows}, metric
        nights = {r["forecast_date"]: json.loads(r["calibration"])
                  for r in con.execute("SELECT forecast_date, calibration FROM night_details")}
        assert points("daily_calibration_offset") == {n: nights[d]["champion"]["q"] for d, n in step.items()}
        psi = {r["psi_checked_date"]: r["psi_demand"] for r in con.execute(
            "SELECT * FROM incident_history WHERE psi_demand IS NOT NULL")}
        assert points("daily_psi") == {n: psi[d] for d, n in step.items() if d in psi}
        alerts = {str((pd.Timestamp(r["forecast_date"]) - pd.Timedelta(days=1)).date()): len(json.loads(r["incidents"]))
                  for r in con.execute("SELECT * FROM incident_history")}
        assert points("daily_open_alerts") == {n: alerts[d] for d, n in step.items()}
        for name in seen:
            seen[name] += len(points(name))
    assert all(seen.values()), seen


def test_shadow_decision_keeps_the_days_it_was_taken_on(history, tmp_path):
    client = history["client"]
    checked = 0
    for run in _production_runs(history, "decision"):
        for key, path in (("data_sha256", history["tmp"] / "fake.csv"), ("config_sha256", history["cfg"])):
            assert run.data.params[key] == sha256(Path(path).read_bytes()).hexdigest()
        if not run.data.metrics["trial_nights_with_real_number"]:
            continue
        days = pd.read_csv(client.download_artifacts(run.info.run_id, "shadow_days.csv", str(tmp_path)))
        assert len(days) == run.data.metrics["trial_nights_with_real_number"]
        for role in ("champion", "challenger"):
            loss = [np.mean([max(q * (r.actual - v), (q - 1) * (r.actual - v)) for q, v in zip(
                (0.1, 0.5, 0.9), (r[f"{role}_lower"], r[f"{role}_forecast"], r[f"{role}_upper"]))])
                for _, r in days.iterrows()]
            assert days[f"{role}_pinball"].to_numpy() == pytest.approx(np.array(loss), abs=1e-9)
            assert run.data.metrics[f"{role}_pinball"] == pytest.approx(np.mean(loss), abs=1e-9)
        checked += 1
    assert checked


def test_production_runs_declare_their_source(history):
    digest = sha256((history["tmp"] / "fake.csv").read_bytes()).hexdigest()
    for origin in ("monitoring", "decision", "evaluation"):
        for run in _production_runs(history, origin):
            (item,) = run.inputs.dataset_inputs
            assert item.dataset.digest.startswith(digest[:8]) and json.loads(item.dataset.profile)["sha256"] == digest
            assert item.dataset.name == "platelet_demand_daily"
            assert "zenodo.14651033" in item.dataset.source


def test_initial_validation_is_reproduced_through_its_training_run(history):
    client = history["client"]
    exp = client.get_experiment_by_name("ops-prod-test-evaluations")
    (run,) = client.search_runs([exp.experiment_id], "tags.phase = 'initial_validation'")
    state = history["state"]
    assert run.data.tags["evidence_run_id"] == state["runs"][state["initial_version"]]["run_id"]
    r = subprocess.run(
        [sys.executable, str(ROOT / "tools/reproduce_run.py"), "--tracking-uri",
         f"sqlite:///{history['tmp'] / 'mlflow.db'}", "--run-id", run.info.run_id], capture_output=True, text=True)
    assert r.returncode == 0 and "RESULT: REPRODUCED" in r.stdout, r.stdout + r.stderr
    assert "folds retrained" in r.stdout and "metric pinball" in r.stdout


@pytest.mark.parametrize("start, end, year", [
    ("2018-01-01", "2018-12-31", "2018"), ("2019-01-01", "2019-12-31", "2019"), ("2018-07-01", "2019-06-30", "2018–2019")])
def test_production_view_names_the_configured_year(start, end, year):
    from bloodcast.tracking import production_view_tags

    text = json.dumps(production_view_tags(start, end), ensure_ascii=False)
    view = json.loads(production_view_tags(start, end)["mlflow.sharedViewState.production"])
    state = json.loads(view["state"])
    assert state["runsHiddenMode"] == "SHOW_ALL"
    assert all(c["xAxisKey"] == "time" and not c["useGlobalXaxisKey"] for c in state["compareRunCharts"])
    assert f"Production {year}" in text
    assert ("2019" in text) == ("2019" in year)


def test_a_long_outage_is_caught_up_in_batches_mlflow_accepts(tmp_path):
    from mlflow import MlflowClient

    from bloodcast.tracking import publish_version_days

    client = MlflowClient(f"sqlite:///{tmp_path / 'm.db'}")
    names = ("pinball", "abs_error", "covered", "served_covered", "calibration_offset", "open_alerts")
    days = [{"version": "1", "period": ("2018-01-01", "2018-12-31", True), "date": str(d.date()), **{k: 1.0 for k in names}}
            for d in pd.date_range("2018-01-01", "2018-12-31")]
    state = {"ops_start": "2018-01-01", "ops_end": "2018-12-31", "registered_model": "m"}
    for _ in range(2):  # the second call must add nothing
        publish_version_days(client, state, days, production="p", about=lambda *_: ({"registered_model": "m"}, {"day": "2018-01-01"}, [], "Ridge"))
    (run,) = client.search_runs([client.get_experiment_by_name("p").experiment_id])
    assert len(client.get_metric_history(run.info.run_id, "daily_open_alerts")) == 365


def test_every_training_and_gate_run_keeps_its_environment(history, tmp_path):
    from bloodcast.tracking import environment_snapshot

    client = history["client"]
    train = client.search_runs([client.get_experiment_by_name("ops-prod-test").experiment_id], "tags.run_type = 'training'")
    assert train
    for run in [*train, *_production_runs(history, "evaluation")]:
        got = json.loads(Path(client.download_artifacts(run.info.run_id, "environment.json", str(tmp_path))).read_text())
        assert got == json.loads(json.dumps(environment_snapshot()))


def test_dirty_rule_counts_tracked_changes_in_the_listed_paths_only(tmp_path, monkeypatch):
    import bloodcast.pipeline as pipeline

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@example.org")
    git("config", "user.name", "t")
    for folder in ("src", "docs"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.txt").write_text("1")
    git("add", ".")
    git("commit", "-qm", "init")
    monkeypatch.setattr(pipeline, "_repo_root", lambda: tmp_path)
    assert pipeline._git_dirty() is False
    (tmp_path / "docs" / "a.txt").write_text("2")  # not a listed path
    (tmp_path / "src" / "new.txt").write_text("x")  # untracked
    assert pipeline._git_dirty() is False
    (tmp_path / "src" / "a.txt").write_text("2")
    assert pipeline._git_dirty() is True
    assert pipeline._git_commit().endswith("-dirty")
    assert len(pipeline._git_head()) == 40
    assert {"src", "configs", "tools", "notebooks", "docker", "pyproject.toml", "requirements.lock.txt"} == set(DIRTY_PATHS)


def test_identity_without_git_uses_the_image_revision(tmp_path, monkeypatch):
    import bloodcast.pipeline as pipeline

    monkeypatch.setattr(pipeline, "_repo_root", lambda: None)
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40 + "-dirty")
    cfg, data = tmp_path / "c.yaml", tmp_path / "d.csv"
    cfg.write_text("a: 1")
    data.write_text("x")
    ident = source_identity(str(cfg), data=str(data))
    assert ident["git_head"] == "a" * 40 and ident["git_dirty"] == "true"
    assert ident["config_sha256"] == sha256(b"a: 1").hexdigest() and ident["data_sha256"] == sha256(b"x").hexdigest()
    monkeypatch.delenv("BLOODCAST_SOURCE_REVISION")
    assert source_identity()["git_dirty"] == "unknown" and source_identity()["git_head"] == "unknown"


def _verify(history, export, *extra):
    return subprocess.run(
        [sys.executable, str(ROOT / "tools/verify_production.py"), "--export", str(export), "--source",
         str(history["tmp"] / "fake.csv"), "--config", history["cfg"], *extra],
        capture_output=True, text=True,
    )


def _tamper(history, name, edit):
    src = history["tmp"] / "export.zip"
    out = history["tmp"] / f"tampered-{name}.zip"
    with zipfile.ZipFile(src) as z:
        files = {n: z.read(n) for n in z.namelist()}
    key, frame = edit(files)
    if frame is not None:
        files[key] = frame
    manifest = json.loads(files["manifest.json"])  # a careful forger also fixes the hashes
    manifest["files"][key]["sha256"] = sha256(files[key]).hexdigest()
    files["manifest.json"] = json.dumps(manifest).encode()
    with zipfile.ZipFile(out, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    return out


def _csv(files, name):
    import io

    return pd.read_csv(io.BytesIO(files[name]), dtype={"model_version": str})


def test_verifier_has_no_bloodcast_import():
    text = (ROOT / "tools/verify_production.py").read_text()
    assert "import bloodcast" not in text and "from bloodcast" not in text


def test_verifier_passes_a_true_history_and_catches_tampering(history):
    ok = _verify(history, history["tmp"] / "export.zip", "--refit")
    assert ok.returncode == 3, ok.stdout + ok.stderr  # no failure, but incomplete: checked without MLflow and night log
    assert "FAIL" not in ok.stdout

    def actual(files):
        frame = _csv(files, "actuals.csv")
        frame.loc[10, "y"] += 1
        return "actuals.csv", frame.to_csv(index=False, float_format="%.17g").encode()

    def forecast(files):
        frame = _csv(files, "forecasts.csv")
        i = frame.index[(frame.role == "champion") & (frame.target_date == "2019-03-15")][0]
        frame.loc[i, ["lower", "forecast", "upper"]] += 0.01
        return "forecasts.csv", frame.to_csv(index=False, float_format="%.17g").encode()

    def missing_alert(files):
        frame = _csv(files, "alerts.csv")
        return "alerts.csv", frame.iloc[1:].to_csv(index=False, float_format="%.17g").encode()

    def promotion(files):
        frame = _csv(files, "model_events.csv")
        i = frame.index[(frame.event == "reject")][0] if (frame.event == "reject").any() else \
            frame.index[(frame.event == "promote") & (frame.details.str.contains("replaced"))][0]
        frame.loc[i, "event"] = "promote" if frame.loc[i, "event"] == "reject" else "reject"
        return "model_events.csv", frame.to_csv(index=False).encode()

    expected = {
        "actual": (actual, "actuals equal the raw source"),
        "forecast": (forecast, "refit"),
        "promotion": (promotion, "shadow decisions"),
    }
    if len(_csv(zipfile.ZipFile(history["tmp"] / "export.zip") and {n: zipfile.ZipFile(history["tmp"] / "export.zip").read(n)
                                                                     for n in ("alerts.csv",)}, "alerts.csv")):
        expected["missing alert"] = (missing_alert, "alerts recomputed")
    for name, (edit, check) in expected.items():
        out = _tamper(history, name.replace(" ", "-"), edit)
        bad = _verify(history, out, "--refit")
        assert bad.returncode == 1, (name, bad.stdout)
        failing = [line for line in bad.stdout.splitlines() if line.startswith("FAIL")]
        assert any(check in line for line in failing), (name, failing)


def test_verifier_catches_a_stale_manifest(history):
    out = history["tmp"] / "stale.zip"
    with zipfile.ZipFile(history["tmp"] / "export.zip") as z:
        files = {n: z.read(n) for n in z.namelist()}
    files["actuals.csv"] = files["actuals.csv"].replace(b"2019-01-02,platelet_total,", b"2019-01-02,platelet_total,9")
    with zipfile.ZipFile(out, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    bad = _verify(history, out)
    assert bad.returncode == 1 and "FAIL  manifest" in bad.stdout


@pytest.fixture(scope="module")
def retry_history(tmp_path_factory):
    """A 2019 history in which an alert stays open, so the loop reviews again (retry_while_open) and counts lower misses."""
    tmp = tmp_path_factory.mktemp("retry2019")
    cfg = _config(tmp)
    ops = yaml.safe_load(Path(cfg).read_text())
    ops["monitoring"]["rules"].update(score_ratio_warning=0.01, lower_misses=3)
    ops["retraining"].update(schedule_days=None, min_days_between=7, retry_while_open=True, shadow_days=3)
    ops["retraining"]["gate"]["tolerance"] = 50.0
    ops["simulation"]["end"] = "2019-02-25"
    ops["experiment"] = "ops-retry-test"
    Path(cfg).write_text(yaml.safe_dump(ops))
    old = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(f"sqlite:///{tmp / 'mlflow.db'}")
    mlflow.create_experiment("ops-retry-test", artifact_location=str(tmp / "artifacts"))
    ctx = load_context(cfg)
    bootstrap(ctx, "2019-01-01")
    for day in pd.date_range("2019-01-01", "2019-02-25"):
        run_day(ctx, day)
    ctx.store.close()
    _export(tmp / "ops" / "t.db", tmp / "export.zip")
    yield {"cfg": cfg, "tmp": tmp}
    mlflow.set_tracking_uri(old)


def test_verifier_checks_retries_and_lower_misses(retry_history):
    h = retry_history
    ok = _verify(h, h["tmp"] / "export.zip", "--refit")
    assert ok.returncode == 3 and "0 failed" in ok.stdout, ok.stdout  # incomplete: no MLflow or night log given
    events = pd.read_csv(h["tmp"] / "export.zip" if False else zipfile.ZipFile(h["tmp"] / "export.zip").open("model_events.csv"))
    gates = events[events.event.isin(["gate_pass", "gate_fail"])]
    assert len(gates) >= 3 and gates.details.str.contains('"retry": true').any()

    def drop_retry(files):
        frame = _csv(files, "model_events.csv")
        first = frame.index[frame.details.str.contains('"retry": true') & frame.event.isin(["gate_pass", "gate_fail"])][0]
        return "model_events.csv", frame.drop(index=[first, first + 1]).to_csv(index=False).encode()

    out = _tamper(h, "retry", drop_retry)
    bad = _verify(h, out)
    assert bad.returncode == 1 and "FAIL  retraining" in bad.stdout


def test_a_2018_rehearsal_with_the_production_role_makes_the_same_kinds_of_records(tmp_path):
    """The staging test: the role in the configuration, not the year, selects Production records."""
    cfg = _config(tmp_path)
    ops = yaml.safe_load(Path(cfg).read_text())
    ops["initial_validation"] = {"start": "2018-05-01", "end": "2018-05-31"}
    ops["simulation"] = {"start": "2018-06-01", "end": "2018-07-31"}
    Path(cfg).write_text(yaml.safe_dump(ops))
    old = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(f"sqlite:///{tmp_path / 'mlflow.db'}")
    try:
        mlflow.create_experiment("ops-prod-test", artifact_location=str(tmp_path / "artifacts"))
        ctx = load_context(cfg)
        bootstrap(ctx, "2018-06-01")
        for day in pd.date_range("2018-06-01", "2018-07-31"):
            run_day(ctx, day)
        client = ctx.registry.client
        names = {e.name for e in client.search_experiments()}
        assert PRODUCTION_EXPERIMENT in names and "zenodo-2018-gates" not in names
        exp = client.get_experiment_by_name(PRODUCTION_EXPERIMENT)
        assert {r.data.tags["run_type"] for r in client.search_runs([exp.experiment_id])} == {"monitoring"}
        for part in ("decisions", "evaluations"):
            assert client.search_runs([client.get_experiment_by_name("ops-prod-test-" + part).experiment_id])
        ctx.store.close()
    finally:
        mlflow.set_tracking_uri(old)
