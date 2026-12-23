"""Unit tests for notebook selection helpers (synthetic data only, no hospital data)."""

from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

_NOTEBOOKS_DIR = str(Path(__file__).resolve().parents[1] / "notebooks")
if _NOTEBOOKS_DIR not in sys.path:
    sys.path.insert(0, _NOTEBOOKS_DIR)

from _selection_core import (
    CycleConfig,
    LassoResQModel,
    build_candidate_table,
    calendar_cv_blocks,
    contiguous_block_indices,
    contiguous_runs,
    holiday_window_summary,
    paired_metric_gain,
    pinball_daily,
    replay_selection_cycle,
    run_group_addition_calibration,
    run_noise_calibration,
    run_planted_signal_calibration,
    select_features,
)


def _synthetic_daily(n_days: int = 420, gap_range: tuple[str, str] | None = None):
    rng = np.random.default_rng(7)
    idx = pd.date_range("2024-01-01", periods=n_days, freq="D")
    is_wk = (idx.day_of_week < 5).astype(float)
    holidays = [
        {"name": "hol1", "start": "2024-02-10", "end": "2024-02-16"},
        {"name": "hol2", "start": "2024-07-01", "end": "2024-07-05"},
        {"name": "hol3", "start": "2025-01-25", "end": "2025-01-31"},
    ]
    in_hol = np.zeros(n_days, dtype=float)
    for h in holidays:
        in_hol += ((idx >= h["start"]) & (idx <= h["end"])).astype(float)
    in_hol = np.clip(in_hol, 0.0, 1.0)

    # Strong weekday + holiday*weekday interaction + AR(1)
    y = np.zeros(n_days, dtype=float)
    y[0] = 30.0
    for i in range(1, n_days):
        base = 32.0 if is_wk[i] else 16.0
        if in_hol[i] and is_wk[i]:
            base = 16.0
        y[i] = max(0.0, 0.7 * base + 0.3 * y[i - 1] + rng.normal(0.0, 2.5))
    counts = pd.Series(y, index=idx)
    if gap_range is not None:
        counts = counts.loc[
            ~((counts.index >= gap_range[0]) & (counts.index <= gap_range[1]))
        ]
    weather = pd.DataFrame({"temp_max": rng.normal(32.0, 2.0, size=n_days)}, index=idx)
    return counts, weather, holidays


def test_7d_and_28d_tables_separate_and_no_holdout_leak():
    counts, weather, holidays = _synthetic_daily(
        420, gap_range=("2024-06-01", "2024-06-30")
    )
    cutoff = "2025-02-01"
    X7, y7 = build_candidate_table(counts, cutoff, weather, holidays, horizon="7d")
    X28, y28 = build_candidate_table(counts, cutoff, weather, holidays, horizon="28d")

    assert X7.index.max() < pd.Timestamp(cutoff)
    assert X28.index.max() < pd.Timestamp(cutoff)
    # 7d recovers 21 days at start + 21 days after the June gap = +42 rows
    assert len(X7) - len(X28) == 42
    assert X7.index[X7.index > "2024-06-30"][0] == pd.Timestamp("2024-07-08")
    assert X28.index[X28.index > "2024-06-30"][0] == pd.Timestamp("2024-07-29")
    assert "holiday_x_weekday" in X7.columns
    assert "roll_mean_28" not in X7.columns
    assert "roll_mean_28" in X28.columns


def test_contiguous_blocks_never_cross_missing_gap():
    idx1 = pd.date_range("2025-01-09", "2025-09-30", freq="D")
    idx2 = pd.date_range("2025-11-08", "2026-08-31", freq="D")
    idx = idx1.append(idx2)
    runs = contiguous_runs(idx)
    assert len(runs) == 2
    assert len(runs[0]) == len(idx1) and len(runs[1]) == len(idx2)

    draws = contiguous_block_indices(
        idx, block_days=14, n_boot=50, rng=np.random.default_rng(1)
    )
    assert draws.shape == (50, len(idx))
    # Every 14-row block must consist of 14 consecutive calendar days
    n_full = len(idx) // 14
    for row in draws:
        for b in range(n_full):
            block_dates = idx[row[b * 14 : (b + 1) * 14]]
            diffs = np.diff(block_dates.to_numpy())
            assert np.all(diffs == np.timedelta64(1, "D"))


