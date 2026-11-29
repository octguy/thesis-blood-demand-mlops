"""Kiểm tra feature không dùng thông tin tương lai (chống data leakage)."""
import numpy as np
import pandas as pd

from bloodcast.features import build_features

CFG = {"lags": [1, 7, 14], "rolling_windows": [7], "exogenous": ["temp"], "same_day_exogenous": False}


def _series(n=60):
    idx = pd.date_range("2020-01-01", periods=n, freq="D")
    return pd.Series(np.arange(n, dtype=float), index=idx)


def test_lags_use_only_past_values():
    y = _series()
    f = build_features(y, None, CFG)
    for t in f.index:
        assert f.loc[t, "lag_1"] == y[t - pd.Timedelta(days=1)]
        assert f.loc[t, "lag_7"] == y[t - pd.Timedelta(days=7)]


def test_rolling_excludes_current_day():
    y = _series()
    f = build_features(y, None, CFG)
    t = f.index[0]
    window = y[t - pd.Timedelta(days=7): t - pd.Timedelta(days=1)]
    assert f.loc[t, "roll_mean_7"] == window.mean()


def test_changing_today_does_not_change_todays_features():
    y = _series()
    t = y.index[40]
    before = build_features(y, None, CFG).loc[t].drop("y")
    y2 = y.copy()
    y2[t] = 9999
    after = build_features(y2, None, CFG).loc[t].drop("y")
    pd.testing.assert_series_equal(before, after)


def test_exogenous_is_lagged_by_default():
    y = _series()
    exog = pd.DataFrame({"temp": np.arange(len(y), dtype=float) * 10}, index=y.index)
    f = build_features(y, exog, CFG)
    t = f.index[0]
    assert f.loc[t, "exog_temp"] == exog.loc[t - pd.Timedelta(days=1), "temp"]
