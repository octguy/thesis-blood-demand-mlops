"""Test cho model thống kê ETS / ARIMA (StatsModel)."""

import numpy as np
import pandas as pd
import pytest

from bloodcast.models import StatsModel, make_model, model_quantile

WEEKLY = np.array([10.0, 12.0, 14.0, 13.0, 11.0, 6.0, 5.0])


def _frame(n=210, noise=0.3, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2020-01-01", periods=n, freq="D")
    y = np.tile(WEEKLY, n // 7 + 1)[:n] + rng.normal(0, noise, n)
    return pd.DataFrame({"y": y}, index=idx)


@pytest.mark.parametrize("kind", ["ets", "arima"])
def test_make_model_builds_point_forecaster(kind):
    spec = {"name": f"{kind}_test", "kind": kind, "params": {"season_length": 7}}
    assert isinstance(make_model(spec), StatsModel)
    assert model_quantile(spec) is None


@pytest.mark.parametrize("kind", ["ets", "arima"])
def test_no_leakage_prediction_ignores_today_and_future(kind):
    # Dự báo ngày t chỉ được dùng y đến ngày t-1: đổi y từ ngày t trở đi không làm đổi dự báo ngày t
    frame = _frame()
    train, test = frame.iloc[:180], frame.iloc[180:]
    model = StatsModel("m", kind, {"season_length": 7}).fit(train)
    base = model.predict(test)

    t = 10
    changed = test.copy()
    changed.iloc[t:, 0] = changed.iloc[t:, 0] * 50
    again = model.predict(changed)
    np.testing.assert_allclose(again[: t + 1], base[: t + 1])
    assert not np.allclose(
        again[t + 1 :], base[t + 1 :]
    )  # các ngày sau thì có dùng y(t)


def test_ets_learns_weekly_pattern():
    frame = _frame()
    train, test = frame.iloc[:180], frame.iloc[180:]
    pred = StatsModel("ets", "ets", {"season_length": 7}).fit(train).predict(test)
    mae = np.mean(np.abs(pred - test["y"].to_numpy()))
    assert mae < 1.0  # nhiễu có độ lệch chuẩn 0,3; naive (hôm qua) sai khoảng 2,6


def test_predict_rejects_dates_inside_train():
    frame = _frame()
    model = StatsModel("ets", "ets", {"season_length": 7}).fit(frame.iloc[:180])
    with pytest.raises(ValueError):
        model.predict(frame.iloc[170:190])


@pytest.mark.parametrize("kind", ["ets", "arima"])
def test_rows_with_empty_y(kind):
    # build_features giữ lại dòng có y rỗng (ngày cần dự báo, chưa biết y)
    frame = _frame()
    train, test = frame.iloc[:180], frame.iloc[180:190]
    spec = {"season_length": 7}
    model = StatsModel("m", kind, spec).fit(train)
    base = model.predict(test)

    # 1. Dòng cuối chưa biết y: dự báo giống hệt khi đã biết y (dự báo không dùng y của chính ngày đó)
    one = test.copy()
    one.iloc[-1, 0] = np.nan
    np.testing.assert_allclose(model.predict(one), base)

    # 2. Hai dòng cuối chưa biết y: vẫn ra số hữu hạn, các dòng trước không đổi
    two = test.copy()
    two.iloc[-2:, 0] = np.nan
    pred = model.predict(two)
    assert np.isfinite(pred).all()
    np.testing.assert_allclose(pred[:-1], base[:-1])

    # 3. y rỗng ở cuối tập train: bỏ dòng đó, kết quả giống hệt train không có nó
    tail = frame.iloc[:181].copy()
    tail.iloc[-1, 0] = np.nan
    np.testing.assert_allclose(
        StatsModel("m", kind, spec).fit(tail).predict(test), base
    )

    # Bỏ dòng cuối rồi dự báo từ ngày sau nó thì hở 1 ngày, lệch thứ trong tuần: phải báo lỗi
    with pytest.raises(ValueError, match="hở"):
        StatsModel("m", kind, spec).fit(tail).predict(frame.iloc[181:190])

    # 4. y rỗng ở GIỮA tập train làm lệch chu kỳ tuần: phải báo lỗi rõ ràng
    hole = train.copy()
    hole.iloc[90, 0] = np.nan
    with pytest.raises(ValueError, match="rỗng"):
        StatsModel("m", kind, spec).fit(hole)
