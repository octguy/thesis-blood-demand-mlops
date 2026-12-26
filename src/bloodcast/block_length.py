"""Block length for the block bootstrap, read from the data themselves.

Politis and White (2004), "Automatic block-length selection for the dependent bootstrap", for the circular bootstrap. The
study itself uses the moving-block bootstrap (overlapping blocks, the end not joined to the beginning); the paper (p. 61)
says that the circular block size serves it too. The correction of Patton, Politis and White (2009) changes only the constant
of the stationary bootstrap, so the circular formula below is the one of 2004:

    b = (2 G^2 / D)^(1/3) n^(1/3),   G = sum of |k| R(k),   D = 4/3 g(0)^2,   g(0) = sum of R(k)

with R(k) the autocovariances, weighted by a flat-top window whose width follows from the first run of autocorrelations that
are not significant. The numbers in this file belong to that method and are not settings of this study. The formula gives
Table 1 of the 2009 paper. The width of the window is twice the first lag of the insignificant run, as in the published
packages np (R) and arch (Python); the literal text of the 2004 paper gives one lag less. That lag and rounding up to whole
days are also what gives Table 3 of the 2009 paper; tests/test_block_length.py checks both tables.
"""

from __future__ import annotations

import numpy as np

from .policy import ROUNDING


def optimal_block(autocovariance, weights, n: int) -> float:
    """The formula above for R(0), R(1), ... and their weights."""
    r, w = np.asarray(autocovariance, dtype=float), np.asarray(weights, dtype=float)
    k, both_sides = np.arange(len(r)), np.where(np.arange(len(r)) == 0, 1, 2)
    slope, spectrum = (both_sides * w * k * r).sum(), (both_sides * w * r).sum()
    return float((2 * slope**2 / (4 / 3 * spectrum**2)) ** (1 / 3) * n ** (1 / 3)) if spectrum else np.inf


def estimated_block(values) -> float:
    """The estimate before it is rounded to whole days."""
    x = np.asarray(values, dtype=float)
    n = len(x)
    x = x - x.mean()
    run = max(5, int(np.ceil(np.sqrt(np.log10(n)))))  # this many lags in a row must be insignificant
    widest = min(int(np.ceil(np.sqrt(n))) + run, n - 1)
    r = np.array([x[k:] @ x[: n - k] for k in range(widest + 1)]) / n
    if r[0] <= ROUNDING**2 * np.square(np.asarray(values, dtype=float)).mean():
        return 1.0  # constant apart from rounding (r[0] is a square, so ROUNDING is squared too): nothing to keep together
    small = np.abs(r / r[0]) < 2 * np.sqrt(np.log10(n) / n)
    first = next((m for m in range(1, widest - run + 2) if small[m : m + run].all()), None)
    if first is None:
        first = int(np.flatnonzero(~small)[-1])  # no such run: the last lag that is significant
    width = min(2 * max(first, 1), widest)
    share = np.arange(width + 1) / width
    flat_top = np.where(share <= 0.5, 1.0, 2 * (1 - share))
    return min(optimal_block(r[: width + 1], flat_top, n), np.ceil(min(3 * np.sqrt(n), n / 3)))


def automatic_block(values) -> int:
    """Whole days, rounded up, at least 1."""
    return max(1, int(np.ceil(estimated_block(values))))
