"""Synthetic examples only. No study data or local protocol tag required."""

import sys
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy.stats import t as student_t

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import robustness_statistics as stats


def test_lock_precedes_inputs(monkeypatch):
    monkeypatch.setattr(stats.study, "git", lambda *args: "")
    with pytest.raises(SystemExit, match=stats.TAG):
        stats.locked_commit()


def test_centred_p_and_no_two_sided():
    assert not hasattr(stats, "two_sided")
    assert stats.centred_p([0.0, 0.0, 0.0, 0.0], 0.0) == 1.0
    # Centred samples: [-2, -1, 0, 1, 2]; |centred| >= 1.5 holds for -2 and 2 -> (1 + 2) / 6 = 0.5.
    samples = np.array([8.0, 9.0, 10.0, 11.0, 12.0])
    assert stats.centred_p(samples, 1.5) == pytest.approx(3 / 6)
    assert stats.centred_p(samples, -1.5) == pytest.approx(3 / 6)
    assert stats.centred_p(samples, 5.0) == pytest.approx(1 / 6)


def test_holm_and_bh_unsorted_with_tie():
    holm, bh = stats.adjust([.03, .001, .04, .03, .9])
    np.testing.assert_allclose(holm, [.12, .005, .12, .12, .9])
    np.testing.assert_allclose(bh, [.05, .005, .05, .05, .9])


def test_pooled_draws_stratified_by_year_and_weighted_by_scored_days():
    # Consecutive Dec 31 -> Jan 1 boundary: 30 days of 0 in 2000 and 15 days of 3 in 2001.
    d1 = pd.date_range("2000-12-02", "2000-12-31")
    d2 = pd.date_range("2001-01-01", "2001-01-15")
    s = pd.Series([0.0] * len(d1) + [3.0] * len(d2), index=d1.append(d2))
    out = stats.draws(s, block=7, n=500, seed=42)
    # Stratified resampling never mixes years and weights 30:15 -> exact 45/45 = 1.0 every draw.
    np.testing.assert_allclose(out, 1.0)
    # Single-year draws match study.resampled_means bit-for-bit.
    single = pd.Series(np.arange(30.0), index=d1)
    np.testing.assert_array_equal(stats.draws(single, 7, n=200, seed=42),
                                  stats.study.resampled_means(single, 7, 200, 42))


def test_dm_hln_calendar_lags_and_identical_pairs():
    days = pd.date_range("2000-01-01", periods=7).delete(3)  # Jan 4 missing
    x = pd.Series([0., 1., 2.] * 2, index=days)
    # Zero / identical series is not computed.
    z_stat, z_p = stats.dm(pd.Series(0.0, index=days), 1)
    assert np.isnan(z_stat) and np.isnan(z_p)

    # lag = 0 matches exact 1-sample Student-t (df = T - 1).
    t0, p0 = stats.dm(x, 0)
    expected_t0 = x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))
    assert t0 == pytest.approx(expected_t0)
    assert p0 == pytest.approx(2 * student_t.sf(abs(expected_t0), df=len(x) - 1))

    # lag = 1 with gap: centred [-1, 0, 1, (gap), -1, 0, 1], no nonzero lag-1 calendar pair -> var = 4.
    t1_gap, p1_gap = stats.dm(x, 1)
    expected_t1_gap = np.sqrt(5 / 6) * 3.0
    assert t1_gap == pytest.approx(expected_t1_gap)
    assert p1_gap == pytest.approx(2 * student_t.sf(abs(expected_t1_gap), df=5))

    # lag = 1 without gap: var = 4 + 2*0.5*(-1) = 3.
    t1_full, _ = stats.dm(x.set_axis(pd.date_range("2000-01-01", periods=6)), 1)
    assert t1_full == pytest.approx(np.sqrt(5 / 6) * 6 / np.sqrt(3))

    # lag = 2 with gap: Jan 3 and Jan 5 are 2 calendar days apart -> lag-2 sum is (-1) + (-1) + (-1) = -3.
    # var = 4 + 2*(2/3)*0 + 2*(1/3)*(-3) = 2 -> stat = sqrt(5/6) * 6 / sqrt(2).
    t2_gap, _ = stats.dm(x, 2)
    assert t2_gap == pytest.approx(np.sqrt(5 / 6) * 6 / np.sqrt(2))


