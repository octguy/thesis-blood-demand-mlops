"""How far the forecast can be trusted: what the forecast page says, worked out from the forecasts that were served and the
demand that really came. Rules: docs/giao-thuc-do-tin-cay.md, part I. Settings: configs/public/forecast_page.yaml.

Nothing here draws anything. Only days before the forecast day are looked at. A day without a real number is not scored and
not filled: the last 28 (or 365) days are the last ones that have a number, and an average that needs a missing day does not
exist.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .evaluate import contiguous_block_indices

SETTINGS = Path("configs/public/forecast_page.yaml")
NONE, CHECK, USABLE = "none", "check", "usable"  # the three conclusions, in the order they are looked at
OFTEN_ABOVE, WORSE_YEAR = "often above", "worse year"  # the two reasons to check, in the order they are shown
INSIDE, ABOVE, BELOW = "inside", "above", "below"
DAY = pd.Timedelta(days=1)


@dataclass(frozen=True)
class Rules:
    window_days: int
    alert_level: int  # days above the range within the window, the level at which the system opens its own alert
    plain_average_days: int
    comparison_days: int
    bootstrap: dict = field(hash=False)


def load_rules(root: Path = Path(".")) -> Rules:
    """The settings of the page. {file, value} is read where it was chosen."""
    def read(path) -> dict:
        return yaml.safe_load((root / path).read_text(encoding="utf-8"))

    def value(entry):
        if not isinstance(entry, dict):
            return entry
        found = read(entry["file"])
        for key in entry["value"].split("."):
            found = found[key]
        return found

    return Rules(**{name: value(entry) for name, entry in read(SETTINGS).items()})


@dataclass(frozen=True)
class Day:
    date: pd.Timestamp
    demand: float
    where: str


@dataclass(frozen=True)
class Reliability:
    """None: there is no such number, and the page says so."""
    conclusion: str
    missing: str | None = None  # why there is no conclusion: "forecast" or "yesterday"
    warnings: tuple[str, ...] = ()  # why the forecast has to be checked
    target: pd.Timestamp | None = None
    forecast: float | None = None
    lower: float | None = None
    upper: float | None = None
    error: float | None = None  # mean of |forecast - demand| over `days`
    last_seven: float | None = None  # mean demand of the 7 days before the forecast day
    last_week: float | None = None  # of the calendar week before the one of the forecast day, Monday to Sunday
    same_weekday: float | None = None  # demand exactly 7 days before
    days: tuple[Day, ...] = ()
    largest_above: float = 0.0
    compared_days: int = 0  # days with a number, a forecast and a plain average
    error_year: float | None = None  # over the compared days
    average_error_year: float | None = None

    def count(self, where: str) -> int:
        return sum(day.where == where for day in self.days)

    @property
    def inside(self) -> int:
        return self.count(INSIDE)

    @property
    def above(self) -> int:
        return self.count(ABOVE)

    @property
    def below(self) -> int:
        return self.count(BELOW)


def served_range(rows: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """The range people saw: the adjusted one, or the one of the model where none was stored."""
    def side(name):
        raw = pd.to_numeric(rows[name])
        return pd.to_numeric(rows[f"served_{name}"]).fillna(raw) if f"served_{name}" in rows else raw

    return side("lower"), side("upper")


def monthly_history(rows: pd.DataFrame, target: pd.Timestamp) -> pd.DataFrame:
    """Calendar days up to yesterday, including gaps. Never substitute a filled value for actual use."""
    if rows.empty:
        return rows
    history = rows.set_index(pd.to_datetime(rows["date"])).sort_index()
    history = history[history.index < target]
    if history.empty:
        return history
    history = history.reindex(pd.date_range(history.index[0].replace(day=1), target - DAY))
    history["lower"], history["upper"] = served_range(history)
    if "actual" not in history:
        history["actual"] = np.nan
    history["error"] = (history["actual"] - history["forecast"]).abs()
    return history


def month_totals(days: pd.DataFrame) -> tuple[float | None, float | None, int]:
    scored = days.dropna(subset=["actual", "lower", "upper"])
    outside = ~scored["actual"].between(scored["lower"], scored["upper"])
    return number(days["actual"].sum(min_count=1)), number(days["error"].mean()), int(outside.sum())


def extra_error(ours: pd.Series, average: pd.Series, boot: dict) -> tuple[float, float]:
    """The interval of how much larger our error is than the one of the plain average: paired blocks of days that never cross
    a missing day. The same draws, digit for digit, as `compare` of tools/run_thesis_study.py."""
    more = ours - average
    draws = contiguous_block_indices(more.index, boot["block_days"], boot["draws"], np.random.default_rng(boot["seed"]))
    outside = (100 - boot["confidence_percent"]) / 200
    low, high = np.quantile(more.to_numpy()[draws].mean(axis=1), [outside, 1 - outside])
    return float(low), float(high)


def assess(rows: pd.DataFrame | None, latest: dict | None, rules: Rules, today=None) -> Reliability:
    """What the page shows. rows: one row per served day (date, actual, forecast, lower, upper, served_lower, served_upper).
    latest: the forecast to show. today: only where forecast days follow the calendar; an older forecast is then not the one
    for tomorrow, and there is no conclusion."""
    if not latest:
        return Reliability(NONE, "forecast")
    target = pd.Timestamp(latest["target_date"]).normalize()
    lower, upper = (float(side.iloc[0]) for side in served_range(pd.DataFrame([latest])))
    shown = {"target": target, "forecast": float(latest["forecast"]), "lower": lower, "upper": upper}
    if not np.isfinite([shown["forecast"], lower, upper]).all():
        return Reliability(NONE, "forecast")
    late = today is not None and target < pd.Timestamp(today).normalize()  # good until the end of the day it is for

    scored = pd.DataFrame(columns=["actual", "forecast"]) if rows is None or not len(rows) else rows.assign(date=pd.to_datetime(rows["date"])).set_index("date").sort_index()
    scored = scored[scored.index < target] if len(scored) else scored
    scored = scored.assign(actual=pd.to_numeric(scored["actual"]), forecast=pd.to_numeric(scored["forecast"])).dropna(subset=["actual", "forecast"])
    if not len(scored):
        return Reliability(NONE, "forecast" if late else "yesterday", **shown)

    n = rules.plain_average_days
    demand = scored["actual"].reindex(pd.date_range(min(scored.index[0], target - 2 * n * DAY), target))
    average = demand.rolling(n, min_periods=n).mean().shift(1)  # of the 7 days before each day

    monday = last_monday(target)
    week = demand.loc[monday : monday + 6 * DAY]
    window = scored.tail(rules.window_days)
    low, high = served_range(window)
    where = np.select([window["actual"] > high, window["actual"] < low], [ABOVE, BELOW], INSIDE)
    shown |= {
        "error": float((window["forecast"] - window["actual"]).abs().mean()),
        "last_seven": number(average[target]), "last_week": number(week.mean(skipna=False)), "same_weekday": number(demand[target - 7 * DAY]),
        "days": tuple(Day(date, float(y), str(w)) for date, y, w in zip(window.index, window["actual"], where)),
        "largest_above": float((window["actual"] - high).clip(lower=0).max()),
    }

    plain = average.reindex(scored.index).dropna().tail(rules.comparison_days)
    year = scored.loc[plain.index]
    ours, simple = (year["forecast"] - year["actual"]).abs(), (plain - year["actual"]).abs()
    clearly_worse = False
    if len(plain):
        shown |= {"compared_days": len(plain), "error_year": float(ours.mean()), "average_error_year": float(simple.mean())}
        clearly_worse = len(plain) == rules.comparison_days and ours.mean() > simple.mean() and extra_error(ours, simple, rules.bootstrap)[0] > 0

    if late or pd.isna(demand[target - DAY]):
        return Reliability(NONE, "forecast" if late else "yesterday", **shown)
    found = {OFTEN_ABOVE: (where == ABOVE).sum() >= rules.alert_level, WORSE_YEAR: clearly_worse}
    warnings = tuple(reason for reason, holds in found.items() if holds)
    return Reliability(CHECK if warnings else USABLE, warnings=warnings, **shown)


def last_monday(target: pd.Timestamp) -> pd.Timestamp:
    """The first day of the calendar week before the one of the forecast day. "The same weekday last week" is always in it."""
    return target - (target.day_of_week + 7) * DAY


def number(value) -> float | None:
    return None if pd.isna(value) else float(value)
