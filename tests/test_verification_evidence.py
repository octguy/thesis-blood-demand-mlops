"""The checking tools themselves must not report success on missing, unrelated or wrong evidence.

Synthetic data only.
"""

import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import mlflow
import numpy as np
import pandas as pd
import pytest

from test_production_2019 import _csv, _verify, history, ridge_history  # noqa: F401  (module fixture: one synthetic Production history)

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "release: every decision"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_missing_day_that_is_the_last_one_known_keeps_its_place_in_the_calendar():
    days = pd.date_range("2018-03-01", "2018-03-20", name="date").drop(pd.Timestamp("2018-03-15"))
    raw = pd.DataFrame({"y": np.arange(19.0), "max_temp": 1.0, "min_temp": 0.0, "rainy": 0.0}, index=days)
    y, _, imputed = _load("verify_production").make_series(raw, "2018-03-15")
    assert y.index[-1] == pd.Timestamp("2018-03-15") and imputed == {y.index[-1]}
    assert y.iloc[-1] == y.loc["2018-03-08"]  # filled by the value a week earlier, as the pipeline does


# ------------------------------------------------------------------------------------------- reproduce_run.py
@pytest.fixture(scope="module")
def gate_folder(tmp_path_factory):
    tool = _load("reproduce_run")
    folder = tmp_path_factory.mktemp("gate")
    days = pd.date_range("2018-01-01", periods=80, name="date")
    rng = np.random.default_rng(0)
    frame = pd.DataFrame({"x": rng.normal(size=80)}, index=days)
    frame["y"] = 20 + 3 * frame.x + rng.normal(size=80)
    frame.to_csv(folder / "inputs.csv", float_format="%.17g")
    params = {"max_iter": 10, "random_state": 0}
    start = days[66]
    (folder / "configuration.json").write_text(json.dumps({
        "model": {"kind": "gradient_boosting", "params": params, "columns": ["x"]},
        "refit_every_days": 7, "evaluation_start": str(start.date()), "operations": {"quantiles": [0.1, 0.5, 0.9]}}))
    rows = []
    for fold in (start, start + pd.Timedelta(days=7)):
        test = frame[(frame.index >= fold) & (frame.index < fold + pd.Timedelta(days=7))]
        q = tool.predict_set(frame[frame.index < fold], test, ["x"], "y", params, [0.1, 0.5, 0.9])
        rows.append(pd.DataFrame(q, index=test.index, columns=["lower", "forecast", "upper"]).assign(actual=test.y))
    preds = pd.concat(rows)
    preds.to_csv(folder / "predictions.csv", float_format="%.17g")
    score = float(tool.pinball(preds.actual, preds[["lower", "forecast", "upper"]], [0.1, 0.5, 0.9]).mean())
    return tool, folder, score


def _run(metrics):
    return SimpleNamespace(data=SimpleNamespace(metrics=metrics, params={}), info=SimpleNamespace(run_id="r"))


def test_reproduction_succeeds_only_when_predictions_and_metrics_both_match(gate_folder, capsys):
    tool, folder, score = gate_folder
    assert tool.reproduce_evaluation_run(_run({"pinball": score}), folder) is True
    assert tool.reproduce_evaluation_run(_run({"pinball": 999.0}), folder) is False
    out = capsys.readouterr().out
    assert "PASS  2 folds" in out and "FAIL  metric pinball: logged 999" in out


def test_reproduction_without_any_metric_to_compare_is_not_a_success(gate_folder):
    tool, folder, _ = gate_folder
    assert tool.reproduce_evaluation_run(_run({"unrelated": 1.0}), folder) is False


@pytest.mark.parametrize("params, ok", [({}, True), ({"score_precision": "full"}, False)])
def test_a_gate_run_is_reproduced_at_the_precision_it_was_logged_with(gate_folder, params, ok):
    tool, folder, score = gate_folder
    run = SimpleNamespace(data=SimpleNamespace(metrics={"candidate_pinball": score + 0.0004}, params=params),
                          info=SimpleNamespace(run_id="r"))
    assert tool.reproduce_evaluation_run(run, folder) is ok


# ------------------------------------------------------------------------------------------- verify_production.py
HEAD = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


@pytest.fixture
def clean(history, tmp_path):  # noqa: F811
    return _clean(history, tmp_path)


@pytest.fixture
def clean_ridge(ridge_history, tmp_path):  # noqa: F811
    return _clean(ridge_history, tmp_path)