def test_pairs_directional_mde_ref_denominator_and_identical_pair(monkeypatch):
    days = pd.date_range("2000-01-01", periods=30)
    # A has pinball 5, B has pinball 4, C has pinball 2, S1 is identical to A.
    views = {
        "A": pd.DataFrame({.1: 0., .5: 0., .9: 0., "y_true": 10.}, index=days),
        "S1": pd.DataFrame({.1: 0., .5: 0., .9: 0., "y_true": 10.}, index=days),
        "B": pd.DataFrame({.1: 2., .5: 2., .9: 2., "y_true": 10.}, index=days),
        "C": pd.DataFrame({.1: 6., .5: 6., .9: 6., "y_true": 10.}, index=days),
    }
    planned = list(combinations(views, 2))
    # Asymmetric centred draws: [-4, -1, 0, 1, 2] around mean -> skewed left.
    skew = np.array([-4.0, -1.0, 0.0, 1.0, 2.0])
    skew = skew - skew.mean()
    q025, q20, q80, q975 = np.quantile(skew, [.025, .20, .80, .975])
    records = []
    for a, b in planned:
        g = float((stats.study.daily_loss(views[b], stats.Q) - stats.study.daily_loss(views[a], stats.Q)).mean())
        lo, hi = (g, g) if {a, b} == {"A", "S1"} else (g + q025, g + q975)
        records.append({"policy": a, "against": b, "gain": g,
                        **{f"gain_low{s}": lo for s in ("", "_block7", "_block28")},
                        **{f"gain_high{s}": hi for s in ("", "_block7", "_block28")}})
    f = SimpleNamespace(s={"comparisons": planned}, table=lambda _: pd.DataFrame(records))
    monkeypatch.setattr(stats, "draws", lambda s, _: np.zeros(5) if np.allclose(s, 0) else s.mean() + skew)

    out = pd.DataFrame(stats.pairs(f, views))
    # Identical pair A vs S1
    ident = out.query("policy == 'A' & against == 'S1' & block == 14").iloc[0]
    assert ident.mde_status == "no difference to estimate"
    assert np.isnan(ident.mde80_pos) and np.isnan(ident.dm_t) and np.isnan(ident.dm_p)
    assert ident.bootstrap_p == 1.0

    # Non-identical pair B vs C uses reference policy C's pinball (2.0), NOT A's (5.0).
    bc = out.query("policy == 'B' & against == 'C' & block == 14").iloc[0]
    assert bc.pinball_reference == pytest.approx(2.0)
    assert bc.mde80_pos == pytest.approx(q975 - q20)
    assert bc.mde80_neg == pytest.approx(q80 - q025)
    assert bc.mde80_pos != pytest.approx(bc.mde80_neg)
    assert bc.mde80_pos_pct_ref == pytest.approx(100 * (q975 - q20) / 2.0)
    assert bc.mde80_neg_pct_ref == pytest.approx(100 * (q80 - q025) / 2.0)
    assert bc.mde80_normal == pytest.approx(2.8 * skew.std(ddof=1))
    assert bc.mde80_normal_pct_ref == pytest.approx(100 * 2.8 * skew.std(ddof=1) / 2.0)


def test_mcs_T_R_and_T_max(monkeypatch):
    monkeypatch.setattr(stats, "DRAWS", 999)
    x = np.random.default_rng(17).normal(size=80)
    losses = pd.DataFrame({"a": x, "b": x, "c": x + 1.0}, index=pd.date_range("2000", periods=len(x)))
    for stat in ("T_R", "T_max"):
        result = pd.DataFrame(stats.mcs(losses, block=7, stat=stat))
        assert result.set_index("model").kept_90.to_dict() == {"a": True, "b": True, "c": False}
        assert result.mcs_p.is_monotonic_increasing
        equal_res = list(stats.mcs(losses.assign(c=x), block=7, stat=stat))
        assert all(r["kept_90"] and r["mcs_p"] == 1.0 for r in equal_res)
    # For two models, T_R and T_max are algebraically identical.
    y = np.random.default_rng(23).normal(0.2, 1.0, size=80)
    two = pd.DataFrame({"a": x, "b": y}, index=pd.date_range("2000", periods=len(x)))
    r_tr = pd.DataFrame(stats.mcs(two, block=7, stat="T_R")).set_index("model")["mcs_p"]
    r_tm = pd.DataFrame(stats.mcs(two, block=7, stat="T_max")).set_index("model")["mcs_p"]
    np.testing.assert_allclose(r_tr.loc[["a", "b"]], r_tm.loc[["a", "b"]])


