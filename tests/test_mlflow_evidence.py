"""The questions and the evidence of the workbench MLflow (tools/mlflow_questions.py, tools/mlflow_evidence.py), on the
synthetic store of test_organize_mlflow with invented forecasts."""
# ruff: noqa: F811

import json

import mlflow
import numpy as np
import pandas as pd
import pytest
from test_organize_mlflow import CURRENT, NOTE, Lab, fill, finished, lab, tool  # noqa: F401  (fixture)

import mlflow_evidence as proof  # noqa: E402
import mlflow_questions as questions  # noqa: E402

PREDICTORS, MODELS, CADENCE, THRESHOLDS, BASIS = CURRENT
START = "quantile_regression"
DAYS = pd.date_range("2018-01-01", "2018-12-31")


def forecasts(model):
    rng = np.random.default_rng(len(model))
    y = pd.Series(np.random.default_rng(1).normal(50, 12, len(DAYS)).round(), DAYS)
    middle = y.rolling(7, min_periods=1).mean() + rng.normal(0, 3, len(DAYS))
    f = pd.DataFrame({"0.1": middle - 15, "0.5": middle, "0.9": middle + 15, "y_true": y})
    return f.rename_axis("date")


def scored(client, experiment, folder, name, model, tags, mae_off=0.0, **params):
    """A trial with the files of the study and the scores of these files."""
    f = forecasts(model)
    e = (f["0.5"] - f["y_true"]).abs()
    run = client.create_run(experiment, run_name=name, tags={"kind": "trial", **tags}).info.run_id
    for k, v in {"model": model, "refit_days": 30, **params}.items():
        client.log_param(run, k, v)
    for k, v in {"mae": e.mean() + mae_off, "coverage_80": f["y_true"].between(f["0.1"], f["0.9"]).mean(), "pinball": 4.0}.items():
        client.log_metric(run, k, v)
    f.to_csv(folder / "forecasts.csv")
    learned = {"0.5": {"offset": 1}} if model == "ma7" else {"target_anchor": "level_90"} if model == "hist_gbdt" else {"0.1": {"dev_lag_1": 9}, "0.5": {"dev_lag_1": 2.0, "holiday": -1.0}}
    pd.DataFrame({"fitted_on": ["2018-01-01", "2018-01-31"], "learned": [json.dumps(learned)] * 2}).to_csv(folder / "refits.csv", index=False)
    for n in ("forecasts.csv", "refits.csv"):
        client.log_artifact(run, str(folder / n))
    client.set_terminated(run, "FINISHED")
    return run


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """The store of the organiser's tests, with trials under its decisions."""
    folder = tmp_path_factory.mktemp("evidence")
    uri = f"sqlite:///{folder / 'store.db'}"
    fill(uri, (folder / "files").as_uri())
    client = mlflow.MlflowClient(uri, uri)
    ids = {n: client.get_experiment_by_name(n).experiment_id for n in CURRENT}
    for model in (START, "hist_gbdt", "ma7"):
        scored(client, ids[MODELS], folder, f"{model} · 2018", model, {"step": "score on 2018"})
    for days in ("0", "90"):
        scored(client, ids[CADENCE], folder, f"{START} · {days}", START, {"cadence_days": days})
    note = "Chosen."
    finished(client, ids[MODELS], "xgboost · tuning decision", {"kind": "decision", "step": "tuning on 2017", "model": "xgboost", NOTE: note}, {"chosen": "max_leaves=7"})
    for leaves in (3, 7):
        finished(client, ids[MODELS], f"xgboost · {leaves}", {"kind": "trial", "step": "tuning on 2017"}, {"model": "xgboost", "hp_max_leaves": leaves, "hp_seed": 42}, {"pinball": leaves})
    finished(client, ids[MODELS], "a check", {"kind": "trial", "step": "feature check on 2018"}, {"model": "ridge"})
    finished(client, ids[BASIS], "level_window 28", {"kind": "trial", "test": "level_window"}, {"model": "ridge"})
    finished(client, ids[BASIS], "xgboost · learning_rate=0.01, n_estimators=600 · 2018", {"kind": "trial", "test": "extra trees"}, {"model": "xgboost"})
    finished(client, ids[BASIS], "lightgbm · random_state=3 · 2017", {"kind": "trial", "test": "extra trees"}, {"model": "lightgbm"})
    for median_of, days in ((4, 28), (8, 28), (4, 90)):
        finished(client, ids[BASIS], f"missing {median_of} {days}", {"kind": "trial", "test": "extra missing_day"}, {"median_of": median_of, "score_days": days})
    return folder / "store.db"


