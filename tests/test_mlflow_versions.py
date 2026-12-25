"""What the versions of policy C show (tools/mlflow_versions.py), on invented numbers. A whole invented study goes through the
import in tests/test_organize_mlflow.py."""

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import usage_tables as usage  # noqa: E402

import mlflow_versions as past  # noqa: E402

S = {"quantiles": [0.1, 0.5, 0.9], "bootstrap": {"block_days": 14, "draws": 500, "seed": 42, "sensitivity_block_days": [], "confidence_percent": 95}}
DAYS = pd.date_range("2018-01-01", periods=60)
Y = pd.Series(np.random.default_rng(3).normal(50, 9, len(DAYS)), DAYS)


def shown(off):
    return pd.DataFrame({"lower": Y - 10 + off, "forecast": Y + off, "upper": Y + 10 + off})


def test_a_retraining_is_judged_by_the_same_days_and_a_short_one_gets_no_interval():
    found = past.judge(shown(1), shown(3), Y, S, 28, usage)
    assert found["days"] == 60 and found["mae_gain"] == pytest.approx(2) and found["mae_gain_low"] == pytest.approx(2)
    assert found["mae_verdict"] == found["pinball_verdict"] == usage.BETTER
    assert past.judge(shown(3), shown(1), Y, S, 28, usage)["mae_verdict"] == usage.WORSE
    assert past.judge(shown(1), shown(1), Y, S, 28, usage)["mae_verdict"] == usage.NO_DIFFERENCE
    short = past.judge(shown(1).iloc[:27], shown(3).iloc[:27], Y.iloc[:27], S, 28, usage)
    assert short["mae_verdict"] == short["pinball_verdict"] == past.TOO_SHORT and "mae_gain_low" not in short and short["mae_gain"] == pytest.approx(2)


def version(number, off, issued=None, **more):
    model = SimpleNamespace(predict=lambda _, days: shown(off).loc[days.index].to_numpy(), columns=["y"])
    return past.Version(number, DAYS[0], more.get("model", "lasso"), "calendar", True, None, Path(), shown(off) if issued is None else issued, model)


def test_a_version_that_does_not_give_back_its_stored_forecasts_stops_everything():
    frame = pd.DataFrame({"y": Y})
    past.check([version("1", 0), version("2", 1)], frame)
    other = shown(1)
    other.iloc[7, 1] = np.nextafter(other.iloc[7, 1], np.inf)  # the last digit of one number
    with pytest.raises(SystemExit, match="version 2 gives other forecasts than the study stored on 1 of 60 days, first 2018-01-08"):
        past.check([version("1", 0), version("2", 1, other)], frame)


def test_a_data_version_stands_beside_the_one_before():
    y = pd.Series([1.0, 3.0, math.nan, 8.0, 10.0], pd.date_range("2018-01-01", periods=5))
    first = past.data_row(y, pd.Timestamp("2018-01-02"), None)
    second = past.data_row(y, pd.Timestamp("2018-01-05"), first)
    assert (first["days"], first["mean"], first["before_days"]) == (2, 2.0, None)
    assert (second["days"], second["missing_days"], second["mean"], second["days_added"], second["missing_days_added"], second["added_mean"]) == (5, 1, 5.5, 3, 1, 9.0)
    assert (second["before_days"], second["before_mean"], str(second["before_last_day"])) == (2, 2.0, "2018-01-02")


def test_problem_nights_name_what_happened_and_what_was_served():
    nights = [f"2018-01-0{i}" for i in range(1, 7)]
    answers = {
        "model_events": [{"date": nights[0], "event": "value_confirmed", "details": json.dumps({"day": "2017-12-31", "value": 400})}, {"date": nights[1], "event": "value_confirmed", "details": json.dumps({"day": nights[0], "value": None})},
                         {"date": nights[4], "event": "train", "details": "{}"}],
        "night_details": [{"forecast_date": nights[1], "observed_date": nights[0]}],
        "night_runs": [{"forecast_date": nights[2], "n": 2}],
        "FROM forecasts": [{"target_date": n, "model_version": "1", "lower": 1.0, "forecast": 2.0, "upper": 3.0, "served_lower": None if n == nights[0] else 0.5, "served_upper": 3.5} for n in nights if n != nights[3]]}
    query = lambda sql: next(v for k, v in answers.items() if k in sql)  # noqa: E731
    history = pd.DataFrame({"night": nights, "late_days": "", "changed_days": ["", "", "", "", "", "2018-01-02"], "removed_days": ""})
    found = {r["night"]: r for r in past.problem_nights(query, [[nights[0], "0", "1.0"], [nights[0], "1", "1.0"]], history)}
    assert {n: [p["what"] for p in r["problems"]] for n, r in found.items()} == {
        nights[0]: ["value_confirmed", "retry"], nights[1]: ["missing_confirmed", "imputed"], nights[2]: ["retry"], nights[3]: ["old_forecast_kept"], nights[5]: ["changed_days"]}
    assert (found[nights[0]]["lower"], found[nights[1]]["lower"], found[nights[3]]["forecast"]) == (1.0, 0.5, None)
