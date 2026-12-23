"""The missing-day study: synthetic demand, one day removed at a time."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from test_daily import _fake_zenodo

from bloodcast.pipeline import _series_frame
from bloodcast.sources import SourceData

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("imputation", ROOT / "tools/imputation_sensitivity.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _series(n=60):
    return pd.Series(np.arange(n, dtype=float) ** 1.5, index=pd.date_range("2018-01-01", periods=n))


def test_each_rule_reads_only_the_days_it_names(tool):
    y, day = _series(), pd.Timestamp("2018-02-15")
    before = {k: y[day - pd.Timedelta(days=k)] for k in (1, 7, 14, 21, 28)}
    assert tool.RULES["same_weekday_last_week"](y, day) == before[7]
    assert tool.RULES["previous_day"](y, day) == before[1]
    assert tool.RULES["median_same_weekday_4_weeks"](y, day) == np.median([before[k] for k in (7, 14, 21, 28)])
    later = y.copy()
    later[day:] = -1  # neither the missing value nor the future may matter
    assert all(rule(later, day) == rule(y, day) for rule in tool.RULES.values())


def test_the_current_rule_is_the_one_the_pipeline_applies(tool):
    y, day = _series(), pd.Timestamp("2018-02-15")
    demand = y.drop(day).rename_axis("date").rename("y").reset_index().assign(series="s")
    filled, imputed = _series_frame(SourceData(demand=demand), "s")
    assert list(imputed) == [day] and filled[day] == tool.RULES[tool.CURRENT](y, day)


def test_the_study_stops_at_2018_and_measures_every_month(tool, tmp_path):
    _fake_zenodo(tmp_path / "fake.csv", start="2016-01-01", end="2019-06-30")
    pipe = yaml.safe_load((ROOT / "configs/public/zenodo_daily.yaml").read_text())
    pipe["source"]["path"] = str(tmp_path / "fake.csv")
    (tmp_path / "pipe.yaml").write_text(yaml.safe_dump(pipe))
    ops = yaml.safe_load((ROOT / "configs/public/ops_zenodo_dev2018.yaml").read_text())
    ops["pipeline_config"] = str(tmp_path / "pipe.yaml")
    (tmp_path / "ops.yaml").write_text(yaml.safe_dump(ops))
    seen = tool.study(tmp_path / "ops.yaml")
    assert len(seen) == 12 * 3 and set(seen.rule) == set(tool.RULES)
    assert list(seen.missing_day.unique()) == [f"2018-{m:02d}-01" for m in range(1, 13)]
    assert (seen.days == 28).all() and np.isfinite(seen[["pinball", "complete_pinball", "largest_forecast_change"]]).all().all()
    exact = seen[seen.filled == seen.actual]
    assert (exact.largest_forecast_change == 0).all()

    raw = pd.read_csv(tmp_path / "fake.csv")
    raw.loc[1096:, ["D1", "D2"]] = 0  # another 2019 changes nothing
    raw.to_csv(tmp_path / "fake.csv", index=False)
    pd.testing.assert_frame_equal(tool.study(tmp_path / "ops.yaml"), seen)


@pytest.mark.parametrize("worse_months, factor, clearly", [(8, 1.02, True), (7, 1.05, False), (12, 1.005, False)])
def test_clearly_worse_needs_both_conditions(tool, worse_months, factor, clearly):
    rows = []
    for m in range(12):
        current = 4 * factor * 12 / 12 if m < worse_months else 4 - 1e-6
        rows += [{"missing_day": m, "rule": tool.CURRENT, "pinball": current},
                 {"missing_day": m, "rule": "previous_day", "pinball": 4.0},
                 {"missing_day": m, "rule": "median_same_weekday_4_weeks", "pinball": 9.0}]
    verdict = tool.verdict(pd.DataFrame(rows)).set_index("alternative")
    assert bool(verdict.loc["previous_day", "current_clearly_worse"]) is clearly
    assert not verdict.loc["median_same_weekday_4_weeks", "current_clearly_worse"]
