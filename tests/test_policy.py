"""Policy C replayed on cases small enough to work out by hand."""

import numpy as np
import pandas as pd
import pytest

from bloodcast.policy import ROUNDING, SERVED, Settings, lowest, passes_gate, replay, served_quantiles, wins_shadow

Q = [0.1, 0.5, 0.9]
START = pd.Timestamp("2018-01-01")


def day(n):
    return START + pd.Timedelta(days=n)


def rules(**changed):
    return Settings(**{"alert_level": 0, "shadow_days": 14, "margin_percent": 0, "gate": "better", "recheck_days": 28, "monitor_days": 28, "calibration_days": None, **changed})


def flat(value, days, warm=0):
    """A model that forecasts the same three quantiles every day."""
    index = pd.date_range(day(-warm), periods=days + warm)
    return pd.DataFrame([np.broadcast_to(value, 3)] * len(index), index=index, columns=Q, dtype=float)


def constant(value, days, warm=0):
    return pd.Series(float(value), pd.date_range(day(-warm), periods=days + warm))


def happened(events, *names):
    return [(e["event"], (e["date"] - START).days) for e in events if not names or e["event"] in names]


@pytest.mark.parametrize("misses, opened", [(5, False), (6, True)])
def test_alert_opens_at_exactly_k_misses(misses, opened):
    demand = constant(50, 29)
    demand.iloc[10 : 10 + misses] = 61  # the upper bound is 60
    table, events = replay({"a": flat([40, 50, 60], 29)}, demand, "a", rules(alert_level=6), START)
    assert table["misses"].iloc[-1] == misses and table["alert_open"].iloc[-1] == opened
    assert happened(events) == ([("comparison", 28)] if opened else [])


def test_demand_equal_to_the_bound_is_not_a_miss():
    table, _ = replay({"a": flat([40, 50, 60], 29)}, constant(60, 29), "a", rules(alert_level=1), START)
    assert table["misses"].iloc[-1] == 0


def test_nothing_is_counted_before_28_scored_days_and_the_warm_up_never_counts():
    demand = constant(99, 30, warm=40)  # every day is a miss
    table, events = replay({"a": flat([40, 50, 60], 30, warm=40)}, demand, "a", rules(alert_level=1), START)
    assert table["misses"].iloc[:28].isna().all() and not table["alert_open"].iloc[:28].any()
    assert table["misses"].iloc[28:].tolist() == [28, 28]
    assert events[0]["date"] == pd.Timestamp("2018-01-29")


def test_a_miss_leaves_the_window_after_28_days():
    demand = constant(50, 40)
    demand.iloc[5] = 61
    table, _ = replay({"a": flat([40, 50, 60], 40)}, demand, "a", rules(alert_level=1), START)
    assert table.index[table["alert_open"]].tolist() == [day(28), day(29), day(30), day(31), day(32), day(33)]


@pytest.mark.parametrize("recheck, days", [(28, [28, 56, 84]), (14, [28, 42, 56, 70, 84, 98])])
def test_comparisons_keep_their_distance_while_the_model_in_use_stays_best(recheck, days):
    pool = {"a": flat(100, 100), "b": flat(90, 100)}
    _, events = replay(pool, constant(100, 100), "a", rules(recheck_days=recheck), START)
    assert happened(events) == [("comparison", d) for d in days]
    assert events[0]["scores"] == {"a": 0, "b": 5}  # 10 too low costs 1, 5 and 9: on average 5


def test_no_comparison_during_a_shadow_and_the_switch_waits_for_its_end():
    pool = {"a": flat(90, 100), "b": flat(95, 100)}
    table, events = replay(pool, constant(100, 100), "a", rules(shadow_days=42), START)
    # a comparison was due on day 56, in the middle of the shadow of days 28 to 69
    assert happened(events) == [("comparison", 28), ("proposal", 28), ("shadow start", 28), ("switch", 70), ("comparison", 70), ("comparison", 98)]
    assert events[2]["last_day"] == day(69)
    assert (events[3]["active_pinball"], events[3]["candidate_pinball"]) == (5, 2.5)
    assert table["model"].tolist() == ["a"] * 70 + ["b"] * 30


