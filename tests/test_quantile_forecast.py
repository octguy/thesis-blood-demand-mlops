"""Test cho dự báo trung vị + khoảng dự báo của vòng lặp vận hành, và việc bỏ ngày được điền khỏi tập train."""

import numpy as np
import pandas as pd
import pytest

from bloodcast.backtest import rolling_origin
from bloodcast.models import (
    QuantileSetModel,
    make_model,
    model_quantile,
    quantile_member_specs,
    quantile_model_spec,
)
from bloodcast.ops.scoring import QuantileScore


class _Const:
    def __init__(self, v):
        self.v = v

    def fit(self, train):
        return self

    def predict(self, frame):
        return np.full(len(frame), self.v, dtype=float)


def test_quantile_set_sorts_crossed_quantiles():
    m = QuantileSetModel(
        "t", [0.1, 0.5, 0.9], [_Const(5.0), _Const(3.0), _Const(9.0)]
    )  # 0,1 > 0,5: bị ngược
    out = m.predict(pd.DataFrame(index=range(2)))
    assert out.tolist() == [[3.0, 5.0, 9.0]] * 2


def test_member_specs_need_a_quantile_model():
    gb = quantile_member_specs(
        {"kind": "gradient_boosting", "params": {"max_iter": 5}}, [0.1, 0.9]
    )
    assert [s["params"]["quantile"] for s in gb] == [0.1, 0.9] and gb[0]["params"][
        "loss"
    ] == "quantile"
    rq = quantile_member_specs(
        {"kind": "residual_quantile", "base": "moving_average_7"}, [0.5]
    )
    assert rq[0]["quantile"] == 0.5
    with pytest.raises(ValueError, match="phân vị"):
        quantile_member_specs({"kind": "ets"}, [0.5])
    spec = {
        "name": "x",
        "kind": "quantile_set",
        "quantiles": [0.1, 0.5, 0.9],
        "model": {"kind": "residual_quantile", "base": "naive"},
    }
    assert isinstance(make_model(spec), QuantileSetModel)


def test_mean_pinball_score_by_hand():
    actual = pd.Series([10.0], index=pd.DatetimeIndex(["2019-01-01"]))
    s = QuantileScore(actual, [0.1, 0.5, 0.9])
    # y = 10, dự báo [8, 11, 14]: 0,1·2 = 0,2 ; 0,5·1 = 0,5 ; 0,1·4 = 0,4 → TB 0,3667
    assert s.day([8, 11, 14], "2019-01-01") == pytest.approx((0.2 + 0.5 + 0.4) / 3)
    assert s.period(pd.DataFrame([[8, 11, 14]], index=actual.index)) == pytest.approx(
        (0.2 + 0.5 + 0.4) / 3
    )
    assert s.covered(8, 14, "2019-01-01") == 1 and s.covered(11, 14, "2019-01-01") == 0


def test_imputed_days_are_not_training_labels():
    idx = pd.date_range("2020-01-01", periods=40, freq="D")
    frame = pd.DataFrame(
        {"y": np.full(40, 10.0), "roll_mean_7": np.full(40, 10.0)}, index=idx
    )
    frame.loc["2020-01-15", "y"] = 100.0  # giá trị điền (không phải quan sát)
    spec = {
        "name": "max_residual",
        "kind": "residual_quantile",
        "base": "moving_average_7",
        "quantile": 1.0,
    }
    with_fill = rolling_origin(frame, spec, "2020-02-01", 30)
    without = rolling_origin(
        frame, spec, "2020-02-01", 30, exclude_train={pd.Timestamp("2020-01-15")}
    )
    assert with_fill["y_pred"].iloc[0] == 100.0  # học theo giá trị điền
    assert without["y_pred"].iloc[0] == 10.0


@pytest.mark.parametrize("q, column", [(0.1, 0), (0.5, 1), (0.9, 2)])
def test_one_ridge_quantile_equals_that_column_of_the_production_model(q, column):
    """The backtest scores each quantile as a model of its own; it must be the model Production trains."""
    days = pd.date_range("2018-01-01", periods=120)
    rng = np.random.default_rng(3)
    frame = pd.DataFrame({"x": rng.normal(size=120)}, index=days)
    frame["y"] = 20 + 3 * frame.x + rng.normal(size=120)
    base = {"kind": "ridge_resq", "columns": ["x"], "lookback_days": 60}
    whole = make_model({**base, "name": "all", "quantiles": [0.1, 0.5, 0.9]}).fit(frame[:100]).predict(frame[100:])
    spec = {**base, "name": "one", "quantile": q}
    one = make_model(spec).fit(frame[:100]).predict(frame[100:])
    assert one.shape == (20,) and np.array_equal(one, whole[:, column])
    assert model_quantile(spec) == q
    assert len(rolling_origin(frame, spec, "2018-04-11", 10)) == 20


