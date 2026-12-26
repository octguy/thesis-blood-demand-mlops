"""The study runner: what a trial may see, how a winner is chosen, and what MLflow keeps."""

import importlib.util
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from test_daily import _fake_zenodo

from bloodcast.models import make_model

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("run_thesis_study", ROOT / "tools/run_thesis_study.py")
study = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(study)
CFG = yaml.safe_load(study.CONFIG.read_text(encoding="utf-8"))
Q = CFG["quantiles"]
BOOT = {"block_days": 14, "sensitivity_block_days": [7, 28], "draws": 300, "seed": 42}


def toy(days=460, seed=0):
    """'signal' moves demand and is known the day before; 'noise' does not."""
    rng, index = np.random.default_rng(seed), pd.date_range("2016-01-01", periods=days, name="date")
    x = pd.DataFrame({"a": rng.normal(size=days), "b": rng.normal(size=days), "signal": rng.normal(size=days), "noise": rng.normal(size=days), "level_90": np.full(days, 50.0)}, index=index)
    return x.assign(y=50 + 3 * x["a"] + 8 * x["signal"] + rng.normal(size=days))


def toy_cfg():
    return {"quantiles": Q, "development_refit_days": 30, "bootstrap": BOOT,
            "predictors": {"start": "2017-01-01", "end": "2017-03-31", "initial": ["a", "b"], "candidates": {"signal": ["signal"], "noise": ["noise"]}},
            "models": {"ridge": {"base": CFG["models"]["ridge"]["base"]}}}


def job(frame, name="ridge", columns=("a", "b"), end="2017-03-31"):
    return {"frame": frame, "spec": study.model_spec(name, CFG["models"][name]["base"], list(columns), Q), "start": "2017-01-01", "end": end, "refit_days": 30}


@pytest.mark.parametrize("name", list(CFG["models"]))
def test_forecasts_do_not_depend_on_the_day_itself_or_later(name):
    frame = toy()
    changed = frame.copy()
    changed.loc["2017-02-15":, "y"] += 1000
    before, after = (study.fit_trial(job(f, name))["forecasts"][Q] for f in (frame, changed))
    # the fit of 2017-01-31 serves until 2017-03-01, so nothing before that date may move
    pd.testing.assert_frame_equal(before[:"2017-03-01"], after[:"2017-03-01"])
    assert not np.allclose(before["2017-03-02":], after["2017-03-02":])


@pytest.mark.parametrize("name", ["ridge", "xgboost"])
def test_a_stored_forecast_scores_exactly_as_it_did(name, tmp_path):
    made = study.fit_trial(job(toy(), name))["forecasts"]
    made.to_csv(tmp_path / "f.csv", index_label="date")
    assert study.score(study.read_forecasts(tmp_path / "f.csv"), Q) == study.score(made, Q)


@pytest.fixture
def invented_file(tmp_path, monkeypatch):
    """Invented demand in the format and on the days of the public file, which is not in the repository."""
    _fake_zenodo(tmp_path / "fake.csv", start="2016-01-01", end="2018-12-31")
    monkeypatch.setattr(study, "DATA", tmp_path / "fake.csv")


def test_locked_settings_are_even_and_use_known_columns(invented_file):
    assert {np.prod([len(v) for v in m["grid"].values()]) for m in CFG["models"].values()} == {12}
    assert {m["base"].get("target_anchor") for m in CFG["models"].values()} == {CFG["target_anchor"]}
    assert CFG["lookback_days"] is None
    assert all(m["base"].get("lookback_days") is None for m in CFG["models"].values())
    frame = study.load_frame(CFG)
    units = [c for columns in CFG["predictors"]["candidates"].values() for c in columns]
    assert set(units) | set(CFG["predictors"]["initial"]) | {CFG["target_anchor"]} <= set(frame.columns)
    assert not set(units) & set(CFG["predictors"]["initial"])
    assert frame.index.max() == pd.Timestamp("2018-12-31")


def test_fixed_penalty_reaches_the_linear_model():
    spec = study.model_spec("ridge", CFG["models"]["ridge"]["base"], ["a"], Q, {"alpha": 30})
    fitted = make_model(spec).fit(toy())
    inner = getattr(fitted, "inner", fitted)
    assert inner.alpha_ == pytest.approx(30)


