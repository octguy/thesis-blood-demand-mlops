"""What the forecast page says about the forecast (docs/giao-thuc-do-tin-cay.md, part I). Made-up numbers, except the last test."""

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bloodcast import reliability as rel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
RULES = rel.load_rules()
TARGET = pd.Timestamp("2018-12-31")
FORECAST = {"target_date": "2018-12-31", "forecast": 80.0, "lower": 60.0, "upper": 100.0, "served_lower": 55.5, "served_upper": 98.4}


def days(n, above=0, error=5.0, seed=0):
    """`n` scored days up to the day before TARGET, the last `above` of them higher than the range."""
    actual = np.random.default_rng(seed).normal(80, 12, n).round()
    rows = pd.DataFrame({"date": pd.date_range(end=TARGET - pd.Timedelta(days=1), periods=n), "actual": actual, "forecast": actual + error})
    rows = rows.assign(lower=actual - 1, upper=actual + 1, served_lower=actual - 20, served_upper=actual + 20.0)
    rows.loc[rows.index[n - above:], "served_upper"] = actual[n - above:] - 3.0
    return rows


def without(rows, *dates):
    return rows[~rows["date"].isin(pd.to_datetime(list(dates)))]


def say(rows, forecast=FORECAST, **kw):
    return rel.assess(rows, forecast, RULES, **kw)


def test_the_settings_are_the_locked_ones_and_the_level_is_the_one_of_the_system():
    assert (RULES.window_days, RULES.alert_level, RULES.plain_average_days, RULES.comparison_days) == (28, 7, 7, 365)
    assert {k: RULES.bootstrap[k] for k in ("block_days", "draws", "seed", "confidence_percent")} == {"block_days": 14, "draws": 10000, "seed": 42, "confidence_percent": 95}
    from run_policy_study import study
    chosen = rel.yaml.safe_load((study.OUT / "4_selected_thresholds.yaml").read_text())["thresholds"]
    assert (RULES.window_days, RULES.alert_level) == (chosen["monitor_days"]["chosen"], chosen["alert_level"]["chosen"])


# ---------------------------------------------------------------- the three conclusions, their order and the two reasons to warn

def test_usable_is_what_is_left():
    assert say(days(400)).conclusion == rel.USABLE


@pytest.mark.parametrize(("above", "conclusion"), [(6, rel.USABLE), (7, rel.CHECK)])
def test_the_warning_starts_at_seven_of_the_last_28_days(above, conclusion):
    seen = say(days(60, above=above))
    assert (seen.above, seen.conclusion) == (above, conclusion)
    assert seen.warnings == ((rel.OFTEN_ABOVE,) if above == 7 else ())


def test_days_before_the_window_do_not_count():
    rows = days(60)
    rows.loc[rows.index[:32], "served_upper"] = rows["actual"] - 3
    assert say(rows).above == 0
    rows.loc[rows.index[32], "served_upper"] = rows["actual"].iloc[32] - 3
    assert say(rows).above == 1


@pytest.mark.parametrize(("compared", "conclusion"), [(364, rel.USABLE), (365, rel.CHECK)])
def test_the_warning_about_a_worse_year_needs_365_compared_days(compared, conclusion):
    seen = say(days(compared + 7, error=40.0))  # the first 7 days have no average of 7 days before them
    assert (seen.compared_days, seen.conclusion) == (compared, conclusion)
    assert seen.warnings == ((rel.WORSE_YEAR,) if compared == 365 else ())
    assert seen.error_year > seen.average_error_year


def test_worse_but_not_clearly_is_still_usable():
    rows = days(400)
    plain = rows["actual"].rolling(7).mean().shift(1)
    size = (plain - rows["actual"]).abs()
    rows["forecast"] = rows["actual"] + size + np.where(np.arange(400) % 60 < 30, 9.0, -8.9).clip(-size)
    seen = say(rows)
    assert seen.error_year > seen.average_error_year and (seen.conclusion, seen.warnings) == (rel.USABLE, ())


def test_both_reasons_are_kept_and_no_conclusion_comes_before_them():
    bad = days(400, above=10, error=40.0)
    assert (say(bad).conclusion, say(bad).warnings) == (rel.CHECK, (rel.OFTEN_ABOVE, rel.WORSE_YEAR))
    for rows in (bad, days(60, above=10)):
        seen = say(without(rows, "2018-12-30"))
        assert (seen.conclusion, seen.warnings) == (rel.NONE, ())