def test_calendar_cv_blocks_skip_missing_month():
    idx1 = pd.date_range("2025-01-09", "2025-09-30", freq="D")
    idx2 = pd.date_range("2025-11-08", "2026-02-28", freq="D")
    idx = idx1.append(idx2)
    splits = calendar_cv_blocks(
        idx, block_days=28, n_blocks=6, min_block_obs=14, min_train_obs=120
    )
    assert len(splits) >= 3
    for tr_pos, va_pos in splits:
        assert idx[tr_pos].max() < idx[va_pos].min()
        span = (idx[va_pos].max() - idx[va_pos].min()).days
        assert span <= 27
        assert len(va_pos) >= 14


def test_lasso_scaler_fits_each_training_prefix_before_full_refit(monkeypatch):
    dates = pd.date_range("2024-01-01", periods=60)
    X = pd.DataFrame({"trend": np.arange(60.0)}, index=dates)
    fitted = []
    original = StandardScaler.fit

    def record_fit(self, values, *args, **kwargs):
        fitted.append(tuple(np.asarray(values)[:, 0]))
        return original(self, values, *args, **kwargs)

    monkeypatch.setattr(StandardScaler, "fit", record_fit)
    model = LassoResQModel(cv_splits=2).fit(X, X["trend"] + 3)
    assert set(fitted[:-1]) == {tuple(range(20)), tuple(range(40))}
    assert fitted[-1] == tuple(range(60))
    np.testing.assert_allclose(model.pipe_.named_steps["scaler"].mean_, [29.5])


def test_forecasters_non_crossing_and_nonnegative():
    from _selection_study import MODELS, study_forecaster

    counts, weather, holidays = _synthetic_daily(240)
    X, y = build_candidate_table(counts, "2024-08-20", weather, holidays, horizon="7d")
    tr, te = X.iloc[:-20], X.iloc[-20:]
    y_tr, y_te = y.iloc[:-20], y.iloc[-20:]

    for kind in MODELS:
        model = study_forecaster(kind)
        model.fit(tr, y_tr)
        q = model.predict_quantiles(te)
        assert q.shape == (len(te), 3)
        assert np.all(q >= 0.0)
        assert np.all(q[:, 0] <= q[:, 1]) and np.all(q[:, 1] <= q[:, 2])
        assert pinball_daily(y_te, q).mean() > 0.0


def test_selectors_and_fair_replay_cycle_run_cleanly():
    counts, weather, holidays = _synthetic_daily(340)
    X, y = build_candidate_table(counts, "2024-12-01", weather, holidays, horizon="7d")

    res_l = select_features(
        X.iloc[:220], y.iloc[:220], method="lasso_bootstrap", n_boot=60, seed=0
    )
    assert len(res_l.selected_columns) >= 1
    assert (
        "holiday_x_weekday" in res_l.selected_columns
        or "weekday_Saturday" in res_l.selected_columns
    )

    res_g = select_features(
        X.iloc[:220],
        y.iloc[:220],
        method="group_tscv",
        model_kind="gbdt_reg",
        n_cv_blocks=3,
    )
    assert "Weekday" in res_g.selected_groups

    cfg = CycleConfig(
        model_kind="lasso_resq",
        selection_mode="reselect",
        selection_method="lasso_bootstrap",
        selection_kwargs={"n_boot": 50, "seed": 1},
        retrain_schedule_days=30,
        gate_days=28,
        shadow_days=14,
    )
    rep = replay_selection_cycle(X, y, "2024-08-01", cfg)
    assert len(rep.daily) == (X.index >= "2024-08-01").sum()
    assert len(rep.decisions) >= 1
    assert rep.summary["pinball"] > 0

    # Paired gain & holiday summary smoke checks
    p_all = rep.daily[["q10", "q50", "q90"]].to_numpy()
    gain = paired_metric_gain(
        rep.daily["actual"], p_all, p_all, rep.daily.index, metric="pinball", n_boot=100
    )
    assert abs(gain[0]) < 1e-9
    hw = holiday_window_summary(rep.daily["actual"], p_all, p_all, X, metric="pinball")
    assert "Holiday (weekday)" in hw.index