def test_compare_is_positive_when_the_candidate_is_better():
    index = pd.date_range("2017-01-01", periods=90)
    result = study.compare(pd.Series(2.0, index), pd.Series(1.5, index), BOOT)
    assert result["gain"] == result["gain_low"] == result["gain_high"] == 0.5 and result["gain_pct"] == 25
    with pytest.raises(ValueError):
        study.compare(pd.Series(2.0, index), pd.Series(1.5, index[:-1]), BOOT)


def test_only_a_whole_interval_above_zero_counts_as_helpful():
    rows = [{"candidate": "big but unsure", "gain": 0.5, "gain_low": -0.01}, {"candidate": "small", "gain": 0.1, "gain_low": 0.02}, {"candidate": "larger", "gain": 0.2, "gain_low": 0.01}]
    assert study.best_helpful(rows) == "larger"
    assert study.best_helpful(rows[:1]) is None
    assert study.best_candidate(rows, "min_pinball") == "big but unsure"
    assert study.best_candidate([{"candidate": "worse", "gain": -0.1, "gain_low": -0.2}], "min_pinball") is None


def test_stage_keeps_every_trial_and_resumes(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "OUT", tmp_path / "out")
    identity = {"commit": "c", "data_dvc_md5": "d" * 32, "data_sha256": "s", "code_sha256": "x", "features": {}}
    cfg, frame = toy_cfg(), toy()
    book = study.Book(f"sqlite:///{tmp_path / 'm.db'}", "toy", identity, cfg, frame)
    with ThreadPoolExecutor(1) as pool:
        chosen = study.stage_predictors(pool, book, cfg, frame)
        assert chosen["ridge"]["added"] == ["signal"]
        runs = book.client.search_runs([book.experiment_id])
        monkeypatch.setattr(study, "fit_trial", lambda job: pytest.fail("a finished trial was fitted again"))
        assert study.stage_predictors(pool, book, cfg, frame) == chosen
    assert len(book.client.search_runs([book.experiment_id])) == len(runs) == 4 + 2 + 1  # trials, round decisions, final
    trials = [r for r in runs if r.data.tags["kind"] == "trial"]
    assert {r.data.tags["outcome"] for r in trials} == {"reference", "added", "no clear benefit"}
    lost = next(r for r in trials if r.data.tags["outcome"] == "no clear benefit")
    names = {a.path for a in book.client.list_artifacts(lost.info.run_id)}
    assert {"forecasts.csv", "daily_scores.csv", "monthly_scores.csv", "refits.csv", "inputs.csv", "model_settings.json", "fitted_models.joblib", "environment.json", "study_settings.yaml", "protocol.md"} <= names
    assert {"commit", "data_dvc_md5", "columns", "runtime", "hp_alpha_min"} <= set(lost.data.params)
    assert {"pinball", "mae", "bias", "coverage_80", "gain_low", "gain_high", "fit_seconds"} <= set(lost.data.metrics)
    assert lost.inputs.dataset_inputs


def test_settings_grid_and_edges():
    grid = {"a": [1, 2, 3], "b": [0, 1]}
    assert len(study.settings_grid(grid)) == 6 and {"a": 3, "b": 0} in study.settings_grid(grid)
    assert study.at_edge({"a": 3, "b": 0}, grid) == ["a"]  # two values are always both ends
    assert study.at_edge({"a": 2, "b": 0}, grid) == []


def test_average_yardstick_uses_only_the_past_week(invented_file):
    frame = study.load_frame(CFG).loc[:"2017-01-31"]
    made = study.fit_trial({"frame": frame, "spec": study.average_spec(Q), "start": "2017-01-01", "end": "2017-01-31", "refit_days": 30})["forecasts"]
    centre = frame["y"].shift(1).rolling(7).mean().loc[made.index]
    shift = made[0.5] - centre
    assert shift.iloc[:30].std() == pytest.approx(0, abs=1e-9)  # a constant offset within one fit


