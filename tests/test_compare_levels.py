"""The comparisons between levels: what a method without a model may know, blocks that stay inside a run, and what counts as clear."""

import numpy as np
import pandas as pd
import pytest

from compare_levels import closer, compare, holm, mean_of, means, recommended, same_weekdays, scored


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


def test_the_recommended_level_is_the_highest_whose_own_step_passes():
    def asked(S2=0.0, B=0.0, C=0.0, clear=(), near=0.05, low=0.01, every=True, worse=None, years=1):
        gain = {"S2": S2, "B": B, "C": C}
        steps = [("S2", "S1"), ("B", "S2"), ("C", "B"), ("C", "S1")]
        main = pd.DataFrame([{"new": n, "old": o, "days": d, "gain": -1.0 if worse in ((n, d), (n, o, d)) else gain[n], "low": 0.0, "high": 1.0, "p_holm": 0.01, "clear": (n in clear and d == 1) or worse in ((n, d), (n, o, d))} for n, o in steps for d in (1, 7, 30)])
        yearly = pd.DataFrame([{"new": n, "old": o, "days": 1, "gain": gain[n] * k} for n, o in steps for k in (1, years)])
        table = recommended(main, yearly, {"closer_by": near, "low": low, "high": 0.1, "in_every_run": every})
        return table.loc[table["recommended"], "level"].item()
    assert asked() == "S2" and asked(low=-0.01) == asked(every=False) == "S1"
    assert asked(S2=-0.1, clear=("S2",)) == "S1"  # nearer to 80 %, but clearly a worse forecast
    assert asked(C=0.1, clear=("C",)) == "C" and asked(C=0.1, clear=("C",), years=-1) == "S2" and asked(C=0.1) == "S2"
    assert asked(B=0.1, clear=("B",), worse=("B", 30)) == "S2"
    for days in (1, 7, 30):  # better than B, which was worse than the levels below it
        assert asked(C=0.1, clear=("C",), worse=("C", "S1", days)) == "S2"


def test_coverage_is_held_against_the_target_in_each_run():
    rng = np.random.default_rng(0)
    draw = lambda p, n=365: pd.Series((rng.random(n) < p).astype(float))  # noqa: E731
    good = closer([(draw(0.8), draw(0.6)), (draw(0.8), draw(0.62))], 14)
    assert good["in_every_run"] and good["low"] > 0
    apart = closer([(pd.Series([1.0] * 9 + [0.0]), pd.Series([1.0] * 8 + [0.0] * 2)), (pd.Series([1.0] * 7 + [0.0] * 3), pd.Series([1.0] * 8 + [0.0] * 2))], 2)
    assert not apart["in_every_run"] and apart["closer_by"] == pytest.approx(-0.1)  # 90 % and 70 % are not 80 % on average
