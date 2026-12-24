"""The extra basis runner: effects that are planted must be found, days that come later must not matter, and every stage runs
on synthetic data."""

import copy
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from test_basis_study import BASIS, BOOT, CFG, RULES, demand_file
from test_policies import Q, START, WARM_UP, day, empty_mlflow, make, nights, served  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_extra_basis_study as extra  # noqa: E402

basis, study, thresholds = extra.basis, extra.study, extra.thresholds
RULE, PLAN = (yaml.safe_load(p.read_text(encoding="utf-8")) for p in (extra.CONFIG, extra.PLAN))
MONITORING = yaml.safe_load(extra.OTHER_ALERTS.read_text(encoding="utf-8"))["monitoring"]


# --- J --------------------------------------------------------------------------------------------------------------
def test_the_basel_rule_gives_the_levels_of_the_protocol():
    share = 1 - CFG["quantiles"][-1]
    assert [extra.basel_level(w, share) for w in (14, 28, 56, 84)] == [3, 6, 9, 13]
    assert extra.basel_level(RULES["monitor_days"], share) == thresholds.OLD_LEVEL
    assert extra.basel_level(250, 0.01) == 5  # Basel's own case: 99% over 250 days, where the warning zone starts at 5


# --- rules ----------------------------------------------------------------------------------------------------------
DAYS = pd.date_range("2017-01-01", periods=364)


def loss(mean, unsure=0.0):
    return pd.Series(mean + np.repeat([unsure, -unsure], 182), DAYS)


@pytest.mark.parametrize("other, verdict, words", [(loss(4.2), "practical choice", "The result depends on this value: 1 saves -0.2000"), (loss(3.9), "practical choice", "1 saves 0.1000"),
                                                   (loss(4.01, 0.9), extra.CANNOT_TELL, "does not show that they are equal"), (loss(4), "no effect", "the same daily loss")])
def test_a_value_that_is_only_looked_at_is_never_changed(other, verdict, words):
    entry = extra.looked_at(basis.Comparison("x", 0, {0: loss(4), 1: other}), BOOT, "start of the schedule")
    assert (entry["chosen"], entry["verdict"]) == (0, verdict) and words in entry["reason"] and "Nothing is chosen" in entry["reason"]


@pytest.mark.parametrize("none, verdict, words", [(4.0, "changed", "It is clearly better than none"), (3.8, "practical choice", "It is not clearly better than none")])
def test_a_penalty_that_wins_is_also_compared_with_no_penalty(none, verdict, words):
    # 20 beats the 5 in use. Whether it also beats no penalty depends on how unsure that one is.
    c = basis.Comparison("m_reg_lambda", 5, {"none": loss(none, 0 if none == 4 else 1), 5: loss(4), 20: loss(3.7)})
    entry = extra.against_none(c, extra.judged(c, BOOT, "trees"), BOOT)
    assert (entry["chosen"], entry["verdict"]) == (20, verdict) and words in entry["reason"]
    assert entry["contrasts"] == {"trees": [2, 0], extra.AGAINST_NONE: [1, 0]}
    kept = basis.Comparison("m_reg_lambda", 5, {"none": loss(4.2), 5: loss(4), 20: loss(4.1)})
    assert extra.AGAINST_NONE not in extra.against_none(kept, extra.judged(kept, BOOT, "trees"), BOOT)["contrasts"]


def test_blocks_that_disagree_about_none_disagree_about_the_decision(monkeypatch):
    c = basis.Comparison("m_reg_lambda", 5, {"none": loss(4), 5: loss(4), 20: loss(3.7)})
    entry = extra.judged(c, BOOT, "trees")
    clear = {"gain": 0.3, "gain_low": 0.1, "gain_high": 0.5, "gain_low_block7": 0.1, "gain_high_block7": 0.5, "gain_low_block28": -0.1, "gain_high_block28": 0.7}
    monkeypatch.setattr(thresholds, "compare", lambda *_: clear)
    assert entry["same_decision_with_blocks"] == {7: True, 28: True} and extra.against_none(c, entry, BOOT)["same_decision_with_blocks"] == {7: True, 28: False}


def test_every_entry_says_how_much_the_result_moves():
    entry = extra.judged(basis.Comparison("x", 2, {1: loss(4.4), 2: loss(4), 3: loss(3.6)}), BOOT, "trees")
    assert (entry["chosen"], entry["verdict"]) == (3, "changed")
    assert entry["if_changed"] == "Pinball runs from 3.6000 (3) to 4.4000 (1), a range of 20.00% of the 4.0000 with 2."
    assert extra.moves({1: 4.0, 2: 4.0 * (1 + 1e-15)}, 1) == "Pinball is the same with every option (4.0000)."


def test_weights_of_the_quantiles():
    trials = pd.DataFrame({"model": ["a", "b"], "pinball": [3.9, 4.0], "pinball_q10": [2.0, 2.2], "pinball_q90": [3.0, 3.3], "mae": [12, 13]})
    criteria = [c for c in trials if c != "model"]
    assert extra.leaders(trials, criteria, "a")[1]["verdict"] == "no effect"
    trials.loc[1, "pinball_q90"] = 2.5
    table, entry = extra.leaders(trials, criteria, "a")
    assert entry["verdict"] == "practical choice" and "pinball_q90: b" in entry["reason"] and "20.00% above" in entry["if_changed"]
    assert table[(table["option"] == "pinball_q90") & table["leads"]]["model"].tolist() == ["b"]
    with pytest.raises(SystemExit, match="lowest pinball"):
        extra.leaders(trials, criteria, "b")


# --- H: a missing day -----------------------------------------------------------------------------------------------
class SameAs:
    """A model that learned nothing: every quantile is one column."""

    def __init__(self, column):
        self.column = column

    def predict(self, frame):
        return np.repeat(frame[[self.column]].to_numpy(dtype=float), 3, axis=1)


def missing(demand, days, models, **changed):
    ctx = extra.Context(None, None, CFG, BASIS, RULES, {}, extra={**RULE, "missing_day": {**RULE["missing_day"], **changed}})
    exog = pd.DataFrame({"max_temp": 20.0, "min_temp": 10.0, "rainy": 0.0}, demand.index)
    return extra.later_losses(ctx, (demand, exog), models, days)


LONG = pd.date_range("2016-01-01", "2016-12-31")
WEEKLY = pd.Series(np.array([50, 80, 60, 90, 70, 40, 30.0])[LONG.day_of_week], LONG)
OLD = LONG[0]


def test_the_way_that_fits_the_pattern_costs_nothing_and_the_other_does():
    days, models = pd.date_range("2016-08-01", periods=42), {"m": [(OLD, SameAs("lag_7"))]}
    made = missing(WEEKLY, days, models)
    assert made[None].abs().max(axis=None) < 1e-9 and made[7].equals(made[None]) and made["median of the same weekday"].equals(made[None])
    # one of the 28 days is wrong, by the step from the day before: pinball of three equal quantiles is half of it
    step = WEEKLY.diff().abs().loc[days].to_numpy()
    assert made[1]["m"].to_numpy() == pytest.approx(step / 2 / 28)
    series = {o: 4 + made[o]["m"] for o in RULE["missing_day"]["options"]}
    assert basis.Comparison("x", 7, series).choose(BOOT) == (7, "kept") and basis.Comparison("x", 1, series).choose(BOOT)[1] == "changed"


def test_the_filled_number_also_moves_the_level_of_the_later_days():
    days = pd.date_range("2016-08-01", periods=14)
    level, step = WEEKLY.shift(1).rolling(90).mean(), WEEKLY.shift(1) - WEEKLY
    made = missing(WEEKLY, days, {"m": [(OLD, SameAs("level_90"))]})
    for d in days:
        after = pd.date_range(d + pd.Timedelta(days=1), periods=28)
        assert made[1].loc[d, "m"] == pytest.approx((WEEKLY[after] - level[after] - step[d] / 90).abs().mean() / 2)
        assert made[None].loc[d, "m"] == pytest.approx((WEEKLY[after] - level[after]).abs().mean() / 2)
    assert (made[1]["m"] - made[None]["m"]).abs().min() > 1e-4


def test_a_number_is_never_filled_from_the_day_itself_or_later():
    day_ = pd.Timestamp("2016-08-10")
    for way in RULE["missing_day"]["options"]:
        later = WEEKLY.copy()
        later.loc[day_:] = 999.0
        assert extra.fill(later, day_, way, 4) == extra.fill(WEEKLY, day_, way, 4) < 999
    odd = WEEKLY.copy()
    odd.loc[["2016-08-03", "2016-07-27", "2016-07-20", "2016-07-13"]] = [1.0, 2, 30, 40]
    assert (extra.fill(odd, day_, 7, 4), extra.fill(odd, day_, 1, 4), extra.fill(odd, day_, "median of the same weekday", 4)) == (1.0, WEEKLY["2016-08-09"], 16.0)


