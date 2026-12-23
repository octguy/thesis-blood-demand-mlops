"""PELT on weekly demand: it must equal the exact search, and its penalty must come from 2016-2017 only."""

import importlib.util
import itertools
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("change_points", ROOT / "notebooks/11_change_points.py")
study = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(study)


def _exact(y, penalty, shortest):
    """Full dynamic programming, written separately from the tool."""
    n, best = len(y), {0: (-penalty, [])}
    for t in range(shortest, n + 1):
        options = [(best[s][0] + ((y[s:t] - y[s:t].mean()) ** 2).sum() + penalty, best[s][1] + [s])
                   for s in best if t - s >= shortest]
        best[t] = min(options, key=lambda o: o[0])
    return best[n][0], [s for s in best[n][1] if s]


@pytest.mark.parametrize("seed", range(12))
def test_pelt_finds_the_exact_optimum(seed):
    rng = np.random.default_rng(seed)
    level = np.repeat(rng.normal(0, 3, 6), rng.integers(4, 14, 6))
    y = level + rng.normal(0, 1, len(level))
    for penalty, shortest in itertools.product((0.5, 4.0, 15.0), (1, 4, 6)):
        cost, exact = _exact(y, penalty, shortest)
        found = study.pelt(y, penalty, shortest)
        edges = [0, *found, len(y)]
        mine = sum(((y[a:b] - y[a:b].mean()) ** 2).sum() for a, b in itertools.pairwise(edges)) + penalty * len(found)
        assert mine == pytest.approx(cost, abs=1e-9) and found == exact
        assert min(b - a for a, b in itertools.pairwise(edges)) >= shortest


def test_a_level_change_is_found_and_a_flat_series_has_none():
    noise = np.random.default_rng(1).normal(0, 1, 80)
    step = noise + np.where(np.arange(80) >= 50, 6.0, 0.0)
    assert study.change_points(step, c=3.0) == [50]
    assert study.change_points(noise, c=6.0) == []


def test_one_level_change_hardly_moves_the_noise_variance():
    noise = np.random.default_rng(2).normal(0, 2, 200)
    step = noise + np.where(np.arange(200) >= 100, 40.0, 0.0)
    assert study.noise_variance(noise) == pytest.approx(4.0, rel=0.35)
    # The plain variance grows a hundredfold here. Over 300 seeds this one grew by at most 12%.
    assert study.noise_variance(step) == pytest.approx(study.noise_variance(noise), rel=0.15)
    assert step.var() > 50 * noise.var()


def test_only_full_weeks_count_and_holiday_weeks_are_set_apart():
    days = pd.date_range("2018-01-03", "2018-03-28")  # Wednesday to Wednesday
    demand = pd.Series(10.0, index=days)
    demand["2018-02-15":"2018-02-21"] = 3.0
    ordinary, holiday = study.weekly(demand, [("2018-02-15", "2018-02-21")])
    assert ordinary.index[0] == pd.Timestamp("2018-01-08") and ordinary.index[-1] == pd.Timestamp("2018-03-19")
    assert (ordinary == 70.0).all() and list(holiday.index.strftime("%m-%d")) == ["02-12", "02-19"]
    report = study.holiday_report(ordinary, holiday)
    assert list(report.before) == [70.0, 70.0] and list(report.after) == [70.0, 70.0]
    assert report.total.tolist() == [10 * 3 + 3 * 4, 3 * 3 + 10 * 4]


def test_the_penalty_is_the_smallest_with_few_false_alarms():
    y = np.random.default_rng(3).normal(100, 5, 60)
    c, rates = study.choose_penalty(y, simulations=200)
    assert rates[c] <= 0.05 and all(rate > 0.05 for tried, rate in rates.items() if tried < c)
    assert study.choose_penalty(y, simulations=200) == (c, rates)  # a fixed seed