def test_without_a_shadow_the_switch_takes_effect_on_the_day_of_the_comparison():
    pool = {"a": flat(90, 40), "b": flat(95, 40)}
    table, events = replay(pool, constant(100, 40), "a", rules(shadow_days=0, margin_percent=5), START)
    assert happened(events) == [("comparison", 28), ("proposal", 28), ("switch", 28)]
    assert table["model"].tolist() == ["a"] * 28 + ["b"] * 12


def test_the_shadow_is_judged_on_its_own_days_only():
    better_then_worse = flat(95, 60)
    better_then_worse.iloc[28:42] = 80  # exactly the 14 shadow days
    table, events = replay({"a": flat(90, 60), "b": better_then_worse}, constant(100, 60), "a", rules(), START)
    assert happened(events, "switch", "rejection") == [("rejection", 42)]
    assert (events[3]["active_pinball"], events[3]["candidate_pinball"]) == (5, 10)
    assert set(table["model"]) == {"a"}


def test_a_tie_does_not_switch():
    same_from_28 = flat(95, 50)
    same_from_28.iloc[28:] = 90
    _, events = replay({"a": flat(90, 50), "b": same_from_28}, constant(100, 50), "a", rules(), START)
    assert happened(events, "switch", "rejection") == [("rejection", 42)]
    _, events = replay({"a": flat(90, 50), "b": flat(90, 50)}, constant(100, 50), "a", rules(), START)
    assert happened(events) == [("comparison", 28)]  # nor is it proposed


@pytest.mark.parametrize("margin, outcome", [(0, "switch"), (2, "switch"), (5, "rejection")])
def test_margin(margin, outcome):
    pool = {"a": flat(90, 50), "b": flat(90.3, 50)}  # losses 5 and 4.85: 3% lower
    _, events = replay(pool, constant(100, 50), "a", rules(margin_percent=margin), START)
    assert happened(events, "switch", "rejection") == [(outcome, 42)]


@pytest.mark.parametrize("gate, value, proposed", [("better", 89.6, False), ("within_5_percent", 89.6, True), ("within_5_percent", 89.4, False), ("none", 50, True)])
def test_gate_decides_whether_a_worse_model_may_start_a_shadow(gate, value, proposed):
    pool = {"a": flat(90, 50), "b": flat(value, 50)}  # 89.6 loses 4% more, 89.4 6% more
    _, events = replay(pool, constant(100, 50), "a", rules(gate=gate), START)
    assert ("proposal" in [e["event"] for e in events]) == proposed
    assert not happened(events, "switch")


def test_rules_on_their_own():
    assert not passes_gate(5, 5, "better") and passes_gate(5, 5, "within_5_percent") and passes_gate(9, 5, "none")
    assert not wins_shadow(5, 5, 0) and wins_shadow(4.99, 5, 0) and not wins_shadow(4.99, 5, 1)
    with pytest.raises(ValueError):
        passes_gate(1, 2, "loose")


def test_rounding_is_neither_better_nor_worse():
    up, down = np.nextafter(0.3, 1), np.nextafter(0.3, 0)
    assert 0.1 + 0.2 > 0.3 and not passes_gate(0.3, 0.1 + 0.2, "better") and not wins_shadow(0.3, 0.1 + 0.2, 0)
    assert not passes_gate(down, up, "better") and passes_gate(np.nextafter(1.05 * 5, 9), 5, "within_5_percent")
    assert not wins_shadow(np.nextafter(5 * 0.95, 0), 5, 5) and wins_shadow(4.7499, 5, 5)
    assert lowest({"a": up, "b": down, "c": 0.4}) == ["a", "b"] and lowest({}) == []


