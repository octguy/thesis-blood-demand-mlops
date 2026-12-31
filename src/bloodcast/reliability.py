"""How far the forecast can be trusted: what the forecast page says, worked out from the forecasts that were served and the
demand that really came. Rules: docs/giao-thuc-do-tin-cay.md, part I. Settings: configs/public/forecast_page.yaml.

Nothing here draws anything. Only days before the forecast day are looked at. A day without a real number is not scored and
not filled: the last 28 (or 365) days are the last ones that have a number, and an average that needs a missing day does not
exist.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .evaluate import contiguous_block_indices

SETTINGS = Path("configs/public/forecast_page.yaml")
CHECK, NONE, FEW, CALM, SILENT = "check", "none", "few days", "no warning", "error not watched"  # the conclusions
OFTEN_ABOVE, HIGH_ERROR, WORSE_YEAR = "often above", "high error", "worse year"  # the reasons to check, in the order they are shown
ABOVE_ALERT, ERROR_ALERT = "upper_misses", "error_too_high"  # the rules of the system whose open alerts are the first two reasons
ENOUGH_DAYS = 7  # below this the page says "only N days so far" under the mean error
INSIDE, ABOVE, BELOW = "inside", "above", "below"
DAY = pd.Timedelta(days=1)
GRACE = pd.Timedelta(hours=1)  # after the daily time of the night, before the page says that its forecast is missing
MOST_FILLED = 3  # of the last 7 days: with more of them filled in, the forecast rests on stand-ins and there is no conclusion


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
    forecast: float  # whole bags, like the range
    lower: float
    upper: float


@dataclass(frozen=True)
class Reliability:
    """None: there is no such number, and the page says so."""
    conclusion: str
    missing: str | None = None  # what is not there: "forecast", "week" or "yesterday"; said next to an open warning too
    known_week: int | None = None  # days with a number among the 7 before the forecast day
    late_forecasts: int = 0  # forecasts made after their day had begun: in no error and no count here
    warnings: tuple[str, ...] = ()  # why the forecast has to be checked
    target: pd.Timestamp | None = None
    forecast: float | None = None
    lower: float | None = None  # the smallest and the largest whole number of bags inside the range
    upper: float | None = None
    error: float | None = None  # mean of |forecast - demand| over `days`
    error_week: float | None = None  # the same over the last 7 of them
    last_seven: float | None = None  # mean demand of the 7 days before the forecast day
    last_week: float | None = None  # of the calendar week before the one of the forecast day, Monday to Sunday
    same_weekday: float | None = None  # demand exactly 7 days before
    days: tuple[Day, ...] = ()
    skipped: tuple[pd.Timestamp, ...] = ()  # days from the first of `days` to yesterday that have no number
    largest_above: float = 0.0
    compared_days: int = 0  # days with a number, a forecast and a plain average
    error_year: float | None = None  # over the compared days
    average_error_year: float | None = None
    extra: tuple[float, float] | None = None  # interval of our error minus that of the plain average, over the compared days

    def count(self, where: str) -> int:
        return sum(day.where == where for day in self.days)

    @property
    def bags(self) -> float:
        """The forecast in whole bags."""
        return float(whole_forecast(self.forecast, self.lower, self.upper))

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
    """The range people saw, in whole bags: the adjusted one, or the one of the model where none was stored."""
    def side(name):
        raw = pd.to_numeric(rows[name])
        return pd.to_numeric(rows[f"served_{name}"]).fillna(raw) if f"served_{name}" in rows else raw

    return whole_range(side("lower"), side("upper"))


def whole_range(lower: pd.Series, upper: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Demand is counted in whole bags, so the range is shown and compared as the smallest and largest whole number inside it.
    119 bags against a limit of 118.7 is above, and the page then says 118. A range too narrow to hold a whole number becomes
    the nearest one."""
    low, high = np.ceil(lower).clip(lower=0), np.floor(upper).clip(lower=0)
    nearest = np.rint((lower + upper) / 2).clip(lower=0)
    return low.where(~(low > high), nearest), high.where(~(low > high), nearest)


def whole_bags(forecast: float, lower: float, upper: float):
    """The scalar equivalent of the forecast page's whole-bag columns."""
    low, high = (float(v.iloc[0]) for v in whole_range(pd.Series([lower]), pd.Series([upper])))
    return low, float(whole_forecast(forecast, low, high)), high


def said(forecast: float, lower: float, upper: float, unit: str = "túi") -> str:
    low, middle, high = whole_bags(forecast, lower, upper)
    return f"{middle:.0f} {unit}, từ {low:.0f} đến {high:.0f}"


def whole_forecast(forecast, lower, upper):
    """Rounded, but never to the bag just outside a range that holds the forecast itself."""
    near = np.clip(np.rint(forecast), lower, upper)
    return np.where(np.abs(near - forecast) < 1, near, np.rint(forecast))