def test_the_interval_is_the_one_of_the_studies():
    from run_thesis_study import compare
    index = pd.date_range("2018-01-01", periods=120).delete(50)
    ours, average = (pd.Series(np.random.default_rng(s).gamma(2, 5, 119), index) for s in (1, 2))
    made = compare(average, ours, RULES.bootstrap)
    assert rel.extra_error(ours, average, RULES.bootstrap) == pytest.approx((-made["gain_high"], -made["gain_low"]), rel=1e-12)


# ---------------------------------------------------------------- only what was known before the forecast day

def test_a_later_day_changes_nothing():
    rows = days(420, above=3)
    later = pd.DataFrame({"date": pd.date_range(TARGET, periods=40), "actual": 999.0, "forecast": 1.0, "lower": 0.0, "upper": 2.0, "served_lower": 0.0, "served_upper": 2.0})
    assert say(pd.concat([rows, later])) == say(rows) == say(pd.concat([later.assign(actual=0.0), rows]))


def test_the_first_day_of_operation():
    for rows in (pd.DataFrame(), None, days(3).assign(actual=None)):
        seen = say(rows)
        assert (seen.conclusion, seen.missing) == (rel.NONE, "yesterday")
        assert (seen.forecast, seen.lower, seen.upper) == (80.0, 55.5, 98.4)
        assert (seen.error, seen.last_seven, seen.last_week, seen.same_weekday, seen.days, seen.compared_days) == (None, None, None, None, (), 0)


def test_a_few_days_are_counted_as_they_are():
    seen = say(days(3))
    assert (len(seen.days), seen.compared_days, seen.conclusion) == (3, 0, rel.USABLE)
    assert seen.error == 5.0 and seen.last_seven is None and seen.error_year is None


def test_without_a_forecast_for_tomorrow_there_is_no_conclusion():
    assert (say(days(60), None).conclusion, say(days(60), None).missing) == (rel.NONE, "forecast")
    late = say(days(60, above=9), today="2019-01-01")
    assert (late.conclusion, late.missing, late.forecast) == (rel.NONE, "forecast", 80.0)
    assert say(days(60), today="2018-12-31").conclusion == rel.USABLE


@pytest.mark.parametrize("name", ["forecast", "lower", "served_upper"])
def test_a_forecast_without_a_number_is_no_forecast(name):
    latest = {"target_date": TARGET, "forecast": 80.0, "lower": 50.0, "upper": 100.0, "served_lower": 55.5, "served_upper": 98.4} | {name: float("nan")}
    if name == "served_upper":  # then the range of the model is shown, which must be missing too
        latest["upper"] = float("nan")
    if name == "lower":
        latest["served_lower"] = float("nan")
    seen = rel.assess(days(60), latest, RULES)
    assert (seen.conclusion, seen.missing) == (rel.NONE, "forecast")


@pytest.mark.parametrize(("target", "monday"), [("2018-12-31", "2018-12-24"), ("2019-01-03", "2018-12-24"), ("2019-01-06", "2018-12-24"), ("2019-01-07", "2018-12-31")])
def test_last_week_is_the_calendar_week_that_holds_the_same_weekday(target, monday):
    """Monday to Sunday, whatever the forecast day; on a Monday it is also the last 7 days."""
    target, monday = pd.Timestamp(target), pd.Timestamp(monday)
    assert rel.last_monday(target) == monday and monday <= target - 7 * rel.DAY <= monday + 6 * rel.DAY


# ---------------------------------------------------------------- days without a real number

def test_a_missing_day_is_not_scored_and_the_window_goes_one_day_further_back():
    rows = days(60)
    seen = say(without(rows, "2018-12-20"))
    assert len(seen.days) == 28 and pd.Timestamp("2018-12-20") not in [d.date for d in seen.days]
    assert (seen.days[0].date, seen.days[-1].date) == (pd.Timestamp("2018-12-02"), pd.Timestamp("2018-12-30"))
    empty = rows.assign(actual=rows["actual"].where(rows["date"] != "2018-12-20"))
    assert say(empty) == seen  # no row and a row without a number are the same


