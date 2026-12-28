"""Transfer probe must issue the same forecast before it sees a changed label."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_bike_trial as bike  # noqa: E402


def test_bike_causal_forecasts_and_calibration():
    with pytest.raises(ValueError, match="SHA-256"):
        bike.demand(b"unexpected archive")
    days = pd.date_range("2011-11-01", periods=100)
    counts = pd.Series(np.arange(len(days)) % 13 + 30, index=days)
    cutoff = pd.Timestamp("2012-01-29")
    raw, served = bike.forecasts(bike.build_features(counts, None, {}), 28)
    counts.loc[cutoff:] += 200
    altered = bike.forecasts(bike.build_features(counts, None, {}), 28)
    np.testing.assert_array_equal(raw[:, 1], served[:, 1])
    n = len(counts.loc[bike.START:cutoff])
    for before, after in zip((raw, served), altered, strict=True):
        np.testing.assert_array_equal(before[:n], after[:n])
