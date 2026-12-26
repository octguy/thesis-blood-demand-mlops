"""tools/run_private_policy.py: what it takes from the public study and what it may choose. Made-up numbers only."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))

import run_private_policy as tool  # noqa: E402

PRIVATE = {"policy": "C", "choose_starting_model": True, "start": "2025-11-01", "end": "2025-12-31", "untouched_from": None, "source": {}, "target_series": "RBC_ALL",
           "holidays_file": "configs/holidays_vn.yaml", "output": "x"}


def test_the_period_may_not_reach_the_days_kept_untouched():
    with pytest.raises(SystemExit, match="kept untouched"):
        tool.settings({**PRIVATE, "untouched_from": "2025-12-31"})
    with pytest.raises(SystemExit, match="missing"):
        tool.settings({k: v for k, v in PRIVATE.items() if k != "policy"})


def table(path, after):
    """A weekly pattern up to 30 September, a missing October, and `after` from 1 November on."""
    days = pd.date_range("2025-01-01", "2025-12-31")
    y = pd.Series(20 + 10 * (days.day_of_week < 5) + np.random.default_rng(1).integers(0, 3, len(days)), days)
    y[y.index >= "2025-11-01"] = after
    y = y[y.index.month != 10]
    pd.DataFrame({"date": y.index.strftime("%Y-%m-%d"), "red": y.to_numpy()}).to_csv(path, index=False)


def test_dev_uses_the_known_days_before_operation_and_nothing_after(tmp_path):
    spec = lambda base: {"name": base, "kind": "quantile_set", "model": {"kind": "residual_quantile", "base": base, "lookback_days": None}, "quantiles": [0.1, 0.5, 0.9]}  # noqa: E731
    s = {"start": "2025-11-01", "warm_up_days": 112, "cadence_days": 90, "quantiles": [0.1, 0.5, 0.9], "target_series": "RBC_ALL",
         "holidays_file": str(tool.study.ROOT / "configs/holidays_vn.yaml"), "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": []},
         "specs": {"average": spec("moving_average_7"), "weekly": spec("seasonal_naive")},
         "source": {"name": "hospital_daily", "path": str(tmp_path / "t.csv"), "start_date": "2025-01-01", "series": "RBC_ALL", "column": "red"}}
    table(tmp_path / "t.csv", 25)
    found = tool.score_on_dev(s)
    assert found["model"].tolist() == ["weekly", "average"]  # the pattern is weekly
    assert set(found["days"]) == {81} and str(found["first"].iloc[0]) == "2025-07-12" and str(found["last"].iloc[0]) == "2025-09-30"
    table(tmp_path / "t.csv", 900)
    pd.testing.assert_frame_equal(found, tool.score_on_dev(s))