def _clean(history, tmp_path):  # noqa: F811
    """The history as a clean release would have left it: real commit, recorded release, one night log row per night."""
    db = tmp_path / "mlflow.db"
    shutil.copy(history["tmp"] / "mlflow.db", db)
    with sqlite3.connect(db) as con:
        con.execute("UPDATE params SET value = 'false' WHERE key = 'git_dirty'")
        con.execute("UPDATE params SET value = ? WHERE key = 'git_head'", (HEAD,))
    with zipfile.ZipFile(history["tmp"] / "export.zip") as z:
        files = {n: z.read(n) for n in z.namelist()}
    state = json.loads(files["state.json"])
    config = Path(history["cfg"]).read_bytes() + (history["tmp"] / "pipe.yaml").read_bytes()
    state["releases"] = [{"commit": HEAD, "dirty": False, "config_bundle_sha256": sha256(config).hexdigest(),
                          "data_sha256": sha256((history["tmp"] / "fake.csv").read_bytes()).hexdigest()}]
    files["state.json"] = json.dumps(state).encode()
    fc = _csv(files, "forecasts.csv")
    fc["flow_run_id"] = "flow-" + fc.target_date
    fc["git_head"] = HEAD
    files["forecasts.csv"] = fc.to_csv(index=False, float_format="%.17g").encode()
    night = fc.groupby("target_date")  # a night with a shadow issues two forecasts, maybe a second apart
    nights = night.agg(started_at=("issued_at", "min"), finished_at=("issued_at", "max"),
                       flow_run_id=("flow_run_id", "first")).rename_axis("forecast_date").reset_index()
    nights = nights.assign(status="ok", attempt_id=[f"attempt-{i}" for i in range(len(nights))])
    files["night_runs.csv"] = nights.to_csv(index=False).encode()
    manifest = json.loads(files["manifest.json"])
    manifest["files"]["state.json"]["sha256"] = sha256(files["state.json"]).hexdigest()
    manifest["files"]["forecasts.csv"]["sha256"] = sha256(files["forecasts.csv"]).hexdigest()
    manifest["files"]["night_runs.csv"] = {"sha256": sha256(files["night_runs.csv"]).hexdigest(), "rows": len(nights)}
    files["manifest.json"] = json.dumps(manifest).encode()
    attempts = dict(zip(nights.forecast_date, nights.attempt_id))
    with sqlite3.connect(db) as con:  # the sampled traces name the same flow run and attempt
        for trace, content in con.execute("SELECT trace_id, content FROM spans WHERE name = 'forecast inference'").fetchall():
            span = json.loads(content)
            day = json.loads(span["attributes"]["target_date"])
            span["attributes"] |= {"flow_run_id": json.dumps(f"flow-{day}"), "attempt_id": json.dumps(attempts[day])}
            con.execute("UPDATE spans SET content = ? WHERE trace_id = ?", (json.dumps(span), trace))
    out = tmp_path / "export.zip"
    with zipfile.ZipFile(out, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    return SimpleNamespace(history=history, db=db, export=out,
                           check=lambda *extra, export=out: _verify(history, export, "--mlflow-uri", f"sqlite:///{db}", *extra))


def _files(export):
    with zipfile.ZipFile(export) as z:
        return {n: z.read(n) for n in z.namelist()}


def _line(result, start):
    lines = result.stdout.splitlines()
    i = next(i for i, line in enumerate(lines) if line[6:].startswith(start))
    return " ".join(lines[i:i + 2])


def test_only_a_full_check_of_a_full_history_says_complete(clean):
    full = clean.check("--refit")
    assert full.returncode == 0, full.stdout + full.stderr
    assert "RESULT: COMPLETE" in full.stdout and "0 skipped" in full.stdout


def test_a_ridge_history_is_retrained_and_checked_in_full(clean_ridge):
    full = clean_ridge.check("--refit")
    assert full.returncode == 0, full.stdout + full.stderr
    assert "RESULT: COMPLETE" in full.stdout and "0 skipped" in full.stdout
    events = _csv(dict(_files(clean_ridge.export)), "model_events.csv")
    assert {"gate_pass", "gate_fail"} & set(events.event) and (events.event == "train").sum() >= 2  # more than the first model


def test_a_changed_ridge_forecast_fails_the_retraining_check(clean_ridge):
    def edit(frame):
        frame.loc[frame.target_date == "2019-02-01", "forecast"] += 1e-4
        return frame

    r = clean_ridge.check("--refit", export=_rewrite(clean_ridge, "forecasts.csv", edit))
    assert r.returncode == 1 and _line(r, "refit: ").startswith("FAIL") and "2019-02-01" in _line(r, "refit: "), r.stdout


def test_ridge_runs_are_reproduced_from_mlflow_alone(clean_ridge):
    uri = f"sqlite:///{clean_ridge.history['tmp'] / 'mlflow.db'}"
    tool = [sys.executable, str(ROOT / "tools/reproduce_run.py"), "--tracking-uri", uri]
    client = clean_ridge.history["client"]
    exp = client.get_experiment_by_name("ops-prod-test-evaluations")
    gate = client.search_runs([exp.experiment_id], "tags.phase = 'quality_gate'")[0]
    for args in (["--model", "platelet_total_forecast_x", "--version", clean_ridge.history["state"]["initial_version"]],
                 ["--run-id", gate.info.run_id]):
        r = subprocess.run([*tool, *args], capture_output=True, text=True)
        assert r.returncode == 0 and "RESULT: REPRODUCED" in r.stdout, r.stdout + r.stderr


def test_skipped_checks_are_incomplete_not_success(clean):
    part = clean.check()
    assert part.returncode == 3, part.stdout
    assert "RESULT: INCOMPLETE" in part.stdout and "without failure" not in part.stdout


def _issued_under(clean, cfg):
    """The export as a run under this configuration file would have written it."""
    digest = sha256(Path(cfg).read_bytes()).hexdigest()
    return _rewrite(clean, "forecasts.csv", lambda f: f.assign(config_sha256=digest))


def test_a_history_that_stops_early_is_partial(clean, tmp_path):
    """Checked without MLflow: the longer configuration is a different file, which the release check would refuse."""
    import yaml

    ops = yaml.safe_load(Path(clean.history["cfg"]).read_text())
    ops["simulation"]["end"] = "2019-12-31"
    cfg = tmp_path / "longer.yaml"
    cfg.write_text(yaml.safe_dump(ops))
    r = _verify({**clean.history, "cfg": str(cfg)}, _issued_under(clean, cfg), "--refit")
    assert r.returncode == 3, r.stdout
    assert "RESULT: INCOMPLETE" in r.stdout and "74 of 365 nights" in r.stdout


def _with_simulation(clean, tmp_path, start, end):
    """Checked without MLflow: the edited configuration is a different file, which the release check would refuse."""
    import yaml

    ops = yaml.safe_load(Path(clean.history["cfg"]).read_text())
    ops["simulation"] = {"start": start, "end": end}
    cfg = tmp_path / "other_period.yaml"
    cfg.write_text(yaml.safe_dump(ops))
    return _verify({**clean.history, "cfg": str(cfg)}, _issued_under(clean, cfg), "--refit")


ISSUED = "forecasts: each issued"


@pytest.mark.parametrize("column, value, says", [
    ("git_head", "b" * 40, "not a recorded release"),
    ("config_sha256", "c" * 64, "configuration"),
    ("flow_run_id", "another-flow", "flow run"),
    ("issued_at", None, "no issue time"),
    ("issued_at", "2001-01-01T00:00:00+00:00", "outside"),
])
def test_verifier_checks_who_issued_each_forecast(clean, column, value, says):
    def edit(frame):
        frame.loc[frame.target_date == "2019-02-01", column] = value
        return frame

    r = clean.check(export=_rewrite(clean, "forecasts.csv", edit))
    line = _line(r, ISSUED)
    assert r.returncode == 1 and line.startswith("FAIL") and "2019-02-01" in line and says in line, line


def test_issue_times_must_follow_the_simulated_days(clean):
    early = "2001-01-01T00:00:00+00:00"
    forecasts = _rewrite(clean, "forecasts.csv", lambda f: f.assign(
        issued_at=f.issued_at.where(f.target_date != "2019-02-01", early)))
    moved = SimpleNamespace(export=forecasts)
    both = _rewrite(moved, "night_runs.csv", lambda n: n.assign(
        started_at=n.started_at.where(n.forecast_date != "2019-02-01", early)))
    r = clean.check(export=both)
    assert r.returncode == 1 and "before the forecast of an earlier day" in _line(r, ISSUED)


def _without(export, table):
    """The export without one table, as a release that did not have it would have written it."""
    with zipfile.ZipFile(export) as z:
        files = {n: z.read(n) for n in z.namelist() if n != table}
    manifest = json.loads(files["manifest.json"])
    manifest["files"].pop(table)
    files["manifest.json"] = json.dumps(manifest).encode()
    out = export.with_name(f"without-{table}.zip")
    with zipfile.ZipFile(out, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    return out


def _edited(clean, **tables):
    """The clean export with several tables changed: name of the table -> edit."""
    export = clean.export
    for table, edit in tables.items():
        export = _rewrite(SimpleNamespace(export=export), f"{table}.csv", edit)
    return export


@pytest.mark.parametrize("edit", [
    lambda f: f.assign(issued_at=f.issued_at.where(f.target_date != "2019-01-01")),
    lambda f: f.assign(issued_at=None),
    lambda f: f.drop(columns="issued_at"),
], ids=["first night", "every night", "column"])
def test_blank_issue_times_do_not_move_the_boundary(clean, edit):
    r = clean.check(export=_edited(clean, forecasts=edit))
    line = _line(r, ISSUED)
    assert r.returncode == 1 and line.startswith("FAIL") and "2019-01-01" in line, line
    assert "Traceback" not in r.stderr


def test_an_upgraded_store_excuses_only_its_older_nights(clean):
    new = "2019-02-01"
    older = dict(
        incident_history=lambda f: f.assign(recorded_at=f.recorded_at.where(f.forecast_date >= new)),
        night_details=lambda f: f[f.forecast_date >= new])
    blank = ["issued_at", "git_head", "config_sha256", "flow_run_id"]
    fine = clean.check(export=_edited(clean, **older, forecasts=lambda f: f.assign(
        **{c: f[c].where(f.target_date >= new) for c in blank}), night_runs=lambda n: n.assign(
        flow_run_id=n.flow_run_id.where(n.forecast_date >= new))))
    line = _line(fine, ISSUED)
    assert line.startswith("PASS") and "older rows have no issue time" in line, line
    one_more = clean.check(export=_edited(clean, **older, forecasts=lambda f: f.assign(
        **{c: f[c].where(f.target_date > new) for c in blank})))
    line = _line(one_more, ISSUED)
    assert line.startswith("FAIL") and new in line, line


def test_issue_times_without_an_independent_boundary_are_incomplete(clean):
    export = _without(_edited(clean, incident_history=lambda f: f.drop(columns="recorded_at")), "night_details.csv")
    assert _line(clean.check(export=export), ISSUED).startswith("SKIP")


def test_every_accepted_success_status_is_compared(clean):
    export = _edited(clean, night_runs=lambda n: n.assign(status="success", flow_run_id=n.flow_run_id.where(
        n.forecast_date != "2019-02-01", "another-flow")))
    line = _line(clean.check(export=export), ISSUED)
    assert line.startswith("FAIL") and "flow run" in line and "2019-02-01" in line, line


@pytest.mark.parametrize("column", ["started_at", "finished_at", "flow_run_id"])
def test_a_missing_attempt_column_is_named(clean, column):
    line = _line(clean.check(export=_edited(clean, night_runs=lambda n: n.drop(columns=column))), ISSUED)
    assert line.startswith("FAIL") and column in line, line


@pytest.mark.parametrize("value", ["not-a-time", "2026-01-01T00:00:00"])
@pytest.mark.parametrize("table, day, column", [("forecasts", "target_date", "issued_at"),
                                                ("night_runs", "forecast_date", "started_at"),
                                                ("night_runs", "forecast_date", "finished_at")])
def test_a_malformed_time_is_a_dated_failure(clean, table, day, column, value):
    r = clean.check(export=_edited(clean, **{table: lambda f: f.assign(
        **{column: f[column].where(f[day] != "2019-02-01", value)})}))
    line = _line(r, ISSUED)
    assert r.returncode == 1 and "Traceback" not in r.stderr, r.stderr
    assert line.startswith("FAIL") and "2019-02-01" in line and column in line, line


def test_a_recovered_night_may_lack_its_end(clean):
    export = _edited(clean, night_runs=lambda n: n.assign(finished_at=n.finished_at.where(n.forecast_date != "2019-02-01")))
    r = clean.check(export=export)
    assert _line(r, ISSUED).startswith("PASS") and _line(r, NIGHTS).startswith("PASS"), r.stdout


def test_an_export_from_before_the_columns_keeps_the_note(clean):
    old = _rewrite(clean, "forecasts.csv", lambda f: f.drop(columns=["issued_at", "git_head", "config_sha256", "flow_run_id"]))
    old = _rewrite(SimpleNamespace(export=old), "incident_history.csv", lambda f: f.drop(columns="recorded_at"))
    old = _without(old, "night_details.csv")  # the release before the columns wrote neither
    line = _line(clean.check(export=old), ISSUED)
    assert line.startswith("PASS") and "no issue time" in line


DETAILS = "night details"


def _change_feature(frame):
    row = frame.forecast_date == "2019-02-01"
    features = json.loads(frame.loc[row, "features"].iloc[0])
    features["lag_7"] += 1e-3
    frame.loc[row, "features"] = json.dumps(features)
    return frame


def _features(value):
    return lambda f: f.assign(features=f.features.where(f.forecast_date != "2019-02-01", value))


@pytest.mark.parametrize("value", [None, "", "{", "null", "[1]", "3"])
def test_features_that_are_not_an_object_are_a_dated_failure(clean, value):
    status, detail = _details_check(clean, _rewrite(clean, "night_details.csv", _features(value)))
    assert status == "FAIL" and "2019-02-01" in detail and "features" in detail, detail


@pytest.mark.parametrize("edit, says", [
    (lambda f: f.drop(columns="features"), "features"),
    (lambda f: f.drop(columns="imputed_value"), "imputed_value"),
    (lambda f: f.assign(forecast_date=f.forecast_date.where(f.forecast_date != "2019-02-01")), "forecast_date"),
])
def test_missing_night_detail_fields_are_named(clean, edit, says):
    status, detail = _details_check(clean, _rewrite(clean, "night_details.csv", edit))
    assert status == "FAIL" and says in detail, detail


def _details_check(clean, export):
    import yaml

    tool = _load("verify_production")
    ops = yaml.safe_load(Path(clean.history["cfg"]).read_text())
    pcfg = yaml.safe_load(Path(ops["pipeline_config"]).read_text())
    raw = tool.load_raw(Path(pcfg["source"]["path"]), pcfg["source"]["start_date"], None)
    refit = tool.Refit(raw, pcfg, [], ops, tool.make_series(raw)[2])
    report = tool.Report()
    for name in tool.CHECKS:
        report.declare(name)
    data, state, *_ = tool.read_export(export)
    tool.check_details(report, data.get("night_details"), refit, state["ops_start"], state["last_run_day"])
    return tuple(report.rows[18][1:])


@pytest.mark.parametrize("edit, says", [
    (_change_feature, "lag_7"),
    (lambda f: f.assign(rows_seen=f.rows_seen + (f.forecast_date == "2019-02-01")), "rows_seen"),
    (lambda f: f.assign(observed_value=f.observed_value + (f.forecast_date == "2019-02-01")), "observed_value"),
    (lambda f: f.assign(data_seen_sha256=f.data_seen_sha256.where(f.forecast_date != "2019-02-01", "0" * 64)), "data_seen_sha256"),
    (lambda f: f.assign(imputed=f.imputed + (f.forecast_date == "2019-02-01")), "imputed"),
    (lambda f: f[f.forecast_date != "2019-02-01"], "no details"),
])
def test_verifier_compares_night_details_with_the_raw_source(clean, edit, says):
    """The check itself, without retraining any model: the command line runs it with --refit (the full check above)."""
    status, detail = _details_check(clean, _rewrite(clean, "night_details.csv", edit))
    assert status == "FAIL" and "2019-02-01" in detail and says in detail, detail


def test_untouched_night_details_pass_and_older_nights_are_not_guessed(clean):
    assert _details_check(clean, clean.export)[0] == "PASS"
    upgraded = _rewrite(clean, "night_details.csv", lambda f: f[f.forecast_date >= "2019-02-01"])
    assert _details_check(clean, upgraded) == ("SKIP", "nights before 2019-02-01 have no details")


def test_an_export_without_night_details_is_not_complete(clean, tmp_path):
    out = tmp_path / "old.zip"
    with zipfile.ZipFile(clean.export) as z, zipfile.ZipFile(out, "w") as w:
        for name in z.namelist():
            data = z.read(name)
            if name == "manifest.json":
                manifest = json.loads(data)
                del manifest["files"]["night_details.csv"]
                data = json.dumps(manifest).encode()
            if name != "night_details.csv":
                w.writestr(name, data)
    r = clean.check(export=out)
    assert r.returncode == 3 and _line(r, DETAILS).startswith("SKIP"), r.stdout


FORECASTS = "forecasts: one champion per day"


def test_a_history_that_starts_late_fails(clean, tmp_path):
    r = _with_simulation(clean, tmp_path, "2018-12-01", "2019-03-15")
    assert r.returncode == 1, r.stdout
    assert "starts 2019-01-01, configuration says 2018-12-01" in _line(r, FORECASTS)
    assert "74 of 105 nights" in r.stdout


def test_a_history_that_runs_past_the_configured_end_fails(clean, tmp_path):
    r = _with_simulation(clean, tmp_path, "2019-01-01", "2019-03-10")
    assert r.returncode == 1, r.stdout
    assert "ends 2019-03-15, configuration says 2019-03-10" in _line(r, FORECASTS)


def test_a_challenger_forecast_after_the_end_fails(clean):
    """The replay and the champion rows stop on the last night, so nothing else would look at this row."""
    def edit(frame):
        extra = frame[frame.target_date == "2019-03-15"].iloc[[0]].assign(
            target_date="2019-03-16", created_for="2019-03-16", role="challenger")
        return pd.concat([frame, extra])

    r = clean.check("--refit", export=_rewrite(clean, "forecasts.csv", edit))
    line = _line(r, FORECASTS)
    assert r.returncode == 1 and line.startswith("FAIL") and "2019-03-16: challenger" in line, line


def test_a_successful_attempt_outside_the_history_fails(clean):
    r = clean.check(export=_edited(clean, night_runs=lambda n: pd.concat(
        [n, n.iloc[[-1]].assign(forecast_date="2019-03-16", attempt_id="later")])))
    line = _line(r, NIGHTS)
    assert r.returncode == 1 and line.startswith("FAIL") and "2019-03-16" in line, line


def test_one_unrelated_run_with_an_invented_commit_is_not_evidence(clean, tmp_path):
    """The audit's counter-example: it used to pass."""
    uri = f"sqlite:///{tmp_path / 'fake.db'}"
    client = mlflow.MlflowClient(uri, registry_uri=uri)
    exp = client.create_experiment("ops-prod-test-production", artifact_location=str(tmp_path / "a"))
    run = client.create_run(exp)
    client.log_param(run.info.run_id, "git_head", "a" * 40)
    client.log_param(run.info.run_id, "git_dirty", "false")
    r = _verify(clean.history, clean.export, "--mlflow-uri", uri)
    assert r.returncode == 1 and _line(r, RELEASE).startswith("FAIL"), r.stdout


@pytest.mark.parametrize("name, sql, says", [
    ("invented commit", "UPDATE params SET value = '" + "a" * 40 + "' WHERE key = 'git_head'", "commit"),
    ("missing data hash", "DELETE FROM params WHERE key = 'data_sha256'", "data_sha256"),
    ("missing configuration hash", "DELETE FROM params WHERE key = 'config_sha256'", "config_sha256"),
    ("altered fit date", "INSERT OR REPLACE INTO params (run_uuid, key, value) SELECT run_uuid, 'fit_as_of', '2000-01-01' "
     "FROM tags WHERE key = 'run_type' AND value = 'training'", "trained"),
    ("deleted training run", "UPDATE runs SET lifecycle_stage = 'deleted' WHERE run_uuid IN "
     "(SELECT run_uuid FROM tags WHERE key = 'run_type' AND value = 'training')", "training run"),
    ("deleted gate record", "UPDATE runs SET lifecycle_stage = 'deleted' WHERE run_uuid IN "
     "(SELECT run_uuid FROM tags WHERE key = 'phase' AND value = 'quality_gate')", "gate"),
    ("deleted shadow record", "UPDATE runs SET lifecycle_stage = 'deleted' WHERE run_uuid IN "
     "(SELECT run_uuid FROM tags WHERE key = 'run_type' AND value = 'decision')", "decision"),
    ("altered gate score", "UPDATE latest_metrics SET value = value + 1 WHERE key = 'pinball'", "pinball"),
])
def test_mlflow_evidence_must_cover_and_match_the_history(clean, name, sql, says):
    with sqlite3.connect(clean.db) as con:
        assert con.execute(sql).rowcount > 0
    r = clean.check()
    line = _line(r, RELEASE)
    assert r.returncode == 1 and line.startswith("FAIL") and says in line, (name, line)


@pytest.mark.parametrize("origin, key", [("evaluation", "pinball"), ("decision", "champion_pinball")])
@pytest.mark.parametrize("value", ["9e999", "value + 0.001", "value + 0.0004"])
def test_a_score_in_mlflow_must_be_the_stored_one(clean, origin, key, value):
    with sqlite3.connect(clean.db) as con:
        assert con.execute(f"UPDATE latest_metrics SET value = {value} WHERE key = ? AND run_uuid IN "
                           "(SELECT run_uuid FROM tags WHERE key = 'run_type' AND value = ?)", (key, origin)).rowcount > 0
    line = _line(clean.check(), RELEASE)
    assert line.startswith("FAIL") and key in line, line


def test_one_mlflow_run_must_match_every_score_of_a_decision(clean):
    """Two runs that each match one of the two scores are not a record of the decision."""
    with sqlite3.connect(clean.db) as con:
        (rid,) = con.execute("SELECT run_uuid FROM tags WHERE key = 'phase' AND value = 'quality_gate'").fetchone()
        for table in ("runs", "params", "tags", "latest_metrics"):
            columns = [c[1] for c in con.execute(f"PRAGMA table_info({table})")]
            picked = ", ".join("'copy'" if c == "run_uuid" else c for c in columns)
            con.execute(f"INSERT INTO {table} ({', '.join(columns)}) SELECT {picked} FROM {table} WHERE run_uuid = ?", (rid,))
    assert _line(clean.check(), RELEASE).startswith("PASS")  # a faithful second record is harmless
    with sqlite3.connect(clean.db) as con:
        for run, key in ((rid, "pinball"), ("copy", "champion_pinball")):
            con.execute("UPDATE latest_metrics SET value = value + 1 WHERE run_uuid = ? AND key = ?", (run, key))
    line = _line(clean.check(), RELEASE)
    assert line.startswith("FAIL") and "gate" in line, line


def _shifted(clean, event, key):
    """The first decision of this kind with one score moved by less than the old rounding."""
    def edit(frame):
        for i, row in frame.iterrows():
            details = json.loads(row.details) if isinstance(row.details, str) else {}
            if row.event in event and key in details:
                frame.loc[i, "details"] = json.dumps({**details, key: details[key] + 0.0004})
                return frame
        raise AssertionError(f"no {event} with {key}")

    return _rewrite(clean, "model_events.csv", edit)


@pytest.mark.parametrize("event, key, check", [
    (("promote", "reject"), "challenger_pinball", "shadow decisions"),
    (("gate_pass", "gate_fail"), "candidate_pinball", "refit: gate scores"),
])
def test_full_precision_scores_are_compared_at_full_precision(clean, event, key, check):
    line = _line(clean.check("--refit", export=_shifted(clean, event, key)), check)
    assert line.startswith("FAIL") and key in line, line


def test_an_export_with_rounded_scores_is_still_checked_at_its_own_precision(clean, tmp_path):
    def rounded(frame):
        for i, row in frame.iterrows():
            details = json.loads(row.details) if isinstance(row.details, str) else {}
            frame.loc[i, "details"] = json.dumps(
                {k: round(v, 3) if k.endswith("_pinball") else v for k, v in details.items()})
        return frame

    old = _edit_state(_rewrite(clean, "model_events.csv", rounded), tmp_path / "old.zip", lambda s: s.pop("score_precision"))
    r = clean.check("--refit", export=old)
    assert r.returncode == 0, r.stdout + r.stderr


def _rewrite(clean, name, edit):
    """A copy of the clean export with one table changed and its hash corrected, as a careful forger would."""
    with zipfile.ZipFile(clean.export) as z:
        files = {n: z.read(n) for n in z.namelist()}
    frame = edit(_csv(files, name))
    files[name] = frame.to_csv(index=False, float_format="%.17g").encode()
    manifest = json.loads(files["manifest.json"])
    manifest["files"][name] = {"sha256": sha256(files[name]).hexdigest(), "rows": len(frame)}
    files["manifest.json"] = json.dumps(manifest).encode()
    out = clean.export.with_name("rewritten.zip")
    with zipfile.ZipFile(out, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    return out


def _drop_detail(clean, event, key, value=None):
    """Remove `key` from the first gate or shadow decision, or set it to `value`."""
    kinds = {"gate": ("gate_pass", "gate_fail"), "shadow": ("promote", "reject")}[event]

    def edit(frame):
        for i, row in frame.iterrows():
            details = json.loads(row.details) if isinstance(row.details, str) else {}
            if row.event in kinds and (event == "gate" or "shadow_days" in details):
                del details[key]
                if value is not None:
                    details[key] = value
                frame.loc[i, "details"] = json.dumps(details)
                return frame
        raise AssertionError(f"the history has no {event} decision")

    return _rewrite(clean, "model_events.csv", edit)


@pytest.mark.parametrize("value", [None, float("nan"), float("inf")])
@pytest.mark.parametrize("event, key, check", [
    ("shadow", "challenger_pinball", "shadow decisions"),
    ("shadow", "champion_pinball", "shadow decisions"),
    ("gate", "candidate_pinball", "gate verdicts"),
    ("gate", "champion_pinball", "gate verdicts"),
])
def test_a_missing_decision_score_fails(clean, event, key, check, value):
    r = clean.check("--refit", export=_drop_detail(clean, event, key, value))
    assert r.returncode == 1, r.stdout + r.stderr
    assert "Traceback" not in r.stderr
    assert _line(r, check).startswith("FAIL") and key in _line(r, check)
    assert _line(r, RELEASE).startswith("FAIL") and key in _line(r, RELEASE)


def _first_pass(edit_details):
    """Edit the details cell of the first gate that passed."""
    def edit(frame):
        i = frame.index[frame.event == "gate_pass"][0]
        frame.loc[i, "details"] = edit_details(frame.loc[i, "details"])
        return frame
    return edit


def _spec(value):
    return lambda text: json.dumps({**json.loads(text), "candidate_spec": value})


@pytest.mark.parametrize("edit, check, says", [
    (lambda text: "{}", "gate verdicts", "candidate_pinball"),
    (lambda text: "[1]", "gate verdicts", "details"),
    (lambda text: "{", "gate verdicts", "details"),
    (_spec(None), "gate verdicts", "candidate_spec"),
    (_spec("ridge"), "gate verdicts", "candidate_spec"),
    (_spec({"kind": "gradient_boosting", "params": [1]}), "gate verdicts", "candidate_spec"),
    (_spec({"kind": "gradient_boosting", "params": {"no_such_parameter": 1}}), "refit: gate scores", "candidate_spec"),
], ids=["empty", "list", "broken", "no spec", "text spec", "bad params", "unknown parameter"])
def test_an_incomplete_gate_record_fails_without_stopping_the_check(clean, edit, check, says):
    r = clean.check("--refit", export=_rewrite(clean, "model_events.csv", _first_pass(edit)))
    line = _line(r, check)
    assert r.returncode == 1 and "Traceback" not in r.stderr and "RESULT: FAILED" in r.stdout, r.stderr
    assert line.startswith("FAIL") and says in line and "2019-" in line, line


def test_only_the_first_promotion_may_lack_scores(clean):
    def edit(frame):
        for i, row in frame.iterrows():
            if row.event in ("promote", "reject") and "shadow_days" in json.loads(row.details):
                frame.loc[i, ["event", "details"]] = "reject", json.dumps({"reason": "initial champion"})
                return frame
        raise AssertionError("the history has no shadow decision")

    r = clean.check(export=_rewrite(clean, "model_events.csv", edit))
    assert r.returncode == 1 and "challenger_pinball" in _line(r, RELEASE), r.stdout
    assert _line(r, "shadow decisions").startswith("FAIL")


@pytest.mark.parametrize("stored, ok", [(4.0, True), (4.0004, True), (4.001, False), (None, False), ("4.0", False),
                                        (True, False), (float("nan"), False), (float("inf"), False)])
def test_only_a_finite_number_within_the_margin_matches(stored, ok):
    assert _load("verify_production").matches(stored, 4.0, 0.0005) is ok


def _nights(clean, *, copy_ok_row=False, second_ok_same_day=False, failed_before_ok=False):
    def edit(frame):
        extra = frame.iloc[[5]].copy()
        if second_ok_same_day or failed_before_ok:
            extra["attempt_id"] = "another"
        if failed_before_ok:
            extra["status"] = "failed"
        return pd.concat([frame.iloc[:5], extra, frame.iloc[5:]])

    return _rewrite(clean, "night_runs.csv", edit)


NIGHTS = "night runs: "


def test_duplicate_nights_fail_but_retries_pass(clean):
    copied = clean.check("--refit", export=_nights(clean, copy_ok_row=True))
    second = clean.check("--refit", export=_nights(clean, second_ok_same_day=True))
    retried = clean.check("--refit", export=_nights(clean, failed_before_ok=True))
    assert (copied.returncode, second.returncode, retried.returncode) == (1, 1, 0), retried.stdout
    assert "attempt-5" in _line(copied, NIGHTS) and "2 successful attempts" in _line(second, NIGHTS)


# A night that failed after its new version was registered, then succeeded on the next attempt.
@pytest.fixture(scope="module")
def retried_history(tmp_path_factory):
    import yaml

    from bloodcast import flows
    from bloodcast.ops import daily
    from bloodcast.ops.store import export_zip
    from test_production_2019 import _config

    tmp = tmp_path_factory.mktemp("retried")
    cfg = _config(tmp)
    ops = yaml.safe_load(Path(cfg).read_text())
    ops["simulation"]["end"] = "2019-01-31"
    Path(cfg).write_text(yaml.safe_dump(ops))
    uri, old = f"sqlite:///{tmp / 'mlflow.db'}", mlflow.get_tracking_uri()
    original, failures = daily._challenger_calibration, []

    def fails_once(*args):
        if not failures:
            failures.append(1)
            raise RuntimeError("stopped right after the version was registered")
        return original(*args)

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("BLOODCAST_SOURCE_REVISION", HEAD)
        patch.setattr(flows, "get_run_logger", lambda: SimpleNamespace(info=lambda *a: None))
        patch.setattr(flows, "create_markdown_artifact", lambda **kw: None)
        patch.setattr(flows, "_load", flows._load.fn)
        patch.setattr(flows, "night", flows.night.fn)
        patch.setattr(daily, "_challenger_calibration", fails_once)
        mlflow.set_tracking_uri(uri)
        mlflow.create_experiment("ops-prod-test", artifact_location=str(tmp / "artifacts"))
        flows.bootstrap_flow.fn(cfg)
        with pytest.raises(RuntimeError, match="right after"):
            flows.nightly_flow.fn(cfg, "live", until="2019-01-31")
        flows.nightly_flow.fn(cfg, "live", until="2019-01-31")
    versions = sorted(v.version for v in mlflow.MlflowClient(uri).search_model_versions("name='platelet_total_forecast_x'"))
    mlflow.set_tracking_uri(old)
    with sqlite3.connect(tmp / "mlflow.db") as con:  # the checkout under test may have uncommitted changes
        con.execute("UPDATE params SET value = 'false' WHERE key = 'git_dirty'")
        con.execute("UPDATE params SET value = ? WHERE key = 'git_head'", (HEAD,))
    (tmp / "export.zip").write_bytes(export_zip(tmp / "ops" / "t.db"))
    with sqlite3.connect(tmp / "ops" / "t.db") as con:
        state = {k: json.loads(v) for k, v in con.execute("SELECT key, value FROM state")}
        nights = con.execute("SELECT forecast_date, status FROM night_runs ORDER BY rowid").fetchall()
    return SimpleNamespace(history={"cfg": cfg, "tmp": tmp}, uri=uri, export=tmp / "export.zip", state=state,
                           versions=[str(v) for v in versions], nights=nights, day="2019-01-21")


def _edit_state(source, out, edit):
    with zipfile.ZipFile(source) as z:
        files = {n: z.read(n) for n in z.namelist()}
    state = json.loads(files["state.json"])
    edit(state)
    files["state.json"] = json.dumps(state).encode()
    manifest = json.loads(files["manifest.json"])
    manifest["files"]["state.json"]["sha256"] = sha256(files["state.json"]).hexdigest()
    files["manifest.json"] = json.dumps(manifest).encode()
    with zipfile.ZipFile(out, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    return out


def test_a_version_left_by_a_failed_night_is_accounted_for(retried_history, tmp_path):
    h = retried_history
    assert h.versions == ["1", "2", "3"]
    assert [(a["version"], a["as_of"]) for a in h.state["abandoned_versions"]] == [("2", h.day)]
    assert [s for d, s in h.nights if d == h.day] == ["failed", "ok"]

    def check(export):
        return _verify(h.history, export, "--refit", "--mlflow-uri", h.uri)

    r = check(h.export)
    assert r.returncode == 0 and "v2 abandoned" in r.stdout, r.stdout + r.stderr

    versions = "versions: roles"
    unexplained = check(_edit_state(h.export, tmp_path / "a.zip", lambda s: s.pop("abandoned_versions")))
    assert unexplained.returncode == 1 and _line(unexplained, versions).startswith("FAIL")
    other_day = check(_edit_state(h.export, tmp_path / "b.zip",
                                  lambda s: s["abandoned_versions"][0].update(as_of="2019-01-20")))
    assert other_day.returncode == 1 and "no failed attempt" in _line(other_day, versions)
    other_run = check(_edit_state(h.export, tmp_path / "c.zip",
                                  lambda s: s["abandoned_versions"][0].update(run_id="0" * 32)))
    assert other_run.returncode == 1 and "v2" in _line(other_run, RELEASE)


def test_an_abandoned_version_must_be_the_run_mlflow_registered(retried_history, tmp_path):
    h = retried_history
    runs = h.state["runs"]
    other_day = "2019-01-20"

    def check(name, edit, export=None):
        return _verify(h.history, _edit_state(export or h.export, tmp_path / f"{name}.zip", edit), "--mlflow-uri", h.uri)

    for version in ("1", "3"):  # a real training run, of another version
        other = runs[version]["run_id"]
        r = check(f"run{version}", lambda s, rid=other: s["abandoned_versions"][0].update(run_id=rid))
        assert r.returncode == 1 and "abandoned v2" in _line(r, RELEASE), r.stdout
    moved = _rewrite(SimpleNamespace(export=h.export), "night_runs.csv", lambda n: n.assign(
        forecast_date=n.forecast_date.where(n.status != "failed", other_day)))
    r = check("moved", lambda s: s["abandoned_versions"][0].update(as_of=other_day), moved)
    assert r.returncode == 1 and f"as of {h.day}" in _line(r, RELEASE), r.stdout

    versions = "versions: roles"
    active = check("active", lambda s: s["abandoned_versions"].append(
        {"version": "1", "run_id": runs["1"]["run_id"], "as_of": runs["1"]["as_of"]}))
    assert active.returncode == 1 and "v1 is listed as abandoned" in _line(active, versions)
    twice = check("twice", lambda s: s["abandoned_versions"].append(dict(s["abandoned_versions"][0])))
    assert twice.returncode == 1 and "twice" in _line(twice, versions)
    broken = check("broken", lambda s: s["abandoned_versions"].append({"version": "2"}))
    assert broken.returncode == 1 and "unusable entry" in _line(broken, versions) and "Traceback" not in broken.stderr


def test_the_registry_is_read_the_same_way_over_http(monkeypatch):
    import io

    tool = _load("verify_production")
    pages = [{"model_versions": [{"version": "1", "run_id": "a"}], "next_page_token": "next"},
             {"model_versions": [{"version": 2, "run_id": "b"}]}]
    asked = []

    def answer(url, timeout):
        asked.append(url)
        return io.BytesIO(json.dumps(pages[len(asked) - 1]).encode())

    monkeypatch.setattr(tool.urllib.request, "urlopen", answer)
    assert tool.registered_runs("http://mlflow:5000", "m") == {"1": "a", "2": "b"}
    assert "page_token=next" in asked[1] and "page_token" not in asked[0]


def _check_failed(result, name, says):
    assert result.returncode == 1, result.stdout + result.stderr
    line = _line(result, name)
    assert line.startswith("FAIL") and says in line, result.stdout


@pytest.mark.parametrize("role", ["champion", "challenger"])
@pytest.mark.parametrize("column", ["served_lower", "served_upper"])
def test_an_infinite_bound_on_the_last_night_fails(clean, role, column):
    """The last night has no actual yet, so no monitoring row shows what was served."""
    def edit(fc):
        fc.loc[(fc.target_date == "2019-03-15") & (fc.role == role), column] = float("inf")
        return fc

    result = clean.check(export=_rewrite(clean, "forecasts.csv", edit))
    _check_failed(result, "forecasts: each issued", f"2019-03-15: {role} {column} is inf")


def test_a_stored_infinity_never_equals_a_number():
    close = _load("verify_production").close
    assert not close(float("inf"), 1.0) and not close(1.0, float("-inf")) and not close(float("inf"), float("inf"))
    assert close(1.0, 1.0 + 1e-12) and close(None, float("nan")) and not close(None, 1.0)


def _swap_pairs(state):
    state["shadow_scores"] = [[b, a] for a, b in state["shadow_scores"]]


def _champion_scores(state):
    state["cal_scores"] = [100.0] * len(state["cal_scores"])


def _challenger_score(state):
    state["challenger_cal_scores"][-1] += 0.01


def _alpha(state):
    state["cal_alpha"] = 0.05


@pytest.mark.parametrize("edit, says", [(_swap_pairs, "state.shadow_scores"), (_champion_scores, "state.cal_scores"),
                                        (_challenger_score, "state.challenger_cal_scores"), (_alpha, "state.cal_alpha")])
def test_the_scores_the_next_night_would_use_are_replayed(clean, tmp_path, edit, says):
    result = clean.check("--refit", export=_edit_state(clean.export, tmp_path / "state.zip", edit))
    _check_failed(result, "final state", says)


def test_without_refit_the_known_part_of_the_calibration_window_is_still_compared(clean, tmp_path):
    result = clean.check(export=_edit_state(clean.export, tmp_path / "state.zip", _champion_scores))
    _check_failed(result, "final state", "state.cal_scores")


def test_an_actual_recorded_before_its_forecast_was_issued_fails(clean):
    issued = pd.Timestamp(_csv(_files(clean.export), "forecasts.csv").issued_at.iloc[0])

    def edit(actuals):
        actuals.loc[0, "recorded_at"] = (issued - pd.Timedelta(seconds=7)).isoformat()
        return actuals

    result = clean.check(export=_rewrite(clean, "actuals.csv", edit))
    _check_failed(result, "forecasts: each issued", "2019-01-01")
    assert "already recorded" in result.stdout


@pytest.mark.parametrize("changed, says", [
    ({"date": "2019-03-15", "actual": 500.0, "score": 123.0}, "2019-03-15: a monitoring row for a day that was not scored"),
    ({}, "2019-01-01: 2 monitoring rows")])
def test_a_monitoring_row_the_replay_does_not_expect_fails(clean, changed, says):
    def edit(rows):
        return pd.concat([rows, rows.iloc[[0]].assign(**changed)], ignore_index=True)

    result = clean.check(export=_rewrite(clean, "monitoring.csv", edit))
    _check_failed(result, "monitoring", says)


def test_an_alert_stored_twice_fails(clean):
    def edit(alerts):
        return pd.concat([alerts, alerts.iloc[[0]].assign(value=0.0)], ignore_index=True)

    result = clean.check(export=_rewrite(clean, "alerts.csv", edit))
    _check_failed(result, "alerts", "extra alert")


@pytest.fixture(scope="module")
def traced(tmp_path_factory):
    """A clean history whose configuration asks for a kept trace of every forecast."""
    import yaml

    from test_production_2019 import _history

    def every_forecast(path):
        ops = yaml.safe_load(Path(path).read_text())
        Path(path).write_text(yaml.safe_dump({**ops, "tracing": {"inference_sample_rate": 1.0, "retention_days": None}}))

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("BLOODCAST_TRACE_PUBLIC", "1")
        made = _history(tmp_path_factory.mktemp("traced"), then=every_forecast)
    return _clean(made, tmp_path_factory.mktemp("clean"))


def test_a_history_with_every_trace_passes(traced):
    result = traced.check()
    count = len(_csv(_files(traced.export), "forecasts.csv"))
    assert _line(result, RELEASE).startswith("PASS")
    assert f"{count} of {count} forecasts name their own trace" in _line(result, RELEASE), result.stdout


def _trace(day, value):
    def edit(fc):
        fc.loc[fc.target_date == day, "trace_id"] = fc.loc[fc.target_date == "2019-01-02", "trace_id"].iloc[0] if value is None else value
        return fc
    return edit


@pytest.mark.parametrize("value, says", [(None, "names the trace of another forecast"), ("", "has no trace"),
                                         ("tr-" + "0" * 32, "is not in MLflow")])
def test_every_forecast_must_have_its_own_trace(traced, value, says):
    result = traced.check(export=_rewrite(traced, "forecasts.csv", _trace("2019-01-01", value)))
    _check_failed(result, RELEASE, says)


def test_a_trace_of_another_forecast_fails(traced):
    """Two forecasts that swap traces: each trace exists and is used once."""
    def edit(fc):
        first, second = fc.index[fc.target_date.isin(["2019-01-01", "2019-01-02"]) & (fc.role == "champion")]
        fc.loc[[first, second], "trace_id"] = fc.loc[[second, first], "trace_id"].to_numpy()
        return fc

    result = traced.check(export=_rewrite(traced, "forecasts.csv", edit))
    _check_failed(result, RELEASE, "its trace says target_date 2019-01-02")


def test_a_trace_that_ended_in_an_error_is_no_evidence(traced, tmp_path):
    db = tmp_path / "mlflow.db"
    shutil.copy(traced.db, db)
    trace = _csv(_files(traced.export), "forecasts.csv").trace_id.iloc[0]
    with sqlite3.connect(db) as con:
        con.execute("UPDATE spans SET content = replace(content, 'STATUS_CODE_OK', 'STATUS_CODE_ERROR') WHERE trace_id = ?", (trace,))
    result = _verify(traced.history, traced.export, "--mlflow-uri", f"sqlite:///{db}")
    _check_failed(result, RELEASE, "2019-01-01: the champion forecast: its trace says")


def test_traces_are_read_the_same_way_over_http(traced, monkeypatch):
    import io

    tool = _load("verify_production")
    ids = _csv(_files(traced.export), "forecasts.csv").trace_id.tolist()[:3]
    stored = tool.forecast_traces(f"sqlite:///{traced.db}", ids)
    assert set(stored) == set(ids) and stored[ids[0]]["target_date"] == "2019-01-01"

    def answer(url, timeout):
        wanted = [i for i in ids if i in url]
        return io.BytesIO(json.dumps({"traces": [
            {"trace_info": {"trace_id": i, "state": "OK"}, "spans": [{"name": "forecast inference", "status": {"code": "STATUS_CODE_OK"}, "attributes": [
                {"key": k, "value": {"string_value": v}} for k, v in stored[i].items()]}]} for i in wanted]}).encode())

    monkeypatch.setattr(tool.urllib.request, "urlopen", answer)
    assert tool.forecast_traces("http://mlflow:5000", [*ids, "tr-none"]) == stored


def test_a_commit_the_store_never_recorded_as_a_release_fails(clean):
    other = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "-q", "HEAD~1"], capture_output=True, text=True).stdout.strip()
    if not other:
        pytest.skip("shallow clone")
    with sqlite3.connect(clean.db) as con:
        con.execute("UPDATE params SET value = ? WHERE key = 'git_head'", (other,))
    r = clean.check()
    assert r.returncode == 1 and "not a recorded release" in _line(r, RELEASE)


def test_an_unreachable_mlflow_is_reported_as_such(clean):
    r = _verify(clean.history, clean.export, "--mlflow-uri", "http://127.0.0.1:9")
    assert r.returncode == 2 and "cannot read the Production MLflow" in r.stderr, (r.returncode, r.stdout, r.stderr)


def test_demo_verify_runs_every_check():
    text = (ROOT / "demo").read_text()
    body = text[text.index("\n  verify)"):text.index("\n  study)")]
    assert "scheduler \\\n      python tools/verify_production.py" in body  # the API container cannot reach Production MLflow
    assert "--mlflow-uri http://mlflow:5000" in body and "--refit" in body and "--git-dir" in body