def test_gate_too_short_logged_once_not_spammed():
    counts, weather, holidays = _synthetic_daily(340)
    X, y = build_candidate_table(counts, "2024-12-01", weather, holidays, horizon="7d")
    # Force min_gate_obs > gate_days so every retrain hits gate_too_short
    cfg = CycleConfig(
        model_kind="lasso_resq",
        selection_mode="all",
        retrain_schedule_days=30,
        gate_days=28,
        min_gate_obs=40,
    )
    rep = replay_selection_cycle(X, y, "2024-08-01", cfg)
    assert (rep.decisions["decision"] == "gate_too_short").sum() == 1


def test_noise_and_planted_calibration_smoke():
    counts, weather, holidays = _synthetic_daily(280)
    X, y = build_candidate_table(counts, "2024-10-01", weather, holidays, horizon="7d")
    sel_fn = lambda df, s: select_features(
        df, s, method="lasso_bootstrap", n_boot=30, seed=0
    )
    noise = run_noise_calibration(X, y, selector_fn=sel_fn, n_runs=3, seed=0)
    assert 0.0 <= noise["any_noise_rate"] <= 1.0
    planted = run_planted_signal_calibration(
        X,
        y,
        selector_fn=sel_fn,
        effect_sds=(0.40,),
        mode="independent",
        n_runs=3,
        seed=0,
    )
    assert planted.loc[0, "Detection rate"] > 0.5
    g_noise, g_power = run_group_addition_calibration(
        X,
        y,
        model_kind="gbdt_reg",
        n_cv_blocks=2,
        effect_sds=(0.40,),
        n_noise_runs=2,
        n_signal_runs=2,
        seed=0,
    )
    assert 0.0 <= g_noise["any_noise_rate"] <= 1.0
    assert len(g_power) == 2


def test_study_refits_on_calendar_boundaries_and_keeps_unscored_history():
    from _selection_study import MODELS, _predict_single

    index = pd.date_range("2024-01-01", periods=11).delete(3)
    X = pd.DataFrame(index=index)
    y = pd.Series(index.day, index=index, dtype=float)
    dates = pd.to_datetime(["2024-01-05", "2024-01-07", "2024-01-11"])
    # Jan 4 is missing. Refits still fall on Jan 4, 7 and 10.
    prefixes = [[1, 2, 3], [1, 2, 3, 5, 6], [1, 2, 3, 5, 6, 7, 8, 9]]
    expected = [np.quantile(history, [0.1, 0.5, 0.9]) for history in prefixes]
    for kind in MODELS:
        actual = _predict_single(X, y, [], "2024-01-04", dates, kind, 3)
        np.testing.assert_allclose(actual, expected)


def test_study_and_operations_score_the_same_quantiles():
    from bloodcast.evaluate import quantile_metrics
    from bloodcast.ops.scoring import QuantileScore

    y = pd.Series([50.0, 0.0], index=pd.date_range("2024-01-01", periods=2))
    qs = [0.1, 0.5, 0.9]
    preds = pd.DataFrame([[10, 25, 40], [0, 10, 20]], index=y.index, columns=qs)
    expected = np.array([(4 + 12.5 + 9) / 3, (0 + 5 + 2) / 3])
    np.testing.assert_allclose(pinball_daily(y, preds), expected)
    scorer = QuantileScore(y, qs)
    np.testing.assert_allclose(scorer.period(preds), expected.mean())
    losses = [
        quantile_metrics(y.to_numpy(), preds[q].to_numpy(), q)["pinball"] for q in qs
    ]
    np.testing.assert_allclose(np.mean(losses), expected.mean())


