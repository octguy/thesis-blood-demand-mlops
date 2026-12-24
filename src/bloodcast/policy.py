"""Replay of policies B and C of docs/giao-thuc-nguong.md, day by day, from forecasts that already exist.

Pure logic: no files, no MLflow, no fitting. The forecasts are fixed, so a policy only decides which model serves which
day. This is the reference that the nightly loop can be checked against, so the timing is spelled out:

- Everything decided for day T uses demand up to T-1. The order before each day T is
  1. a shadow that has run its D days ends, and a switch takes effect on T itself;
  2. misses are counted over the `monitor_days` days up to T-1, and the alert is open or not for T;
  3. if it is open, no shadow is running and the last comparison is at least `recheck_days` old, all models are compared;
  4. a proposed model starts its shadow on T and runs next to the serving model on T .. T+D-1;
  5. T is served by the model in use, with its interval adjusted by its own latest `calibration_days` errors.
- A switch after a shadow started on T therefore takes effect on T+D. With D = 0 there is no shadow: the proposed model
  serves T itself, and the minimum margin, which is judged at the end of a shadow, is not used.
- Models are compared on their raw quantiles. Misses are days with demand above the upper bound that was shown.
- Policy B is `alert_level=None`.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .evaluate import pinball_daily
from .ops import calibration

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


def passes_gate(candidate: float, active: float, gate: str) -> bool:
    """May the candidate be proposed, given both losses over the comparison window? A tie is not better."""
    if gate not in GATES:
        raise ValueError(f"Unknown gate: {gate!r}")
    return gate == "none" or (candidate < active if gate == "better" else candidate <= 1.05 * active)


def wins_shadow(candidate: float, active: float, margin_percent: float) -> bool:
    """Is the candidate's loss lower by more than the margin? A tie is not a win."""
    return bool(candidate < active * (1 - margin_percent / 100))


def served_quantiles(raw: pd.DataFrame, demand: pd.Series, window: int | None) -> pd.DataFrame:
    """Quantiles as shown to the user: each day's bounds moved by the errors of the `window` days before it."""
    if window is None:
        return raw.copy()
    low, mid, high = raw.columns
    bounds, _, _ = calibration.run(raw.to_numpy(), demand.to_numpy(dtype=float), 1 - (high - low), 0.0, window)
    return pd.DataFrame({low: bounds[:, 0], mid: raw[mid], high: bounds[:, 1]}, index=raw.index)


def replay(forecasts: dict[str, pd.DataFrame], demand: pd.Series, starting_model: str, settings: Settings, start) -> tuple[pd.DataFrame, list[dict]]:
    """Daily table and events from `start` on. Each frame holds one column per quantile; days before `start` warm up."""
    s, index, first = settings, demand.index, pd.Timestamp(start)
    if starting_model not in forecasts or s.gate not in GATES:
        raise ValueError("Unknown starting model or gate")
    if not index.equals(pd.date_range(index[0], index[-1])) or demand.isna().any():
        raise ValueError("Demand must cover every day")
    if any(not f.index.equals(index) or f.isna().any(axis=None) for f in forecasts.values()):
        raise ValueError("Every model must forecast every day of the demand")
    if first not in index or index.get_loc(first) < (s.calibration_days or 0):
        raise ValueError("The warm-up is shorter than the calibration window")

    y, begin = demand.to_numpy(dtype=float), index.get_loc(first)
    loss = {m: pinball_daily(y, f.to_numpy(), list(f.columns)) for m, f in forecasts.items()}
    served = {m: served_quantiles(f, demand, s.calibration_days).to_numpy() for m, f in forecasts.items()}
    active, shadow, compared, missed = starting_model, None, None, np.zeros(len(index), dtype=bool)
    rows, events = [], []

    for t in range(begin, len(index)):
        def record(event, **details):
            events.append({"date": index[t], "event": event, "active": active, **details})

        if shadow and t == shadow["ends"]:
            days, candidate = slice(shadow["began"], t), shadow["model"]
            means = {"active_pinball": float(loss[active][days].mean()), "candidate_pinball": float(loss[candidate][days].mean())}
            won, shadow = wins_shadow(means["candidate_pinball"], means["active_pinball"], s.margin_percent), None
            record("switch" if won else "rejection", candidate=candidate, **means)
            active = candidate if won else active

        window = slice(t - s.monitor_days, t)
        misses = int(missed[window].sum()) if t - begin >= s.monitor_days else None
        alert = s.alert_level is not None and misses is not None and misses >= s.alert_level

        if alert and shadow is None and (compared is None or t - compared >= s.recheck_days):
            compared, scores = t, {m: float(values[window].mean()) for m, values in loss.items()}
            record("comparison", scores=scores)
            candidate = min((m for m in scores if m != active), key=scores.get, default=None)
            if candidate and passes_gate(scores[candidate], scores[active], s.gate):
                record("proposal", candidate=candidate)
                if s.shadow_days:
                    shadow = {"model": candidate, "began": t, "ends": t + s.shadow_days}
                    record("shadow start", candidate=candidate, last_day=index[t] + pd.Timedelta(days=s.shadow_days - 1))
                else:
                    record("switch", candidate=candidate)
                    active = candidate

        shown = served[active][t]
        rows.append([active, *forecasts[active].iloc[t], *shown, misses, alert, y[t]])
        missed[t] = y[t] > shown[2]  # known from T+1 on

    table = pd.DataFrame(rows, columns=["model", *RAW, *SERVED, "misses", "alert_open", "y_true"], index=index[begin:])
    return table.astype({"misses": "Int64"}).rename_axis("date"), events
