"""Synthetic studies only. These tests never need the study data or protocol tag."""

import sys
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_robustness_study as tool

study, nightly = tool.study, tool.nightly
Q = [0.1, 0.5, 0.9]
BOOT = {"block_days": 3, "sensitivity_block_days": [2, 4], "draws": 100, "seed": 42}
MODELS = [tool.QR, "lightgbm"]


def test_lock_required_before_inputs(monkeypatch):
    monkeypatch.setattr(study, "git", lambda *args: "")
    monkeypatch.setattr(sys, "argv", ["study", "--stage", "verify"])
    monkeypatch.setattr(tool, "prepare", lambda *args: pytest.fail("read data before lock"))
    with pytest.raises(SystemExit, match="robustness-protocol-locked"):
        tool.main()


def synthetic(tmp_path, year, y, gaps=()):
    frame = nightly.build_features(y, None, {"level_window": 12, "level_min_periods": 7})
    names = ["dev_lag_1", "dev_roll_mean_7"]
    specs = {m: study.model_spec(m, {"kind": "quantile_regression", "params": {"alpha": 0.05}, "target_anchor": "level_12"}, names, Q) for m in MODELS}
    start, end = f"{year}-01-01", f"{year}-01-31"
    s = {"year": year, "start": start, "end": end, "specs": specs, "quantiles": Q, "starting_model": MODELS[0],
         "bootstrap": BOOT, "policies": tool.read(nightly.CONFIG)["policies"], "warm_up_days": 10, "cadence_days": 10,
         "alert_level": 2, "shadow_days": 4, "margin_percent": 0, "recheck_days": 4, "comparison_days": 4,
         "miss_window_days": 4, "calibration_days": 7, "calibration_gamma": 0, "agreement_tolerance": 1e-8,
         "features": {"level_window": 12}, "still_better_days": 8,
         "calendar": {"missing_dates": list(gaps), "forecast_days": 31, "scored_days": 31 - len(gaps)}}
    return tool.Run(s, frame, pd.DatetimeIndex(gaps), tmp_path)


@pytest.mark.parametrize("variant", ["level", "direct"])
def test_forecast_sees_only_earlier_demand(tmp_path, variant):
    y = pd.Series(np.random.default_rng(5).integers(1, 30, 120), pd.date_range(end="2016-01-31", periods=120))
    day = pd.Timestamp("2016-01-11")
    run = synthetic(tmp_path / "before", 2016, y)
    original = run.forecast(tool.QR, 10, variant, make=True)
    y.loc[day:] += 200
    changed = synthetic(tmp_path / "after", 2016, y).forecast(tool.QR, 10, variant, make=True)
    pd.testing.assert_frame_equal(original.loc[:day, Q], changed.loc[:day, Q])
    assert original.at[day, "y_true"] != changed.at[day, "y_true"]
    pd.testing.assert_frame_equal(run.forecast(tool.QR, 10, variant), original)
    path = next(run.cache.rglob("*.csv"))
    path.write_text(path.read_text() + "\n")
    with pytest.raises(SystemExit, match="not the file"):
        run.forecast(tool.QR, 10, variant)


def test_reselection_excludes_today_future_and_expired_losses():
    rules = {"candidates": ["a", "b"], "selection_rule": "min_pinball"}
    index = pd.date_range("2016-01-01", periods=10)
    losses = pd.DataFrame({frozenset(k): v for k, v in [("", 5.), ("a", 2.), ("b", 3.), ("ab", 4.)]}, index=index)
    losses.iloc[:2, 1] = 100
    assert tool.reselect(losses, index[6], rules, 4) == {"a"}
    losses.iloc[6:, 1] = 100
    assert tool.reselect(losses, index[6], rules, 4) == {"a"}
    assert tool.reselect(losses, index[7], rules, 4) == {"b"}


def test_anova_and_cluster_windows():
    grid = pd.DataFrame(product([0, 1], repeat=3), columns=tool.FACTORS)
    grid["pinball"] = grid.cadence + 2 * grid.alert
    result = tool.anova(grid).set_index("term")
    assert result.at["alert", "share"] == pytest.approx(.8)
    assert result.share.sum() == pytest.approx(1)
    dates = pd.date_range("2015-01-01", periods=15)
    switches = pd.DataFrame({"date": dates[[0, 2, 13, 14]], "new_model": list("abaa")})
    groups = tool.cluster_switches(switches, 14).event_id
    assert groups.nunique() == 3 and groups[0] == groups[2]


