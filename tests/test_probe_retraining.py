"""Synthetic controls for the exploratory probe. No study data required."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bloodcast.features import build_features
from bloodcast.models import quantile_model_spec

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import probe_retraining as probe


@pytest.mark.parametrize(("part", "change", "shift"), [
    ("shift", [[2, 2, 2], [2, 2, 2]], 2),
    ("conditional", [[2, 2, 2], [-2, -2, -2]], 0),
    ("spread", [[-2, 0, 2], [-2, 0, 2]], 0),
])
def test_only_changed_component_gets_credit(part, change, shift):
    fixed = np.array([[6., 10., 14.]] * 2)
    refit = fixed + change
    result = probe.decompose(fixed, refit, np.full(2, shift),
                             lambda p: probe.pinball_daily([16, 4], p, probe.Q))
    assert np.any(result["gain"])
    for name in probe.PARTS:
        np.testing.assert_allclose(result[name], result["gain"] if name == part else 0)


def test_matched_refit_excludes_gap_and_future():
    y = pd.Series(np.random.default_rng(1).integers(10, 40, 130), pd.date_range("2017-10-01", periods=130))
    spec = quantile_model_spec({"name": "qr", "kind": "quantile_regression", "params": {"alpha": 0.01},
                                "columns": ["dev_lag_1", "dev_roll_mean_7"], "target_anchor": "level_12"}, probe.Q)
    start, gap, future = y.index[100], y.index[103], y.index[120]
    frame = build_features(y, None, {"level_window": 12})

    def run(f):
        return probe.probe(f, [gap], spec, start, y.index[-1], cadence=10, warmup=20, window=7)

    result = run(frame)
    assert gap not in result.index and len(result) == 29
    # The raw first fit is shared, but each arm carries its own calibration history.
    np.testing.assert_allclose(result["gain"]["raw"].iloc[:9], 0, atol=1e-10)
    assert result["gain"]["served"].iloc[:9].abs().max() > 0
    assert result["gain"]["raw"].abs().max() > 0
    # Hold the causal features fixed and change only the imputed label.
    frame.loc[gap, "y"] = 500
    pd.testing.assert_frame_equal(result, run(frame))
    y.loc[future:] += 100
    changed = build_features(y, None, {"level_window": 12})
    pd.testing.assert_frame_equal(result.loc[:future].iloc[:-1], run(changed).loc[:future].iloc[:-1])
    old = probe.matched(frame, [gap], spec, start, future, 10)
    new = probe.matched(changed, [gap], spec, start, future, 10)
    for a, b in zip(old, new, strict=True):
        np.testing.assert_allclose(a, b)


def test_crossed_variants_only_change_anchor_and_lags():
    model = {"columns": ["dev_lag_1", "holiday", "dev_roll_mean_7"]}
    spec = {"model": model, "target_anchor": "level_90"}
    arms = probe.variants(spec)
    assert arms["lags_only"] == {"model": model}
    assert arms["target_only"] == {"model": {"columns": ["lag_1", "holiday", "roll_mean_7"]},
                                    "target_anchor": "level_90"}
    assert arms["direct"] == {"model": arms["target_only"]["model"]}
    assert arms["level"] == spec