def test_adjust_by_family_keeps_identical_and_skips_unavailable():
    raw = pd.DataFrame([
        {"family": "f1", "candidate": "a", "reference": "r", "status": "recomputed", "p": 0.02},
        {"family": "f1", "candidate": "b", "reference": "r", "status": "recomputed", "p": 1.0},
        {"family": "f2", "candidate": "c", "reference": "r", "status": "recomputed", "p": 0.02},
        {"family": "f3", "candidate": "d", "reference": "r", "status": "cannot be recomputed", "p": np.nan},
    ])
    out = stats.adjust_by_family(raw)
    # f1 has m=2 (including identical p=1.0), so 0.02 * 2 = 0.04; f2 has m=1, so 0.02 stays 0.02.
    assert out.loc[0, "family_m"] == 2 and out.loc[0, "holm_p"] == pytest.approx(0.04)
    assert out.loc[1, "holm_p"] == pytest.approx(1.0)
    assert out.loc[2, "family_m"] == 1 and out.loc[2, "holm_p"] == pytest.approx(0.02)
    assert pd.isna(out.loc[3, "holm_p"]) and pd.isna(out.loc[3, "family_m"])


def test_t65_april_sensitivity_suppresses_april_alert_switches(monkeypatch):
    monkeypatch.setattr(stats, "DRAWS", 500)
    # 160 days from 2018-03-01 to 2018-08-07.
    days = pd.date_range("2018-03-01", periods=160)
    y = np.full(len(days), 10.0)
    # Trigger >=7 misses for model "m1" in early April (so alert opens in April, shadow=28 switches in May!).
    y[35:43] = 25.0  # 2018-04-05 .. 2018-04-12 (8 misses > upper=15)
    m1_raw = pd.DataFrame({0.1: 5.0, 0.5: 10.0, 0.9: 15.0}, index=days)
    m2_raw = pd.DataFrame({0.1: 5.0, 0.5: 10.0, 0.9: 30.0}, index=days)
    # Make m2 much better during April & May so it wins comparison and shadow.
    m2_raw.iloc[30:] = np.column_stack([y[30:], y[30:], y[30:]])

    def daily_table(raw_df, name):
        t = pd.DataFrame(index=days)
        t["model"] = name
        t[stats.policy.RAW] = raw_df.to_numpy()
        t[stats.policy.SERVED] = raw_df.to_numpy()
        t["y_true"] = y
        return t

    baselines = {"m1": daily_table(m1_raw, "m1"), "m2": daily_table(m2_raw, "m2")}
    settings = stats.policy.Settings(alert_level=7, shadow_days=28, margin_percent=0, gate="better",
                                     recheck_days=28, monitor_days=28, calibration_days=None)
    # Verify replay_from_daily matches bloodcast.policy.replay identically when not suppressing.
    ref_table, _ = stats.policy.replay({"m1": m1_raw, "m2": m2_raw}, pd.Series(y, index=days),
                                       "m1", settings, days[0])
    got_table, got_events = stats.replay_from_daily(baselines, "m1", settings, suppress_alert_month=None)
    assert got_table["model"].equals(ref_table["model"])
    np.testing.assert_allclose(got_table[stats.policy.SERVED], ref_table[stats.policy.SERVED])
    switches = [e for e in got_events if e["event"] == "switch"]
    assert len(switches) == 1
    assert switches[0]["alert_opened"].month == 4 and switches[0]["date"].month == 5

    # Run april_sensitivity for shadows (28, 14): full switches, exclude_April suppresses April-alert switch.
    summary, sw_df = stats.april_sensitivity(baselines, settings, shadows=(28, 14))
    assert set(summary["shadow_days"]) == {28, 14}
    full28 = summary.query("shadow_days == 28 & ~exclude_April").iloc[0]
    drop28 = summary.query("shadow_days == 28 & exclude_April").iloc[0]
    assert full28.switches == 1 and full28.gain > 0 and np.isfinite(full28.gain_low) and np.isfinite(full28.gain_low_block7)
    assert drop28.switches == 0 and drop28.suppressed_switches >= 1 and drop28.gain == 0.0
    assert drop28.conclusion == stats.review.NO_DIFFERENCE
    assert len(sw_df) == 2 and sw_df["in_April"].all()

    # Non-April alert (June) is NOT suppressed when exclude_April=True.
    y_june = np.full(len(days), 10.0)
    y_june[95:103] = 25.0  # 2018-06-04 .. 2018-06-11
    m2_june = m1_raw.copy()
    m2_june.iloc[90:] = np.column_stack([y_june[90:], y_june[90:], y_june[90:]])
    base_june = {
        "m1": daily_table(m1_raw, "m1").assign(y_true=y_june),
        "m2": daily_table(m2_june, "m2").assign(y_true=y_june),
    }
    _, ev_june = stats.replay_from_daily(base_june, "m1", settings, suppress_alert_month=4)
    june_switches = [e for e in ev_june if e["event"] == "switch"]
    assert len(june_switches) == 1 and june_switches[0]["alert_opened"].month == 6