def test_study_runner_cache_privacy_and_hit_consistency(tmp_path):
    import pytest

    from _selection_study import (
        StudyRunner,
        holiday_passes,
        review_action,
        run_backward_verification,
        run_combinations,
        run_individual_core,
        run_stage1_solo,
        solo_role,
    )

    # Privacy guard: refuse cache paths inside repo outside data/private_reports/
    fake_repo = tmp_path / "repo"
    (fake_repo / "data/private_reports").mkdir(parents=True)
    (fake_repo / "src").mkdir()
    counts, weather, holidays = _synthetic_daily(300)
    sources = {"Synthetic": (counts, weather, holidays, "2024-07-01", "2024-10-20")}

    with pytest.raises(ValueError, match="private_reports"):
        StudyRunner.from_sources(
            sources,
            models={"lasso_resq": "Lasso + ResQ"},
            workers=1,
            n_boot=40,
            cache_dir=fake_repo / "src/bad_cache",
            repo=fake_repo,
        )

    cache_dir = fake_repo / "data/private_reports/.selection_cache"
    runner1 = StudyRunner.from_sources(
        sources,
        models={"lasso_resq": "Lasso + ResQ"},
        refit_days=60,
        workers=2,
        n_boot=40,
        cache_dir=cache_dir,
        repo=fake_repo,
    )
    computed1 = runner1.fit_many(
        [
            ("Synthetic", "lasso_resq", ()),
            ("Synthetic", "lasso_resq", ("yesterday_Usage",)),
        ]
    )
    assert computed1 == 2
    assert len(list(cache_dir.glob("*.npy"))) == 2

    # Second runner reuses disk cache with zero recomputation and identical arrays.
    runner2 = StudyRunner.from_sources(
        sources,
        models={"lasso_resq": "Lasso + ResQ"},
        refit_days=60,
        workers=2,
        n_boot=40,
        cache_dir=cache_dir,
        repo=fake_repo,
    )
    computed2 = runner2.fit_many(
        [
            ("Synthetic", "lasso_resq", ()),
            ("Synthetic", "lasso_resq", ("yesterday_Usage",)),
        ]
    )
    assert computed2 == 0
    np.testing.assert_array_equal(
        runner1.forecast("Synthetic", "lasso_resq", ("yesterday_Usage",)),
        runner2.forecast("Synthetic", "lasso_resq", ("yesterday_Usage",)),
    )

    # Pure helper checks: solo_role floor, holiday_passes, Superseded vs Substitution
    assert (
        solo_role({"Decision": "Below target", "Family": "Weekday", "Gain %": 0.01})
        == "Not promising"
    )
    assert (
        solo_role({"Decision": "Below target", "Family": "Weekday", "Gain %": 0.12})
        == "Weak positive"
    )
    trial = {"weekday": 16.0, "ordinary": -4.9, "overall": -1.0, "leave_one_out": 1.0}
    assert holiday_passes(trial) and not holiday_passes({**trial, "weekday": 15.0})
    assert not holiday_passes({**trial, "ordinary": -5.0})

    membership = {("P", "M"): ("weekday_Sunday",)}
    fam_of = {
        ("P", "lag_7"): "Extended lags",
        ("P", "lag_2"): "Extended lags",
        ("P", "weekday_Sunday"): "Weekday",
    }
    assert (
        review_action(
            pd.Series(
                {
                    "Product": "P",
                    "Model": "M",
                    "Family": "Extended lags",
                    "Column": "lag_7",
                    "In shortlist": False,
                    "Solo": "Pass",
                    "Conditional": "Harm",
                }
            ),
            membership,
            fam_of,
        )
        == "Superseded"
    )
    assert (
        review_action(
            pd.Series(
                {
                    "Product": "P",
                    "Model": "M",
                    "Family": "Extended lags",
                    "Column": "lag_2",
                    "In shortlist": False,
                    "Solo": "Pass",
                    "Conditional": "Below target",
                }
            ),
            membership,
            fam_of,
        )
        == "Substitution"
    )

    # End-to-end synthetic smoke through Stage 1 -> core -> combinations -> backward verification
    solo, summary = run_stage1_solo(runner2)
    assert len(solo) == len(runner2.columns["Synthetic"])
    assert set(summary.columns) == {
        "Relevant",
        "Unstable",
        "Weak positive",
        "Not promising",
        "Harm",
    }
    core, _ = run_individual_core(runner2, solo)
    _, _, general_stage, _ = run_combinations(runner2, solo, core)
    verified = run_backward_verification(runner2, solo, general_stage)
    assert ("Synthetic", "lasso_resq") in verified["selected"]

    from bloodcast.features import build_features
    from bloodcast.models import make_model, quantile_model_spec
    from freeze_predictors import analyze_candidates, feature_name

    config, reports = analyze_candidates(runner2, "Synthetic")
    scores = reports["selection"]
    assert len(scores) == 3 and scores["Pinball"].is_monotonic_increasing
    ledger = reports["conditional"]
    assert set(ledger["Column"]) == set(runner2.columns["Synthetic"])
    assert ledger["Feature"].tolist() == ledger["Column"].map(feature_name).tolist()
    assert {"Action", "Conditional gain", "In shortlist"} <= set(ledger)
    assert len(reports["enrichment"]) == 2
    assert "Conditional additions to track" in reports["shortlists"]
    assert config["holdout_start"] == "2024-10-20"
    spec = config["candidates"]["lasso_resq"]
    assert spec["status"] == "proposed"
    selected = verified["selected"]["Synthetic", "lasso_resq"]
    assert spec["columns"] == [feature_name(c) for c in selected]
    features = build_features(
        counts, weather, {**config["features"], "holidays": holidays}
    )
    model = make_model(quantile_model_spec(spec, config["quantiles"])).fit(
        features.iloc[:-1]
    )
    assert model.required_columns == spec["columns"]
    assert model.predict(features.iloc[-1:]).shape == (1, 3)