def test_models_are_tuned_and_scored_on_different_years(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "OUT", tmp_path)
    frame = toy(1096)
    frame["roll_mean_7"] = frame["y"].shift(1).rolling(7).mean()
    frame = frame.dropna()
    models = {"ridge": {"base": CFG["models"]["ridge"]["base"], "grid": {"alpha": [0.1, 10000, 100000]}},
              "lasso": {"base": CFG["models"]["lasso"]["base"], "grid": {"alpha": [50, 60, 70]}}}  # a penalty this large ignores every input
    cfg = {**toy_cfg(), "models": models, "score": {"start": "2018-01-01", "end": "2018-03-31"}}
    (tmp_path / "1_selected_predictors.yaml").write_text(yaml.safe_dump({"models": {m: {"columns": ["a", "signal"]} for m in models}}))
    identity = {"commit": "c", "data_dvc_md5": "d" * 32, "data_sha256": "s", "code_sha256": "x", "features": {}}
    book = study.Book(f"sqlite:///{tmp_path / 'm.db'}", "toy", identity, cfg, frame)
    with ThreadPoolExecutor(1) as pool:
        selected = study.stage_models(pool, book, cfg, frame)
    assert selected["starting_model"] == "ridge" and set(selected["pool"]) == {"ridge", "lasso"}
    assert selected["pool"]["ridge"]["params"] == {"alpha": 0.1}
    table = pd.read_csv(tmp_path / "2_model_trials.csv").set_index(["step", "model"])
    assert table.loc[("score", "ma7"), "outcome"] == "yardstick"
    assert table.loc[("score", "lasso"), "outcome"] == "in the pool, clearly worse than the starting model"
    runs = book.client.search_runs([book.experiment_id])
    years = {(r.data.tags["step"], r.data.params["evaluate_from"][:4], r.data.params["evaluate_to"][:4]) for r in runs if r.data.tags["kind"] == "trial"}
    assert years == {("tuning on 2017", "2017", "2017"), ("score on 2018", "2018", "2018"), ("feature check on 2018", "2018", "2018")}
    fcheck = pd.read_csv(tmp_path / "2_feature_check_2018.csv").set_index("model")
    assert fcheck.loc["ridge", "outcome"] == "helped on 2018" and fcheck.loc["ridge", "gain"] > 0


def test_checks_compare_like_with_like_and_leave_the_decisions_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "OUT", tmp_path)
    frame = toy(1096)
    frame["y"] += np.linspace(0, 30, len(frame))  # rising demand, so older errors sit lower
    frame["roll_mean_7"] = frame["y"].shift(1).rolling(7).mean()
    frame["roll_sum_7"] = 7 * frame["roll_mean_7"]
    frame = frame.dropna()
    ridge_365 = {**CFG["models"]["ridge"]["base"], "lookback_days": 365, "target_anchor": None}
    qr_raw = {**CFG["models"]["quantile_regression"]["base"], "target_anchor": None}
    models = {"ridge": {"base": ridge_365}, "quantile_regression": {"base": qr_raw}}
    cfg = {**toy_cfg(), "models": models, "score": {"start": "2018-01-01", "end": "2018-03-31"}}
    chosen = yaml.safe_dump({"pool": {m: {"columns": ["a", "b"], "params": {"alpha": 0.1}} for m in models}})
    (tmp_path / "2_selected_models.yaml").write_text(chosen)
    identity = {"commit": "c", "data_dvc_md5": "d" * 32, "data_sha256": "s", "code_sha256": "x", "features": {}}
    book = study.Book(f"sqlite:///{tmp_path / 'm.db'}", "toy", identity, cfg, frame)
    with ThreadPoolExecutor(1) as pool:
        out = study.stage_checks(pool, book, cfg, frame)
    table = pd.read_csv(tmp_path / "checks_after_stage_2.csv").set_index(["check", "model", "variant"])
    assert len(table) == out["trials"] == 5 + 6 and out["candidates tried with tuned settings"] == 4
    assert "ridge + signal" in out["interval above zero"] and "ridge + noise" not in out["interval above zero"]
    full, locked = (table.loc[("range history", "ridge", v)] for v in ("all history", "as locked"))
    assert full["bias"] < locked["bias"] and full["gain"] == pytest.approx(locked["pinball"] - full["pinball"], abs=2e-6)
    yard = table.loc[("range history", "ma7", "all history"), "pinball"]
    assert table.loc[("range history", "ma7", "all history"), "mean_width"] != table.loc[("range history", "ma7", "as locked"), "mean_width"]
    assert full["vs_ma7_gain"] == pytest.approx(yard - full["pinball"], abs=2e-6)
    assert np.isnan(locked["vs_ma7_gain"])  # models are only compared when their ranges use the same history
    assert table.loc[("range history", "quantile_regression", "as locked"), "vs_ridge_gain"] == pytest.approx(full["pinball"] - table.loc[("range history", "quantile_regression", "as locked"), "pinball"], abs=2e-6)
    assert (tmp_path / "2_selected_models.yaml").read_text() == chosen
    assert set(pd.read_csv(tmp_path / "checks_high_demand_2018.csv")["model"]) == {"ridge", "quantile_regression", "ma7"}


