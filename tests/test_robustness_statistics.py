"""Synthetic examples only. No study data or local protocol tag required."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import robustness_statistics as stats


def test_lock_precedes_inputs(monkeypatch):
    monkeypatch.setattr(stats.study, "git", lambda *args: "")
    with pytest.raises(SystemExit, match=stats.TAG):
        stats.locked_commit()


def test_holm_and_bh_unsorted_with_tie():
    holm, bh = stats.adjust([.03, .001, .04, .03, .9])
    np.testing.assert_allclose(holm, [.12, .005, .12, .12, .9])
    np.testing.assert_allclose(bh, [.05, .005, .05, .05, .9])


def test_dm_uses_calendar_lags():
    # Centered [-1,0,1,-1,0,1], the only nonzero lag-one product straddles the gap.
    days = pd.date_range("2000-01-01", periods=7).delete(3)
    x = pd.Series([0., 1., 2.] * 2, index=days)
    assert stats.dm(x, 1)[0] == pytest.approx(3.)
    assert stats.dm(x.reset_index(drop=True).set_axis(pd.date_range("2000", periods=6)), 1)[0] == pytest.approx(6 / np.sqrt(3))


def test_mcs_keeps_equal_models_and_drops_dominated(monkeypatch):
    monkeypatch.setattr(stats, "DRAWS", 999)
    x = np.random.default_rng(17).normal(size=80)
    losses = pd.DataFrame({"a": x, "b": x, "c": x + 1}, index=pd.date_range("2000", periods=len(x)))
    result = pd.DataFrame(stats.mcs(losses, 7))
    assert result.set_index("model").kept_90.to_dict() == {"a": True, "b": True, "c": False}
    assert result.mcs_p.is_monotonic_increasing
    assert all(r["kept_90"] for r in stats.mcs(losses.assign(c=x), 7))


def test_interval_boundaries_calendar_gap_and_forecast_tertiles():
    days = pd.date_range("2000", periods=7).delete(3)
    data = pd.DataFrame({.1: 0, .5: [3, 3, 1, 1, 2, 2], .9: 4, "y_true": [0, 5, 5, 5, 4, -1]}, index=days)
    year, *parts = stats.calibration(data)
    assert year["coverage"] == 2 / 6
    assert year["below_q10"] == 1 / 6 and year["below_q90"] == 2 / 6
    assert year["longest_above"] == year["longest_outside"] == 2
    assert [r["coverage"] for r in parts if r["split"] == "tertile"] == [0., .5, .5]


def test_break_even_including_parallel_lines():
    assert stats.break_even((52, 1), (2, 3)) == ("equal", 25)
    assert stats.break_even((52, 3), (2, 1)) == ("never", None)
    assert stats.break_even((52, 3), (2, 3)) == ("never", None)
    assert stats.break_even((2, 3), (2, 3)) == ("every rate", None)


def test_historical_contrast_missing_or_recomputed(monkeypatch):
    monkeypatch.setattr(stats, "DRAWS", 200)
    a = pd.Series(np.arange(30.), index=pd.date_range("2000", periods=30))
    scores = {"a": a, "b": a + 1, "c": "missing input"}
    assert stats.comparison("test", "a", "b", scores, 1.)["gain"] == 1
    missing = stats.comparison("test", "a", "c", scores)
    assert missing["status"] == "cannot be recomputed" and "p" not in missing
    with pytest.raises(ValueError, match="Wrong daily records"):
        stats.comparison("test", "a", "b", scores, 2.)


def test_april_cluster_is_dropped_as_one_event():
    dates = pd.date_range("2000-04-29", periods=30)
    baseline = pd.DataFrame({.1: 0., .5: 0., .9: 0., "y_true": 2.}, index=dates)
    changed = {}
    for i, start in enumerate(("a", "b")):
        table = baseline.set_axis([*stats.policy.SERVED, "y_true"], axis=1).assign(model=start)
        table[stats.policy.RAW] = 0.
        table.loc[dates[i * 3]:, "model"] = "c"
        table.loc[dates[i * 3]:, stats.policy.SERVED] = 2.
        changed[start] = table
    events = stats.event_gains(dict.fromkeys(changed, baseline), changed)
    full, dropped = stats.event_summary(events)
    assert full["events"] == 1 and full["gain"] == pytest.approx(57 / 60)
    assert dropped["events"] == 0 and dropped["gain"] == 0
    assert dropped["gain_low"] is None


def test_actions_and_damage_are_per_injected_fault(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(stats.review.faults, "FAULTS", ("missing day",))
    monkeypatch.setattr(stats.engineer, "work", lambda f, n: {"khi dữ liệu đúng": 3 if n == "A" else 1})
    settings = {"start": "2000-01-01", "end": "2000-01-14"}

    def one(name, root, policy, check, fault):
        a = policy == "A"
        return pd.Series({"injected": 2, "day_of_the_month": 15, "checks": 0, "confirmations": 0, "corrections": 2,
                          "reruns": 0 if a else 2, "reruns_after_confirmation": 0, "manual_actions": 2 if a else 4,
                          "routine_checks_in_the_year": stats.review.faults.routine_checks(settings, check),
                          "wrong_days": 4 if a else 2, "total_deviation": 18 if a else 2})

    rows = pd.DataFrame(stats.scenarios(SimpleNamespace(one=one, s=settings, fault=None)))
    row = rows.query("policy == 'C' & A_check == 'weekly' & faults_per_year == 2").iloc[0]
    assert row.faults_at_equality == 2 and row.actions == 5
    assert row.bags_avoided == 16 and row.wrong_forecasts_avoided == 2


def test_mde_and_lower_bound_use_a_as_denominator(monkeypatch):
    from itertools import combinations
    from types import SimpleNamespace

    days = pd.date_range("2000", periods=30)
    views = {name: pd.DataFrame({.1: i, .5: i, .9: i, "y_true": 10.}, index=days)
             for i, name in enumerate("ABCD")}
    planned = list(combinations(views, 2))
    records = []
    for a, b in planned:
        gain = (ord(a) - ord(b)) / 2
        records.append({"policy": a, "against": b, "gain": gain,
                        **{f"gain_{side}{suffix}": gain + z for side, z in (("low", -.95), ("high", .95))
                           for suffix in ("", "_block7", "_block28")}})
    f = SimpleNamespace(s={"comparisons": planned}, table=lambda _: pd.DataFrame(records))
    monkeypatch.setattr(stats, "draws", lambda x, _: x.mean() + np.array([-1., 0., 1.]))
    first = next(stats.pairs(f, views))
    assert first["mde80_pct_A"] == pytest.approx(56)
    assert first["harm_not_excluded_pct_A"] == pytest.approx(29)


def test_stages_keep_provenance_and_each_others_tables(tmp_path, monkeypatch):
    monkeypatch.setattr(stats, "OUT", tmp_path)
    monkeypatch.setattr(stats, "locked_commit", lambda: "locked")
    monkeypatch.setattr(stats, "statistics", lambda: {"t6_previous": pd.DataFrame(
        {"p": [.01, np.nan], "holm_p": [.01, np.nan], "bh_p": [.01, np.nan]})})
    monkeypatch.setattr(stats, "cached_models", lambda _: pd.DataFrame(
        {"block": [14, 14], "kept_90": [True, False], "model": ["a", "b"]}))
    for stage in ("statistics", "mcs2019"):
        monkeypatch.setattr(sys, "argv", ["tool", "--stage", stage])
        stats.main()
    doc = stats.review.read(tmp_path / "result_statistics.yaml")
    assert doc["historical"]["unavailable"] == 1
    assert doc["t6_mcs_2019"] == ["a"]
    assert len(doc["tables"]) == 2
    for name, command in doc["tables"].items():
        table = pd.read_csv(tmp_path / name)
        assert table.command.eq(command).all() and table.protocol_commit.eq("locked").all()
