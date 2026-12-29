"""Transfer probe must issue the same forecast before it sees a changed label."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_bike_trial as bike


@pytest.mark.parametrize("anchor", [None, "roll_mean_7"])
def test_bike_causal_forecasts_and_calibration(anchor):
    with pytest.raises(ValueError, match="SHA-256"):
        bike.demand(b"unexpected archive")
    days = pd.date_range("2011-11-01", periods=100)
    counts = pd.Series(np.arange(len(days)) % 13 + 30, index=days)
    cutoff = pd.Timestamp("2012-01-29")
    raw, served = bike.forecasts(
        bike.build_features(counts, None, {}), 28, anchor=anchor
    )
    counts.loc[cutoff:] += 200
    altered = bike.forecasts(bike.build_features(counts, None, {}), 28, anchor=anchor)
    np.testing.assert_array_equal(raw[:, 1], served[:, 1])
    n = len(counts.loc[bike.START : cutoff])
    for before, after in zip((raw, served), altered, strict=True):
        np.testing.assert_array_equal(before[:n], after[:n])


def test_point_comparison_uses_past_days_and_weights_each_day_equally(monkeypatch):
    days = pd.date_range("2011-12-01", "2012-04-01")
    counts = pd.Series(np.arange(len(days)), index=days)
    counts.iloc[-1] += 92

    def fixed_forecast(frame, every, *, anchor):
        return np.zeros((len(frame.loc[bike.START :]), 3)), None

    monkeypatch.setattr(bike, "forecasts", fixed_forecast)
    scores = bike.point_comparison(counts).set_index("method")
    assert list(scores.loc["naive"]) == [2, 1, 93]
    assert scores.loc["seasonal_naive", "mae"] == 8
    assert scores.loc["moving_average_7", "mae"] == 5
