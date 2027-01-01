"""What is wrong with the forecasts, and since when? The three signals of the life cycle (docs/dac-ta-vong-doi.md, 1.1).

All three are taken from the forecasts for tomorrow, because their errors are known first: the error of a 30-day total is known a
month after it was issued.
- V, `upper_misses`: demand was above the upper bound that people saw on at least `monitoring.rules.upper_misses` of the last days.
  Only days forecast by the version in use count. Looked at every night, and one look is enough: a shortage is the costly side.
- T, `error_rise`: the error is high. That has one meaning in the whole system: the mean over the last `periods` is higher than over
  every stretch as long during the warm-up. The error is the pinball loss of the model's own interval as a share of the usual level of demand:
  adjusting the interval can hide a bad model, and more demand means larger errors in bags.
- K, the name of a group: the errors still depend on something the model should know, the overall level of demand, the weekday, recent
  demand or the weather. Then the relation between that and demand is no longer the one the model learned. The group is named, and
  inside it the one feature that explains the errors best.
T and K are looked at every `every_days` days and count when two looks running say the same.

Why the inputs themselves are not compared with their past: they always move. The 90-day average differed from its own past at almost
every check of 2017 and 2018, whatever it was compared with, so naming it said nothing about the model.

Everything here uses days before T, with the numbers as they are known tonight. A signal only starts something (ops/lifecycle.py): each
of them can be wrong.
"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

DAY = pd.Timedelta(days=1)
SHUFFLES, KEPT = 499, 60
MISSES, RISE = "upper_misses", "error_rise"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def groups(columns) -> dict[str, list[str]]:
    """The inputs of a model by what they say. Level and weekday are known for every day, whether the model uses them or not."""
    columns = list(columns)
    found = {"level": [], "weekday": [], "recent_demand": [c for c in columns if c.startswith(("dev_", "lag_", "roll_"))], "weather": [c for c in columns if c.startswith("exog_")]}
    return {k: v for k, v in found.items() if v or k in ("level", "weekday")}


def one_sided(errors: np.ndarray) -> float:
    """How often whole weeks with a random sign give a mean error as large as this one: is demand above, or below, the forecasts?"""
    weeks = errors.reshape(-1, 7).mean(1)
    signs = np.array(list(itertools.product((1, -1), repeat=len(weeks))))
    return float((np.abs((signs * weeks).mean(1)) >= abs(weeks.mean()) - 1e-12).mean())


def _basis(x: np.ndarray) -> np.ndarray:
    u, s, _ = np.linalg.svd(x - x.mean(0), full_matrices=False)
    return u[:, s > 1e-9 * max(s.max(), 1e-12)]


def _explained(errors: np.ndarray, basis: np.ndarray) -> np.ndarray:
    """R2 of every row of errors on an orthonormal basis."""
    e = errors - errors.mean(1, keepdims=True)
    total = (e**2).sum(1)
    return np.divide(((e @ basis) ** 2).sum(1), total, out=np.zeros(len(e)), where=total > 0)


def p_values(errors: np.ndarray, inputs: dict[str, np.ndarray], rng) -> dict[str, float]:
    """How often chance alone explains the errors as well as each group does. Weekday: days are shuffled inside each week.
    The others: the errors are shifted in time by at least a week, which keeps how alike neighbouring days are."""
    n = len(errors)
    order = np.argsort(rng.random((SHUFFLES, n // 7, 7)), axis=2) + 7 * np.arange(n // 7)[None, :, None]
    shuffled, shifted = errors[order.reshape(SHUFFLES, n)], np.array([np.roll(errors, k) for k in range(7, n - 6)])
    out = {}
    for group, x in inputs.items():
        null, basis = (shuffled if group == "weekday" else shifted), _basis(x)
        seen = _explained(errors[None], basis)[0]
        out[group] = float((1 + (_explained(null, basis) >= seen - 1e-12).sum()) / (len(null) + 1))
    return out


def _strongest(group: str, errors: pd.Series, days: pd.DataFrame, columns: list[str]) -> str:
    """The one feature of the group that the errors depend on most: a column, a weekday, or which way the level went."""
    if group == "level":
        return "level_up" if errors.mean() > 0 else "level_down"
    if group == "weekday":
        by_day = (errors - errors.mean()).groupby(errors.index.day_of_week).mean()
        return WEEKDAYS[int(by_day.abs().idxmax())]
    return max(columns, key=lambda c: _explained(errors.to_numpy()[None], _basis(days[[c]].to_numpy(float)))[0])


def errors_of(issued: pd.DataFrame, T, days: int) -> pd.Series | None:
    """The errors of the last days as a share of the usual level. None if the window is not complete enough."""
    dates = pd.date_range(end=T - DAY, periods=days)
    errors = ((issued["y"] - issued["middle"]) / issued["level"]).reindex(dates)
    return None if errors.isna().sum() > days // 28 else errors.fillna(0.0)  # a day without a number says nothing: 0, the middle


def misses(issued: pd.DataFrame, version: str, periods: int) -> int:
    """How often demand was above the bound that people saw, on the last days that this version forecast."""
    mine = issued.tail(periods)
    mine = mine[mine["version"] == version]
    return int((mine["y"] > mine["high"]).sum())


def high(losses: pd.Series, periods: int, limit: float) -> tuple[bool, float]:
    """(is the error high, its mean over the last `periods`). `limit`: the highest such mean of the warm-up."""
    now = float(losses.tail(periods).mean())
    return len(losses) >= periods and now > limit, now


def look(ctx, T, version: str, issued: pd.DataFrame, limit: float, before: dict) -> dict:
    """What T and K say tonight. `before`: the look one step earlier, or nothing. `open` has what both looks say."""
    rule, periods = ctx.ops["policy"]["life_cycle"]["signals"], ctx.ops["policy"]["life_cycle"]["periods"]
    seen = {"date": str(T.date()), "version": version, "unexplained": []}
    mine = issued.tail(periods)
    if len(mine) == periods and (mine["version"] == version).all():
        risen, now = high(mine["loss"], periods, limit)
        seen |= {"error_ratio": now / limit, "risen": risen}
    if (errors := errors_of(issued, T, rule["depends"]["window_days"])) is not None:
        days, found = ctx.frame.reindex(errors.index).ffill().bfill(), groups(ctx.registry.columns(version) or ctx.registry._loaded(version).columns)
        p = {"level": one_sided(errors.to_numpy())} | p_values(
            errors.to_numpy(), {g: np.eye(7)[errors.index.day_of_week] if g == "weekday" else days[c].to_numpy(float) for g, c in found.items() if g != "level"},
            np.random.default_rng(T.toordinal()))
        unexplained = sorted((g for g in p if p[g] <= rule["depends"]["p"]), key=p.get)
        seen |= {"p": p, "unexplained": unexplained, "strongest": {g: _strongest(g, errors, days, found[g]) for g in unexplained}}
    seen["open"] = [*(g for g in seen["unexplained"] if g in before.get("unexplained", [])), *([RISE] if seen.get("risen") and before.get("risen") else [])]
    return seen