@pytest.fixture(scope="module")
def applied(tmp_path_factory, template):
    """The store after one run of the tool. For tests that only read; `first` holds the runs as they were."""
    one = Lab(tmp_path_factory.mktemp("applied"), template)
    one.first = {r.info.run_id: r for n in CURRENT for r in by_name(one, n).values()}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "final_year", lambda studies: "")
        one.journal = one.apply()
    return one


def by_name(lab, experiment):
    """The runs by the name they had at first."""
    return {r.data.tags.get(tool.OLD_NAME, r.info.run_name): r for r in lab.client.search_runs([lab.experiment(experiment).experiment_id])}


def parent(lab, experiment, name):
    runs = by_name(lab, experiment)
    found = runs[name].data.tags.get(questions.PARENT)
    return next((n for n, r in runs.items() if r.info.run_id == found), None)


def test_every_trial_gets_its_decision_or_a_reason_and_every_decision_a_question(applied):
    lab = applied
    assert parent(lab, MODELS, f"{START} · 2018") == "starting model and pool"
    assert parent(lab, MODELS, "xgboost · 3") == "xgboost · tuning decision"
    assert parent(lab, CADENCE, f"{START} · 90") == "cadence decision"
    assert parent(lab, BASIS, "level_window 28") == "level_window decision"
    assert parent(lab, BASIS, "xgboost · learning_rate=0.01, n_estimators=600 · 2018") == "extra xgboost_learning_rate decision"
    assert parent(lab, BASIS, "lightgbm · random_state=3 · 2017") == "extra lightgbm_random_state_2017 decision"
    assert [parent(lab, BASIS, f"missing {x}") for x in ("4 28", "8 28", "4 90")] == [f"extra missing_day_{x} decision" for x in ("fill", "median_of", "score_days")]
    alone = by_name(lab, MODELS)["a check"].data.tags
    assert questions.PARENT not in alone and "không quyết định gì" in alone[questions.UNLINKED]
    for page in CURRENT:
        for r in by_name(lab, page).values():
            t = r.data.tags
            assert r.data.tags["kind"] != "trial" or questions.PARENT in t or questions.UNLINKED in t
            assert t.get(tool.ACCEPTED) != "yes" or all(t[k] for k in (questions.QUESTION, questions.ANSWER, questions.TOPIC))
    basis = by_name(lab, BASIS)
    assert basis["level_window decision"].data.tags[questions.ANSWER] == "90 ngày (lựa chọn thực dụng)"
    assert by_name(lab, MODELS)["xgboost · tuning decision"].data.tags[questions.ANSWER] == "max_leaves = 7"


def test_a_trial_that_fits_no_decision_stops_the_tool(lab):
    finished(lab.client, lab.experiment(BASIS).experiment_id, "odd", {"kind": "trial", "test": "never heard of"})
    with pytest.raises(SystemExit, match="fits no decision"):
        lab.run()


