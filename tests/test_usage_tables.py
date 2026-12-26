"""The secondary tables of docs/giao-thuc-2019-v2.md, changes 49 to 51, on small series that can be checked by hand."""

import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import usage_tables as usage  # noqa: E402

study, Q = usage.study, [0.1, 0.5, 0.9]
S = {"quantiles": Q, "bootstrap": {"block_days": 14, "sensitivity_block_days": [7, 28], "draws": 200, "seed": 42}, "independence": {"permutations": 200, "seed": 42},
     "arima": {"season_days": 7, "skipped_days": 28}, "refit_comparison_days": 28}
DAYS = pd.date_range("2018-01-01", periods=120, name="date")


def shown(median, below=10.0, above=10.0, y=100.0, days=DAYS):
    return pd.DataFrame({0.1: median - below, 0.5: median, 0.9: median + above, "y_true": y}, days).astype(float)


def series(text, start="2018-01-01"):
    """'.' a day without a miss, 'x' a miss, ' ' a day without a score."""
    days = pd.date_range(start, periods=len(text))
    return pd.Series([c == "x" for c in text if c != " "], days[[c != " " for c in text]])


def test_the_independence_statistic_of_a_series_worked_out_by_hand():
    # ..xxx....x has 9 pairs: 4 without and without, 2 without and with, 1 with and without, 2 with and with a miss.
    found = usage.independence(series("..xxx....x"), 10_000, 42)
    # 2 [6 ln(2/3) + 3 ln(1/3) - 5 ln(5/9) - 4 ln(4/9)] = 2 (-5.728628 + 6.182654)
    assert found["lr"] == pytest.approx(0.908052, abs=2e-6) and found["pairs"] == 9
    assert (found["after_a_miss"], found["after_no_miss"]) == pytest.approx((2 / 3, 1 / 3))
    # p is the share among all 210 orders of 4 misses on 10 days
    ratios = []
    for days in itertools.combinations(range(10), 4):
        x = np.isin(np.arange(10), days)
        ratios.append(float(usage.likelihood_ratio(*(np.count_nonzero(a & b) for a, b in ((~x[:-1], ~x[1:]), (~x[:-1], x[1:]), (x[:-1], ~x[1:]), (x[:-1], x[1:]))))))
    assert found["p"] == pytest.approx(np.mean(np.array(ratios) >= found["lr"] - 1e-9), abs=0.02)


def test_only_two_scored_days_in_a_row_are_a_pair():
    # A miss on 28 February and one on 2 March, with no score on 1 March.
    apart = usage.independence(series(".x x.", "2019-02-27"), 100, 1)
    assert apart["pairs"] == 2 and apart["after_a_miss"] == 0 and apart["after_no_miss"] == 1
    assert usage.independence(series(".xx.", "2019-02-27"), 100, 1)["pairs"] == 3


def test_the_p_value_is_never_0_and_no_miss_says_nothing():
    runs = usage.independence(series("." * 100 + "x" * 20), 100, 1)
    assert runs["p"] == 1 / 101 and runs["lr"] > 50
    none = usage.independence(series("." * 30), 100, 1)
    assert (none["lr"], none["p"], none["after_a_miss"], none["after_no_miss"]) == (0, 1, None, 0)


def test_the_plain_average_adds_no_errors_and_uses_the_seven_days_before():
    demand = pd.Series(np.arange(120.0) ** 2, DAYS)
    plain = usage.plain_average(demand, 7)
    assert plain.iloc[:7].isna().all() and plain.iloc[7] == np.mean(np.arange(7.0) ** 2)
    demand.iloc[20:] = 0
    assert usage.plain_average(demand, 7).iloc[:21].equals(plain.iloc[:21])  # nothing of the day itself
    assert len({usage.PLAIN, usage.AVERAGE}) == 2


def test_the_two_results_of_the_hospital_user():
    y = pd.Series(100.0, DAYS)
    y.iloc[:4] = [110, 112, 115, 80]  # on the bound of 110 is inside
    good, average = shown(100, y=y), shown(100, above=5.0, y=y)
    table = usage.hospital({"A": good, "B": shown(140, y=y), "C": shown(100, y=y)}, pd.Series(np.r_[np.full(60, 120.0), np.full(60, 90.0)], DAYS), average, S).set_index("policy")
    a = table.loc["A"]
    assert (a["days_above"], a["mean_above"], a["largest_above"], a["days_below"], a["mean_width"]) == (2, 3.5, 5, 1, 20)
    assert a["reference_days_above"] == 3 and a["mae"] == pytest.approx((10 + 12 + 15 + 20) / 120)
    assert a["mae_gain"] == pytest.approx(a["reference_mae"] - a["mae"]) and a["mae_gain_low"] > 0 and a["mae_gain_pct"] == pytest.approx(100 * a["mae_gain"] / a["reference_mae"])
    # 0.9 a "túi" for each one that the bound was too low, 0.1 for each that it was too high
    assert a["upper_pinball"] == pytest.approx((0.9 * (2 + 5) + 0.1 * 30 + 116 * 0.1 * 10) / 120)
    assert table["conclusion"].tolist() == ["có thể tham khảo", "kém hơn trung bình 7 ngày", "có thể tham khảo"] and set(table["unit"]) == {"túi"}
    y = pd.Series(100 + np.random.default_rng(0).normal(0, 5, 120), DAYS)
    unsure = usage.hospital({"A": shown(100.5, y=y)}, pd.Series(99.5, DAYS), shown(100, y=y), S)
    assert unsure["conclusion"].tolist() == ["chưa đủ bằng chứng"]
    with pytest.raises(ValueError, match="do not cover"):
        usage.hospital({"A": good}, pd.Series(100.0, DAYS[1:]), average, S)


