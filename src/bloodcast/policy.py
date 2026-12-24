"""Replay of policies B and C of docs/giao-thuc-nguong.md, day by day, from forecasts that already exist.

Pure logic: no files, no MLflow, no fitting. The forecasts are fixed, so a policy only decides which model serves which
day. This is the reference that the nightly loop can be checked against, so the timing is spelled out:

- Everything decided for day T uses demand up to T-1. The order before each day T is
  1. a shadow that has run its D days ends, and a switch takes effect on T itself;
  2. misses are counted over the `monitor_days` days up to T-1, and the alert is open or not for T;
  3. if it is open, no shadow is running and the last comparison is at least `recheck_days` old, all models are compared
     over the `compare_days` days up to T-1, once that many days have been scored since `start`;
  4. a proposed model starts its shadow on T and runs next to the serving model on T .. T+D-1;
  5. T is served by the model in use, with its interval adjusted by its own latest `calibration_days` errors.
- A switch after a shadow started on T therefore takes effect on T+D. With D = 0 there is no shadow: the proposed model
  serves T itself, and the minimum margin, which is judged at the end of a shadow, is not used.
- Models are compared on their raw quantiles. Misses are days with demand above the upper bound that was shown.
- Policy B is `alert_level=None`.
- A day in `unscored` has no real demand, only a filled value. It is served, but it is never scored, is no error for the
  interval and is left out of every count of days above: window, shadow and distance between comparisons.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .evaluate import pinball_daily
from .ops import calibration

# Two results that should be equal can differ in their last digits. A mean loss here adds up to 366 days of a few operations
# each, on demand up to some tens of times the loss, so rounding moves it by at most about 400 x 40 machine steps, or 4e-12
# of its size. The square root of the machine step (1.5e-8, half of the digits a float holds) is safely above that, and far
# below any difference between two models. This is the only definition of "equal" for the policy and for the studies.
ROUNDING = float(np.finfo(float).eps ** 0.5)

GATES = ("none", "better", "within_5_percent")
RAW, SERVED = ["raw_lower", "raw_median", "raw_upper"], ["served_lower", "served_median", "served_upper"]


@dataclass(frozen=True)
class Settings:
    alert_level: int | None  # misses in the window that open the alert; None = no alert (policy B)
    shadow_days: int
    margin_percent: float
    gate: str
    recheck_days: int
    monitor_days: int  # window of the miss count and of the comparison
    calibration_days: int | None  # None = serve the raw interval
    compare_days: int | None = None  # window of the comparison alone; None = monitor_days
    calibration_gamma: float = 0.0  # step of the nightly correction of the miss rate; 0 = plain sliding window


def beyond_rounding(difference: float, *sizes: float) -> bool:
    """Is the difference positive by more than rounding can make of numbers of these sizes?"""
    return bool(difference > ROUNDING * max(map(abs, sizes)))


def lowest(values: dict) -> list:
    """Every key whose value ties for the lowest, in the order given."""
    least = min(values.values(), default=None)
    return [k for k, v in values.items() if not beyond_rounding(v - least, v, least)]


def passes_gate(candidate: float, active: float, gate: str) -> bool:
    """May the candidate be proposed, given both losses over the comparison window? A tie is not better."""
    if gate not in GATES:
        raise ValueError(f"Unknown gate: {gate!r}")
    if gate == "better":
        return beyond_rounding(active - candidate, active, candidate)
    return gate == "none" or not beyond_rounding(candidate - 1.05 * active, active, candidate)


def wins_shadow(candidate: float, active: float, margin_percent: float) -> bool:
    """Is the candidate's loss lower by more than the margin? A tie is not a win."""
    return beyond_rounding(active * (1 - margin_percent / 100) - candidate, active, candidate)


def served_quantiles(raw: pd.DataFrame, demand: pd.Series, window: int | None, gamma: float = 0.0) -> pd.DataFrame:
    """Quantiles as shown to the user: each day's bounds moved by the errors of the `window` days before it. A day
    without demand (NaN) adds no error."""
    if window is None:
        return raw.copy()
    low, mid, high = raw.columns
    bounds, _, _ = calibration.run(raw.to_numpy(), demand.to_numpy(dtype=float), 1 - (high - low), gamma, window)
    return pd.DataFrame({low: bounds[:, 0], mid: raw[mid], high: bounds[:, 1]}, index=raw.index)