def test_t9_calibration_le_quantiles_A_tertiles_and_gap_streak():
    days = pd.date_range("2019-02-26", periods=7).delete(3)  # 2019-03-01 missing
    # Boundary values y == q10 (0), y == q50 (2), y == q90 (4) must count under y <= q.
    a_median = pd.Series([10., 10., 1., 1., 5., 5.], index=days)
    # Policy B has a different median ordering than A; tertiles must follow A's median (ties by date).
    data = pd.DataFrame({.1: 0., .5: [1., 2., 3., 4., 5., 6.], .9: 4., "y_true": [0., 5., 5., 5., 4., -1.]}, index=days)
    year, *parts = stats.calibration(data, reference_median=a_median)
    assert year["coverage"] == pytest.approx(2 / 6)  # y=0 (in [0,4]) and y=4 (in [0,4])
    assert year["le_q10"] == pytest.approx(2 / 6)  # y=-1 and y=0 <= 0
    assert year["le_q90"] == pytest.approx(3 / 6)  # y=-1, 0, 4 <= 4
    # Three consecutive y=5 days span the gap (indices 1,2 before gap, index 3 after gap) -> streak is 2, not 3.
    assert year["longest_above"] == 2 and year["longest_outside"] == 2
    # A's median tertiles: T1 = indices (2,3) -> y=[5,5] cov=0; T2 = (4,5) -> y=[4,-1] cov=0.5; T3 = (0,1) -> y=[0,5] cov=0.5.
    assert [r["coverage"] for r in parts if r["split"] == "tertile"] == [0.0, 0.5, 0.5]


def test_break_even_crossing_and_no_crossing():
    assert stats.break_even((52, 1), (2, 3)) == ("crossing", 25.0)
    assert stats.break_even((52, 3), (2, 1)) == ("no crossing", None)
    assert stats.break_even((52, 0), (0, 0)) == ("no crossing", None)
    assert stats.break_even((2, 3), (2, 3)) == ("every rate", None)