def test_later_numbers_do_not_change_what_an_earlier_missing_day_costs():
    rng = np.random.default_rng(1)
    demand, days = WEEKLY + rng.normal(0, 5, len(WEEKLY)), pd.date_range("2016-08-01", periods=40)
    models = {"m": [(OLD, SameAs("roll_mean_7"))]}
    changed = demand.copy()
    changed.loc["2016-09-10":] += 300
    before, now = missing(demand, days, models), missing(changed, days, models)
    whole = days[days + pd.Timedelta(days=28) < pd.Timestamp("2016-09-10")]
    for o in before:
        pd.testing.assert_frame_equal(before[o].loc[whole], now[o].loc[whole])
        assert not before[o].loc[days[-1]].equals(now[o].loc[days[-1]])


def test_the_model_in_use_on_the_missing_day_stays_and_the_day_is_not_scored():
    days = pd.DatetimeIndex(["2016-08-09", "2016-08-10", "2016-08-11"])
    models = {"m": [(OLD, SameAs("lag_7")), (pd.Timestamp("2016-08-10"), SameAs("lag_1"))]}
    made = missing(WEEKLY, days, models)[None]["m"]
    assert made.iloc[0] == 0 < made.iloc[1]  # the first keeps the old model past the refit; the refit of the missing day has not seen it
    spike = WEEKLY.copy()
    spike.loc["2016-08-09"] = 900  # a filled number replaces it, so with score_days shorter than every lag nothing is left of it
    alone = missing(spike, days[:1], {"m": [(OLD, SameAs("lag_7"))]}, score_days=3)
    assert alone[None].iloc[0, 0] == alone[1].iloc[0, 0] == 0
    with pytest.raises(ValueError, match="fitted before"):
        missing(WEEKLY, days, {"m": [(days[1], SameAs("lag_7"))]})


# --- I: the alerts --------------------------------------------------------------------------------------------------
def flagged(starts, length, worse, noise=0.3, models=("a", "b"), years=(2017, 2018), seed=0):
    """Days judged in two years with the alert open from each start on, and a loss that is `worse` meanwhile."""
    rng, parts = np.random.default_rng(seed), []
    for y in years:
        days = pd.date_range(f"{y}-01-29", f"{y}-12-04")
        for m in models:
            is_open = pd.Series(False, days)
            for s in starts:
                is_open.iloc[s : s + length] = True
            parts.append(extra.tidy(pd.DataFrame({"x": is_open}), 4 + worse * is_open + rng.normal(0, noise, len(days)), "x", year=y, model=m))
    return pd.concat(parts, ignore_index=True)


def weekly(t):
    """The weekly origins of the same table, where the best model wins at every origin with the alert open and at no other."""
    o = t[t.groupby(["year", "model"]).cumcount() % 7 == 0].copy()
    o["origin_number"], o["value"] = o.groupby(["year", "model"]).cumcount(), o["open"].astype(float)
    o["began"] = o["open"] & ~o.groupby(["year", "model"])["open"].shift(1, fill_value=False)
    return o


STARTS = (20, 80, 140, 200, 260)


def entry_of(t, alert="lower_misses", origins=None, reference=None):
    origins = weekly(t) if origins is None else origins
    return extra.alert_entry(alert, 6, t, origins, origins if reference is None else reference, BOOT, 6, 28)


def test_a_planted_signal_is_kept_and_a_planted_nothing_is_dropped():
    good, idle = entry_of(flagged(STARTS, 20, 1.0)), entry_of(flagged(STARTS, 20, 0.0))
    assert (good["chosen"], good["verdict"]) == (6, "kept") and good["intervals"]["after an opening, against days without an alert"]["gain"] == pytest.approx(1, abs=0.2)
    assert (idle["chosen"], idle["verdict"]) == ("none", "changed") and "dropped from the configuration" in idle["reason"]
    assert good["openings"] == 5 * 2 * 2 and good["opening_dates"] == 5 * 2 and "Removing it changes no forecast" in good["if_changed"] and "%" in good["if_changed"]
    harmless = entry_of(flagged(STARTS, 20, -1.0))
    assert harmless["verdict"] == "changed"


@pytest.mark.parametrize("starts, length", [((), 0), ((100,), 120)])
def test_one_opening_is_not_enough_however_long_it_is(starts, length):
    t = flagged(starts, length, 3.0, years=(2018,))
    entry = entry_of(t)
    assert (entry["chosen"], entry["verdict"]) == ("none", extra.NOT_ENOUGH) and "Too few openings" in entry["reason"] and "kept" not in entry["reason"]
    assert entry["openings"] == 2 * len(starts) and entry["opening_dates"] == len(starts) and "cannot be said" in entry["if_changed"]


def test_the_alert_on_the_upper_bound_is_reported_but_not_dropped():
    for t, verdict in ((flagged(STARTS, 20, 0.0), "practical choice"), (flagged(STARTS, 20, 1.0), "kept"), (flagged((), 0, 0.0), extra.NOT_ENOUGH)):
        entry = entry_of(t, extra.REFERENCE)
        assert (entry["chosen"], entry["verdict"]) == (6, verdict) and "threshold study decides" in entry["reason"]


def test_a_difference_between_the_years_alone_keeps_nothing():
    late = flagged(STARTS, 30, 0.0, years=(2018,)).assign(value=lambda x: x["value"] + 2)
    t = pd.concat([flagged((), 0, 0.0, years=(2017,)), late], ignore_index=True)
    assert entry_of(t)["verdict"] == "changed" and extra.counts(t, weekly(t))["difference_pooled"] > 1


def cells(value, opened, model="a", year=2018):
    """One model and year: a value for every day and the days (start, length) with the alert open."""
    days, is_open = pd.date_range(f"{year}-01-29", periods=len(value)), np.zeros(len(value), dtype=bool)
    for start, length in opened:
        is_open[start : start + length] = True
    return extra.tidy(pd.DataFrame({"x": is_open}, days), pd.Series(np.asarray(value), days, dtype=float), "x", year=year, model=model)


def test_a_loss_that_rises_only_after_the_alert_has_been_open_for_long_does_not_keep_it():
    loss_, starts = np.full(338, 4.0), (30, 100, 170, 240)
    for s_ in starts:
        loss_[s_ + 28 : s_ + 42] = 8.0  # the 28 days of the alert itself are as good as any other
    t = cells(extra.after(pd.Series(loss_), 28), [(s_, 28) for s_ in starts])
    entry = entry_of(t)
    assert t.loc[t["began"], "value"].eq(4).all() and entry["verdict"] == "changed" and entry["intervals"]["after an opening, against days without an alert"]["gain"] <= 0
    assert t.loc[t["open"], "value"].mean() > t.loc[~t["open"], "value"].mean()  # what was measured before


def test_one_poor_model_that_often_alerts_is_no_sign_of_a_useful_alert():
    t = pd.concat([cells(np.full(310, 10.0), [(s_, 20) for s_ in STARTS], "poor"), *(cells(np.full(310, 4.0), [], m) for m in "abcdef")], ignore_index=True)
    entry, n = entry_of(t), extra.counts(t, weekly(t))
    assert entry["verdict"] == "changed" and entry["intervals"]["after an opening, against days without an alert"] == {"block_7": [0, 0], "block_14": [0, 0], "block_28": [0, 0], "gain": 0}
    assert n["difference_pooled"] > 5 and n["difference_equal_weight_per_model_and_year"] == 0


def test_an_opening_with_no_day_to_compare_is_left_out_and_counted():
    always = cells(np.full(310, 9.0), [(0, 310)], "b")
    t = pd.concat([flagged(STARTS, 20, 1.0, models=("a",)), always], ignore_index=True)
    with_, without = entry_of(t), entry_of(flagged(STARTS, 20, 1.0, models=("a",)))
    assert with_["openings_without_a_day_to_compare"] == 1 and "Left out: 1 openings" in with_["reason"] and with_["openings_compared"] == 10
    gain = lambda e: e["intervals"]["after an opening, against days without an alert"]["gain"]  # noqa: E731
    assert gain(with_) == pytest.approx(gain(without))
    alone = entry_of(always)
    assert alone["verdict"] == extra.NOT_ENOUGH and alone["contrasts"]["alerts"] == [0, 1]


