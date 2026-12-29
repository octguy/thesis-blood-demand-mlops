"""Regression checks for the public operational trade-off replay."""

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/thesis_study/exploratory/ops_value"
sys.path.insert(0, str(ROOT / "tools"))
import measure_ops as ops


def test_response_needs_a_breach_then_seven_full_windows():
    y = pd.Series([10] * 21)
    assert ops.recovery(y, y, 0) == (None, None)
    pred = y.copy()
    pred[0] = 11
    assert ops.recovery(y[:-1], pred[:-1], 0) == (14, None)
    assert ops.recovery(y, pred, 0) == (14, 21)


def test_fault_handling_with_monday_and_sunday_submissions():
    days = pd.date_range("2017-01-01", "2018-12-31")
    y = pd.Series(100.0, index=days)
    rows = pd.DataFrame(ops.fault_cases(y, "test", 2018))
    zero = rows[rows.fault == "zero"]
    held = zero[zero.policy == "delayed"].set_index("date")
    assert held.loc["2018-01-15", "missing"] == 7
    assert held.loc["2018-04-15", "missing"] == 1
    assert held.wrong.sum() == held.detected_days.sum() == 0
    assert zero[zero.policy == "hybrid"].corrected_days.sum() == 0
    small = rows[rows.fault == "plus30"]
    assert small[small.policy == "immediate"].detected_days.isna().all()
    assert small[small.policy == "hybrid"].corrected_days.min() == 1


def test_public_tables_and_existing_one_day_replay():
    pd.testing.assert_frame_equal(
        pd.DataFrame(ops.workload()), pd.read_csv(OUT / "actions.csv")
    )
    trials = pd.read_csv(OUT / "faults.csv")
    totals = trials.groupby(["series", "policy"])[["wrong", "missing"]].sum()
    public = pd.read_csv(OUT / "fault_totals.csv", index_col=[0, 1])
    pd.testing.assert_frame_equal(totals, public[["wrong", "missing"]])
    assert (trials.wrong + trials.missing <= 7).all()
    assert totals.loc["platelets", "wrong"].to_dict() == {
        "weekly": 190,
        "immediate": 88,
        "delayed": 88,
        "hybrid": 47,
    }
    daily = pd.read_csv(OUT / "daily.csv", keep_default_na=False)
    clean = daily.query("series == 'platelets' and scenario == 'clean'")
    original = pd.read_csv(OUT.parent / "horizons/scores.csv").query("h == 1")
    paired = clean.merge(
        original, left_on=["day", "mode"], right_on=["first", "mode"], validate="1:1"
    )
    assert len(paired) == 364 * 3 and paired.forecast_x.equals(paired.forecast_y)
    pairs = daily.pivot(
        index=["series", "scenario", "onset", "day"], columns="mode", values="forecast"
    )
    assert len(pairs) == 365 + 366 + 18 * 90 and pairs.fixed.equals(pairs.adaptive)
    for name, group in daily.query(
        "scenario != 'clean' and mode == 'adaptive'"
    ).groupby("series"):
        checks = 0
        for (_, start), run in group.groupby(["scenario", "onset"]):
            assert len(run) == 90
            assert (
                run.forecast.iloc[0]
                == daily.query(
                    "series == @name and scenario == 'clean' and mode == 'fixed' and day == @start"
                ).forecast.item()
            )
            checks += int((run.review == "error").any())
        assert checks == {"platelets": 5, "bikes": 8}[name]
