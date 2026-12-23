"""Kiểm tra feature không dùng thông tin tương lai (chống data leakage)."""

import numpy as np
import pandas as pd

from bloodcast.features import build_features

CFG = {
    "lags": [1, 7, 14],
    "rolling_windows": [7],
    "exogenous": ["temp"],
    "same_day_exogenous": False,
}


def _series(n=60):
    idx = pd.date_range("2020-01-01", periods=n, freq="D")
    return pd.Series(np.arange(n, dtype=float), index=idx)


def test_adjacent_holiday_windows_match_study_only_when_requested():
    cfg = {
        "holidays": [
            {"name": "a", "start": "2020-01-20", "end": "2020-01-21"},
            {"name": "b", "start": "2020-01-22", "end": "2020-01-23"},
        ],
        "holiday_indicators": True,
    }
    default = build_features(_series(), None, cfg)
    study = build_features(
        _series(), None, {**cfg, "allow_holiday_window_overlap": True}
    )
    for date, flag in [
        ("2020-01-21", "week_before_holiday"),
        ("2020-01-22", "week_after_holiday"),
    ]:
        assert default.loc[date, flag] == 0
        assert study.loc[date, flag] == 1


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
    window = y[t - pd.Timedelta(days=7) : t - pd.Timedelta(days=1)]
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


def test_optional_calendar_and_rolling_sum_features_are_opt_in_and_leak_free():
    y = _series(90)
    holidays = [{"name": "tet", "start": "2020-02-10", "end": "2020-02-16"}]  # Mon..Sun
    legacy = build_features(y, None, {**CFG, "holidays": holidays})
    assert "weekday_Saturday" not in legacy.columns
    assert "roll_sum_7" not in legacy.columns
    assert "holiday_x_weekday" not in legacy.columns

    extended = build_features(
        y,
        None,
        {
            **CFG,
            "holidays": holidays,
            "rolling_sums": [7],
            "weekday_indicators": True,
            "holiday_indicators": True,
        },
    )
    # 7-day rolling sum uses strictly past days T-7..T-1
    t = pd.Timestamp("2020-02-12")  # Wednesday inside holiday
    assert (
        extended.loc[t, "roll_sum_7"]
        == y[t - pd.Timedelta(days=7) : t - pd.Timedelta(days=1)].sum()
    )
    assert extended.loc[t, "weekday_Wednesday"] == 1
    assert extended.loc[t, "weekday_Sunday"] == 0
    assert extended.loc[t, "holiday"] == 1
    assert extended.loc[t, "holiday_x_weekday"] == 1
    # Holiday weekend: holiday=1, holiday_x_weekday=0
    sat = pd.Timestamp("2020-02-15")
    assert extended.loc[sat, "holiday"] == 1
    assert extended.loc[sat, "holiday_x_weekday"] == 0
    assert extended.loc[sat, "weekday_Saturday"] == 1
    # Adjacent weeks
    assert extended.loc[pd.Timestamp("2020-02-05"), "week_before_holiday"] == 1
    assert extended.loc[pd.Timestamp("2020-02-19"), "week_after_holiday"] == 1
    # Mutating today's y does not change today's extended features
    y2 = y.copy()
    y2[t] = 9999.0
    extended2 = build_features(
        y2,
        None,
        {
            **CFG,
            "holidays": holidays,
            "rolling_sums": [7],
            "weekday_indicators": True,
            "holiday_indicators": True,
        },
    )
    pd.testing.assert_series_equal(
        extended.loc[t].drop("y"), extended2.loc[t].drop("y")
    )