def test_t7_scenarios_with_without_december_and_outage(monkeypatch):
    monkeypatch.setattr(stats.review.faults, "FAULTS", ("missing day",))
    monkeypatch.setattr(stats.engineer, "work", lambda f, n: {"khi dữ liệu đúng": 52 if n == "A" else 0})
    settings = {"start": "2000-01-01", "end": "2000-12-31"}
    months = [f"2000-{m:02d}-15" for m in range(1, 13)]

    case_rows = []
    for fault in ("missing day", "outage"):
        for name in ("A", "S1", "B", "C"):
            checks = ("monthly", "weekly", "daily") if name == "A" else ("system",)
            for chk in checks:
                for day in months:
                    dec = day.startswith("2000-12")
                    if fault == "outage":
                        actions, wrong, missing, dev = (0, 0, 1, 10.0) if name == "A" else (0, 0, 0, 0.0)
                    else:
                        # Monthly A misses Dec-15 (0 actions in Dec, 2 in other 11 months); C takes 3 actions every month.
                        actions = (0 if (chk == "monthly" and dec) else 2) if name == "A" else 3
                        wrong, missing, dev = (4, 0, 18.0) if name == "A" else (1, 0, 2.0)
                    case_rows.append({
                        "policy": name, "check": chk, "fault": fault, "fault_day": day, "not_injected": np.nan,
                        "checks": 0, "confirmations": 0, "corrections": actions, "reruns": 0,
                        "reruns_after_confirmation": 0, "manual_actions": actions,
                        "wrong_days": wrong, "missing_days": missing, "total_deviation": dev,
                    })
    cases_df = pd.DataFrame(case_rows)

    def one(name, root, policy, check, fault):
        c = cases_df[(cases_df.policy == policy) & (cases_df.check == check) & (cases_df.fault == fault)]
        return pd.Series({
            "injected": len(c), "routine_checks_in_the_year": stats.review.faults.routine_checks(settings, check),
            "manual_actions": int(c.manual_actions.sum()), "total_deviation": float(c.total_deviation.sum()),
            "wrong_days": int(c.wrong_days.sum()), "missing_days": int(c.missing_days.sum()),
        })

    f = SimpleNamespace(table=lambda n, *_: cases_df, one=one, s=settings, fault=None)
    rows = pd.DataFrame(stats.scenarios(f))

    # Monthly A on data fault: 12 routine checks.
    # All 12 months: A c1 = 22/12, C c1 = 3 -> crossing = 12 / (3 - 22/12) = 144/14.
    all_m = rows.query("fault == 'missing day' & months == 'all_12_months' & A_check == 'monthly' & policy == 'C' & faults_per_year == 12").iloc[0]
    no_dec = rows.query("fault == 'missing day' & months == 'without_december' & A_check == 'monthly' & policy == 'C' & faults_per_year == 12").iloc[0]
    assert all_m.fault_kind == "data_fault" and all_m.C_equals_A == "crossing"
    assert all_m.faults_at_equality == pytest.approx(12 / (3 - 22 / 12))
    assert no_dec.faults_at_equality == pytest.approx(12.0)  # 12 / (3 - 2) = 12
    assert no_dec.bags_avoided == pytest.approx(12 * 16.0) and no_dec.wrong_forecasts_avoided == pytest.approx(12 * 3.0)

    # Outage is kept apart with fault_kind == "outage" and has no crossing.
    outage = rows.query("fault == 'outage' & months == 'all_12_months' & A_check == 'weekly' & policy == 'C' & faults_per_year == 6").iloc[0]
    assert outage.fault_kind == "outage" and outage.C_equals_A == "no crossing" and pd.isna(outage.faults_at_equality)
    assert outage.missing_forecasts_avoided == pytest.approx(6.0)


def test_stages_keep_provenance_and_separate_mcs_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(stats, "OUT", tmp_path)
    monkeypatch.setattr(stats, "locked_commit", lambda: "locked")
    monkeypatch.setattr(stats, "statistics", lambda: {"t6_previous": pd.DataFrame({
        "family": ["f1", "f2"], "status": ["recomputed", "cannot be recomputed"],
        "p": [.01, np.nan], "holm_p": [.01, np.nan], "bh_p": [.01, np.nan],
    })})
    mcs_df = pd.DataFrame({
        "stat": ["T_R", "T_R", "T_max", "T_max"], "block": [14, 14, 14, 14],
        "kept_90": [True, False, True, True], "model": ["a", "b", "a", "b"],
    })
    monkeypatch.setattr(stats, "cached_models", lambda _: {"t6_mcs_2018": mcs_df, "t6_mcs_2019": mcs_df})
    for stage in ("statistics", "mcs"):
        monkeypatch.setattr(sys, "argv", ["tool", "--stage", stage])
        stats.main()
    doc = stats.review.read(tmp_path / "result_statistics.yaml")
    assert doc["historical"]["unavailable"] == 1
    assert doc["historical"]["by_family"]["f1"] == {"m": 1, "holm_005": 1, "bh_005": 1}
    assert doc["t6_mcs_2018"] == {"T_R": ["a"], "T_max": ["a", "b"]}
    assert doc["t6_mcs_2019"] == {"T_R": ["a"], "T_max": ["a", "b"]}
    assert set(doc["tables"]) == {"t6_previous.csv", "t6_mcs_2018.csv", "t6_mcs_2019.csv"}
    for name, command in doc["tables"].items():
        table = pd.read_csv(tmp_path / name)
        assert table.command.eq(command).all() and table.protocol_commit.eq("locked").all()