def replay(forecasts: dict[str, pd.DataFrame], demand: pd.Series, starting_model: str, settings: Settings, start, unscored=()) -> tuple[pd.DataFrame, list[dict]]:
    """Daily table and events from `start` on. Each frame holds one column per quantile; days before `start` warm up."""
    s, index, first = settings, demand.index, pd.Timestamp(start)
    if starting_model not in forecasts or s.gate not in GATES:
        raise ValueError("Unknown starting model or gate")
    if not index.equals(pd.date_range(index[0], index[-1])) or demand.isna().any():
        raise ValueError("Demand must cover every day")
    if any(not f.index.equals(index) or f.isna().any(axis=None) for f in forecasts.values()):
        raise ValueError("Every model must forecast every day of the demand")
    scored = ~index.isin(pd.DatetimeIndex(unscored))
    if first not in index or scored[: index.get_loc(first)].sum() < (s.calibration_days or 0):
        raise ValueError("The warm-up is shorter than the calibration window")

    demand = demand.where(scored)  # NaN: no loss, no miss and no error on that day
    y, begin = demand.to_numpy(dtype=float), index.get_loc(first)
    loss = {m: pinball_daily(y, f.to_numpy(), list(f.columns)) for m, f in forecasts.items()}
    served = {m: served_quantiles(f, demand, s.calibration_days, s.calibration_gamma).to_numpy() for m, f in forecasts.items()}
    compare_days = s.compare_days or s.monitor_days
    active, shadow, compared, missed = starting_model, None, None, np.zeros(len(index), dtype=bool)
    rows, events = [], []

    def scored_days(since, until):
        return since + np.flatnonzero(scored[since:until])

    for t in range(begin, len(index)):
        def record(event, **details):
            events.append({"date": index[t], "event": event, "active": active, **details})

        if shadow and len(scored_days(shadow["began"], t)) == s.shadow_days:
            days, candidate = scored_days(shadow["began"], t), shadow["model"]
            means = {"active_pinball": float(loss[active][days].mean()), "candidate_pinball": float(loss[candidate][days].mean())}
            won, shadow = wins_shadow(means["candidate_pinball"], means["active_pinball"], s.margin_percent), None
            record("switch" if won else "rejection", candidate=candidate, **means)
            active = candidate if won else active

        window = scored_days(begin, t)[-s.monitor_days :]
        misses = int(missed[window].sum()) if len(window) == s.monitor_days else None
        alert = s.alert_level is not None and misses is not None and misses >= s.alert_level

        window = scored_days(begin, t)[-compare_days:]
        if alert and shadow is None and len(window) == compare_days and (compared is None or len(scored_days(compared, t)) >= s.recheck_days):
            compared, scores = t, {m: float(values[window].mean()) for m, values in loss.items()}
            record("comparison", scores=scores)
            candidate = next(iter(lowest({m: v for m, v in scores.items() if m != active})), None)
            if candidate and passes_gate(scores[candidate], scores[active], s.gate):
                record("proposal", candidate=candidate)
                if s.shadow_days:
                    shadow = {"model": candidate, "began": t}
                    ahead = pd.date_range(index[t], periods=s.shadow_days + len(unscored))
                    record("shadow start", candidate=candidate, last_day=ahead[~ahead.isin(pd.DatetimeIndex(unscored))][s.shadow_days - 1])
                else:
                    record("switch", candidate=candidate)
                    active = candidate

        shown = served[active][t]
        rows.append([active, *forecasts[active].iloc[t], *shown, misses, alert, y[t]])
        missed[t] = y[t] > shown[2]  # known from T+1 on

    table = pd.DataFrame(rows, columns=["model", *RAW, *SERVED, "misses", "alert_open", "y_true"], index=index[begin:])
    return table.astype({"misses": "Int64"}).rename_axis("date"), events
