"""Unit tests for bloodcast.selection (synthetic data only, no hospital data)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from bloodcast.selection import (
    CycleConfig,
    GBDTQuantileModel,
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
        counts = counts.loc[~((counts.index >= gap_range[0]) & (counts.index <= gap_range[1]))]
    weather = pd.DataFrame({"temp_max": rng.normal(32.0, 2.0, size=n_days)}, index=idx)
    return counts, weather, holidays


def test_7d_and_28d_tables_separate_and_no_holdout_leak():
    counts, weather, holidays = _synthetic_daily(420, gap_range=("2024-06-01", "2024-06-30"))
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

    draws = contiguous_block_indices(idx, block_days=14, n_boot=50, rng=np.random.default_rng(1))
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
    splits = calendar_cv_blocks(idx, block_days=28, n_blocks=6, min_block_obs=14, min_train_obs=120)
    assert len(splits) >= 3
    for tr_pos, va_pos in splits:
        assert idx[tr_pos].max() < idx[va_pos].min()
        span = (idx[va_pos].max() - idx[va_pos].min()).days
        assert span <= 27
        assert len(va_pos) >= 14


def test_forecasters_non_crossing_and_nonnegative():
    counts, weather, holidays = _synthetic_daily(240)
    X, y = build_candidate_table(counts, "2024-08-20", weather, holidays, horizon="7d")
    tr, te = X.iloc[:-20], X.iloc[-20:]
    y_tr, y_te = y.iloc[:-20], y.iloc[-20:]

    for model in (LassoResQModel(), GBDTQuantileModel()):
        model.fit(tr, y_tr)
        q = model.predict_quantiles(te)
        assert q.shape == (len(te), 3)
        assert np.all(q >= 0.0)
        assert np.all(q[:, 0] <= q[:, 1]) and np.all(q[:, 1] <= q[:, 2])
        assert pinball_daily(y_te, q).mean() > 0.0


def test_selectors_and_fair_replay_cycle_run_cleanly():
    counts, weather, holidays = _synthetic_daily(340)
    X, y = build_candidate_table(counts, "2024-12-01", weather, holidays, horizon="7d")

    res_l = select_features(X.iloc[:220], y.iloc[:220], method="lasso_bootstrap", n_boot=60, seed=0)
    assert len(res_l.selected_columns) >= 1
    assert "holiday_x_weekday" in res_l.selected_columns or "weekday_Saturday" in res_l.selected_columns

    res_g = select_features(X.iloc[:220], y.iloc[:220], method="group_tscv", model_kind="gbdt_reg", n_cv_blocks=3)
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
    gain = paired_metric_gain(rep.daily["actual"], p_all, p_all, rep.daily.index, metric="pinball", n_boot=100)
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
    sel_fn = lambda df, s: select_features(df, s, method="lasso_bootstrap", n_boot=30, seed=0)
    noise = run_noise_calibration(X, y, selector_fn=sel_fn, n_runs=3, seed=0)
    assert 0.0 <= noise["any_noise_rate"] <= 1.0
    planted = run_planted_signal_calibration(
        X, y, selector_fn=sel_fn, effect_sds=(0.40,), mode="independent", n_runs=3, seed=0
    )
    assert planted.loc[0, "Detection rate"] > 0.5
    g_noise, g_power = run_group_addition_calibration(
        X, y, model_kind="gbdt_reg", n_cv_blocks=2, effect_sds=(0.40,), n_noise_runs=2, n_signal_runs=2, seed=0
    )
    assert 0.0 <= g_noise["any_noise_rate"] <= 1.0
    assert len(g_power) == 2

