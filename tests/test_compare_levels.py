"""The comparisons between levels: what a method without a model may know, blocks that stay inside a run, and what counts as clear."""

import numpy as np
import pandas as pd
import pytest

from judge_decisions import outcome
from compare_levels import adaptation, closer, compare, holm, mean_of, means, same_weekdays, scored, workload


@pytest.mark.parametrize("days", [1, 7, 30])
def test_the_simple_method_knows_nothing_of_the_period_it_forecasts(days):
    index = pd.date_range("2017-01-01", periods=700)
    y = pd.Series(50 + 10 * (index.day_of_week == 0) + np.random.default_rng(0).normal(0, 3, 700), index)
    made = same_weekdays(y, days, 8)
    T = index[600]
    later = y.copy()
    later[later.index >= T] = 900.0
    pd.testing.assert_series_equal(same_weekdays(later, days, 8).loc[T], made.loc[T])
    want = np.mean([y[y.index < T][lambda s, d=d: s.index.day_of_week == d.day_of_week].tail(8).mean() for d in pd.date_range(T, periods=days)])
    assert made.loc[T, "middle"] == pytest.approx(want)
    known = [mean_of(y, days)[t] - made.loc[t, "middle"] for t in pd.date_range(end=T - pd.Timedelta(days=days), periods=365)]
    assert made.loc[T, "high"] - made.loc[T, "middle"] == pytest.approx(np.quantile(known, 0.9))


def test_a_period_that_is_not_over_or_has_a_gap_is_not_scored():
    y = pd.Series(10.0, pd.date_range("2018-01-01", periods=20))
    y.iloc[8] = np.nan
    shown = pd.DataFrame({"low": 8.0, "middle": 9.0, "high": 11.0}, y.index)
    got = scored(mean_of(y, 7), shown)
    assert list(got.index) == [*y.index[:2], *y.index[9:14]] and got["pinball"].iloc[0] == pytest.approx((0.1 * 2 + 0.5 * 1 + 0.1 * 1) / 3)


def test_blocks_stay_inside_their_run():
    first, second = np.zeros(100), np.ones(300)
    assert means([first, second], 14) == pytest.approx(np.full(10_000, 0.75))  # joined, some draws would hold more of one run


def test_clear_needs_the_interval_and_the_corrected_p_value():
    rng = np.random.default_rng(1)
    runs = [[pd.Series(rng.normal(m, 1, 365)) for _ in range(2)] for m in (1.0, 0.0, 0.09)]
    table = holm(pd.DataFrame([compare(r, 14) for r in runs]))
    assert table["clear"].tolist()[:2] == [True, False] and (table["p_holm"] >= table["p"]).all()
    same = holm(pd.DataFrame([compare([pd.Series(np.zeros(100))], 14)]))
    assert same.loc[0, "p"] == 1 and not same.loc[0, "clear"]


def test_coverage_is_held_against_the_target_in_each_run():
    rng = np.random.default_rng(0)
    draw = lambda p, n=365: pd.Series((rng.random(n) < p).astype(float))  # noqa: E731
    good = closer([(draw(0.8), draw(0.6)), (draw(0.8), draw(0.62))], 14)
    assert good["in_every_run"] and good["low"] > 0
    apart = closer([(pd.Series([1.0] * 9 + [0.0]), pd.Series([1.0] * 8 + [0.0] * 2)), (pd.Series([1.0] * 7 + [0.0] * 3), pd.Series([1.0] * 8 + [0.0] * 2))], 2)
    assert not apart["in_every_run"] and apart["closer_by"] == pytest.approx(-0.1)  # 90 % and 70 % are not 80 % on average


def test_the_days_until_the_system_adapts_are_counted_from_the_change():
    index = pd.date_range("2019-06-01", "2021-12-31")
    y = pd.Series(100.0, index)
    y["2020-03-16":] = 40.0
    level = pd.Series(100.0, index)
    level["2020-05-15":] = 40.0  # this model follows sixty days later
    raw = pd.DataFrame({"low": level - 5, "middle": level, "high": level + 5}).loc["2020-01-01":]
    events = [{"event": "train", "date": "2020-01-01", "reason": "initial"}, {"event": "comparison", "date": "2020-04-10"}, {"event": "train", "date": "2020-04-10", "role": "challenger (shadow)", "reason": "alert"},
              {"event": "promote", "date": "2020-05-15", "challenger_pinball": 1.0}]
    nights = {d: ["error_too_high"] if d >= pd.Timestamp("2020-03-30") else [] for d in raw.index}
    got = adaptation("x", "C", {"raw": raw, "events": events, "nights": nights, "state": {"error_limit": 0.05}}, y, "2020-03-16")
    assert (got["first alert"], got["first action"], got["new version in use"]) == (14, 25, 60)
    assert got["error high"] < 14 and 60 < got["error no longer high"] <= 60 + 28
    calm = adaptation("x", "B", {"raw": raw.assign(low=y - 5, middle=y, high=y + 5), "events": events[:1], "nights": {}, "state": {"error_limit": 0.05}}, y, "2020-03-16")
    assert calm["first action"] is calm["error high"] is calm["error no longer high"] is None


def test_what_is_left_for_people_is_counted_per_year():
    days = pd.date_range("2018-01-01", periods=730)
    h = {"nights": {d: ["upper_misses"] if k < 73 else [] for k, d in enumerate(days)}, "alerts": [{"rule": "upper_misses"}] * 4, "events": [{"event": "value_confirmed"}] * 6 + [{"event": "train", "role": "champion"}, {"event": "train", "reason": "initial"}]}
    got = workload("x", h)
    assert (got["asked"], got["new alert upper_misses"], got["nights with an open alert"], got["models changed by itself"]) == (3, 2, 0.1, 0.5)


def test_a_decision_is_judged_by_what_was_chosen():
    good, bad = np.ones(28), np.full(28, 2.0)
    assert outcome("update used", good, bad)["better_percent"] == 50 and outcome("model kept", good, bad)["better_percent"] == -100
    assert outcome("update refused", bad, good)["chosen_was_better"] and not outcome("model replaced", bad, good)["chosen_was_better"]