@pytest.mark.parametrize(("gone", "field"), [("2018-12-25", "last_seven"), ("2018-12-24", "last_week"), ("2018-12-24", "same_weekday")])
def test_the_recent_demand_is_not_filled(gone, field):
    full, seen = say(days(60)), say(without(days(60), gone))
    assert getattr(full, field) is not None and getattr(seen, field) is None


def test_a_day_whose_average_needs_a_missing_day_is_not_compared():
    assert say(days(100)).compared_days == 93
    assert say(without(days(100), "2018-11-01")).compared_days == 93 - 8  # the day itself and the 7 after it


def test_365_days_are_days_with_a_number_not_days_of_the_calendar():
    gone = without(days(380, error=40.0), "2018-06-01")
    assert say(gone).compared_days == 365 and say(gone).warnings == (rel.WORSE_YEAR,)
    assert say(without(days(379, error=40.0), "2018-06-01")).compared_days == 364


# ---------------------------------------------------------------- counting

def test_a_demand_equal_to_a_bound_is_inside_and_the_largest_excess_is_kept():
    rows = days(28)
    rows["actual"], rows["served_lower"], rows["served_upper"] = 80.0, 80.0, 80.0
    rows.loc[rows.index[3], "actual"], rows.loc[rows.index[5], "actual"], rows.loc[rows.index[9], "actual"] = 91.5, 83.0, 70.0
    seen = say(rows)
    assert (seen.inside, seen.above, seen.below, seen.largest_above) == (25, 2, 1, 11.5)
    assert [d.where for d in seen.days].index(rel.ABOVE) == 3


def test_the_raw_range_is_used_where_no_served_one_was_stored():
    rows = days(28).assign(served_lower=None, served_upper=None)
    rows["actual"] += 2
    assert say(rows).above == 28
    assert (say(rows, {**FORECAST, "served_lower": None, "served_upper": None}).lower) == 60.0


# ---------------------------------------------------------------- 2018, policy B: the numbers of the approved sketch

DAILY = Path("/home/ubuntu/thesis-runs/trial_49_54/whole/daily_scores.csv")


@pytest.mark.skipif(not os.access(DAILY, os.R_OK), reason="the daily table of the 2018 trial is only on the machine that ran it")
@pytest.mark.parametrize(("day", "numbers", "history", "counts", "conclusion"), [
    ("2018-10-15", (58, 41, 79, 12.5), (66, 66, 60), (22, 3, 3), rel.USABLE),
    ("2018-12-31", (79, 56, 98, 13.8), (84, 84, 89), (19, 8, 1), rel.CHECK),
])
def test_the_numbers_of_2018(day, numbers, history, counts, conclusion):
    b = pd.read_csv(DAILY, parse_dates=["date"]).query("policy == 'B'")
    rows = b.rename(columns={"y_true": "actual", "served_median": "forecast", "raw_lower": "lower", "raw_upper": "upper"})
    latest = rows[rows["date"] == day].iloc[0].to_dict() | {"target_date": day}
    seen = say(rows, latest)
    assert (round(seen.forecast), round(seen.lower), round(seen.upper), round(seen.error, 1)) == numbers
    assert (round(seen.last_seven), round(seen.last_week), round(seen.same_weekday)) == history
    assert (seen.inside, seen.above, seen.below) == counts
    assert seen.conclusion == conclusion and seen.error_year < seen.average_error_year


def test_month_uses_only_prior_actuals_and_unrounded_served_limits():
    rows = pd.DataFrame({
        "date": ["2019-02-28", "2019-03-01", "2019-03-02", "2019-03-04", "2019-03-05"],
        "actual": [50, None, 85, 70, 999], "forecast": [50, 69, 80.5, 72, 1],
        "lower": 71, "upper": 90, "served_lower": 70, "served_upper": 84.9,
    })
    history = rel.monthly_history(rows, pd.Timestamp("2019-03-05"))
    march = history.loc["2019-03"]
    assert list(march.index.day) == [1, 2, 3, 4]
    assert march.forecast.iloc[0] == 69 and march.actual.isna().tolist() == [True, False, True, False]
    assert rel.month_totals(march) == (155, 3.25, 1)
    assert rel.month_totals(march.iloc[:1]) == (None, None, 0)