def where(actual, lower, upper) -> np.ndarray:
    """Each day against the numbers that are shown for it."""
    bags = np.rint(actual)
    return np.select([bags > upper, bags < lower], [ABOVE, BELOW], INSIDE)


def monthly_history(rows: pd.DataFrame, target: pd.Timestamp, pending=()) -> pd.DataFrame:
    """Calendar days up to yesterday, including gaps. Never substitute a filled value for actual use."""
    if rows.empty:
        return rows
    history = rows.set_index(pd.to_datetime(rows["date"])).sort_index()
    history = history[history.index < target]
    if history.empty:
        return history
    history = history.reindex(pd.date_range(history.index[0], target - DAY))
    history["lower"], history["upper"] = served_range(history)
    history["actual"] = pd.to_numeric(history.get("actual", np.nan))
    # Staff can reconcile the latest totals without changing the assessment at issue time.
    for item in pending:
        day = pd.Timestamp(item["day"])
        if day in history.index:
            history.at[day, "actual"] = item["total"]
    history["error"] = (history["actual"] - history["forecast"]).abs()
    history["where"] = np.where(history[["actual", "forecast", "lower", "upper"]].notna().all(axis=1),
                                where(history["actual"], history["lower"], history["upper"]), "")
    return history


def month_totals(days: pd.DataFrame) -> tuple[float | None, float | None, int | None]:
    """Demand, mean error (before rounding) and days outside the range. Without a scored day none was outside or inside."""
    outside = int(days["where"].isin([ABOVE, BELOW]).sum()) if (days["where"] != "").any() else None
    return number(days["actual"].sum(min_count=1)), number(days["error"].mean()), outside


def extra_error(ours: pd.Series, average: pd.Series, boot: dict) -> tuple[float, float]:
    """The interval of how much larger our error is than the one of the plain average: paired blocks of days that never cross
    a missing day. The same draws, digit for digit, as `compare` of tools/run_thesis_study.py."""
    more = ours - average
    draws = contiguous_block_indices(more.index, boot["block_days"], boot["draws"], np.random.default_rng(boot["seed"]))
    outside = (100 - boot["confidence_percent"]) / 200
    low, high = np.quantile(more.to_numpy()[draws].mean(axis=1), [outside, 1 - outside])
    return float(low), float(high)


