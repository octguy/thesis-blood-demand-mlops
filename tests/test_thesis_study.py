"""The study runner: what a trial may see, how a winner is chosen, and what MLflow keeps."""

import importlib.util
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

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
    x = pd.DataFrame({"a": rng.normal(size=days), "b": rng.normal(size=days), "signal": rng.normal(size=days), "noise": rng.normal(size=days)}, index=index)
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


def test_locked_settings_are_even_and_use_known_columns():
    assert {np.prod([len(v) for v in m["grid"].values()]) for m in CFG["models"].values()} == {12}
    frame = study.load_frame(CFG)
    units = [c for columns in CFG["predictors"]["candidates"].values() for c in columns]
    assert set(units) | set(CFG["predictors"]["initial"]) <= set(frame.columns)
    assert not set(units) & set(CFG["predictors"]["initial"])
    assert frame.index.max() == pd.Timestamp("2018-12-31")


def test_fixed_penalty_reaches_the_linear_model():
    spec = study.model_spec("ridge", CFG["models"]["ridge"]["base"], ["a"], Q, {"alpha": 30})
    assert make_model(spec).fit(toy()).alpha_ == pytest.approx(30)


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
