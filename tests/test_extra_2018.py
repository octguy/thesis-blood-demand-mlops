"""The refit, median-correction and size-aware alert analyses: only past days are used, and the rules are the written ones."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("extra_2018", ROOT / "notebooks/12_extra_2018.py")
study = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(study)


def _served(actual, forecast=60.0, half=20.0):
    days = pd.date_range("2018-01-01", periods=len(actual))
    return pd.DataFrame({"actual": np.asarray(actual, dtype=float), "forecast": forecast,
                         "served_lower": forecast - half, "served_upper": forecast + half}, index=days)


def test_the_correction_waits_for_14_days_and_uses_only_the_past():
    rows = _served([65.0] * 20)
    out = study.correct_median(rows)
    assert (out.forecast[:14] == 60.0).all() and (out.forecast[14:] == 65.0).all()
    later = rows.copy()
    later.iloc[16:, 0] = 500.0  # day 17 on: day 17 itself must not see its own demand
    assert study.correct_median(later).forecast[:17].equals(out.forecast[:17])


def test_the_correction_learns_from_the_issued_median_and_stays_inside_the_range():
    out = study.correct_median(_served([95.0] * 40))
    assert (out.forecast[14:] == 80.0).all() and out.held[14:].all() and not out.held[:14].any()
    assert (study.correct_median(_served([65.0] * 40)).forecast[14:] == 65.0).all()  # errors do not feed back


def test_the_count_rule_is_the_production_one():
    actual = [60.0] * 40
    for i in range(24, 30):
        actual[i] = 81.0
    fired = study.count_rule(_served(actual))
    assert not fired[:29].any() and fired[29:].all()
    assert not study.count_rule(_served([90.0] * 27)).any()  # no full window yet


def test_the_size_rule_adds_up_how_far_demand_went_over():
    actual = [60.0] * 60
    actual[30] = 180.0  # one day, 100 over the range
    size = study.excess(_served(actual), mean_demand=50.0)
    assert np.isnan(size.iloc[26]) and size.iloc[27] == 0.0
    assert (size.iloc[30:58] == 2.0).all() and size.iloc[58] == 0.0
    assert not study.count_rule(_served(actual)).any()  # the count rule never sees one large day


def test_openings_and_what_followed():
    fired = pd.Series(False, index=pd.date_range("2018-01-01", periods=100))
    fired.iloc[[10, 11, 12, 50]] = True
    loss = pd.Series(4.0, index=fired.index)
    loss.iloc[13:39] = 6.0
    rows = study.episodes(fired, loss, reference=4.0)
    assert list(rows.opened.astype(str)) == ["2018-01-11", "2018-02-20"] and list(rows.days_open) == [3, 1]
    assert rows.after_opening[0] == pytest.approx((2 * 4 + 26 * 6) / 28 - 4) and rows.after_opening[1] == 0.0


def test_paired_difference_has_the_planned_blocks():
    days = pd.date_range("2018-01-01", periods=120)
    a, b = pd.Series(1.0, index=days), pd.Series(2.0, index=days)
    rows = study.paired("a - b", a, b)
    assert [r["block_days"] for r in rows] == [14, 7, 28]
    assert all((r["mean_difference"], r["low"], r["high"]) == (-1.0, -1.0, -1.0) for r in rows)


def test_the_backtest_runs_the_production_model_with_its_calibration():
    days = pd.date_range("2016-01-01", "2017-12-31")
    demand = pd.Series(60.0 + np.random.default_rng(1).normal(0, 10, len(days)) - 15 * (days.dayofweek >= 5), index=days, name="y")
    run = object.__new__(study.Study)
    run.ops = study.yaml.safe_load((ROOT / study.CONFIG).read_text(encoding="utf-8"))
    pipe = study._resolve_config(study.yaml.safe_load((ROOT / run.ops["pipeline_config"]).read_text(encoding="utf-8")))
    run.frame, run.imputed = study.build_features(demand, pd.DataFrame(index=days), pipe["features"]), {days[-3]}
    run.quantiles = [float(q) for q in run.ops["quantiles"]]
    rows, state = run.backtest("2017-09-01", "2017-12-31", 30)
    assert len(rows) == 121 and days[-3] not in rows.index  # the filled day is not scored
    assert (rows.lower <= rows.forecast).all() and (rows.forecast <= rows.upper).all()
    assert (rows.served_lower != rows.lower).any() and state[1]
    assert np.isfinite(rows[["raw_pinball", "pinball"]].to_numpy()).all()
