"""Two things that make a score mean something: the same score for a simple method, and how certain a difference is.

The simple method is the 7-day average with the quantiles of its own past errors around it. It is worked out every night and
only compared: nothing here takes part in a forecast or a decision.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..evaluate import contiguous_block_indices, pinball_daily

NAME, DAYS, PAST = "7-day average", 7, 365
# As in the studies (bootstrap of configs/public/method_review.yaml): blocks of 14 nights, 10 000 draws, a fixed seed, 95 %.
BLOCK, DRAWS, SEED, OUTSIDE = 14, 10_000, 42, 0.025
CLEARLY = {"better": "clearly better", "worse": "clearly worse", "open": "not certain"}


def forecasts(total: pd.Series, imputed, days, quantiles) -> pd.DataFrame:
    """[low, middle, high] for each day, from the days before it. A filled day counts in the average, not in the errors."""
    if total.empty:
        return pd.DataFrame.from_dict({day: [np.nan] * len(quantiles) for day in days}, orient="index", columns=list(quantiles), dtype=float)
    average = total.rolling(DAYS, min_periods=DAYS).mean().shift(1)
    average.loc[total.index[-1] + pd.Timedelta(days=1)] = total.iloc[-DAYS:].mean()  # the day after the last number
    errors = (total - average.reindex(total.index)).drop(index=[d for d in imputed if d in total.index]).dropna()
    rows = {}
    for day in days:
        past = errors[errors.index < day].iloc[-PAST:]
        rows[day] = np.maximum(average.get(day, np.nan) + np.quantile(past, quantiles), 0) if len(past) else [np.nan] * len(quantiles)
    return pd.DataFrame.from_dict(rows, orient="index", columns=list(quantiles), dtype=float)


def score(ctx, days) -> float | None:
    """Its mean pinball loss on these days."""
    try:
        made = forecasts(ctx.total, ctx.imputed, list(days), ctx.quantiles)
        loss = float(np.mean(pinball_daily(ctx.total.reindex(made.index).to_numpy(float), made.to_numpy(), np.asarray(ctx.quantiles))))
    except (ValueError, KeyError, IndexError):  # too few days before the first one
        return None
    return loss if np.isfinite(loss) else None


def certainty(days, candidate, active) -> dict:
    """The mean difference in loss (candidate minus the version in service) with its interval, from blocks of nights that
    follow each other. Fewer than two blocks give no interval: that is said, and the difference counts as not certain."""
    gap = pd.Series(np.asarray(candidate, float) - np.asarray(active, float), index=pd.DatetimeIndex(days))
    found = {"mean": float(gap.mean()), "low": None, "high": None, "nights": len(gap), "verdict": CLEARLY["open"]}
    longest = int(gap.groupby((gap.index.to_series().diff() != pd.Timedelta(days=1)).cumsum().to_numpy()).size().max()) if len(gap) else 0
    if len(gap) < 2 * BLOCK or longest < BLOCK:
        return found
    draws = contiguous_block_indices(gap.index, BLOCK, DRAWS, np.random.default_rng(SEED))
    low, high = (float(v) for v in np.quantile(gap.to_numpy()[draws].mean(axis=1), [OUTSIDE, 1 - OUTSIDE]))
    return {**found, "low": low, "high": high, "verdict": CLEARLY["better" if high < 0 else "worse" if low > 0 else "open"]}


def said(found: dict | None, base: float | None) -> str:
    """The interval in percent of the same loss as the difference beside it (`base`: that of the version in service)."""
    if not found:
        return ""
    if found["low"] is None or not base:
        return f"{found['nights']} nights are too few for an interval: {found['verdict']}"
    low, high = (f"{100 * found[k] / base:+.1f} %".replace("-", "−") for k in ("low", "high"))
    return f"95 % interval {low} to {high}: {found['verdict']}"


def flat(found: dict) -> dict:
    """For the details of an event and for metrics: plain numbers and one word."""
    return {"certainty": found["verdict"], "certainty_nights": found["nights"],
            **({} if found["low"] is None else {"certainty_low": found["low"], "certainty_high": found["high"]})}


def of_event(d: dict, change: float | None) -> dict | None:
    return {"verdict": d["certainty"], "nights": d["certainty_nights"], "low": d.get("certainty_low"), "high": d.get("certainty_high"), "mean": change} if "certainty" in d else None