def test_the_check_of_the_range_before_and_after_the_adjustment():
    y = pd.Series(np.where(np.arange(120) % 10 == 0, 115.0, 100.0), DAYS)
    table = usage.engineer({"B": {"raw": shown(100, y=y), "served": shown(100, above=15.0, y=y)}}, S).set_index("range")
    raw, served = table.loc["before adjustment"], table.loc["after adjustment"]
    assert (raw["share_above"], raw["share_inside"], raw["share_below"], served["share_above"]) == pytest.approx((0.1, 0.9, 0, 0))
    assert raw["share_above_low"] <= 0.1 <= raw["share_above_high"] and {"share_above_low_block7", "share_above_low_block28"} <= set(table)
    assert raw["above_after_a_miss"] == 0 and raw["above_pairs"] == 119 and raw["pinball"] == pytest.approx(study.score(shown(100, y=y), Q)["pinball"])


def test_the_same_forecast_every_day_is_no_difference_and_not_an_unsure_one():
    rng = np.random.default_rng(3)
    f = shown(100, y=pd.Series(100 + rng.normal(0, 5, 120), DAYS))

    def verdicts(g):
        return set(usage.against_references({"B": {"raw": g, "served": g}}, {"ARIMA": f}, S)["verdict"])

    assert verdicts(f.copy()) == {"không có khác biệt nào xảy ra"}
    assert verdicts(f.assign(**{}).mul({0.1: 1 + 1e-15, 0.5: 1, 0.9: 1, "y_true": 1})) == {"không có khác biệt nào xảy ra"}  # only rounding
    other = f.copy()
    other.loc[DAYS[50], 0.9] += 1e-3
    assert verdicts(other) == {"not told apart"}


def test_an_equal_loss_of_another_forecast_is_not_no_difference():
    """5 below and 5 above the demand cost the same, and are not the same forecast."""
    y = pd.Series(100.0, DAYS)
    low, high = (shown(95, below=15.0, above=25.0, y=y), shown(105, below=25.0, above=15.0, y=y))
    assert low[Q].iloc[0].tolist() == [80, 95, 120] and high[Q].iloc[0].tolist() == [80, 105, 120]
    table = usage.against_references({"B": {"raw": low, "served": low}}, {"ARIMA": high}, S)
    assert table["gain"].abs().max() < 1e-12 and set(table["verdict"]) == {"not told apart"}
    user = usage.hospital({"B": low}, pd.Series(105.0, DAYS), high, S).iloc[0]
    assert (user["mae_verdict"], user["upper_verdict"]) == ("not told apart", "not told apart")
    refits = usage.old_and_new({"B": [(DAYS[0], DAYS[-1], "m")]}, {"m": low}, {"m": high}, S, [])
    assert refits["verdict"].tolist() == ["not told apart"]


# --- change 50 ------------------------------------------------------------------------------------------------------
def demand(days=230):
    rng, index = np.random.default_rng(7), pd.date_range("2017-06-01", periods=days, name="date")
    return pd.DataFrame({"y": 60 + 15 * np.sin(2 * np.pi * np.arange(days) / 7) + rng.normal(0, 4, days)}, index)


def test_arima_uses_no_demand_of_the_day_it_forecasts_or_later():
    frame, spec = demand(), usage.arima_spec(S)
    start, end, changed = frame.index[190], frame.index[-1], frame.index[213]
    made = usage.arima_quantiles(frame, spec, start, 20, end)
    other = frame.copy()
    other.loc[changed:, "y"] += 50
    again = usage.arima_quantiles(other, spec, start, 20, end)
    assert made.loc[:changed, Q].equals(again.loc[:changed, Q]) and not made.loc[changed:, Q].iloc[1:].equals(again.loc[changed:, Q].iloc[1:])
    assert made.index.equals(frame.loc[start:end].index) and (made[0.1] < made[0.5]).all() and (made[0.5] < made[0.9]).all()