def test_equal_means_400_days_of_40_machine_steps():
    assert ROUNDING == pytest.approx(3.6e-12, rel=0.02) and ROUNDING == 400 * 40 * 2.0**-52
    assert not passes_gate(4 * (1 - 3e-12), 4, "better") and passes_gate(4 * (1 - 5e-12), 4, "better")
    assert lowest({"a": 1.000000001, "b": 1.0}) == ["b"]


def test_misses_shown_by_the_old_model_still_count_after_a_switch():
    pool = {"a": flat([80, 85, 90], 60), "b": flat([80, 100, 120], 60)}  # a always misses 100, b never
    table, events = replay(pool, constant(100, 60), "a", rules(alert_level=20), START)
    assert happened(events, "switch") == [("switch", 42)]
    assert table["misses"].iloc[42:].tolist() == [28 - n for n in range(18)]
    assert table["alert_open"].iloc[42:].tolist() == [True] * 9 + [False] * 9


def test_the_comparison_window_can_differ_from_the_alert_window():
    flips = flat(80, 90)
    flips.iloc[30:] = 95  # worse than a for 30 days, better afterwards
    pool = {"a": flat(90, 90), "b": flips}
    _, events = replay(pool, constant(100, 90), "a", rules(compare_days=14, recheck_days=1), START)
    assert happened(events, "proposal")[0] == ("proposal", 40)  # 4 days of 10 and 10 of 2.5 are the first mean below 5
    _, events = replay(pool, constant(100, 90), "a", rules(recheck_days=1), START)
    assert happened(events, "proposal")[0] == ("proposal", 49)  # over 28 days it takes 19 of them
    _, events = replay(pool, constant(100, 90), "a", rules(compare_days=56), START)
    assert happened(events, "comparison")[0] == ("comparison", 56)  # no full window earlier, and the warm-up never fills it


def test_gamma_reaches_the_served_interval():
    raw = flat([40, 50, 60], 60, warm=56)
    demand = constant(50, 60, warm=56) + np.random.default_rng(0).normal(0, 15, 116)
    plain, moved = (served_quantiles(raw, demand, 56, gamma) for gamma in (0.0, 0.05))
    assert plain.equals(served_quantiles(raw, demand, 56)) and not plain.equals(moved)
    table, _ = replay({"a": raw}, demand, "a", rules(alert_level=None, calibration_days=56, calibration_gamma=0.05), START)
    assert table[SERVED].to_numpy().tolist() == moved.loc[START:].to_numpy().tolist()


def test_the_interval_follows_the_46th_smallest_of_the_last_56_errors():
    raw, demand = flat([40, 50, 60], 1, warm=57), constant(50, 1, warm=57)
    demand.iloc[0] = 1000  # 57 days back: outside the window
    demand.iloc[1:12] = 63  # 11 errors of +3; the other 45 are -10, so the 46th smallest is +3
    assert served_quantiles(raw, demand, 56).iloc[-1].tolist() == [37, 50, 63]
    demand.iloc[11] = 50  # one fewer, and the 46th smallest is -10
    assert served_quantiles(raw, demand, 56).iloc[-1].tolist() == [50, 50, 50]


def test_a_new_model_brings_its_own_errors_for_the_interval():
    pool = {"a": flat([40, 50, 60], 60, warm=56), "b": flat([60, 65, 68], 60, warm=56)}
    table, events = replay(pool, constant(70, 60, warm=56), "a", rules(calibration_days=56), START)
    assert happened(events, "switch") == [("switch", 42)]
    assert table[SERVED].loc[day(41)].tolist() == [30, 50, 70]  # a was 10 short on each of its days
    assert table[SERVED].loc[day(42)].tolist() == [58, 65, 70]  # b was 2 short, also before it served anyone


def test_policy_b_never_compares():
    table, events = replay({"a": flat(90, 60), "b": flat(95, 60)}, constant(100, 60), "a", rules(alert_level=None), START)
    assert events == [] and set(table["model"]) == {"a"} and not table["alert_open"].any()
    assert table["misses"].iloc[-1] == 28  # still counted