def test_previous_families_sizes_and_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(stats, "REPORT", tmp_path)
    monkeypatch.setattr(stats, "DRAWS_P", 200)
    days = pd.date_range("2000-01-01", periods=30)
    y = np.full(len(days), 10.0)
    base_df = pd.DataFrame({0.1: 8.0, 0.5: 10.0, 0.9: 12.0, "y_true": y}, index=days)
    alt_df = pd.DataFrame({0.1: 7.0, 0.5: 9.0, 0.9: 11.0, "y_true": y}, index=days)
    alt_df.iloc[::2, 1] = 10.5  # non-constant difference
    fake_trials = {"r_base": base_df, "r_alt": alt_df}
    monkeypatch.setattr(stats, "trial", lambda rid, replay=False: fake_trials[rid])
    gain_val = float((stats.study.daily_loss(base_df, stats.Q) - stats.study.daily_loss(alt_df, stats.Q)).mean())

    # 1. predictors_2018 (m=7, one identical model with initial_run_id == selected_run_id)
    pd.DataFrame([
        {"model": f"m{i}", "initial_run_id": "r_base", "selected_run_id": "r_base" if i == 0 else "r_alt",
         "gain": 0.0 if i == 0 else gain_val}
        for i in range(7)
    ]).to_csv(tmp_path / "2_feature_check_2018.csv", index=False)

    # 2. cadence_2018 (m=5: 4 other intervals + "none" against best)
    pd.DataFrame([
        {"role": "starting_model", "window": "90", "run_id": "r_alt", "best_gain": np.nan},
        *[{"role": "starting_model", "window": w, "run_id": "r_base", "best_gain": gain_val}
          for w in ("0", "1", "3", "7", "30")],
        {"role": "reference", "window": "90", "run_id": "r_base", "best_gain": np.nan},
    ]).to_csv(tmp_path / "3_cadence_trials.csv", index=False)

    # 3. alert_level_2018 shadow14 (m=5) and shadow28 (m=5)
    alert_rows = []
    for opt in ("none", "4", "5", "6", "7", "8"):
        rid = "r_base" if opt == "none" else "r_alt"
        alert_rows.append({"option": opt, "start": "mean of all starting models", "role": "decision",
                           "run_id": np.nan, "vs_first_gain": np.nan if opt == "none" else gain_val})
        for i in range(7):
            alert_rows.append({"option": opt, "start": f"m{i}", "role": "reference", "run_id": rid, "vs_first_gain": np.nan})
    pd.DataFrame(alert_rows).to_csv(tmp_path / "4_alert.csv", index=False)
    pd.DataFrame([{**r, "recheck_days": "28"} for r in alert_rows]).to_csv(tmp_path / "4_recheck.csv", index=False)

    # Minimal method_review files
    mr1 = tmp_path / "method_review" / "I"
    mr2 = tmp_path / "method_review" / "II"
    mr1.mkdir(parents=True)
    mr2.mkdir(parents=True)
    for name in ("1_starting_model", "2_cadence", "3_alert_level"):
        pd.DataFrame([{"option": "cur", "current": "True", "2017_gain": np.nan},
                      {"option": "alt", "current": "False", "2017_gain": "0.1"}]).to_csv(mr1 / f"{name}.csv", index=False)
    pd.DataFrame([{"group": "normal refit", "what": "pinball", "gate": "G2"}]).to_csv(mr2 / "gate_evidence.csv", index=False)

    loss_base = stats.study.daily_loss(base_df, stats.Q)
    loss_alt = stats.study.daily_loss(alt_df, stats.Q)
    policy_losses = {
        year: [("S1", "A", loss_base, loss_base, True)] + [(f"P{i}", "A", loss_base, loss_alt, False) for i in range(5)]
        for year in (2018, 2019)
    }
    table = stats.adjust_by_family(pd.DataFrame(stats.previous(policy_losses)))
    recomp = table[table.status == "recomputed"]
    counts = recomp.groupby("family")["family_m"].first().to_dict()
    assert counts == {
        "predictors_2018": 7, "cadence_2018": 5,
        "alert_level_2018_shadow14": 5, "alert_level_2018_shadow28": 5,
        "policies_2018": 6, "policies_2019": 6,
    }
    # Identical pairs keep p = 1.0 and stay inside their family.
    assert recomp.query("family == 'predictors_2018' & candidate == 'm0'").iloc[0].p == 1.0
    assert recomp.query("family == 'policies_2018' & candidate == 'S1'").iloc[0].p == 1.0
    # Non-daily decisions are listed as cannot be recomputed.
    assert (table.query("family == 'shadow_2018'").status == "cannot be recomputed").all()