def test_replay_check_stops_on_one_different_quantile(tmp_path):
    y = pd.Series(np.arange(120) % 7 + 1, pd.date_range(end="2016-01-31", periods=120))
    run = synthetic(tmp_path, 2016, y, ["2016-01-03"])
    for model in MODELS:
        run.forecast(model, 10, make=True)
    run.forecast(tool.QR, 0, make=True)
    tables = []
    for label, kind in run.s["policies"].items():
        pool = run.pool(0, [tool.QR]) if kind in tool.policies.FIXED else run.pool(10)
        table, _ = run.replay(pool, tool.QR, nightly.settings(run.s, kind))
        tables.append(table.assign(policy=label))
    reference = tmp_path / "stored.csv"
    saved = pd.concat(tables)
    saved.to_csv(reference)
    assert len(tool.agreement(run, reference)) == len(tables)
    saved.loc[saved.policy == "C", "served_upper"] += 2e-8
    saved.to_csv(reference)
    with pytest.raises(SystemExit, match="differs"):
        tool.agreement(run, reference)


def test_all_checks_on_small_bank(tmp_path, monkeypatch):
    days = pd.date_range("2013-11-01", "2016-01-31")
    y = pd.Series(np.random.default_rng(8).integers(10, 20, len(days)), days)
    runs = [synthetic(tmp_path, 2015, y), synthetic(tmp_path, 2016, y, ["2016-01-03"])]
    runs[0].s.update(end="2015-12-31", calendar={"forecast_days": 365, "scored_days": 365, "missing_dates": []})
    continuous = tool.replace(runs[-1], s={**runs[-1].s, "start": "2014-12-01"})
    cfg = {"bootstrap": BOOT, "windows": [0, 10], "quantiles": Q, "development_refit_days": 10,
           "predictors": {"initial": ["dev_lag_1"], "candidates": {"a": ["dev_lag_7"]}, "selection_rule": "min_pinball",
                          "start": "2014-12-01", "end": "2014-12-31"},
           "models": {m: {"base": {"kind": "quantile_regression", "params": {"alpha": .01}}} for m in MODELS}}
    options = {**tool.read(tool.CONFIG), "selection_window": 15, "selection_draws": 5}
    rules = {"alert": {"levels": [2]}, "shadow": {"days": [0, 4]}}
    workers = SimpleNamespace(map=map)

    def fake(cache, name, spec, periods, frame, gaps, *args):
        index = pd.date_range(periods[0][0], periods[-1][1])
        value = 11 + int(spec["name"] == MODELS[0]) + int(periods[-1][-1] == 10)
        return pd.DataFrame({Q[0]: value - 2, Q[1]: value, Q[2]: value + 2, "y_true": frame.y.loc[index]}, index=index)

    monkeypatch.setattr(nightly, "forecast", fake)
    monkeypatch.setattr(study, "OUT", tmp_path)
    tool.write(tmp_path / "1_selected_predictors.yaml", "models: {quantile_regression: {added: []}, lightgbm: {added: [a]}}")
    tool.write(tmp_path / "method_review/IIIa/rises.csv", "rise\n2015-01-01\n")
    assert tool.t1(tmp_path / "T1", runs, cfg, rules, workers)["distinct_cells"] == 6
    tool.t2(tmp_path / "T2", runs)
    tool.t3(tmp_path / "T3", runs, options)
    tool.t4(tmp_path / "T4", continuous)
    tool.t5(tmp_path / "T5", runs, options)
    tool.t11(tmp_path / "T11", runs, options)
    tool.t12(tmp_path / "T12", runs, cfg, options, workers)
    assert tool.stars(tmp_path / "stars", runs, cfg, options)["comparisons"] == 6
    assert "2016-01-03" not in (tmp_path / "T5/daily_losses.csv").read_text()
    assert len(pd.read_csv(tmp_path / "T12/stability.csv")) == 2


def test_alert_selection_reduces_to_replay_with_constant_predictors(tmp_path):
    days = pd.date_range(end="2016-01-31", periods=72)
    y = pd.Series(10., days)
    y.loc["2016-01-01":] = 40. + np.arange(31)
    run = synthetic(tmp_path, 2016, y, ["2016-01-06"])
    initial = dict.fromkeys(MODELS, frozenset())
    pool = {m: pd.DataFrame({.1: v - 1, .5: v, .9: v + 1, "y_true": y}, index=days[-41:]) for m, v in zip(MODELS, [10, 40])}
    stored = {m: {initial[m]: f} for m, f in pool.items()}
    table, events = run.replay(pool, tool.QR, nightly.settings(run.s, "pool"))
    assert any(e["event"] == "switch" for e in events)
    actual, _ = tool.alert_selection(run, tool.QR, initial, lambda day: initial, stored)
    pd.testing.assert_frame_equal(actual, nightly.views(table, Q)["served"], check_names=False, check_freq=False, check_dtype=False)