def test_demand_from_a_day_on_changes_nothing_up_to_and_including_that_day():
    rng, index = np.random.default_rng(1), pd.date_range(day(-56), periods=236)
    demand = pd.Series(rng.normal(60, 12, len(index)), index)
    pool = {m: pd.DataFrame(np.add.outer(rng.normal(55, 6, len(index)), [-9, 0, 9]), index=index, columns=Q) for m in "abc"}
    pool["a"].iloc[100:] -= 20  # so that there is a shadow and a switch to check
    settings = rules(alert_level=6, calibration_days=56)
    table, events = replay(pool, demand, "a", settings, START)
    assert happened(events, "switch") and happened(events, "comparison")
    for t in range(28, 180):
        changed = demand.copy()
        changed.loc[day(t) :] = 500
        table2, events2 = replay(pool, changed, "a", settings, START)
        pd.testing.assert_frame_equal(table.drop(columns="y_true").loc[: day(t)], table2.drop(columns="y_true").loc[: day(t)])
        assert [e for e in events if e["date"] <= day(t)] == [e for e in events2 if e["date"] <= day(t)]


def test_refuses_gaps_and_a_short_warm_up():
    pool, demand = {"a": flat(90, 40, warm=55)}, constant(100, 40, warm=55)
    with pytest.raises(ValueError, match="warm-up"):
        replay(pool, demand, "a", rules(calibration_days=56), START)
    with pytest.raises(ValueError, match="every day"):
        replay(pool, demand.drop(day(3)), "a", rules(), START)
    with pytest.raises(ValueError, match="every day"):
        replay({"a": pool["a"].iloc[1:]}, demand, "a", rules(), START)


# --- a day without real demand ---------------------------------------------------------------------------------------
def test_an_unscored_day_moves_every_count_by_one_day():
    pool = {"a": flat(90, 120), "b": flat(95, 120)}
    settings = rules(monitor_days=10, shadow_days=5, recheck_days=12)
    _, events = replay(pool, constant(100, 120), "a", settings, START)
    assert happened(events)[:6] == [("comparison", 10), ("proposal", 10), ("shadow start", 10), ("switch", 15), ("comparison", 22), ("comparison", 34)]
    for gap, moved in ((3, [11, 11, 11, 16, 23, 35]), (12, [10, 10, 10, 16, 23, 35]), (18, [10, 10, 10, 15, 23, 35]), (30, [10, 10, 10, 15, 22, 35])):
        _, events = replay(pool, constant(100, 120), "a", settings, START, unscored=[day(gap)])
        assert [d for _, d in happened(events)][:6] == moved, gap
        assert events[2]["last_day"] == day(moved[3] - 1)


def test_the_filled_value_of_an_unscored_day_changes_nothing():
    rng, index = np.random.default_rng(3), pd.date_range(day(-20), periods=120)
    demand = pd.Series(rng.normal(60, 12, len(index)), index)
    pool = {m: pd.DataFrame(np.add.outer(rng.normal(55, 6, len(index)), [-9, 0, 9]), index=index, columns=Q) for m in "ab"}
    settings, gap = rules(alert_level=2, monitor_days=12, calibration_days=18, shadow_days=6, recheck_days=12), [day(-5), day(40)]
    tables = []
    for filled in (0, 5000):
        demand.loc[gap] = filled
        tables.append(replay(pool, demand, "a", settings, START, unscored=gap))
    pd.testing.assert_frame_equal(tables[0][0], tables[1][0])
    assert tables[0][1] == tables[1][1] and np.isnan(tables[0][0].loc[day(40), "y_true"])
    assert not np.isnan(tables[0][0].loc[day(40), "served_upper"])  # it is still served
    with pytest.raises(ValueError, match="warm-up"):  # 20 days of warm-up hold only 19 errors
        replay(pool, demand, "a", rules(calibration_days=20), START, unscored=gap[:1])