def test_catalog_preflight_and_preservation(tmp_path):
    import pytest
    import yaml
    from freeze_predictors import check_catalog, write_proposal

    path = tmp_path / "test_candidates.yaml"
    base = {"kind": "ridge_resq", "columns": ["lag_1"], "status": "proposed"}
    config = {
        "features": {"lags": [14]},
        "quantiles": [0.1, 0.5, 0.9],
        "candidates": {"ridge": base},
    }
    assert write_proposal(path, config) == path
    assert check_catalog(yaml.safe_load(path.read_text()), tmp_path) == 1
    reviewed = yaml.safe_load(path.read_text())
    reviewed["candidates"]["alternative"] = {
        **base,
        "columns": ["lag_14", "lag_1"],
        "status": "approved",
        "notes": "audit",
    }
    path.write_text(yaml.safe_dump(reviewed))
    assert write_proposal(path, config) == tmp_path / "test_proposals.yaml"
    assert yaml.safe_load(path.read_text()) == reviewed
    assert check_catalog(reviewed, tmp_path, "alternative") == 1
    reviewed["features"]["lags"] = []
    with pytest.raises(ValueError, match="lag_14"):
        check_catalog(reviewed, tmp_path, "alternative")
    with pytest.raises(ValueError, match="candidate name"):
        check_catalog(reviewed, tmp_path, "missing")
    reviewed["features"]["lags"] = [0]
    with pytest.raises(ValueError, match="past demand"):
        check_catalog(reviewed, tmp_path)


