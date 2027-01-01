"""Rolling demand totals. Day one is exactly the number on the staff card."""

import numpy as np
import pandas as pd

from ..reliability import DAY, whole_bags
from .calibration import conformal_q

HORIZONS = (7, 30)
WEEKS = 8
PAST = 365
MIN_ERRORS = 60


def issue(ctx, first: pd.Timestamp, champion: dict) -> dict | None:
    """Use the last eight weeks for the weekday profile and only finished periods for errors."""
    calendar = pd.date_range(end=first - DAY, periods=PAST)
    history = ctx.total.reindex(calendar).mask(calendar.isin(ctx.imputed))
    recent = history.tail(7 * WEEKS)
    groups = recent.groupby(recent.index.day_of_week)
    if groups.count().min() < WEEKS // 2 or not np.isfinite(champion["forecast"]):
        return None

    dates = pd.date_range(first, periods=max(HORIZONS))
    daily = groups.mean().round().astype(int).loc[dates.day_of_week].tolist()
    low, high = (champion[k] if champion.get(f"served_{k}") is None else champion[f"served_{k}"] for k in ("lower", "upper"))
    daily[0] = int(whole_bags(champion["forecast"], low, high)[1])

    issued = ctx.store.outlooks(str(calendar[0].date()), str(calendar[-1].date()))
    periods = {}
    for n in HORIZONS:
        # Index the total by the FIRST day. A gap or an unfinished window leaves NaN.
        actual = history.rolling(n).sum().shift(1 - n).dropna()
        errors = [abs(y - plan["periods"][str(n)]["total"]) for day, y in actual.items()
                  if (plan := issued.get(str(day.date()))) and str(n) in plan["periods"]]
        total = sum(daily[:n])
        period = {"through": str(dates[n - 1].date()), "total": total, "completed": len(errors)}
        if len(errors) >= MIN_ERRORS:
            radius = conformal_q(errors, 0.2)
            period.update(lower=max(0, total - radius), upper=total + radius)
        periods[str(n)] = period
    return {"first": str(first.date()), "daily": daily, "periods": periods}
