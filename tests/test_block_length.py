"""The automatic block length against the published answers for AR(1) series (Patton, Politis and White 2009)."""

import numpy as np
import pytest
from scipy.signal import lfilter

from bloodcast.block_length import automatic_block, optimal_block

# rho, days, Table 1: best circular block, Table 3: mean of estimated / best over 1,000 series
PUBLISHED = [(0.7, 200, 13.12, 0.896), (0.7, 800, 20.83, 0.951), (0.1, 200, 2.31, 1.142), (0.1, 800, 3.66, 1.022), (-0.4, 200, 6.48, 1.135), (-0.4, 800, 10.23, 1.128)]


def series(rho, days, seed):
    return lfilter([1], [1, -rho], np.random.default_rng([seed, days]).normal(size=days + 200))[200:]  # the start is forgotten


@pytest.mark.parametrize("rho, days, best, _", PUBLISHED)
def test_formula_gives_the_published_best_length(rho, days, best, _):
    k = np.arange(200)
    assert optimal_block(np.sign(rho) ** k * abs(rho) ** k, np.ones(200), days) == pytest.approx(best, rel=0.006)


@pytest.mark.parametrize("rho, days, best, ratio", PUBLISHED)
def test_estimate_is_as_close_to_it_as_published(rho, days, best, ratio):
    made = np.mean([automatic_block(series(rho, days, seed)) for seed in range(1000)]) / best
    assert made == pytest.approx(ratio, abs=0.08 if days == 200 else 0.03)  # the short series vary more


def test_scale_and_level_do_not_matter_and_a_constant_has_no_length():
    x = series(0.7, 400, 1)
    assert automatic_block(x) == automatic_block(1000 + 5 * x) > automatic_block(series(0.0, 400, 1)) >= 1
    assert automatic_block(np.zeros(365)) == automatic_block(np.full(365, 0.1) + 0.2) == automatic_block(np.resize([0.3, 0.1 + 0.2], 365)) == 1
    assert automatic_block(1 + 1e-10 * x) == automatic_block(x)  # small, but far more than rounding