def test_the_evidence_repeats_the_stored_scores_and_stands_beside_the_old_numbers(applied):
    lab = applied
    run = by_name(lab, MODELS)[f"{START} · 2018"]
    m, f = run.data.metrics, proof.forecasts_of(tool.proof.Files(lab.client, lab.uri, None).read(run, "forecasts.csv"))
    days = lab.client.get_metric_history(run.info.run_id, "daily_abs_error")
    assert len(days) == 365 and np.isclose(np.mean([x.value for x in days]), m["mae"], rtol=1e-12)
    first = min(days, key=lambda x: x.step)
    assert (first.step, pd.Timestamp(first.timestamp, unit="ms")) == (1, DAYS[0])
    for what, whole in (("mae", m["mae"]), ("coverage", m["coverage_80"])):
        assert np.isclose((m[f"{what}_weekdays"] * m["days_weekdays"] + m[f"{what}_weekend"] * m["days_weekend"]) / 365, whole)
    assert m["days_holiday"] == 17
    assert np.isclose(m["below_q90"] - m["below_q10"], m["coverage_80"], atol=0.02) and np.isclose(m["below_q50"], (f["y_true"] <= f[0.5]).mean())
    assert {"model_report.png", "worst_20_days.csv", "learned_by_refit.csv"} <= {a.path for a in lab.client.list_artifacts(run.info.run_id)}
    assert run.info.run_name == "Hồi quy phân vị" and "trung bình 7 ngày + sai số quá khứ" in run.data.tags[NOTE] and not run.data.tags[NOTE].startswith(("*", "|", "#"))
    assert "learned_by_refit.csv" not in {a.path for a in lab.client.list_artifacts(by_name(lab, MODELS)["hist_gbdt · 2018"].info.run_id)}
    for old in lab.first.values():
        now = lab.client.get_run(old.info.run_id)
        assert {k: now.data.metrics[k] for k in old.data.metrics} == dict(old.data.metrics) and now.data.params == old.data.params
        assert (now.info.start_time, now.info.end_time) == (old.info.start_time, old.info.end_time)


def test_undo_gives_back_every_name_and_label_and_says_what_stays(lab, capsys):
    before = lab.dump()
    journal, done = lab.apply(), lab.dump()
    capsys.readouterr()
    lab.run()
    assert "already in order" in capsys.readouterr().out and lab.dump() == done  # a second run finds nothing to do
    lab.run("--undo", journal, "--apply")
    said, after = capsys.readouterr().out, lab.dump()
    assert "MLflow cannot take them back" in said and "daily_abs_error" in said and "in 5 runs" in said
    known = {eval(row)[0] for row in before["runs"]}
    old = lambda part, at: [r for r in after[part] if eval(r)[at] in known]  # without the runs of the start page
    assert old("runs", 0) == before["runs"] and old("run tags", 2) == before["run tags"]
    assert set(before["metrics"]) <= set(after["metrics"])
    record = lab.backup()
    lab.run("--apply", "--backup-record", record)  # and it can be done again, with every number once
    counts = [len(lab.client.get_metric_history(r.info.run_id, "daily_abs_error")) for r in by_name(lab, MODELS).values() if "daily_abs_error" in r.data.metrics]
    assert counts == [365] * 3


def test_a_name_or_label_that_a_person_changed_is_left_alone(lab, capsys):
    journal = lab.apply()
    run = by_name(lab, MODELS)[f"{START} · 2018"].info.run_id
    lab.client.update_run(run, name="mine")
    lab.client.set_tag(run, questions.PARENT, "0" * 32)
    capsys.readouterr()
    with pytest.raises(SystemExit):
        lab.run("--undo", journal, "--apply")
    assert "the name of the run 'mine'" in capsys.readouterr().out
    now = lab.client.get_run(run)
    assert now.info.run_name == "mine" and now.data.tags[questions.PARENT] == "0" * 32


def test_forecasts_that_do_not_give_the_stored_score_stop_the_tool(lab):
    lab.client.log_metric(by_name(lab, MODELS)["hist_gbdt · 2018"].info.run_id, "mae", 1.0)
    with pytest.raises(SystemExit, match="give mae"):
        lab.run()