def test_the_effect_is_the_plain_mean_over_openings_on_the_draws_of_the_study():
    rng = np.random.default_rng(5)
    t = pd.concat([cells(rng.normal(4, 1, 310), [(s_ + k, 15) for s_ in STARTS[:k + 2]], m, y) for k, (m, y) in enumerate([("a", 2017), ("b", 2017), ("a", 2018)])], ignore_index=True)
    by_hand = [r.value - t[(t["model"] == r.model) & (t["year"] == r.year) & ~t["open"]]["value"].mean() for r in t[t["began"]].itertuples()]
    x = extra.per_cell(t, "began")
    assert len(by_hand) == 2 + 3 + 4 and extra.observed(x) == pytest.approx(np.mean(by_hand)) and len(x) == t["day"].nunique()
    # the same days are drawn: a loss of 0 without an alert leaves the mean of the openings, which two resampled means give as well
    flat = x.copy()
    flat["free_value"] = 0.0
    boot = {**BOOT, "draws": 1500}
    hits, values = (study.resampled_means(flat[f].sum(axis=1), 14, boot["draws"], boot["seed"]) for f in ("hit", "hit_value"))
    ours = extra.resampled_effect(flat, 14, boot)
    assert np.nanmax(np.abs(ours - values / np.where(hits > 0, hits, np.nan))) < 1e-9 and (np.isnan(ours) == (hits == 0)).all()


def test_a_weekly_origin_counts_without_the_opening_in_the_draw():
    """18 origins with the alert open, all won, and then 18 without, all lost: the opening itself is one origin a year."""
    o = pd.concat([cells(np.repeat([1.0, 0.0], 18), [(0, 18)], year=y).assign(origin_number=range(36)) for y in (2017, 2018)], ignore_index=True)
    entry = entry_of(flagged(STARTS, 20, 1.0), origins=o)
    wins = entry["intervals"]["best model wins, open against not open"]
    assert (wins["gain"], wins["gain_low"], wins["gain_high"]) == (1, 1, 1) and entry["contrasts"]["weekly win rate"] == [1, 0]


