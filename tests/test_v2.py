"""Test cho các phần thêm ở v2: feature ngày lễ, dự báo phân vị, critical ratio."""
import numpy as np
import pandas as pd
import pytest

from bloodcast.evaluate import critical_ratio, quantile_metrics
from bloodcast.features import build_features, holiday_features
from bloodcast.models import ResidualQuantileModel, make_model, model_quantile

HOLIDAYS = [{"name": "tet", "start": "2020-01-24", "end": "2020-01-30"}]


def test_holiday_features_inside_before_after():
    idx = pd.date_range("2020-01-20", "2020-02-03")
    f = holiday_features(idx, HOLIDAYS, window=14)
    assert f.loc["2020-01-25", "in_holiday"] == 1
    assert f.loc["2020-01-23", "in_holiday"] == 0
    assert f.loc["2020-01-20", "days_to_holiday"] == 4
    assert f.loc["2020-02-02", "days_after_holiday"] == 3
    assert f.loc["2020-01-25", "in_holiday_tet"] == 1


def test_holiday_features_only_depend_on_calendar():
    # Lịch lễ biết trước: feature của ngày t không phụ thuộc giá trị y
    idx = pd.date_range("2020-01-01", periods=60)
    cfg = {"lags": [1, 7], "rolling_windows": [7], "holidays": HOLIDAYS}
    a = build_features(pd.Series(np.arange(60.0), index=idx), None, cfg)
    b = build_features(pd.Series(np.arange(60.0) * 3, index=idx), None, cfg)
    cols = [c for c in a.columns if "holiday" in c]
    pd.testing.assert_frame_equal(a[cols], b[cols])


def test_critical_ratio():
    assert critical_ratio(500, 200) == pytest.approx(500 / 700)


def test_quantile_metrics_coverage():
    y = np.array([1.0, 2.0, 3.0, 4.0])
    res = quantile_metrics(y, np.array([2.0, 2.0, 2.0, 2.0]), 0.5)
    assert res["coverage"] == 0.5


def test_residual_quantile_adds_offset():
    idx = pd.date_range("2020-01-01", periods=100)
    frame = pd.DataFrame({"y": np.full(100, 10.0), "roll_mean_7": np.full(100, 8.0)}, index=idx)
    m = ResidualQuantileModel("ma_q", "moving_average_7", 0.9).fit(frame)
    assert np.allclose(m.predict(frame), 10.0)   # 8 + phân vị 90% của sai số (luôn bằng 2)


def test_model_quantile_detection():
    assert model_quantile({"name": "naive"}) is None
    spec = {"name": "gbq", "kind": "gradient_boosting", "params": {"loss": "quantile", "quantile": 0.8}}
    assert model_quantile(spec) == 0.8
    assert make_model(spec).model.quantile == 0.8