def test_study_runner_cache_key_changes_when_model_preset_changes(
    tmp_path, monkeypatch
):
    from _selection_core import TREE_PRESETS
    from _selection_study import StudyRunner

    counts, weather, holidays = _synthetic_daily(n_days=220)
    fake_repo = tmp_path / "repo"
    cache_dir = fake_repo / "data/private_reports/.selection_cache"
    runner = StudyRunner.from_sources(
        {"Synthetic": (counts, weather, holidays, "2024-06-01", "2024-08-01")},
        models={"xgboost": "XGBoost"},
        refit_days=30,
        workers=1,
        cache_dir=cache_dir,
        repo=fake_repo,
    )
    before = runner._cache_file("Synthetic", "xgboost", ("yesterday_Usage",))
    monkeypatch.setitem(
        TREE_PRESETS,
        "xgboost",
        {**TREE_PRESETS["xgboost"], "n_estimators": 999},
    )
    after = runner._cache_file("Synthetic", "xgboost", ("yesterday_Usage",))
    assert before is not None and after is not None and before != after


def test_notebook_fits_are_recorded_in_the_local_store(tmp_path):
    import mlflow
    from _fit_tracking import track_local_fits
    from _selection_study import StudyRunner

    counts, weather, holidays = _synthetic_daily(300)

    def runner():
        study = StudyRunner.from_sources(
            {"Synthetic": (counts, weather, holidays, "2024-07-01", "2024-10-20")},
            models={"lasso_resq": "Lasso + ResQ"},
            refit_days=60,
            workers=2,
            cache_dir=tmp_path / "data/private_reports/.selection_cache",
            repo=tmp_path,
        )
        track_local_fits(study, tmp_path, "notebook")
        return study

    specs = [("Synthetic", "lasso_resq", ()), ("Synthetic", "lasso_resq", ("yesterday_Usage",))]
    before = mlflow.get_tracking_uri()
    first = runner()
    assert first.fit_many(specs) == 2  # still fitted in parallel
    assert runner().fit_many(specs) == 0  # a cache hit is not a new experiment
    assert mlflow.get_tracking_uri() == before

    client = mlflow.MlflowClient(
        f"sqlite:///{tmp_path / 'data/private_reports/.selection_tracking/mlflow.db'}"
    )
    experiment = client.get_experiment_by_name("notebook-predictor-fits")
    assert "data/private_reports" in experiment.artifact_location
    runs = client.search_runs([experiment.experiment_id])
    assert {r.data.params["features"] for r in runs} == {"", "yesterday_Usage"}
    for run in runs:
        assert run.info.status == "FINISHED"
        assert run.data.metrics["pinball"] > 0
        assert len(run.data.params["inputs_sha256"]) == 64
        assert {"git_commit", "runtime"} <= set(run.data.params)
        assert [a.path for a in client.list_artifacts(run.info.run_id)] == ["predictions.csv"]


def test_exploratory_fit_is_recorded_without_predictions(tmp_path):
    import mlflow
    from _fit_tracking import record_exploratory_fit

    history = pd.DataFrame({"ds": pd.date_range("2024-01-01", periods=3), "y": [1.0, 2.0, 3.0]})
    run_id = record_exploratory_fit(
        tmp_path, "Prophet", "Synthetic", history, {"weekly_seasonality": "auto"}, {"in_sample_mae": 0.5}
    )
    client = mlflow.MlflowClient(
        f"sqlite:///{tmp_path / 'data/private_reports/.selection_tracking/mlflow.db'}"
    )
    run = client.get_run(run_id)
    assert run.data.params["series"] == "Synthetic" and run.data.params["n_days"] == "3"
    assert run.data.tags["study_role"] == "exploration"
    assert run.data.metrics["in_sample_mae"] == 0.5