def test_a_usual_pinball_of_zero_gives_no_percentage():
    t = pd.concat([cells(np.where(np.isin(np.arange(310) // 20, (1, 4, 7, 10, 13)), 1.0, 0.0), [(s_, 20) for s_ in (20, 80, 140, 200, 260)], "a", y) for y in (2017, 2018)], ignore_index=True)
    entry = entry_of(t)
    assert entry["verdict"] == "kept" and entry["if_changed"].endswith("against 0.0000 usual for the same models and years.")


def test_an_interval_beside_its_own_gain_keeps_no_alert(monkeypatch):
    monkeypatch.setattr(extra, "raised", lambda *_: {"gain": -0.1, "gain_low": 0.1, "gain_high": 0.2})
    monkeypatch.setattr(extra, "interval", lambda *_: {"gain": 0.0, "gain_low": 0.1, "gain_high": 0.2})
    entry = entry_of(flagged(STARTS, 20, 1.0))
    assert entry["verdict"] == "changed" and "a direction to try" not in entry["reason"]


def test_signals_are_compared_within_the_same_model_and_year():
    """A model that the others always beat, and that alone has the alert open, says nothing about the alert."""
    beaten, fine = flagged(STARTS, 20, 0.0, models=("beaten",)), flagged((), 0, 0.0, models=("fine",))
    o = weekly(pd.concat([beaten, fine], ignore_index=True)).assign(value=lambda x: (x["model"] == "beaten").astype(float))
    entry = entry_of(pd.concat([beaten, fine], ignore_index=True), origins=o, reference=weekly(flagged(STARTS, 20, 0.0)).assign(value=0.0))
    assert entry["intervals"]["best model wins, open against not open"]["gain"] == 0 and "a direction to try" not in entry["reason"]
    assert o[o["open"]]["value"].mean() - o[~o["open"]]["value"].mean() > 0.5


def test_a_better_signal_for_comparing_models_is_named_and_an_equal_one_is_not():
    t = flagged(STARTS, 20, 0.0)
    rng = np.random.default_rng(3)
    poor = weekly(t).assign(value=lambda x: rng.integers(0, 2, len(x)).astype(float))
    assert "a direction to try, policy C does not change" in entry_of(t, reference=poor)["reason"]
    equal = entry_of(t)
    assert "a direction to try" not in equal["reason"] and equal["intervals"]["the same, against upper_misses"]["gain"] == 0
    assert "at 100% of" in equal["reason"] and "and at 0% of" in equal["reason"]


def test_days_after_the_end_are_not_made_up():
    values = extra.after(pd.Series([1.0, 2, 3, 4], DAYS[:4]), 3)
    assert values.tolist()[:2] == [2.0, 3.0] and values.iloc[2:].isna().all()


def year_of_forecasts(seed=2):
    days = pd.date_range("2017-09-11", "2018-12-31")
    rng = np.random.default_rng(seed)
    y = pd.Series(60 + rng.normal(0, 8, len(days)), days)
    y.loc["2018-05-01":"2018-06-15"] += 25
    y.loc["2018-09-01":"2018-10-01"] -= 25
    f = pd.DataFrame({0.1: 50.0, 0.5: 60.0, 0.9: 70.0}, days).assign(y_true=y)
    demand = pd.concat([pd.Series(60 + rng.normal(0, 8, 619), pd.date_range("2016-01-01", periods=619)), y])
    return f, demand


def judge(f, demand):
    monitoring = {**MONITORING, "window_days": 28}
    return extra.open_alerts(f, extra.policy.served_quantiles(f[Q], f["y_true"], 56), demand, "2018-01-01", 90, monitoring)


def test_alerts_open_on_planted_days_and_never_see_the_day_they_judge():
    f, demand = year_of_forecasts()
    made = judge(f, demand)
    assert made.index[0] == pd.Timestamp("2018-01-29") and made.index[-1] == pd.Timestamp("2018-12-31")
    assert not made.loc[:"2018-05-01"][["upper_misses", "score_ratio_warning"]].any(axis=None) and made.loc["2018-05-20", ["upper_misses", "score_ratio_warning", "score_ratio_critical", "coverage_drop", "psi_warning"]].all()
    assert not made.loc["2018-05-20", "lower_misses"] and made.loc["2018-09-20", "lower_misses"]
    assert (made["psi_critical"] <= made["psi_warning"]).all()
    for cut in ("2018-05-06", "2018-05-07", "2018-05-13"):
        later, seen = f.copy(), demand.copy()
        later.loc[cut:] = 500.0
        seen.loc[cut:] = 500.0
        changed = judge(later, seen)
        pd.testing.assert_frame_equal(changed.loc[:cut], made.loc[:cut])  # the day `cut` itself is judged the evening before
        assert not changed.equals(made)


def test_the_alerts_are_those_of_the_nightly_loop(make):  # noqa: F811
    """The same nights through ops/daily.py, with limits low enough that every rule opens and closes. The policies no longer have
    these alerts, so the loop runs without one and serves its first model on every night."""
    from bloodcast.backtest import rolling_origin_quantiles
    from bloodcast.ops.daily import bootstrap, load_context, model_spec

    path, last = Path(make.config("scheduled", 80)), 80
    ops = yaml.safe_load(path.read_text())
    ops["monitoring"]["rules"] = {"score_ratio_warning": 1.1, "score_ratio_critical": "validation_max", "coverage_drop": 0.1, "coverage_drop_critical": "validation_max", "psi_warning": 0.3, "psi_critical": 1.5, "upper_misses": 3, "lower_misses": 3}
    ops["monitoring"] |= {k: MONITORING[k] for k in ("psi_window_days", "psi_bins", "psi_reference_days", "psi_every_days")}
    ops["retraining"] = {"schedule_days": None, "trigger_rules": [], "shadow_days": 14, "min_days_between": 14, "gate": {"tolerance": 1.0, "eval_days": 28}}
    cadence = ops.pop("policy")["cadence_days"]
    path.write_text(yaml.safe_dump(ops, sort_keys=False))
    ctx = load_context(str(path))
    try:
        ctx.defer_outcomes, ctx.data_version = True, {"dvc_md5": "d" * 32, "size": 1, "sha256": "s", "file": "f"}
        bootstrap(ctx, START)
        warm_up = rolling_origin_quantiles(ctx.frame, model_spec(ctx), str(day(-WARM_UP).date()), cadence, str(day(-1).date()))
        demand = ctx.total.copy()
        nights(ctx, last)
        shown = served(ctx)
        found = {pd.Timestamp(r["forecast_date"]): {(a["rule"], a["level"]) for a in json.loads(r["incidents"])} for r in ctx.store.query("SELECT * FROM incident_history")}
    finally:
        ctx.store.close()
    year = shown[["raw_lower", "raw_median", "raw_upper"]].set_axis(Q, axis=1).assign(y_true=demand)
    f = pd.concat([warm_up, year])
    made = extra.open_alerts(f, shown[["served_lower", "served_median", "served_upper"]].set_axis(Q, axis=1), demand, START, last + 1, ops["monitoring"])
    assert len(made) == last - ops["monitoring"]["window_days"]
    rules = {"upper_misses": ("upper_misses", None), "lower_misses": ("lower_misses", None), "score_ratio": ("error_too_high", "critical"), "coverage_drop": ("coverage_too_low", "critical"), "psi": ("demand_drift", "critical")}
    for name, (rule, critical) in rules.items():
        columns = [c for c in made if c.startswith(name)]
        assert made[columns].any(axis=1).tolist() == [any(r == rule for r, _ in found[d]) for d in made.index], name
        assert made[columns].any(axis=1).nunique() == 2, f"{name} must open and close for this test to say anything"
        if critical:
            assert made[next(c for c in columns if c.endswith("critical"))].tolist() == [(rule, "CRITICAL") in found[d] for d in made.index], name


def test_the_dates_of_2018_moved_to_2017():
    ctx = extra.Context(None, None, CFG, BASIS, RULES, {})
    moved = extra.year_before(ctx, RULES)
    assert moved["warm_up"] == {"start": "2016-09-11", "end": "2016-12-31"} and moved["period"] == BASIS["choose_on"]
    assert (moved["origins"]["start"], moved["origins"]["end"], moved["origins"]["every_days"]) == ("2017-01-29", "2017-11-19", 7)


# --- every stage ----------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    """Synthetic data taken through steps 3 and 4 of the study for a linear and a tree model, and then through every stage."""
    tmp, patch = tmp_path_factory.mktemp("extra"), pytest.MonkeyPatch()
    patch.setattr(study, "DATA", tmp / "d.csv")
    demand_file(study.DATA)
    for module, out in ((study, tmp / "out"), (thresholds, tmp / "out"), (basis, tmp / "out/basis"), (extra, tmp / "out/basis")):
        patch.setattr(module, "OUT", out)
    (tmp / "out").mkdir()
    cfg = {**CFG, "bootstrap": BOOT, "windows": [90, 0], "development_refit_days": 180, "models": {m: CFG["models"][m] for m in ("ridge", "lightgbm")}}
    cfg["models"]["lightgbm"] = {**cfg["models"]["lightgbm"], "grid": {"n_estimators": [5, 10], "num_leaves": [3, 7], "learning_rate": [0.03, 0.1]}}
    rules = {**RULES, "bootstrap": BOOT, "shadow": {"days": [0, 14]}, "alert": {"start_from": 14, "levels": [4, 6]}, "margin": {"percent": [0, 5]}}
    rules["injected"] = {**RULES["injected"], "always_shift_percent": [10], "live_shift_percent": [10]}
    small = copy.deepcopy(RULE)
    small["trees"] = {"settings": {"least_in_a_leaf": {"parameter": {"lightgbm": "min_child_samples"}, "options": [10, 200]}, "l2_penalty": {"parameter": {"lightgbm": "reg_lambda"}, "options": [0, 5]}}, "seeds": [42, 1],
                      "next_values": {"lightgbm": {"learning_rate": 0.01, "num_leaves": 2}}, "trees_with_a_slower_learning_rate": RULE["trees"]["trees_with_a_slower_learning_rate"]}
    small["schedule_start"]["offset_days"] = [0, 30]
    small["missing_day"]["options"] = [7, 1]
    small["missing_day_settings"] = {"median_of": [2, 4], "score_days": [28, 90]}
    columns = [*cfg["predictors"]["initial"], "dev_lag_2", "weekday_Saturday", "weekday_Sunday"]
    pool_ = {"ridge": {"columns": columns, "params": {"alpha": 300}}, "lightgbm": {"columns": columns, "params": {"n_estimators": 10, "num_leaves": 3, "learning_rate": 0.03}}}
    (tmp / "out/2_selected_models.yaml").write_text(yaml.safe_dump({"study_version": "v2", "commit": "c", "data_dvc_md5": "d", "tuned_on": ["2017-01-01", "2017-12-31"], "scored_on": list(cfg["score"].values()), "starting_model": "ridge", "pool": pool_}))
    identity = {"commit": "c", "data_dvc_md5": "d", "data_sha256": "s", "code_sha256": "x", "policy_sha256": "p", "study_code_sha256": "k", "features": {}}
    uri, frame, asked = f"sqlite:///{tmp / 'm.db'}", study.load_frame(cfg), []
    label = lambda p: ", ".join(f"{k}={v}" for k, v in p.items())  # noqa: E731
    grid = [{"step": "tuning", "model": m, "settings": label(p), "pinball": 4.0 if p == pool_[m]["params"] else 4.1 + i / 10} for m, v in cfg["models"].items() for i, p in enumerate(study.settings_grid(v["grid"]))]
    scores = [{"step": "score", "model": m, "settings": label(pool_[m]["params"]) if m in pool_ else "", "pinball": 4 + i, "pinball_q10": 3 + i, "pinball_q50": 6 + i, "pinball_q90": 3 - i, "mae": 12 + i} for i, m in enumerate(("ridge", "lightgbm", "ma7"))]
    pd.DataFrame([*grid, *scores]).assign(days=365).to_csv(tmp / "out/2_model_trials.csv", index=False)
    patch.setattr(study, "git", lambda *_: "")  # nothing changed since the commit "c"
    real = basis.sources.load
    with ThreadPoolExecutor(1) as pool:
        study.stage_cadence(pool, study.Book(uri, "thesis-v2-3-cadence", identity, cfg, frame), cfg, frame)
        own = {**BASIS, "grid_edges": {}}
        make = lambda: extra.make_context(pool, extra.ExtraBook(uri, "thesis-v2-basis", identity, cfg, None), cfg, own, rules, small, PLAN, MONITORING)  # noqa: E731
        extra.run_stage(make(), "edges")  # before the thresholds exist
        early = yaml.safe_load((extra.OUT / "extra_verdicts.yaml").read_text())["values"]["ends_of_lists"]
        thresholds.run_study(pool, thresholds.ThresholdBook(uri, "thesis-v2-4-thresholds", identity, cfg, frame), cfg, rules, frame)
        ctx = make()  # MLflow writes to the experiment that was opened last
        has = lambda: (p := extra.OUT / "extra_verdicts.yaml").is_file() and "lightgbm_reg_lambda" in p.read_text()  # noqa: E731
        patch.setattr(basis.sources, "load", lambda c: asked.append((c["nrows"], has())) or real(c))
        for stage in extra.STAGES:
            extra.run_stage(ctx, stage)
        yield ctx, asked, early
    patch.undo()


def verdicts():
    return yaml.safe_load((extra.OUT / "extra_verdicts.yaml").read_text())


def test_every_stage_leaves_a_table_and_entries_that_say_how_much_changes(finished):
    doc = verdicts()
    assert {v["stage"] for v in doc["values"].values()} == set(extra.STAGES) and set(doc["values"]) >= {"lightgbm_min_child_samples", "lightgbm_reg_lambda", "lightgbm_random_state_2017", "lightgbm_random_state_2018", "lightgbm_learning_rate", "lightgbm_num_leaves", "lag_1", "quantile_weights", "schedule_start", "missing_day_fill", "missing_day_median_of", "missing_day_score_days", "ends_of_lists", *(f"alert_{a}" for a in extra.ALERTS)}
    words = {"kept", "changed", "practical choice", "no effect", extra.CANNOT_TELL, "not finished", extra.NOT_ENOUGH}
    for name, v in doc["values"].items():
        assert v["verdict"] in words and v["if_changed"].endswith(".") and v["reason"] and v["data_dvc_md5"] == "d", name
        assert name in set(pd.read_csv(extra.OUT / f"extra_{v['stage']}.csv")["value"])
    assert all(doc["values"][f"lightgbm_random_state_{y}"]["verdict"] == "no effect" for y in (2017, 2018)) and doc["values"]["quantile_weights"]["verdict"] == "practical choice"
    assert doc["values"]["lightgbm_reg_lambda"]["options"] == ["none", 5.0]


def test_every_planned_comparison_is_counted_once_under_its_own_name(finished):
    doc = verdicts()
    planned = {"trees": 5, "lag 1": 1, "lag 1, look at 2018": 1, "missing day": 1, "missing day, other settings": 2, "alerts": 7, "trees, look at 2018": 5, "tree seeds": 2, "start of the schedule": 1, "quantile weights": 4, "alert on the upper bound": 1, "weekly win rate": 8, "weekly win rate against the upper bound": 7}
    made = {f: n for f, n in doc["comparisons"].items() if f != extra.AGAINST_NONE}
    assert {f: n["planned"] for f, n in made.items()} == planned and all(n["computed"] + n["not_computable"] == n["planned"] for n in made.values())
    # the same numbers from the tables: a row per option that has an interval, or that was left without one
    table = {stage: pd.read_csv(extra.OUT / f"extra_{stage}.csv") for stage in ("trees", "missing_day", "schedule_start")}
    seeds = table["trees"]["value"].str.contains("random_state")
    with_interval = lambda t: int(t["vs_current_gain_low"].notna().sum())  # noqa: E731
    assert [made[f]["computed"] for f in ("trees", "tree seeds", "missing day", "start of the schedule")] == [with_interval(t) for t in (table["trees"][~seeds], table["trees"][seeds], table["missing_day"], table["schedule_start"])]
    assert made["trees, look at 2018"]["computed"] == with_interval(pd.read_csv(extra.OUT / "look_2018/extra_trees.csv"))
    alerts = [v for n, v in doc["values"].items() if n.startswith("alert_") and n != f"alert_{extra.REFERENCE}"]
    assert made["alerts"]["not_computable"] == sum(v["intervals"]["after an opening, against days without an alert"]["gain"] is None for v in alerts)
    assert made["weekly win rate against the upper bound"]["computed"] == sum(v["intervals"]["the same, against upper_misses"] is not None for v in alerts)
    assert doc["chance"].startswith("14 comparisons can change a value, each at 95%")


def test_a_win_says_that_it_may_be_chance(finished, tmp_path, monkeypatch):
    ctx, _, _ = finished
    monkeypatch.setattr(extra, "OUT", tmp_path)
    other = copy.copy(ctx)
    other.book = copy.copy(ctx.book)
    other.book.decided = lambda *_: None
    entry = lambda name, chosen, verdict, family: (name, pd.DataFrame({"option": [1]}), {"current": 1, "chosen": chosen, "verdict": verdict, "reason": "R.", "if_changed": "C.", "contrasts": {family: [1, 0]}})  # noqa: E731
    extra.write(other, "trees", [entry("won", 2, "changed", "trees"), entry("stayed", 1, "kept", "trees")])
    extra.write(other, "alerts", [entry("signal", 1, "kept", "alerts"), entry("idle", "none", "changed", "alerts"), entry("protected", 1, "kept", "alert on the upper bound")])
    doc = verdicts()
    assert [n for n, v in doc["values"].items() if doc["chance"] in v["reason"]] == ["won", "signal"]
    assert doc["comparisons"]["trees"] == {"planned": 5, "computed": 2, "not_computable": 0}  # what was planned does not follow what was made


@pytest.fixture
def stale(finished):
    """Change one stored file for the length of a test."""
    ctx, _, _ = finished
    kept = {}

    def change(path, old=None, new=None):
        kept.setdefault(path, path.read_bytes())
        text = path.read_text()
        assert old in text
        path.write_text(text.replace(old, new, 1))

    yield ctx, change
    for path, before in kept.items():
        path.write_bytes(before)


def test_results_that_are_incomplete_or_from_another_choice_are_refused(stale):
    ctx, change = stale
    for stage in extra.STAGES:
        extra.check_upstream(ctx, stage)
    two, three, four = (study.OUT / n for n in ("2_model_trials.csv", "3_selected_cadence.yaml", "4_selected_thresholds.yaml"))
    change(four, "chosen: ", "chosen: 7 #")
    with pytest.raises(SystemExit, match="does not offer|chose what"):
        extra.check_upstream(ctx, "alerts")
    extra.check_upstream(ctx, "missing_day")  # which does not read it
    change(three, "chosen_cadence_days: 90", "chosen_cadence_days: 30")
    with pytest.raises(SystemExit, match="3_selected_cadence"):
        extra.check_upstream(ctx, "missing_day")
    extra.check_upstream(ctx, "trees")
    change(two, "alpha=300,4.0", "alpha=300,4.9")
    with pytest.raises(SystemExit, match="alpha=300 of ridge does not have the lowest pinball"):
        extra.check_upstream(ctx, "weights")


@pytest.mark.parametrize("file, old, new, stage, words", [
    ("2_model_trials.csv", "tuning,ridge,alpha=0.1,", "tuning,ridge,alpha=0.2,", "trees", "are not those of its grid"),
    ("2_model_trials.csv", ",365", ",364", "trees", "does not cover its whole year"),
    ("4_alert.csv", "\n6,mean of all", "\n5,mean of all", "alerts", "4_alert.csv cannot be used"),
    ("4_alert.csv", "\n6,ridge", "\n6,lasso", "alerts", "one row for every model"),
    ("3_cadence_trials.csv", "reference,lightgbm", "reference,ridge", "missing_day", "one row for every model"),
    ("2_model_trials.csv", "score,ma7", "score,ma8", "weights", "not those that step 2 chose from"),
    ("2_model_trials.csv", "score,ridge,alpha=300,4.0,3.0,", "score,ridge,alpha=300,4.0,inf,", "weights", "has no score"),
    ("4_selected_thresholds.yaml", "monitor_days:\n    tested: []\n    chosen: 28", "monitor_days:\n    tested: []\n    chosen: 27", "alerts", "monitor_days is 27"),
])
def test_tables_with_other_rows_are_refused(stale, file, old, new, stage, words):
    ctx, change = stale
    change(study.OUT / file, old, new)
    with pytest.raises(SystemExit, match=words):
        extra.check_upstream(ctx, stage)


def test_only_the_files_behind_a_number_make_its_result_stale(finished, monkeypatch):
    ctx, _, _ = finished
    asked = []
    monkeypatch.setattr(study, "git", lambda *a: asked.append([Path(x).name for x in a[5:]]) or "")
    extra.check_upstream(ctx, "alerts")
    assert {"features.py", "models.py", "thesis_study.yaml", "holidays_cn.yaml"} <= {*asked[0]} and "policy.py" in asked[-1] and not {x for a in asked for x in a if x.startswith("run_") or x == "validate.py"}
    monkeypatch.setattr(study, "git", lambda *a: "src/bloodcast/features.py")
    with pytest.raises(SystemExit, match="2_selected_models.yaml cannot be used: changed since c: src/bloodcast/features.py"):
        extra.check_upstream(ctx, "weights")

    def unknown(*_):
        raise extra.subprocess.CalledProcessError(128, "git")

    monkeypatch.setattr(study, "git", unknown)
    with pytest.raises(SystemExit, match="is not in this repository"):
        extra.check_upstream(ctx, "weights")


def test_entries_made_from_an_older_choice_must_be_made_again(finished):
    ctx, _, _ = finished
    other = copy.copy(ctx)
    other.extra = {**ctx.extra, "missing_day": {**ctx.extra["missing_day"], "median_of": 5}}
    with pytest.raises(SystemExit, match="extra_verdicts.yaml cannot be used: missing_day was made from other"):
        extra.check_upstream(other, "edges")
    extra.check_upstream(other, "missing_day")  # which makes them again
    other.book = copy.copy(ctx.book)
    other.book.identity = {**ctx.book.identity, "code_sha256": "y"}
    with pytest.raises(SystemExit, match="trees was made from other"):
        extra.check_upstream(other, "edges")


@pytest.mark.parametrize("stage, file", [("weights", "2_model_trials.csv"), ("schedule_start", "3_cadence_trials.csv"), ("alerts", "4_margin.csv")])
def test_other_scores_make_the_entries_that_read_them_old(stale, stage, file):
    ctx, change = stale
    before = extra.made_from(ctx, stage)
    change(study.OUT / file, "1", "2")
    assert {k for k, v in extra.made_from(ctx, stage).items() if v != before[k]} == {"tables"}


def test_another_way_to_work_out_a_limit_makes_the_alerts_old(finished, monkeypatch):
    ctx, _, _ = finished
    before = [extra.made_from(ctx, s) for s in ("alerts", "missing_day")]
    monkeypatch.setattr(extra, "THRESHOLD_STATISTICS", "another way")
    assert [extra.made_from(ctx, s) == b for s, b in zip(("alerts", "missing_day"), before)] == [False, True]


def tree_entry(name, **changed):
    """Change one entry of the trees stage in the file."""
    path = extra.OUT / "extra_verdicts.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["values"][name] |= changed
    path.write_text(yaml.safe_dump(doc, sort_keys=False))


@pytest.mark.parametrize("name, chosen, base, params", [("lightgbm_reg_lambda", "none", {"reg_lambda": 0}, {}), ("lightgbm_min_child_samples", 200, {"min_child_samples": 200}, {}),
                                                        ("lightgbm_learning_rate", "learning_rate=0.01, n_estimators=20", {}, {"learning_rate": 0.01, "n_estimators": 20})])
def test_a_tree_setting_that_won_stops_the_later_stages_until_it_is_in_use(stale, monkeypatch, name, chosen, base, params):
    ctx, change = stale
    change(extra.OUT / "extra_verdicts.yaml", "", "")  # put back afterwards
    tree_entry(name, chosen=chosen)
    for stage in list(extra.STAGES)[1:]:
        with pytest.raises(SystemExit, match="Record the change in thesis_study.yaml and do steps 1 to 4 again"):
            extra.check_upstream(ctx, stage)
    extra.check_upstream(ctx, "trees")
    now = copy.copy(ctx)
    now.cfg, now.chosen = copy.deepcopy(ctx.cfg), copy.deepcopy(ctx.chosen)
    now.cfg["models"]["lightgbm"]["base"]["params"] |= base
    now.chosen["pool"]["lightgbm"]["params"] |= params
    if params:  # the next value is then tried from the new end of the list
        now.extra = copy.deepcopy(ctx.extra)
        now.extra["trees"]["next_values"]["lightgbm"]["learning_rate"] = 0.005
        now.cfg["models"]["lightgbm"]["grid"] |= {"learning_rate": [0.01, 0.03], "n_estimators": [10, 20]}
    extra.check_models(now, "weights", extra.recorded(now))


def test_a_trees_stage_that_was_stopped_is_not_finished(stale):
    ctx, change = stale
    path = extra.OUT / "extra_verdicts.yaml"
    change(path, "", "")
    doc = yaml.safe_load(path.read_text())
    del doc["values"]["lightgbm_random_state_2018"]
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    for stage in list(extra.STAGES)[1:]:
        with pytest.raises(SystemExit, match="the trees stage was stopped: 1 of 2 comparisons of the family 'tree seeds'"):
            extra.check_upstream(ctx, stage)
    extra.check_upstream(ctx, "trees")


def without_lag_1(ctx):
    now = copy.copy(ctx)
    now.chosen = copy.deepcopy(ctx.chosen)
    for info in now.chosen["pool"].values():
        info["columns"] = [c for c in info["columns"] if c != "dev_lag_1"]
    return now


def test_dropping_lag_1_stops_the_later_stages_until_no_model_uses_it(stale):
    ctx, change = stale
    path = extra.OUT / "extra_verdicts.yaml"
    change(path, "", "")
    doc = yaml.safe_load(path.read_text())
    assert doc["values"]["lag_1"]["current"] == 1 and doc["values"]["lag_1"]["options"] == [1, "none"]
    doc["values"]["lag_1"]["chosen"] = "none"
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    for stage in extra.STAGES:
        if stage in ("trees", "lag_1"):
            extra.check_upstream(ctx, stage)
        else:
            with pytest.raises(SystemExit, match="but the models in use have 1. Record the change in thesis_study.yaml"):
                extra.check_upstream(ctx, stage)
    now = without_lag_1(ctx)
    extra.check_models(now, "weights", extra.recorded(now))
    del doc["values"]["lag_1"]["contrasts"]["lag 1, look at 2018"]
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    with pytest.raises(SystemExit, match="the lag_1 stage was stopped: 0 of 1"):
        extra.check_models(now, "weights", extra.recorded(now))


@pytest.mark.parametrize("without, chosen, verdict", [(3.6, "none", "changed"), (4.0, 1, "practical choice"), (4.4, 1, "kept")])
def test_lag_1_is_chosen_on_2017_for_the_mean_of_the_models(finished, tmp_path, monkeypatch, without, chosen, verdict):
    ctx, _, _ = finished
    monkeypatch.setattr(extra, "OUT", tmp_path)
    asked, wobble = [], np.random.default_rng(3).normal(0, 0.5, 366)

    def trials(ctx, jobs, tags):
        asked.append((tags["period"], [(j["model"], j["option"], "dev_lag_1" in j["columns"], len(j["columns"])) for j in jobs]))
        made = []
        for j in jobs:
            days = pd.date_range(j["start"], j["end"])
            level = {1: 4.0, "none": without if tags["period"] == "2017" else 9.0}[j["option"]] + (1 if j["model"] == "ridge" else -1)
            off = level + (wobble[: len(days)] if j["option"] == "none" else 0)
            made.append({"forecasts": pd.DataFrame({**{q: 100.0 + 2 * off for q in ctx.cfg["quantiles"]}, "y_true": 100.0}, days), "run_id": "r"})
        return made

    monkeypatch.setattr(basis, "run_trials", trials)
    ctx = copy.copy(ctx)
    ctx.book = copy.copy(ctx.book)
    ctx.book.decided = lambda *_: None
    extra.stage_lag_1(ctx)
    entry = verdicts()["values"]["lag_1"]
    assert (entry["chosen"], entry["verdict"]) == (chosen, verdict)
    assert [year for year, _ in asked] == ["2017", "2018"] and asked[0][1] == [("lightgbm", 1, True, 5), ("ridge", 1, True, 5), ("lightgbm", "none", False, 4), ("ridge", "none", False, 4)]
    assert set(pd.read_csv(tmp_path / "look_2018/extra_lag_1.csv")["role"]) >= {"look at 2018, decides nothing"}
    asked.clear()
    extra.lag_1_comparison(without_lag_1(ctx), ctx.basis["choose_on"])  # after the change it can be compared again
    assert [x[2:] for x in asked[0][1]] == [(True, 5)] * 2 + [(False, 4)] * 2


def test_other_settings_of_the_missing_day_only_say_whether_the_conclusion_stays(finished, tmp_path, monkeypatch):
    ctx, _, _ = finished
    table = pd.read_csv(extra.OUT / "extra_missing_day_settings.csv")
    first = pd.read_csv(extra.OUT / "extra_missing_day.csv")
    days = table[table["value"] == "missing_day_score_days"].set_index("option")["missing_days"]
    assert days.to_dict() == {28: 337, 90: 275}  # 2018 has no 90 days left after 2 October
    present = table[table["role"] == "decision"]
    gain = first.loc[(first["role"] == "decision") & (first["option"].astype(str) == "1"), "vs_current_gain"].item()
    assert len(present) == 2 and present["1: gain"].to_numpy() == pytest.approx([gain] * 2)
    monkeypatch.setattr(extra, "OUT", tmp_path)
    monkeypatch.setattr(extra, "models_of_2018", lambda _: ())
    ctx = copy.copy(ctx)
    ctx.book = copy.copy(ctx.book)
    ctx.book.decided = lambda *_: None

    def made(ctx, *_):  # the day before wins only when 90 days are scored
        return basis.Comparison("missing_day_fill", 7, {7: loss(4), 1: loss(3.7 if ctx.extra["missing_day"]["score_days"] == 90 else 4.3)}), {}, 5

    monkeypatch.setattr(extra, "fill_comparison", made)
    extra.stage_missing_day_settings(ctx)
    values = verdicts()["values"]
    median, score = values["missing_day_median_of"], values["missing_day_score_days"]
    assert (median["chosen"], median["verdict"]) == (4, "no effect") and "7 is chosen again. Nothing is chosen" in median["reason"]
    assert (score["chosen"], score["verdict"]) == (28, "practical choice") and "the choice changes with 90 (1)" in score["reason"]


def test_a_penalty_of_zero_in_use_is_the_option_none(finished):
    ctx, _, _ = finished
    now = copy.copy(ctx)
    now.cfg = copy.deepcopy(ctx.cfg)
    now.cfg["models"]["lightgbm"]["base"]["params"]["reg_lambda"] = 0
    current, options = extra.tree_tests(now)["lightgbm", "reg_lambda"]
    assert current == "none" and options == {"none": {"reg_lambda": 0}, 5: {"reg_lambda": 5}}


def test_thresholds_without_a_cadence_are_refused_in_words(finished):
    ctx, _, _ = finished
    path = study.OUT / "3_selected_cadence.yaml"
    text = path.read_text()
    path.unlink()
    try:
        with pytest.raises(SystemExit, match="3_selected_cadence.yaml is missing"):
            extra.check_upstream(ctx, "edges")
    finally:
        path.write_text(text)


def test_basis_results_from_another_step_2_are_refused(finished):
    ctx, _, _ = finished
    other = copy.copy(ctx)
    other.basis = {**ctx.basis, "grid_edges": {"ridge": {"alpha": [3000]}}}
    entry = {"commit": "c", "current": "alpha=300", "chosen": "alpha=300", "options": ["alpha=300", "alpha=3000"]}
    extra.check_verdicts(other, {"grid_edge_ridge": entry})
    with pytest.raises(SystemExit, match="alpha=100, which step 2 no longer chooses"):
        extra.check_verdicts(other, {"grid_edge_ridge": {**entry, "current": "alpha=100"}})
    rule = ctx.basis["foundation"]["level_window"]
    extra.check_verdicts(other, {"level_window": {"commit": "c", **rule}})
    with pytest.raises(SystemExit, match="level_window has other options"):
        extra.check_verdicts(other, {"level_window": {"commit": "c", **rule, "options": [90]}})


def test_a_replay_with_another_policy_input_is_another_run(finished, monkeypatch):
    ctx, _, _ = finished
    seen = []
    book = copy.copy(ctx.book)
    book.replayed = lambda name, test, settings, metrics, files: seen.append(settings) or "run"
    other = copy.copy(ctx)
    other.book = book
    f, demand = year_of_forecasts()
    other.raw = {"2018-12-31": (demand, None)}

    def key(**plan):
        other.plan = {**ctx.plan, **plan}
        extra.alert_rows(other, {"a": f, "b": f + 1.0}, ctx.rules, ctx.monitoring, 90, 56)
        return ctx.book._key(seen[-1])

    first = key()
    assert key() == first and key(calibration_gamma=0.05) != first
    monkeypatch.setattr(extra, "THRESHOLD_STATISTICS", "another way to work out validation_max")
    assert key() != first
    assert {"calibration_gamma", "quantiles", "threshold_statistics", "warm_up_start", "period_end", "monitoring"} <= {*seen[-1]}
    assert "s.max()" in extra.inspect.getsource(sys.modules[extra.daily.__name__]).split("THRESHOLD_STATS = ")[1][:80]


def test_the_threshold_study_keeps_the_keys_of_its_finished_runs():
    """The key is made in run_threshold_study.py, which hashes itself: neither changes with this study."""
    assert "_key" not in vars(extra.ExtraBook) and "_key" not in vars(basis.BasisBook) and "replayed" not in vars(extra.ExtraBook)
    assert not {Path(basis.__file__).resolve(), Path(extra.__file__).resolve()} & {*thresholds.POLICY_CODE}


def test_2019_is_never_read_and_2017_is_decided_first(finished):
    ctx, asked, _ = finished
    assert {rows for rows, _ in asked} == {731, 1096} and asked[0] == (731, False) and all(done for rows, done in asked if rows > 731)
    with pytest.raises(ValueError, match="after 2018-12-31"):
        extra.raw_until(ctx, "2019-01-01")
    late = {**ctx.basis, "choose_on": {"start": "2019-01-01", "end": "2019-12-31"}}
    with pytest.raises(SystemExit, match="after 2018-12-31"):
        extra.make_context(None, copy.copy(ctx.book), ctx.cfg, late, ctx.rules, ctx.extra, ctx.plan, ctx.monitoring)


def test_the_tree_setting_that_ruins_the_model_is_not_kept(finished):
    table = pd.read_csv(extra.OUT / "extra_trees.csv")
    rows = table[(table["value"] == "lightgbm_min_child_samples") & (table["role"] == "reference")].set_index("option")
    assert rows.loc["200", "pinball"] > rows.loc["10", "pinball"] and verdicts()["values"]["lightgbm_min_child_samples"]["chosen"] == 10
    look = pd.read_csv(extra.OUT / "look_2018/extra_trees.csv")
    assert set(look["role"]) == {"look at 2018, decides nothing"} and set(table["year"].dropna()) == {2017, 2018}  # 2018 for the seeds only
    assert set(table[table["value"] != "lightgbm_random_state_2018"]["year"].dropna()) == {2017}
    assert set(table[table["value"] == "lightgbm_random_state_2018"]["year"].dropna()) == {2018}


def test_the_next_values_are_judged_with_one_setting_changed_and_the_trees_once_doubled(finished):
    ctx, _, _ = finished
    table = pd.read_csv(extra.OUT / "extra_trees.csv")
    rows = table[(table["value"] == "lightgbm_learning_rate") & (table["role"] == "reference")].set_index("option")
    assert list(rows.index) == ["learning_rate=0.03, n_estimators=10", "learning_rate=0.01, n_estimators=10", "learning_rate=0.01, n_estimators=20"]
    used = [yaml.safe_load(ctx.book.client.get_run(r).data.tags["mlflow.runName"].split(" · ")[1].split(", ")[0].split("=")[1]) for r in rows["run_id"][1:]]
    assert used == [0.01, 0.01] and rows["pinball"].nunique() == 3
    current = table[(table["role"] == "reference") & table["option"].isin(["10", "5.0", "num_leaves=3", "learning_rate=0.03, n_estimators=10"]) & (table["year"] == 2017)]
    assert current["value"].nunique() == 4 and current["run_id"].nunique() == 1  # the settings in use are one trial, however often they are compared


def test_a_next_value_that_wins_is_followed_and_its_new_end_is_reported(finished):
    ctx, _, _ = finished
    options = [", ".join(f"{k}={v}" for k, v in o.items()) for o in extra.next_values(ctx)["lightgbm", "learning_rate"].values()]
    slower, more = ({"options": options, "chosen": o} for o in options[1:])
    assert extra.grid_lists(ctx, "lightgbm", [None, slower]) == {"n_estimators": ([5, 10], 10), "num_leaves": ([3, 7], 3), "learning_rate": ([0.03, 0.1, 0.01], 0.01)}
    assert extra.grid_lists(ctx, "lightgbm", [more])["n_estimators"] == ([5, 10, 20], 20)
    assert extra.new_end(ctx, "lightgbm", slower) == " The new learning_rate is again the end of what was tried: it is not known whether a value further on is better, and no more are tried."
    assert "learning_rate and n_estimators is again" in extra.new_end(ctx, "lightgbm", more).replace("n_estimators and learning_rate", "learning_rate and n_estimators")
    assert extra.new_end(ctx, "lightgbm", {"options": options, "chosen": options[0]}) == ""
    assert extra.list_place(ctx, "hist_gbdt.max_leaf_nodes", 2, [3, 7, 2]) == "cannot go further" and extra.list_place(ctx, "lightgbm.num_leaves", 2, [3, 7, 2]) == "end"


def test_ends_are_unresolved_new_or_settled(finished):
    ctx, _, _ = finished
    row = lambda name, chosen, options, won=False: {"list": name, "chosen": chosen, "options": options, "added_value_won": won}  # noqa: E731
    stands = lambda r, **found: extra.standing(ctx, r, found)  # noqa: E731
    assert stands(row("lightgbm.num_leaves", 7, [3, 7])) == "end" and stands(row("lightgbm.num_leaves", 15, [3, 7, 15], True)) == "new end"
    assert stands(row("lightgbm.num_leaves", 7, [3, 7, 15])) == "inside" and stands(row("medium_lags", "pending", [[7]])) == "pending"
    lags = row("medium_lags", [7, 14, 28], [[7], [7, 14], [7, 14, 28]])
    assert stands(lags, medium_lags={"verdict": "no effect"}) == "settled" and stands(lags, medium_lags={"verdict": "kept"}) == "end"
    for column, place in (("dev_lag_28", "end"), ("dev_roll_mean_28", "end"), ("dev_lag_2", "settled")):
        now = copy.copy(ctx)
        now.chosen = {**ctx.chosen, "pool": {"ridge": {"columns": ["dev_lag_1", column]}}}
        assert extra.standing(now, lags, {"medium_lags": {"verdict": "no effect"}}) == place
    path, ratio = extra.OUT / "extreme_value_ratio.csv", row("extreme_value_ratio", 5.0, [1.5, 2, 3, 5])
    for flagged_days, place in ((0, "settled"), (1, "end")):
        path.write_text(f"option,false_alarms\n3,2\n5,{flagged_days}\n")
        assert stands(ratio) == place
    path.unlink()
    assert all(ctx.extra["edges"]["settled"].values())


def test_the_range_covers_every_option_that_is_listed():
    scores = {"rate=2, trees=10": 4.0, "rate=5, trees=10": 4.4, "rate=1, trees=10": 5.0, "rate=1, trees=20": 3.8, "rate=2, trees=20": 9.0}
    of = lambda winners: extra.grid_scores({"rate": 2, "trees": 10}, "rate", scores, winners)  # noqa: E731
    assert of([]) == {"2": 4.0, "5": 4.4, "1": 5.0} and extra.change(of([]), [2, 5, 1], 2) == pytest.approx(25)
    assert extra.change(of([]), [2, 5], 2) == pytest.approx(10) and extra.change(None, [2, 5], 2) is None
    for known in (of([]), {}):
        with pytest.raises(SystemExit, match="No score is stored for .*7"):
            extra.change(known, [2, 5, 7], 2)
    assert of(["rate=1, trees=20"])["1"] == 3.8  # the value won with twice the trees


def test_a_next_value_must_lie_beyond_the_end_that_was_chosen(finished):
    ctx, _, _ = finished
    for p, value in (("num_leaves", 5), ("num_leaves", 15), ("n_estimators", 7)):  # inside, beyond the other end, inside
        other = copy.copy(ctx)
        other.extra = {**ctx.extra, "trees": {**ctx.extra["trees"], "next_values": {"lightgbm": {p: value}}}}
        with pytest.raises(SystemExit, match="is not beyond the end"):
            extra.next_values(other)


def test_a_shifted_calendar_scores_the_same_days_with_the_model_before(finished):
    ctx, _, _ = finished
    trials = extra.calendar_trials(ctx, [0, 30], {})
    assert trials[0, "ridge"]["forecasts"].index[0] == pd.Timestamp("2018-01-01") and trials[30, "ridge"]["forecasts"].index[0] == pd.Timestamp("2017-11-02")
    fitted = [d for d, _ in extra.stored_models(ctx.book, trials[30, "ridge"]["run_id"])]
    assert fitted[:3] == [pd.Timestamp(d) for d in ("2017-11-02", "2018-01-31", "2018-05-01")]
    assert set(pd.read_csv(extra.OUT / "extra_schedule_start.csv")["days"].dropna()) == {365}
    with pytest.raises(SystemExit, match="shorter than the cadence"):
        extra.calendar_trials(ctx, [90], {})
    stored = pd.read_csv(study.OUT / "3_cadence_trials.csv").set_index(["model", "window"])["pinball"]
    assert study.daily_loss(trials[0, "lightgbm"]["forecasts"], Q).mean() == pytest.approx(stored["lightgbm", 90], abs=1e-6)


def test_other_models_than_the_stored_ones_are_refused(finished):
    ctx, _, _ = finished
    trials = extra.calendar_trials(ctx, [0], {})
    models = {m: extra.stored_models(ctx.book, r["run_id"]) for (_, m), r in trials.items()}
    extra.check_stored(ctx, ctx.raw["2018-12-31"], models, trials)
    models["ridge"][1] = (models["ridge"][1][0], models["ridge"][0][1])
    with pytest.raises(SystemExit, match="does not give the stored forecasts"):
        extra.check_stored(ctx, ctx.raw["2018-12-31"], models, trials)


def test_ends_of_lists_are_found_before_and_after_the_thresholds_exist(finished):
    _, _, early = finished
    assert early["verdict"] == "not finished" and "alert_level" in early["reason"]
    table = pd.read_csv(extra.OUT / "extra_edges.csv").set_index("list")
    assert "lightgbm.learning_rate = 0.03 of 0.03, 0.1;" in early["reason"].replace("[", "").replace("]", "")  # nothing beyond it was tried yet
    assert table.loc["lightgbm.n_estimators", "place"] == "end" and table.loc["lightgbm.n_estimators", "options"] == "[5, 10]"  # 20 trees were only tried with another learning rate
    assert "0.01" in table.loc["lightgbm.learning_rate", "options"] and table.loc["lightgbm.num_leaves", "options"] == "[3, 7, 2]" and "extra_verdicts.yaml" in table.loc["lightgbm.num_leaves", "source"]
    assert table.loc["ridge.alpha", "place"] == "inside"
    assert table.loc["cadence_days", "place"] == "end" and table.loc["alert_level", "place"] != "pending" and table.loc["level_window", "place"] == "pending"
    assert table.loc["lightgbm.min_child_samples", "place"] == "end" and table.loc["lightgbm.n_estimators", "range_percent"] == pytest.approx(100 * 0.1 / 4.0)


@pytest.mark.parametrize("stage", list(extra.STAGES))
def test_a_finished_stage_fits_and_logs_nothing_again(finished, stage):
    ctx, _, _ = finished
    files = {p: p.read_bytes() for p in extra.OUT.rglob("*.*")}
    count = lambda: len(ctx.book.client.search_runs([ctx.book.experiment_id], max_results=5000))  # noqa: E731
    before, again = count(), copy.copy(ctx)
    again.pool, again.raw = basis.NoFits(), {}
    if stage == "edges":  # the other stages have been finished since, so its answer may be a new one, once
        extra.run_stage(again, stage)
        files, before = {p: p.read_bytes() for p in extra.OUT.rglob("*.*")}, count()
    extra.run_stage(again, stage)
    assert [p.name for p in extra.OUT.rglob("*.*") if files.get(p) != p.read_bytes()] == [] and count() == before


def test_a_stage_that_was_stopped_goes_on_without_counting_a_trial_twice(finished, tmp_path, monkeypatch):
    ctx, _, _ = finished
    monkeypatch.setattr(extra, "OUT", tmp_path)
    book = extra.ExtraBook(f"sqlite:///{study.OUT.parent / 'm.db'}", "stopped", ctx.book.identity, ctx.cfg, None)
    other = extra.make_context(ctx.pool, book, ctx.cfg, ctx.basis, ctx.rules, ctx.extra, ctx.plan, ctx.monitoring)
    real, fitted = study.fit_trial, []

    def stops(job):
        if len(fitted) == 2:
            fitted.append("stopped")
            raise RuntimeError("the machine went down")
        fitted.append(job["name"])
        return real(job)

    monkeypatch.setattr(study, "fit_trial", stops)
    with pytest.raises(RuntimeError, match="went down"):
        extra.run_stage(other, "schedule_start")
    assert not (tmp_path / "extra_verdicts.yaml").exists()
    extra.run_stage(other, "schedule_start")
    runs = book.client.search_runs([book.experiment_id], "tags.kind = 'trial' and attributes.status = 'FINISHED'")
    keys = [r.data.tags["trial_key"] for r in runs]
    assert len(keys) == len(set(keys)) == 4 and fitted.count("lightgbm · calendar 0 days later · 2018") == 1  # the first one was not fitted again
    assert yaml.safe_load((tmp_path / "extra_verdicts.yaml").read_text())["comparisons"]["start of the schedule"] == {"planned": 1, "computed": 1, "not_computable": 0}


def test_entries_from_other_data_are_refused(finished):
    ctx, _, _ = finished
    other = copy.copy(ctx)
    other.book = copy.copy(ctx.book)
    other.book.identity = {**ctx.book.identity, "data_dvc_md5": "e"}
    with pytest.raises(SystemExit, match="other data than e"):
        extra.run_stage(other, "weights")


def test_uncommitted_code_is_refused(monkeypatch):
    monkeypatch.setattr(study, "git", lambda *_: " M tools/run_extra_basis_study.py")
    monkeypatch.setattr(sys, "argv", ["x", "--stage", "trees", "--tracking-uri", "sqlite://"])
    with pytest.raises(SystemExit, match="Commit these"):
        extra.main()


def test_the_real_settings_name_what_the_study_uses():
    ctx = extra.Context(None, None, CFG, BASIS, RULES, {}, extra=RULE)
    values = extra.tree_values(ctx)
    assert len(values) == 9 and all(CFG["models"][m]["base"]["params"][p] in options for (m, p), options in values.items())
    ctx.chosen = yaml.safe_load((ROOT / "reports/thesis_study/2_selected_models.yaml").read_text(encoding="utf-8"))
    tried = {k: list(v.values()) for k, v in extra.next_values(ctx).items()}
    for m, trees, count, leaves, now, further in (("hist_gbdt", "max_iter", 300, "max_leaf_nodes", 3, 2), ("lightgbm", "n_estimators", 150, "num_leaves", 7, 15), ("xgboost", "n_estimators", 300, "max_leaves", 7, 15)):
        assert tried.pop((m, "learning_rate")) == [{"learning_rate": 0.02, trees: count}, {"learning_rate": 0.01, trees: count}, {"learning_rate": 0.01, trees: 2 * count}]
        assert tried.pop((m, leaves)) == [{leaves: now}, {leaves: further}]
    assert tried == {} and len(extra.tree_tests(ctx)) == 9 + 6
    assert extra.planned(ctx) == {"trees": 29, "lag 1": 1, "lag 1, look at 2018": 1, "missing day": 2, "missing day, other settings": 16, "alerts": 7, "trees, look at 2018": 29, "tree seeds": 54, "start of the schedule": 2, "quantile weights": 4, "alert on the upper bound": 1, "weekly win rate": 8, "weekly win rate against the upper bound": 7}
    assert extra.chance(ctx).startswith("39 comparisons can change a value") and {*RULE["edges"]["settled"]} == {"extreme_value_ratio", "medium_lags"}
    assert RULE["missing_day"]["current"] == PLAN["fill_from_days_before"] and RULE["trees"]["seeds"] == BASIS["statistics"]["seeds"]
    names = {"hist_gbdt.max_leaf_nodes", "alert_level", "cadence_days", *BASIS["foundation"], *BASIS["statistics"], *BASIS["checks"], "development_refit_days"}
    assert {x for v in RULE["edges"].values() for x in v} <= names