def test_high_demand_days_are_those_above_everything_seen_before():
    index = pd.date_range("2017-12-30", periods=5)
    frame = pd.DataFrame({"y": [10.0, 20, 30, 40, 50], "roll_sum_7": [70.0, 80, 80, 81, 90]}, index=index)
    f = pd.DataFrame({"y_true": [30.0, 40, 50], 0.1: [30.0, 30, 30], 0.5: [30.0, 35, 35], 0.9: [30.0, 40, 40]}, index=index[2:])
    row = study.high_demand(frame, {"m": f}, Q).iloc[0]
    assert (row["high_days"], row["days"], row["mean_demand_training"], row["highest_forecast"]) == (2, 3, 15, 35)
    assert row["bias_high"] == -10 and row["bias_other"] == 0 and row["pinball_other"] == 0


def test_choose_cadence_picks_coarsest_not_clearly_worse_and_ignores_zero():
    rows = [
        {"window": 1, "pinball": 3.92, "best_gain_low": -0.02},
        {"window": 7, "pinball": 3.90},
        {"window": 30, "pinball": 3.93, "best_gain_low": -0.01},
        {"window": 90, "pinball": 4.05, "best_gain_low": 0.04},
        {"window": 0, "pinball": 3.80, "best_gain_low": -0.20},  # zero is reference only, never chosen
    ]
    best, chosen = study.choose_cadence(rows)
    assert best["window"] == 7 and chosen["window"] == 30
    # When all coarser cadences are clearly worse, the best cadence itself is chosen.
    rows_strict = [
        {"window": 7, "pinball": 3.90},
        {"window": 30, "pinball": 4.00, "best_gain_low": 0.02},
        {"window": 90, "pinball": 4.10, "best_gain_low": 0.05},
    ]
    best2, chosen2 = study.choose_cadence(rows_strict)
    assert best2["window"] == 7 and chosen2["window"] == 7


def test_choose_cadence_ties_and_an_interval_below_zero():
    tie, _ = study.choose_cadence([{"window": 7, "pinball": 3.9, "best_gain_low": 0.0}, {"window": 30, "pinball": 3.9, "best_gain_low": 0.0}])
    assert tie["window"] == 30
    rows = [{"window": 7, "pinball": 3.9}, {"window": 30, "pinball": 3.91, "best_gain_low": -0.02, "best_gain_high": -0.01}]
    assert study.choose_cadence(rows)[1]["window"] == 30  # evidence of being better is not evidence of being worse


def test_cadence_labels_say_what_the_interval_says():
    best = {"window": 7}
    row = lambda low, high, window=30: {"window": window, "best_gain_low": low, "best_gain_high": high}  # noqa: E731
    chosen = row(-0.2, 0.1, 90)
    label = lambda r, starting=True: study.cadence_outcome(r, best, chosen, starting)  # noqa: E731
    assert label(chosen) == "chosen cadence (coarsest not clearly worse than best)" and label(best) == "lowest pinball, finer than chosen"
    below = row(-0.2, -0.1)
    assert label(below) == "interval wholly below 0 against best, finer than chosen"
    assert label(below, False) == "reference · interval wholly below 0 against model best"
    assert study.cadence_outcome(below, best, below, True) == "chosen cadence (coarsest not clearly worse than best; interval wholly below 0)"
    assert label(row(0.1, 0.2)) == "clearly worse than best" and label(row(-0.1, 0.2)) == "not told apart from best, finer than chosen"
    assert label(row(0.1, 0.2), False) == "reference · clearly worse than model best" and label(row(-0.1, 0.2), False) == "reference · not told apart from model best"
    assert label(row(-0.2, -0.1, 0)) == "no retrain reference" and label(row(-0.2, -0.1, 0), False) == "reference · no retrain"
    assert study.cadence_outcome(best, best, best, True) == "chosen cadence (lowest pinball)" and label(best, False) == "reference · lowest pinball"


