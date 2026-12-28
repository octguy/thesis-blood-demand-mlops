"""Synthetic forecasts for G15. Prophet and Torch run in the separate research environment."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gaps_e_convergence as convergence
import run_gaps_e as gap
from gaps_e_models import GRID, OUTSIDE, SEEDS, predict, sequences

from bloodcast.features import build_features


def test_locked_grids_dates_and_winner():
    assert {k: len(set(v)) for k, v in GRID.items()} == {k: 12 for k in ["RF", "LSTM", "ARIMAX", "Prophet"]}
    assert list(SEEDS) == list(range(42, 52))
    assert gap.winners(pd.Series([2.0, 1.0 + 5e-13, 1.0])) == 1
    for year in (2017, 2018, 2019):
        run = SimpleNamespace(s={"start": f"{year}-01-01", "end": f"{year}-12-31", "warm_up_days": 112})
        dates = [pd.date_range(a, z, freq=f"{n}D") for a, z, n in gap.periods(run)]
        assert len(dates[-1]) == 5 and dates[-1][0] == pd.Timestamp(year, 1, 1)
        if year == 2017:
            assert len(dates) == 1
        else:
            assert len(dates[0]) == 2 and dates[-1][0] - dates[0][0] == 112 * gap.DAY


def test_sequences_end_at_current_features_and_average_precedes_adjustment():
    np.testing.assert_array_equal(sequences(np.arange(3), 3), [[0, 0, 0], [0, 0, 1], [0, 1, 2]])
    a = pd.DataFrame([[0., 2., 5.]], columns=gap.Q)
    b = pd.DataFrame([[4., 7., 8.]], columns=gap.Q)
    np.testing.assert_array_equal(gap.mean_forecast([a, b]), [[2., 4.5, 6.5]])


@pytest.mark.parametrize("family,trial", [("RF", 0), ("RF", 6), ("LSTM", 0), ("LSTM", 6),
                                         ("Prophet", 1), ("ARIMAX", 0), ("SARIMAX", 4)])
def test_future_values_cannot_change_forecast(family, trial):
    if family in ("Prophet", "LSTM"):
        pytest.importorskip("prophet" if family == "Prophet" else "torch")
    rng = np.random.default_rng(43)
    dates = pd.date_range("2016-01-01", periods=210)
    y = pd.Series(rng.normal(50, 10, len(dates)), index=dates)
    weather = pd.DataFrame(rng.normal(size=(len(dates), 3)), index=dates, columns=[c[5:] for c in OUTSIDE[:3]])
    cfg = {"lags": [1, 2, 3, 7, 14, 28], "rolling_windows": [7, 28], "level_window": 90,
           "weekday_indicators": True, "holiday_indicators": True, "holiday_window_days": 14,
           "holidays": [{"name": "test", "start": "2016-03-04", "end": "2016-03-08"}]}
    origin, t = dates[-6], dates[-3]

    def make():
        frame = build_features(y, weather, cfg)
        if family == "SARIMAX":
            assert (convergence.ORDER, convergence.SEASON) == GRID["ARIMAX"][trial]
            return convergence.predict(frame, dates[[123]], origin)
        return predict(frame, dates[[123]], origin, family, GRID[family][trial])

    first, detail = make()
    y.loc[t:] *= 3
    weather.loc[t:] += 500
    changed, other = make()
    pd.testing.assert_frame_equal(first.loc[:t], changed.loc[:t], check_exact=True)
    assert detail == other
    assert (first.to_numpy() >= 0).all() and (np.diff(first, axis=1) >= 0).all()


def test_primary_pair_is_only_selected_ensemble_against_c_in_2019():
    rows = [(pd.Timestamp(year, 1, 1), name, float(name == "C"))
            for year in (2018, 2019) for name in [*gap.REFS, "LSTM-direct", "LSTM-deviation"]]
    pairs = list(gap.pairs(pd.DataFrame(rows, columns=["date", "policy", "pinball"]),
                           ["LSTM-direct", "LSTM-deviation"], "LSTM-deviation"))
    assert len(pairs) == 16
    assert [(start, name, ref, delta.iloc[0]) for _, start, name, ref, delta, main in pairs if main] == [
        ("2019-01-01", "LSTM-deviation", "C", 1.)]


def test_selection_keeps_both_targets_but_chooses_one_family_winner(monkeypatch):
    days = pd.date_range("2017-01-01", periods=365)
    run = SimpleNamespace(frame=pd.DataFrame({"y": 0.}, index=days))

    def synthetic(workers, run, grid):
        return {(family, i): [pd.DataFrame(float(abs(i-8)), index=days, columns=gap.Q)]
                for family, i in grid}, None

    monkeypatch.setattr(gap, "bundle", synthetic)
    monkeypatch.setattr(gap, "save", lambda *_: None)
    retained, _ = gap.tune(None, run)
    assert len(retained) == 6
    assert retained[retained.selected].trial.tolist() == [8] * 4
    assert retained[~retained.selected].trial.tolist() == [5, 5]
