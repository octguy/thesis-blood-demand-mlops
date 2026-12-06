import numpy as np
import pandas as pd
import pytest

from bloodcast.evaluate import order_cost
from bloodcast.sources import SourceData
from bloodcast.validate import DataValidationError, validate


def _data(dates, values, series="s"):
    return SourceData(demand=pd.DataFrame({"date": dates, "series": series, "y": values}))


def test_validation_passes_on_clean_data():
    dates = pd.date_range("2020-01-01", periods=10)
    checks = validate(_data(dates, np.arange(10.0)), ["s"])
    assert all(c.passed for c in checks if c.level == "ERROR")


def test_validation_stops_on_missing_day():
    dates = pd.date_range("2020-01-01", periods=10).delete(4)
    with pytest.raises(DataValidationError):
        validate(_data(dates, np.arange(9.0)), ["s"])


def test_validation_stops_on_negative_value():
    dates = pd.date_range("2020-01-01", periods=5)
    with pytest.raises(DataValidationError):
        validate(_data(dates, [1.0, 2.0, -1.0, 3.0, 4.0]), ["s"])


def test_order_cost_matches_paper_rule():
    # emergency=2, regular=10 → total 12
    em, rg = np.array([2.0, 2.0, 2.0]), np.array([10.0, 10.0, 10.0])
    res = order_cost(np.array([1.0, 8.0, 15.0]), em, rg, 1000, 500, 200)
    # day1: 1000*(2-1)=1000; day2: 500*(12-8)=2000; day3: 200*(15-12)=600
    assert res["cost_total"] == 3600
    assert res["days_short_emergency"] == 1
    assert res["days_short_any"] == 2


def test_wape_is_share_of_units_missed():
    from bloodcast.evaluate import accuracy_metrics
    m = accuracy_metrics(np.array([10.0, 0.0, 30.0]), np.array([12.0, 1.0, 27.0]), mase_scale=1.0)
    assert m["wape"] == pytest.approx((2 + 1 + 3) / 40)


def test_interval_metrics():
    from bloodcast.evaluate import interval_metrics
    y = np.array([5.0, 10.0, 20.0, 1.0])
    m = interval_metrics(y, lower=np.array([4.0, 8.0, 12.0, 2.0]), upper=np.array([6.0, 12.0, 18.0, 4.0]), nominal=0.8)
    assert m["coverage"] == 0.5 and m["width"] == pytest.approx(3.5) and m["crossed"] == 0
    # Winkler: độ rộng + (2/0,2) × phần nằm ngoài: ngày 3 vượt 2, ngày 4 thấp hơn 1
    assert m["interval_score"] == pytest.approx(3.5 + 10 * (2 + 1) / 4)
    assert interval_metrics(y, y + 1, y - 1, 0.8)["crossed"] == 4