def test_the_range_of_arima_is_that_of_its_own_errors_without_the_first_and_the_filled_days():
    frame, spec = demand(200), usage.arima_spec(S)
    start, end, filled = frame.index[190], frame.index[-1], frame.index[[100, 150]]
    frame.loc[filled, "y"] = [300, 0]
    model = usage.make_model(spec["model"]).fit(frame.loc[frame.index < start])
    points = model.predict(frame.loc[start:end])
    error = frame["y"].iloc[:190] - model.model.predict_in_sample()["fitted"]
    keep = error.iloc[28:].drop(filled)  # the filled days stay in the history that the model was fitted on
    made = usage.arima_quantiles(frame, spec, start, 90, end, exclude_train=filled)
    assert np.allclose(made[Q].to_numpy(), points[:, None] + np.quantile(keep, Q), rtol=0, atol=1e-9)
    assert not np.allclose(usage.arima_quantiles(frame, spec, start, 90, end)[Q], made[Q])


def test_a_policy_is_held_against_both_references():
    y = pd.Series(100 + np.random.default_rng(2).normal(0, 3, 120), DAYS)
    policy = {"raw": shown(100, y=y), "served": shown(100, below=5.0, above=5.0, y=y)}
    table = usage.against_references({"B": policy}, {usage.ARIMA: shown(100, y=y), usage.AVERAGE: shown(130, y=y)}, S).set_index(["against", "measure", "range"])
    assert len(table) == 6 and table.loc[("ARIMA", "pinball", "before adjustment"), "verdict"] == usage.NO_DIFFERENCE
    assert table.loc[("ARIMA", "pinball", "after adjustment"), "verdict"] == "clearly better" and (table.loc[usage.AVERAGE, "verdict"] == "clearly better").all()
    assert table.loc[("ARIMA", "mae", usage.NOT_ADJUSTED), "value"] == pytest.approx((y - 100).abs().mean())


# --- change 51 ------------------------------------------------------------------------------------------------------
def test_the_old_version_is_held_against_the_new_one_until_the_next_refit():
    first, second = DAYS[40], DAYS[100]
    spans = {"B": usage.refit_spans([(first, "m"), (second, "m")], DAYS[-1])}
    assert spans["B"] == [(first, DAYS[99], "m"), (second, DAYS[-1], "m")]
    y = pd.Series(100.0, DAYS)
    table = usage.old_and_new(spans, {"m": shown(100, y=y)}, {"m": shown(104, y=y)}, S, [DAYS[50]])
    assert table["days"].tolist() == [59, 20] and table["until"].tolist() == [DAYS[99].date(), DAYS[-1].date()]
    # 2 of the 3 quantiles lie nearer: 0.1 x (6 - 10) + 0.5 x 4 + 0.1 x 4, over 3
    assert table["gain"].tolist() == pytest.approx([2 / 3] * 2) and table["verdict"].tolist()[0] == "clearly better"
    assert pd.isna(table.loc[1, ["gain_low", "gain_high", "verdict"]]).all()  # fewer than 28 days: numbers only
    empty = usage.old_and_new({"A": []}, {}, {}, S, [])
    assert empty.empty and {"policy", "refit_on", "model"} <= set(empty)


def test_only_whole_forecasts_of_the_same_days_can_be_the_same():
    """One day without a number hid every other difference; the largest number of the year set the rounding of all."""
    f = shown(100, y=pd.Series(100.0, DAYS))[Q]
    other = f.copy()
    other.loc[DAYS[3], 0.5] = 90.0
    for lost in (np.nan, np.inf):
        for a, b in ((f, other), (other, f)):
            a, b = a.copy(), b.copy()
            a.loc[DAYS[0], 0.1] = lost
            with pytest.raises(ValueError, match="without a number"):
                usage.same_forecast(a, b)
    for wrong in (f.iloc[1:], f.iloc[::-1], f[Q[:2]], f.shift(freq="D")):
        with pytest.raises(ValueError, match="Not the same days and quantiles"):
            usage.same_forecast(f, wrong)
    small, large = f.copy(), f.copy()
    for x in (small, large):
        x.loc[DAYS[0]] = 1e9
    small.loc[DAYS[1], 0.1], large.loc[DAYS[1], 0.1] = 1e-4, 2e-4
    assert not usage.same_forecast(small, large) and usage.same_forecast(small, small.copy())


@pytest.mark.parametrize("gain, low, high, said", [(1, 0.5, 2, usage.BETTER), (-0.1, 0.5, 2, usage.NOT_TOLD_APART), (0, 0.5, 2, usage.NOT_TOLD_APART), (1, -0.5, 2, usage.NOT_TOLD_APART),
                                                   (-1, -2, -0.5, usage.WORSE), (0.1, -2, -0.5, usage.NOT_TOLD_APART), (-1, -2, 0.5, usage.NOT_TOLD_APART)])
def test_clear_needs_the_interval_and_the_observed_difference_on_one_side(monkeypatch, gain, low, high, said):
    """Protocol, section 3. The interval of a bootstrap can lie on one side of 0 and the observed difference on the other."""
    monkeypatch.setattr(usage.study, "compare", lambda *a: {"gain": gain, "gain_low": low, "gain_high": high})
    assert usage.told(None, None, {}, False)["verdict"] == said
    assert usage.told(None, None, {}, True)["verdict"] == usage.NO_DIFFERENCE
