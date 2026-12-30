"""tools/verify_production.py on the history of a pool of models, and tools/compare_with_study.py on a finished study. Every kind of
model that Production compares is trained by the checker itself. Synthetic data only."""

import importlib.util
import io
import json
import logging
import sys
import zipfile
from hashlib import sha256
from pathlib import Path

import pandas as pd
import pytest
import yaml
from test_policies import empty_mlflow, make  # noqa: F401  (fixtures)
from test_refit_gate import databases, quick, ran  # noqa: F401  (fixtures)

from bloodcast import flows
from bloodcast.ops import received
from bloodcast.ops.store import Store, export_zip
from bloodcast.pipeline import _git_head

ROOT = Path(__file__).resolve().parents[1]
NIGHTS = 45


def tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verify, compare = tool("verify_production"), tool("compare_with_study")
COLUMNS = ["dev_lag_1", "dev_lag_7", *(f"weekday_{d}" for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"))]
LINE = {"n_alphas": 1, "cv_splits": 2}
MODELS = {
    "ridge": {"kind": "ridge_resq", "params": {**LINE, "alpha_min": 30.0, "alpha_max": 30.0}, "lookback_days": None},
    "lasso": {"kind": "lasso_resq", "params": {**LINE, "alpha_min": 0.5, "alpha_max": 0.5}, "lookback_days": None},
    "elasticnet": {"kind": "elasticnet_resq", "params": {**LINE, "l1_ratio": 0.2, "alpha_min": 0.3, "alpha_max": 0.3}, "lookback_days": None},
    "quantile_regression": {"kind": "quantile_regression", "params": {"alpha": 0.02}, "columns": ["dev_lag_1"]},  # weak on purpose: it is replaced
    "hist_gbdt": {"kind": "gradient_boosting", "params": {"max_iter": 10, "max_leaf_nodes": 3, "random_state": 0}},
    "lightgbm": {"kind": "lightgbm", "params": {"n_estimators": 10, "num_leaves": 3, "random_state": 0, "n_jobs": 1}},
    "xgboost": {"kind": "xgboost", "params": {"n_estimators": 10, "max_leaves": 3, "tree_method": "hist", "grow_policy": "lossguide", "random_state": 0, "n_jobs": 1}},
}
MODELS = {name: {"columns": COLUMNS, **spec, "name": name, "target_anchor": "level_30"} for name, spec in MODELS.items()}
PEOPLE = {"lower_misses": 2, "score_ratio_critical": "validation_max", "coverage_drop_critical": "validation_max", "psi_warning": 0.1, "psi_critical": 0.25}


@pytest.fixture
def history(make, monkeypatch, tmp_path, request):  # noqa: F811
    """(export, configuration, data file) of nights with comparisons, a trial, a switch, and accepted and blocked refits.
    With the parameter "no limits" the configuration has no alert that only tells people, and no numbers for the shift of demand.
    With "fine-tuned" the pool is the weak first model and LightGBM, which adds four trees at each update."""
    param = getattr(request, "param", None)
    bare, models = param == "no limits", {k: MODELS[k] for k in (("quantile_regression", "lightgbm") if param == "fine-tuned" else MODELS)}
    monkeypatch.setattr(flows, "get_run_logger", lambda: logging.getLogger("test"))
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **_: None)
    monkeypatch.setattr(received, "add_version", lambda home, path, sha, cache=None: {"dvc_md5": sha[:32], "size": 1, "sha256": sha, "file": "f"})
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", _git_head() or "a" * 40)  # the release and the nights name the same commit
    config = Path(make.config("pool", NIGHTS, people={} if bare else PEOPLE, models=models, cadence_days=14 if param == "fine-tuned" else 5, comparison_days=7, recheck_days=7, shadow_days=5, margin_percent=0, extreme_value_ratio=50))
    ops = yaml.safe_load(config.read_text())
    ops |= {"model": MODELS["quantile_regression"], "daily_feed": True}
    ops["policy"]["refit_gate"] = {"tolerance": 0.35, "window_days": 6}
    if param == "fine-tuned":
        ops["policy"] |= {"finetune": {"lightgbm": 4}, "refit_gate": {"tolerance": 1.4, "window_days": 6}}
        ops["policy"]["models"]["lightgbm"]["params"]["min_child_samples"] = 2  # an update brings only fourteen days
    ops["monitoring"] |= {} if bare else {"psi_window_days": 14, "psi_bins": 5, "psi_reference_days": 60, "psi_every_days": 7}
    config.write_text(yaml.safe_dump(ops, sort_keys=False))
    pipe = yaml.safe_load(Path(ops["pipeline_config"]).read_text())
    pipe["features"]["weekday_indicators"] = True
    Path(ops["pipeline_config"]).write_text(yaml.safe_dump(pipe))
    flows.bootstrap_flow.fn(str(config))
    for _ in range(NIGHTS):
        flows.nightly_flow.fn(str(config), "replay")
    export = tmp_path / "export.zip"
    export.write_bytes(export_zip(config.parent / "t.db"))
    return export, config, config.parent / "data.csv"


def check(history, monkeypatch, capsys, *more):
    export, config, data = history
    monkeypatch.setattr(sys, "argv", ["verify", "--export", str(export), "--source", str(data), "--config", str(config), *more])
    status = verify.main()
    lines = capsys.readouterr().out.splitlines()
    return status, {line[6:]: (line[:4].strip(), lines[i + 1].strip() if i + 1 < len(lines) and lines[i + 1].startswith("   ") else "") for i, line in enumerate(lines) if line[:4] in ("PASS", "FAIL", "SKIP")}


def changed(history, tmp_path, table, edit):
    """The export with one table edited, and its hashes made right again."""
    export, config, data = history
    with zipfile.ZipFile(export) as z:
        files = {n: z.read(n) for n in z.namelist()}
    frame = pd.read_csv(io.BytesIO(files[f"{table}.csv"]), dtype=str, keep_default_na=False)
    files[f"{table}.csv"] = edit(frame).to_csv(index=False).encode()
    manifest = json.loads(files["manifest.json"])
    manifest["files"][f"{table}.csv"] |= {"sha256": sha256(files[f"{table}.csv"]).hexdigest(), "rows": len(edit(frame))}
    files["manifest.json"] = json.dumps(manifest).encode()
    out = tmp_path / "changed.zip"
    with zipfile.ZipFile(out, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out, config, data


def details(event, **new):
    """An edit of the first event of this name: its details with other values."""
    def edit(frame):
        row = frame.index[(frame["event"] == event) & frame["details"].str.contains("decision" if event != "train" else "calendar")][0]
        frame = frame.copy()
        frame.loc[row, "details"] = json.dumps({**json.loads(frame.loc[row, "details"]), **new})
        return frame
    return edit


@pytest.mark.parametrize("history", ["no limits"], indirect=True)
def test_the_checker_reads_a_configuration_without_the_optional_limits(history, monkeypatch, capsys):
    status, told = check(history, monkeypatch, capsys)
    assert {k: v for k, v in told.items() if v[0] == "FAIL"} == {} and status == 3
    store = Store(history[1].parent / "t.db", readonly=True)
    measured, rules = store.get_state()["psi_demand"], {r["rule"] for r in store.query("SELECT DISTINCT rule FROM alerts")}
    store.conn.close()
    assert measured is not None and rules == {"upper_misses"}


def test_the_checker_works_out_the_history_of_a_pool_by_itself(history, monkeypatch, capsys, tmp_path):
    status, told = check(history, monkeypatch, capsys, "--refit")
    assert {k: v for k, v in told.items() if v[0] == "FAIL"} == {}
    assert status == 3 and [k for k, v in told.items() if v[0] == "SKIP"] == [verify.CHECKS[16]]  # only MLflow was not given
    store = Store(history[1].parent / "t.db", readonly=True)
    count = {r["event"]: r["n"] for r in store.query("SELECT event, COUNT(*) AS n FROM model_events GROUP BY event")}
    alerts = {r["rule"] for r in store.query("SELECT DISTINCT rule FROM alerts")}
    store.conn.close()
    assert count["comparison"] >= 2 and count["promote"] >= 2 and count["refit_blocked"] >= 1 and count["train"] > count["refit_blocked"] + 3 and len(alerts) >= 3
    assert told[verify.CHECKS[15]][1].startswith(f"{count['comparison']} comparisons of all models retrained")

    drop = lambda event: lambda frame: frame.drop(frame.index[(frame["event"] == event) & frame["details"].str.contains("decision|calendar")][0])  # noqa: E731
    first = next(e for e in verify.read_export(str(history[0]))[0]["model_events"].to_dict("records") if e["event"] == "comparison")
    scores = json.loads(first["details"])["scores"]
    for edit, check_, says in (
        (details("comparison", decision="no better model"), 9, "its scores give"),
        (details("comparison", scores={**scores, "xgboost": scores["xgboost"] + 0.01}), 15, "for xgboost, retrained models give"),
        (details("promote", challenger_pinball=0.5), 10, "stores challenger_pinball"),
        (details("refit_blocked", kept="99"), 12, "names v99"),
        (details("train", distance=0.0), 15, "retrained models give"),
        (drop("comparison"), 8, "a comparison was due and none was recorded"),
        (drop("refit_blocked"), 9, "and was used"),
        (drop("train"), 8, "the calendar asks for a refit"),
    ):
        training = ["--refit"] if check_ == 15 else []  # only what these find needs models trained again
        status, told = check(changed(history, tmp_path, "model_events", edit), monkeypatch, capsys, *training)
        assert status == 1 and told[verify.CHECKS[check_]][0] == "FAIL" and says in told[verify.CHECKS[check_]][1], (says, told[verify.CHECKS[check_]])
    status, told = check(history, monkeypatch, capsys)  # without training: what depends on it is said to be open
    assert status == 3 and "FAIL" not in {v[0] for v in told.values()} and told[verify.CHECKS[15]][0] == "SKIP"


def test_a_history_is_held_against_the_finished_study(ran, tmp_path):  # noqa: F811
    """Here the history is the loop of the study itself. One other number, one other decision or one day more is a difference."""
    import shutil
    import sqlite3

    out, s, _ = ran
    done = tmp_path / "study"  # as main() leaves a finished study
    done.mkdir()
    for name in ("daily_scores.csv", "events.csv", "metrics.csv"):
        shutil.copyfile(out / name, done / name)
    (done / "study.yaml").write_text(yaml.safe_dump({"values": s}))
    report = compare.compare(out / "runs/C/C.db", done, "C")
    assert report["same"] and report["differences"] == [] and report["days"] == 40 and report["blocked_refits"] > 0 and report["comparisons"] > 0
    assert report["largest_difference"] <= report["tolerance"] == s["agreement_tolerance"]
    for sql, says in (("UPDATE forecasts SET forecast = forecast + 1e-7 WHERE role = 'champion' AND target_date = '2018-06-10'", "2018-06-10: raw_median"),
                      ("DELETE FROM model_events WHERE event = 'refit_blocked'", "event only in the study"),
                      ("UPDATE model_events SET details = json_set(details, '$.scores.average', 1) WHERE event = 'comparison'", "scores.average: 1, the study"),
                      ("DELETE FROM forecasts WHERE target_date = '2018-06-05'", "2018-06-05: only in the study")):
        shutil.copyfile(out / "runs/C/C.db", tmp_path / "c.db")
        with sqlite3.connect(tmp_path / "c.db") as con:
            con.execute(sql)
        found = compare.compare(tmp_path / "c.db", done, "C")
        assert not found["same"] and any(says in d for d in found["differences"]), (says, found["differences"][:3])
    with pytest.raises(ValueError, match="no policy X"):
        compare.compare(out / "runs/C/C.db", done, "X")