def test_cadence_reason_says_what_the_numbers_say():
    best = {"window": 7, "pinball": 3.9, "fits": 53, "vs_no_retrain_gain": 0.1, "vs_no_retrain_gain_pct": 2.5, "vs_no_retrain_gain_low": 0.02, "vs_no_retrain_gain_high": 0.2}
    none = {"pinball": 4.0}
    text = study.cadence_reason("m", best, best, none, 90)
    assert "every coarser cadence is clearly worse" in text and "clearly better than no retraining" in text
    assert "no coarser cadence was tried" in study.cadence_reason("m", best, best, none, 7)
    coarse = {**best, "window": 90, "best_gain": 0.01, "best_gain_low": -0.03, "best_gain_high": 0.05, "vs_no_retrain_gain_low": -0.2, "vs_no_retrain_gain_high": -0.1}
    text = study.cadence_reason("m", coarse, best, none, 90)
    assert "contains 0" in text and "clearly worse than no retraining" in text
    text = study.cadence_reason("m", {**coarse, "best_gain_high": -0.01, "vs_no_retrain_gain_high": 0.1}, best, none, 90)
    assert "lies below 0" in text and "not told apart from no retraining" in text


@pytest.mark.parametrize("change", [{"study_version": "v1"}, {"data_dvc_md5": "e"}, {"scored_on": ["2017-01-01", "2017-12-31"]}, {"tuned_on": ["2018-01-01", "2018-12-31"]}, {"tuned_on": None}, {"starting_model": "lasso"}])
def test_cadence_refuses_a_model_selection_from_another_study(change):
    cfg = {"study_version": "v2", "score": {"start": "2018-01-01", "end": "2018-12-31"}, "predictors": {"start": "2017-01-01", "end": "2017-12-31"}, "models": {"ridge": {}}}
    doc = {"study_version": "v2", "data_dvc_md5": "d", "tuned_on": ["2017-01-01", "2017-12-31"], "scored_on": ["2018-01-01", "2018-12-31"], "starting_model": "ridge", "pool": {"ridge": {}}}
    study.check_model_stage(doc, {"data_dvc_md5": "d"}, cfg)
    with pytest.raises(SystemExit):
        study.check_model_stage({**doc, **change}, {"data_dvc_md5": "d"}, cfg)


def test_effective_refit_days_zero_fits_once_without_future_leakage():
    frame = toy(460)
    changed = frame.copy()
    changed.loc["2017-01-01":, "y"] += 1000
    step = study.effective_refit_days(0, "2017-01-01", "2017-03-31")
    r_before = study.fit_trial({"frame": frame, "spec": study.model_spec("ridge", CFG["models"]["ridge"]["base"], ["a", "b"], Q), "start": "2017-01-01", "end": "2017-03-31", "refit_days": step})
    r_after = study.fit_trial({"frame": changed, "spec": study.model_spec("ridge", CFG["models"]["ridge"]["base"], ["a", "b"], Q), "start": "2017-01-01", "end": "2017-03-31", "refit_days": step})
    assert len(r_before["folds"]) == 1
    assert r_before["folds"].iloc[0]["train_end"] == "2016-12-31"
    pd.testing.assert_frame_equal(r_before["forecasts"][Q], r_after["forecasts"][Q])