def test_a_number_that_exists_with_another_value_stops_the_tool(lab):
    lab.client.log_metric(by_name(lab, MODELS)["hist_gbdt · 2018"].info.run_id, "mae_holiday", 1.0)
    with pytest.raises(SystemExit, match="exists with another value"):
        lab.run()


def test_a_changed_old_number_is_seen():
    class Run:
        def __init__(self, name, metrics, tags=None):
            self.info = type("I", (), {"run_id": "r", "experiment_id": "1", "run_name": name, "start_time": 1, "end_time": 2, "status": "FINISHED"})
            self.data = type("D", (), {"metrics": metrics, "params": {}, "tags": tags or {}})
    was = tool.evidence([Run("a", {"mae": 1.0, "mae_28d": 5.0})])["r"]
    assert tool.kept_all(was, Run("b", {"mae": 1.0, "mae_28d": 5.0, "mae_weekend": 2.0}, {tool.OLD_NAME: "a"}))
    for run in (Run("b", was["metrics"] and {"mae": 1.0, "mae_28d": 5.0}), Run("a", {"mae": 1.1, "mae_28d": 5.0}), Run("a", {"mae": 1.0, "mae_28d": 6.0}), Run("a", {"mae": 1.0, "mae_28d": 5.0, "other": 1.0}), Run("a", {"mae": 1.0})):
        assert not tool.kept_all(was, run)


def test_groups_use_only_what_was_known_before_the_day():
    f = proof.forecasts_of(forecasts(START).to_csv().encode())
    whole, changed = proof.groups_of(f, set()), f.copy()
    changed["y_true"] = 0.0  # the demand itself never puts a day into a group
    changed.loc["2018-07-01":, 0.5] *= 3  # and neither do later forecasts
    for name, days in proof.groups_of(changed, set()).items():
        assert days[:"2018-06-30"].equals(whole[name][:"2018-06-30"])
    assert not (whole["high_forecast"] | whole["low_forecast"])[:28].any() and whole["high_forecast"].sum() > 30


def test_the_views_ask_the_question_and_compare_with_a_direction(applied):
    lab = applied
    state = lambda page, key: json.loads(json.loads(lab.experiment(page).tags[f"mlflow.sharedViewState.{key}"])["state"])
    for page in CURRENT:
        first = state(page, "decisions")
        assert "tags.`question`" in first["selectedColumns"] and "tags.kind = 'decision'" in first["searchFilter"] and not any("sha" in c for c in first["selectedColumns"])
        assert lab.experiment(page).tags[tool.KIND] == "custom_model_development"
        assert not lab.note(page).startswith(("*", "#", "|"))
    assert [c["metricKey"] for c in state(CADENCE, "compare")["compareRunCharts"] if c["type"] == "BAR"] == ["vs_no_retrain_gain_pct"]
    assert {c["xAxisKey"] for c in state(MODELS, "time")["compareRunCharts"]} == {"time"}
    shown = lab.client.search_runs([lab.experiment(MODELS).experiment_id], state(MODELS, "time")["searchFilter"])
    assert {r.data.tags[tool.ALGORITHM] for r in shown} == {START, "ma7"}
    assert state(MODELS, "tuning_xgboost")["compareRunCharts"][0]["selectedParams"] == ["hp_max_leaves"]


def test_a_copy_needs_the_folder_with_the_files(lab, tmp_path):
    run = by_name(lab, MODELS)["hist_gbdt · 2018"]
    run.info._artifact_uri = f"mlflow-artifacts:/2/{run.info.run_id}/artifacts"
    with pytest.raises(SystemExit, match="--artifacts"):
        proof.Files(lab.client, lab.uri, None).read(run, "forecasts.csv")
    place = tmp_path / "2" / run.info.run_id / "artifacts"
    place.mkdir(parents=True)
    (place / "forecasts.csv").write_text("x")
    assert proof.Files(lab.client, lab.uri, tmp_path).read(run, "forecasts.csv") == b"x"