def assess(rows: pd.DataFrame | None, latest: dict | None, rules: Rules, today=None, alerts=(), system_counts=False, interval=False, error_watched=True, overdue=False) -> Reliability:
    """What the page shows. rows: one row per served day (date, actual, forecast, lower, upper, served_lower, served_upper), also
    those without a number: before the first served day nothing is missing. An open warning is said whatever else is not there.
    "No warning" is said only once the rules of the system have been looked at, which needs a full window of scored days: the
    night then stores a `rolling_score`; without that column the days are counted.
    latest: the forecast to show. today: only where forecast days follow the calendar; an older forecast is then not the one
    for tomorrow, and there is no conclusion. alerts: the rules of the system that were open when this forecast was made.
    system_counts: the system has its own level for days above the range, so its alert is the first reason; else the page counts
    by its own settings. error_watched: the system has an alert for a high error; without one nobody can say that there is no
    warning about the error, so nothing is said. interval: always work out `extra`, not only when it is needed for the conclusion.
    overdue: the night that makes the forecast for tomorrow should have ended by now (`overdue`)."""
    if not latest:
        return Reliability(NONE, "forecast")
    target = pd.Timestamp(latest["target_date"]).normalize()
    lower, upper = (float(side.iloc[0]) for side in served_range(pd.DataFrame([latest])))
    shown = {"target": target, "forecast": float(latest["forecast"]), "lower": lower, "upper": upper}
    if not np.isfinite([shown["forecast"], lower, upper]).all():
        return Reliability(NONE, "forecast")
    # Good until the end of the day it is for, or until the next one should have been there.
    late = today is not None and (target < pd.Timestamp(today).normalize() or (overdue and target <= pd.Timestamp(today).normalize()))

    scored = pd.DataFrame(columns=["actual", "forecast"]) if rows is None or not len(rows) else rows.assign(date=pd.to_datetime(rows["date"])).set_index("date").sort_index()
    scored = scored[scored.index < target] if len(scored) else scored
    began = scored.index.min() if len(scored) else pd.NaT  # NaT, before nothing: the first day of operation
    scored = scored.reindex(columns=scored.columns.union(["actual"]))
    served = int(min((target - began) / DAY, 7)) if began < target else 0
    known = int(pd.to_numeric(scored["actual"]).reindex(pd.date_range(end=target - DAY, periods=served)).notna().sum())
    if "issued_late" in scored:  # the number of such a day is real and stays in the averages of the demand; its forecast helped nobody
        out = scored["issued_late"].fillna(False).astype(bool)
        shown["late_forecasts"] = int(out.sum())
        scored = scored.assign(forecast=pd.to_numeric(scored["forecast"]).mask(out))
    demand_known = pd.to_numeric(scored["actual"]).dropna()
    scored = scored.assign(actual=pd.to_numeric(scored["actual"]), forecast=pd.to_numeric(scored["forecast"])).dropna(subset=["actual", "forecast"])
    shown["known_week"] = known if served == 7 else None
    missing = "forecast" if late else "week" if served == 7 and known < 7 - MOST_FILLED else "yesterday" if began < target and target - DAY not in scored.index else None
    if not len(scored):
        return Reliability(NONE if late else FEW, missing, **shown)

    n = rules.plain_average_days
    demand = demand_known.reindex(pd.date_range(min(scored.index[0], target - 2 * n * DAY), target))
    average = demand.rolling(n, min_periods=n).mean().shift(1)  # of the 7 days before each day

    monday = last_monday(target)
    week = demand.loc[monday : monday + 6 * DAY]
    window = scored.tail(rules.window_days)
    judged = pd.to_numeric(scored["rolling_score"]).notna().any() if "rolling_score" in scored else len(window) >= rules.window_days
    low, high = served_range(window)
    places = where(window["actual"], low, high)
    shown |= {
        "error": float((window["forecast"] - window["actual"]).abs().mean()),
        "error_week": float((window["forecast"] - window["actual"]).abs().iloc[-ENOUGH_DAYS:].mean()),
        "last_seven": number(average[target]), "last_week": number(week.mean(skipna=False)), "same_weekday": number(demand[target - 7 * DAY]),
        "days": tuple(Day(date, float(y), str(w), float(f), float(a), float(b)) for date, y, w, f, a, b in
                      zip(window.index, window["actual"], places, whole_forecast(window["forecast"], low, high), low, high)),
        "skipped": tuple(pd.date_range(window.index[0], target - DAY).difference(window.index)),
        "largest_above": float((np.rint(window["actual"]) - high).clip(lower=0).max()),
    }

    plain = average.reindex(scored.index).dropna().tail(rules.comparison_days)
    year = scored.loc[plain.index]
    ours, simple = (year["forecast"] - year["actual"]).abs(), (plain - year["actual"]).abs()
    clearly_worse = False
    if len(plain):
        shown |= {"compared_days": len(plain), "error_year": float(ours.mean()), "average_error_year": float(simple.mean())}
        may_warn = len(plain) == rules.comparison_days and ours.mean() > simple.mean()
        if may_warn or interval:
            shown["extra"] = extra_error(ours, simple, rules.bootstrap)
            clearly_worse = may_warn and shown["extra"][0] > 0

    often = ABOVE_ALERT in alerts if system_counts else (places == ABOVE).sum() >= rules.alert_level
    found = {OFTEN_ABOVE: often, HIGH_ERROR: ERROR_ALERT in alerts, WORSE_YEAR: clearly_worse}
    warnings = tuple(reason for reason, holds in found.items() if holds)
    conclusion = CHECK if warnings else NONE if late else FEW if not judged else NONE if missing else CALM if error_watched else SILENT
    return Reliability(conclusion, missing, warnings=warnings, **shown)


def overdue(state: dict, now) -> bool:
    """Should the forecast for tomorrow be there by now? Only for a live system with a daily time; GRACE lets the night end."""
    cron = re.fullmatch(r"([0-5]?\d)\s+([01]?\d|2[0-3])\s+\*\s+\*\s+\*", ((state.get("schedule") or {}).get("cron") or "").strip())
    if now is None or state.get("run_mode") != "live" or not cron:
        return False
    return pd.Timestamp(now) >= pd.Timestamp(now).normalize() + pd.Timedelta(hours=int(cron[2]), minutes=int(cron[1])) + GRACE


def assess_snapshot(snap: dict, rules: Rules, today=None, interval=False) -> Reliability:
    """The same for a snapshot of the API or a recorded day: both carry the alerts that were open for the forecast shown."""
    state = snap.get("state") or {}
    return assess(pd.DataFrame([*(snap.get("monitoring") or []), *(snap.get("unscored") or [])]), snap.get("latest"), rules, today, interval=interval,
                  alerts={rule for rule, _ in state.get("active_alerts") or []}, system_counts=system_counts(state.get("policy")), error_watched=error_watched(state), overdue=overdue(state, today))


def system_counts(policy: dict | None) -> bool:
    return (policy or {}).get(ABOVE_ALERT) is not None


def error_watched(state: dict) -> bool:
    """Whether the system has a limit for its own error (rule `error_too_high`). A store that does not say has the usual rules."""
    return "rule_thresholds" not in state or any(state["rule_thresholds"].get(k) is not None for k in ("score_ratio_warning", "score_ratio_critical"))


def last_monday(target: pd.Timestamp) -> pd.Timestamp:
    """The first day of the calendar week before the one of the forecast day. "The same weekday last week" is always in it."""
    return target - (target.day_of_week + 7) * DAY


def number(value) -> float | None:
    return None if pd.isna(value) else float(value)