def test_stage_cadence_selects_on_starting_model_reports_no_retrain_and_resumes(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "OUT", tmp_path)
    frame = toy(1096)
    # Shift demand regime in 2018 so retraining every 7/30d adapts while no-retrain lags behind.
    frame.loc["2018-01-01":, "y"] += 15.0
    models = {
        "ridge": {"base": CFG["models"]["ridge"]["base"]},
        "lasso": {"base": CFG["models"]["lasso"]["base"]},
    }
    cfg = {**toy_cfg(), "study_version": "v2", "models": models, "score": {"start": "2018-01-01", "end": "2018-03-31"}, "windows": [7, 30, 90, 0]}
    (tmp_path / "2_selected_models.yaml").write_text(yaml.safe_dump({
        "study_version": "v2", "data_dvc_md5": "d" * 32, "tuned_on": [cfg["predictors"]["start"], cfg["predictors"]["end"]], "scored_on": ["2018-01-01", "2018-03-31"],
        "starting_model": "ridge",
        "pool": {
            "ridge": {"columns": ["a", "signal"], "params": {"alpha": 1.0}},
            "lasso": {"columns": ["a", "signal"], "params": {"alpha": 0.1}},
        },
    }))
    identity = {"commit": "c", "data_dvc_md5": "d" * 32, "data_sha256": "s", "code_sha256": "x", "features": {}}
    book = study.Book(f"sqlite:///{tmp_path / 'm.db'}", "toy-cadence", identity, cfg, frame)
    with ThreadPoolExecutor(1) as pool:
        selected = study.stage_cadence(pool, book, cfg, frame)
        runs = book.client.search_runs([book.experiment_id])
        monkeypatch.setattr(study, "fit_trial", lambda job: pytest.fail("a finished cadence trial was fitted again"))
        resumed = study.stage_cadence(pool, book, cfg, frame)
    assert resumed == selected
    assert len(book.client.search_runs([book.experiment_id])) == len(runs) == 8 + 1  # 2 models x 4 windows + 1 decision
    assert selected["starting_model"] == "ridge"
    # Demand jumps on 2018-01-01, so the model that learns weekly wins and the sign of every comparison is known.
    assert selected["best_cadence_days"] == selected["chosen_cadence_days"] == 7 and selected["beats_no_retrain"] is True
    assert set(selected["reference_models"]) == {"lasso"}
    table = pd.read_csv(tmp_path / "3_cadence_trials.csv").set_index(["model", "window"])
    assert len(table) == 8
    assert table.loc[("ridge", 0), "fits"] == 1
    assert table.loc[("ridge", 0), "outcome"] == "no retrain reference"
    assert table.loc[("lasso", 0), "outcome"] == "reference · no retrain"
    assert table.loc[("ridge", 7), "fits"] > table.loc[("ridge", 30), "fits"] > table.loc[("ridge", 0), "fits"]
    assert np.isnan(table.loc[("ridge", 0), "vs_no_retrain_gain"])
    assert np.isfinite(table.loc[("ridge", 30), "vs_no_retrain_gain"])
    assert (table.loc[("ridge", [30, 90, 0]), "best_gain_low"] > 0).all()  # positive: worse than the best cadence
    assert np.isnan(table.loc[("ridge", 7), "best_gain"]) and table.loc[("ridge", 7), "vs_no_retrain_gain_low"] > 0
    assert (table["fit_seconds"] > 0).all()
    # Same forecasts, other bootstrap: the decision is written again instead of keeping the old one.
    with ThreadPoolExecutor(1) as pool:
        study.stage_cadence(pool, book, {**cfg, "bootstrap": {**cfg["bootstrap"], "seed": 7}}, frame)
    assert len(book.client.search_runs([book.experiment_id])) == len(runs) + 1


def test_another_confidence_level_moves_the_ends_of_the_interval():
    days = pd.date_range("2018-01-01", periods=200)
    a, b = (pd.Series(np.random.default_rng(k).normal(4, 1, 200), days) for k in (1, 2))
    boot = {"block_days": 14, "sensitivity_block_days": [], "draws": 2000, "seed": 42}
    usual, narrow, wide = study.compare(a, b, boot), *(study.compare(a, b, {**boot, "confidence_percent": c}) for c in (90, 99))
    assert study.interval_ends(boot) == pytest.approx([0.025, 0.975]) and study.interval_ends({"confidence_percent": 99}) == pytest.approx([0.005, 0.995])
    assert wide["gain_low"] < usual["gain_low"] < narrow["gain_low"] < narrow["gain_high"] < usual["gain_high"] < wide["gain_high"]


def test_new_experiments_have_plain_names_and_an_old_store_keeps_its_own(tmp_path, capsys):
    client = study.connect(f"sqlite:///{tmp_path}/m.db")
    assert [study.experiment_name(client, CFG, s) for s in ("predictors", "models", "cadence", "thresholds", "basis")] == ["predictors", "models", "cadence", "thresholds", "basis"]
    old = client.create_experiment("thesis-v2-3-cadence")
    assert study.experiment_name(client, CFG, "cadence") == "thesis-v2-3-cadence" and "organize_mlflow.py renames it to cadence" in capsys.readouterr().out
    client.rename_experiment(old, "cadence")
    assert study.experiment_name(client, CFG, "cadence") == "cadence"
    client.create_experiment("thesis-v2-3-cadence")
    with pytest.raises(SystemExit, match="both cadence and thesis-v2-3-cadence"):
        study.experiment_name(client, CFG, "cadence")