def test_lookback_days_none_uses_all_training_residuals():
    idx = pd.date_range("2020-01-01", periods=100)
    # First 50 days have residual -10, last 50 days have residual +10
    y = np.concatenate([np.full(50, 40.0), np.full(50, 60.0)])
    frame = pd.DataFrame({"y": y, "roll_mean_7": np.full(100, 50.0), "x": np.zeros(100)}, index=idx)
    recent = make_model(quantile_model_spec({"kind": "residual_quantile", "base": "moving_average_7", "lookback_days": 50}, [0.5])).fit(frame)
    all_hist = make_model(quantile_model_spec({"kind": "residual_quantile", "base": "moving_average_7", "lookback_days": None}, [0.5])).fit(frame)
    assert recent.predict(frame.iloc[:1])[0, 0] == pytest.approx(60.0)
    assert all_hist.predict(frame.iloc[:1])[0, 0] == pytest.approx(50.0)

    lin_recent = make_model(quantile_model_spec({"kind": "ridge_resq", "columns": ["x"], "lookback_days": 50, "params": {"n_alphas": 1, "alpha_min": 1.0, "alpha_max": 1.0, "cv_splits": 2}}, [0.5])).fit(frame)
    lin_all = make_model(quantile_model_spec({"kind": "ridge_resq", "columns": ["x"], "lookback_days": None, "params": {"n_alphas": 1, "alpha_min": 1.0, "alpha_max": 1.0, "cv_splits": 2}}, [0.5])).fit(frame)
    assert lin_recent.predict(frame.iloc[:1])[0, 0] == pytest.approx(60.0)
    assert lin_all.predict(frame.iloc[:1])[0, 0] == pytest.approx(50.0)


@pytest.mark.parametrize("kind", ["ridge_resq", "quantile_regression", "gradient_boosting", "lightgbm", "xgboost"])
def test_anchored_model_extrapolates_level_shifts_and_preserves_negative_deviations(kind):
    """When demand rises +100 above everything seen in training, an anchored model must shift predictions by +100."""
    rng = np.random.default_rng(11)
    n = 120
    idx = pd.date_range("2024-01-01", periods=n)
    level = np.full(n, 50.0)
    dev = rng.normal(0.0, 5.0, size=n)
    # y fluctuates both below and above level (so y - level is frequently negative)
    y = level + 0.6 * dev + rng.normal(0.0, 2.0, size=n)
    train = pd.DataFrame({"y": y, "level_90": level, "dev_lag_1": dev}, index=idx)

    params = {"n_alphas": 1, "alpha_min": 1.0, "alpha_max": 1.0, "cv_splits": 2} if kind == "ridge_resq" else (
        {"max_iter": 30, "random_state": 0} if kind == "gradient_boosting" else (
            {"n_estimators": 30, "random_state": 0} if kind in ("lightgbm", "xgboost") else {"alpha": 0.01}
        )
    )
    spec = quantile_model_spec(
        {"kind": kind, "columns": ["dev_lag_1"], "target_anchor": "level_90", "lookback_days": None, "params": params},
        [0.1, 0.5, 0.9],
    )
    model = make_model(spec).fit(train)
    assert model.required_columns == ["level_90", "dev_lag_1"]

    test_low = pd.DataFrame({"level_90": [50.0, 50.0], "dev_lag_1": [-10.0, 10.0]})
    test_high = pd.DataFrame({"level_90": [150.0, 150.0], "dev_lag_1": [-10.0, 10.0]})
    p_low = model.predict(test_low)
    p_high = model.predict(test_high)
    # Exact shift-equivariance: predictions shift by +100 even for tree models!
    np.testing.assert_allclose(p_high, p_low + 100.0, atol=1e-5)
    # Negative deviations are preserved (q10 sits well below level_90=50)
    assert p_low[0, 0] < 46.0
    assert (p_low[:, 0] <= p_low[:, 1]).all() and (p_low[:, 1] <= p_low[:, 2]).all()
