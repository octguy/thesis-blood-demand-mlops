"""The basis runner: what each option may see, the keep or change rules, and every stage on synthetic data."""

import copy
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_basis_study as basis  # noqa: E402

thresholds, study = basis.thresholds, basis.study
CFG, RULES, BASIS = (yaml.safe_load(p.read_text(encoding="utf-8")) for p in (study.CONFIG, thresholds.CONFIG, basis.CONFIG))
Q = CFG["quantiles"]
BOOT = {"block_days": 14, "sensitivity_block_days": [7, 28], "draws": 200, "seed": 42}
DAYS = pd.date_range("2017-01-01", periods=364)


def demand_file(path, days=1096 + 40, change=None):
    """A file laid out like the real one, whose names of weekdays are one day off. Rows of 2019 cannot be read as numbers."""
    rng, dates = np.random.default_rng(0), pd.date_range("2016-01-01", periods=days)
    y = 50 + np.arange(days) / 60 + 8 * (dates.day_of_week < 5) + rng.normal(0, 5, days)
    raw = pd.DataFrame({"D1": np.round(y / 4), "D2": np.round(3 * y / 4), "MaxTemp": rng.normal(25, 5, days), "MinTemp": rng.normal(15, 5, days), "rainy": rng.integers(0, 2, days)}).astype(object)
    for i, name in enumerate(basis.sources.WEEKDAYS):
        raw[name] = (dates.day_of_week == (i - 1) % 7).astype(int)
    for i, name in enumerate(basis.sources.MONTHS):
        raw[name] = (dates.month == i + 1).astype(int)
    for year in (2016, 2017, 2018, 2019):
        raw[f"Y{year}"] = (dates.year == year).astype(int)
    if change:
        raw.loc[dates >= change, "D2"] = 900
    raw.loc[dates >= "2019-01-01", "D2"] = "2019 was read"
    raw.to_csv(path, index=False)


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "DATA", tmp_path / "d.csv")
    demand_file(study.DATA)


def context(raw=None, **changed):
    return basis.Context(None, None, CFG, {**BASIS, **changed}, RULES, {}, raw or {})


ALL = [(n, o) for n, v in BASIS["foundation"].items() for o in v["options"]]


# --- inputs ---------------------------------------------------------------------------------------------------------
def test_only_the_rows_asked_for_are_read(data):
    demand, exog = basis.load_raw(CFG, "2017-12-31")
    assert len(demand) == len(exog) == 731 and demand.index[-1] == pd.Timestamp("2017-12-31")
    with pytest.raises(ValueError, match="after 2018-12-31"):
        basis.load_raw(CFG, "2019-01-01")


def test_current_options_are_the_inputs_of_the_study(data):
    raw, locked = basis.load_raw(CFG, "2018-12-31"), study.load_frame(CFG)
    columns = [*CFG["predictors"]["initial"], *(c for v in CFG["predictors"]["candidates"].values() for c in v)]
    for name, rule in BASIS["foundation"].items():
        frame, anchor, own = basis.option_inputs(context(), name, rule["current"], raw)
        assert own(columns) == columns and anchor == "level_90"
        pd.testing.assert_frame_equal(frame[["y", anchor, *columns]], locked[["y", anchor, *columns]])


@pytest.mark.parametrize("name, option", ALL)
def test_inputs_of_a_day_do_not_depend_on_that_day_or_later(name, option, data):
    ctx, day = context(), pd.Timestamp("2017-06-15")
    raw = basis.load_raw(CFG, "2017-12-31")
    demand_file(study.DATA, change=day)
    after = basis.load_raw(CFG, "2017-12-31")
    columns = [*CFG["predictors"]["initial"], *(c for v in CFG["predictors"]["candidates"].values() for c in v)]
    made = []
    for source in (raw, after):
        frame, anchor, own = basis.option_inputs(ctx, name, option, source)
        made.append(frame[[*([anchor] if anchor else []), *own(columns)]])
    pd.testing.assert_frame_equal(made[0].loc[:day], made[1].loc[:day])
    assert not made[0].loc[day + pd.Timedelta(days=1) :].equals(made[1].loc[day + pd.Timedelta(days=1) :])


def test_options_change_the_columns_they_name(data):
    raw, ctx = basis.load_raw(CFG, "2017-12-31"), context()
    mine = ["dev_lag_1", "dev_roll_mean_7", "dev_lag_2", "dev_lag_3", "week_before_holiday"]
    own = lambda name, option: basis.option_inputs(ctx, name, option, raw)[2](mine)  # noqa: E731
    assert own("short_lags", [2, 3, 4, 5, 6])[2:7] == [f"dev_lag_{k}" for k in (2, 3, 4, 5, 6)]
    assert own("medium_lags", [7]) == mine  # a model without the group stays without it
    assert own("recent_mean_days", "none") == ["dev_lag_1", *mine[2:]] and own("recent_mean_days", 28)[1] == "dev_roll_mean_28"
    assert own("level_window", "none")[:2] == ["lag_1", "roll_mean_7"] and basis.option_inputs(ctx, "level_window", "none", raw)[1] is None
    frame, _, columns = basis.option_inputs(ctx, "holiday_side_days", 14, raw)
    before = frame["14_days_before_holiday"]
    assert columns(mine)[-1] == before.name and before.loc["2017-01-13":"2017-01-26"].all() and not before.loc["2017-01-12"] and not before.loc["2017-01-27"]
    level = basis.option_inputs(ctx, "level_window", 28, raw)[0]["level_28"]
    assert level.loc["2017-05-01"] == pytest.approx(raw[0].loc["2017-04-03":"2017-04-30"].mean())


def test_width_seven_must_give_the_locked_columns(data, monkeypatch):
    real = basis.holiday_sides
    monkeypatch.setattr(basis, "holiday_sides", lambda cfg, frame, days: real(cfg, frame, days - 1))
    with pytest.raises(AssertionError, match="does not reproduce"):
        basis.option_inputs(context(), "holiday_side_days", 7, basis.load_raw(CFG, "2017-12-31"))


# --- rules ----------------------------------------------------------------------------------------------------------
def loss(mean, unsure=0.0):
    return pd.Series(mean + np.repeat([unsure, -unsure], 182), DAYS)


@pytest.mark.parametrize("options, chosen, verdict", [
    ({90: loss(4), 28: loss(3.9, 0.9), "none": loss(4.5)}, 90, "kept"),
    ({90: loss(4), 28: loss(4.1), "none": loss(4.1, 0.9)}, 90, "practical choice"),
    ({90: loss(4), 28: loss(3.8), 56: loss(3.7), 180: loss(3.6, 0.9)}, 56, "changed"),  # 180 is lower still, but not clearly
    ({90: loss(4), "none": loss(3.8)}, "none", "changed"),
    ({90: loss(4), 28: loss(4) * (1 + 1e-15)}, 90, "no effect"),
])
def test_keep_change_and_practical_choice(options, chosen, verdict):
    entry = basis.Comparison("x", 90, options).entry(BOOT)
    assert (entry["chosen"], entry["verdict"], entry["comparisons"]) == (chosen, verdict, len(options) - 1)
    assert {"gain", "block_7", "block_14", "block_28"} == set(entry["intervals"][str(list(options)[1])])
    words = {"kept": "clearly better than none", "practical choice": "not clearly better than none", "changed": "of the options clearly better than 90", "no effect": "cannot tell them apart"}
    assert words[verdict] in entry["reason"]


def test_a_bound_of_exactly_zero_is_not_clearly_better():
    against = lambda low, high: {"gain": 0.1, "gain_low": low, "gain_high": high}  # noqa: E731
    assert basis.pick({1: 4, 2: 3.9}, {2: against(0.0, 0.2)}, 1) == (1, "kept") and basis.pick({1: 4, 2: 3.9}, {2: against(1e-9, 0.2)}, 1) == (2, "changed")
    assert basis.pick({1: 4, "none": 4}, {"none": against(-0.2, 0.0)}, 1) == (1, "practical choice")


def test_a_value_that_saves_nothing_does_not_win_on_its_interval_alone():
    days, boot = pd.date_range("2018-01-01", periods=365), {**BOOT, "draws": 10_000}
    other = pd.Series(3.99, days)
    other.iloc[[0, -1]] += 1.825  # blocks draw these two days less often than the others
    same, now = pd.Series(4.0, days), basis.Comparison("x", 1, {1: pd.Series(4.0, days), 2: other})
    gain = thresholds.compare(same, other, boot)
    assert gain["gain"] == 0 < gain["gain_low"] and now.entry(boot)["verdict"] == "kept"
    assert basis.clearly({"gain": -0.1, "gain_low": 0.1, "gain_high": 0.2}) == 0 == basis.clearly({"gain": 0.1, "gain_low": -0.2, "gain_high": -0.1})
    # the other way round the interval lies below 0, but "none" is not seen to be worse, so the current value is no more than practical
    turned = basis.Comparison("x", 1, {1: other, "none": same})
    assert thresholds.compare(other, same, boot)["gain_high"] < 0 and turned.entry(boot)["verdict"] == "practical choice"


def test_a_reason_shows_the_digits_that_decided():
    entry = basis.Comparison("x", 1, {1: loss(4), 2: loss(4 - 2e-6)}).entry(BOOT)
    assert entry["verdict"] == "changed" and "2e-06, 95% CI 2e-06 to 2e-06" in entry["reason"]


def test_a_decision_that_other_blocks_would_change_says_so():
    rng = np.random.default_rng(5)
    slow = pd.Series(np.repeat(rng.normal(0.12, 0.5, 13), 28), DAYS)
    entries = [basis.Comparison("x", 1, {1: loss(4), 2: 4 - slow * k}).entry({**BOOT, "draws": 1000}) for k in (1, -1)]
    for entry in entries:
        by_block = {b: entry["intervals"]["2"][f"block_{b}"][0] > 0 for b in (7, 14, 28)}
        assert entry["same_decision_with_blocks"] == {b: by_block[b] == by_block[14] for b in (7, 28)}
        assert ("The decision is different with blocks of" in entry["reason"]) == (not all(entry["same_decision_with_blocks"].values()))


def covered(share, unsure=0.0):
    return pd.Series(np.clip(share + np.repeat([unsure, -unsure], 182), 0, 1), DAYS)


def test_coverage_is_judged_by_its_distance_from_its_own_level():
    aims = {80: 0.8, 50: 0.5, 95: 0.95}
    made = basis.Comparison("x", 80, {80: covered(0.7), 50: covered(0.52), 95: covered(0.94)}, "coverage", aims)
    assert made.score() == pytest.approx({80: 0.1, 50: 0.02, 95: 0.01}) and made.choose(BOOT) == (95, "changed")
    assert basis.Comparison("x", 80, {80: covered(0.7), 50: covered(0.55, 0.3)}, "coverage", aims).choose(BOOT) == (80, "kept")
    # too wide by as much as the other is too narrow is not nearer
    assert basis.nearer(covered(0.7), covered(0.9), (0.8, 0.8), BOOT)["gain_low"] == 0
    # the same days are drawn for both series, so a constant distance has no spread
    shares = pd.Series(np.random.default_rng(0).uniform(0.3, 0.5, 364), DAYS)
    made = basis.nearer(shares, shares + 0.1, (0.8, 0.8), BOOT)
    assert made["gain_low"] == pytest.approx(0.1) == made["gain_high"]
    assert basis.interval_quantiles(80) == Q and basis.interval_quantiles(95) == [0.025, 0.5, 0.975]


def test_nearer_takes_the_sign_of_a_deviation_only_where_it_is_certain():
    boot = {**BOOT, "sensitivity_block_days": []}
    rng = np.random.default_rng(1)
    noise = pd.Series(rng.normal(0, 0.05, 364), DAYS)
    noise -= noise.mean()
    mean = lambda s: study.resampled_means(s, 14, boot["draws"], boot["seed"])  # noqa: E731
    ends = lambda d: np.quantile(d, study.interval_ends(boot))  # noqa: E731
    # both deviations are certain, on different sides of 0.8: the signed difference -(a - 0.8) - (b - 0.8)
    a, b = 0.6 + noise, 0.85 + 0.5 * noise
    made = basis.nearer(a, b, (0.8, 0.8), boot)
    assert made["gain"] == pytest.approx(0.15) and [made["gain_low"], made["gain_high"]] == pytest.approx(ends(-(mean(a) - 0.8) - (mean(b) - 0.8)))
    # the candidate lies at its level: no side is certain, so the interval holds both signs of its deviation
    b = 0.8 + pd.Series(rng.permutation(noise), DAYS) + 0.001
    cases = [ends(-(mean(a) - 0.8) - sign * (mean(b) - 0.8)) for sign in (1, -1)]
    made = basis.nearer(a, b, (0.8, 0.8), boot)
    assert ends(mean(b) - 0.8)[0] < 0 < ends(mean(b) - 0.8)[1]
    assert [made["gain_low"], made["gain_high"]] == pytest.approx([min(c[0] for c in cases), max(c[1] for c in cases)]) and basis.clearly(made) == 1
    # the reference lies at its level too: every case would have to agree, and they cannot
    made = basis.nearer(b, b.shift(1, fill_value=0.8) - 0.002, (0.8, 0.8), boot)
    assert made["gain_low"] < 0 < made["gain_high"] and basis.clearly(made) == 0


def test_starting_model_and_cadence():
    losses = {("a", 30): loss(4), ("b", 30): loss(4.1), ("a", 90): loss(4.2), ("b", 90): loss(4.1)}
    table, entry = basis.leader_by_cadence(losses, [30, 90], 30, BOOT)
    assert entry["verdict"] == "practical choice" and "at 90 days b has the lowest pinball (b lower than a by 0.1000, clearly)" in entry["reason"] and entry["comparisons"] == 1
    assert table[table["leads"]]["model"].tolist() == ["a", "b"]
    losses["b", 90] = loss(4.3)
    assert basis.leader_by_cadence(losses, [30, 90], 30, BOOT)[1]["verdict"] == "no effect"


def test_a_tie_for_the_lead_is_called_a_tie():
    losses = {("a", 30): loss(4), ("b", 30): loss(4), ("a", 90): loss(4.2), ("b", 90): loss(4.1)}
    table, entry = basis.leader_by_cadence(losses, [30, 90], 30, BOOT)
    assert "At 30 days a and b tie for the lowest pinball" in entry["reason"] and "at 90 days b has the lowest" in entry["reason"]
    assert table[table["leads"]][["cadence_days", "model", "tied"]].values.tolist() == [[30, "a", True], [30, "b", True], [90, "b", False]]
    assert (entry["verdict"], entry["comparisons"], list(entry["intervals"])) == ("practical choice", 1, ["90 days, b against a"])
    losses["b", 90] = loss(4.2)
    same = basis.leader_by_cadence(losses, [30, 90], 30, BOOT)[1]
    assert same["verdict"] == "no effect" and same["reason"].startswith("a and b tie for the lowest pinball on 2018 at every cadence")


def test_the_cadence_is_chosen_as_step_3_chose_it():
    assert basis.cadence_choice({1: loss(1.0), 90: loss(1.000000001)}, BOOT) == 1 == basis.cadence_choice({1: loss(1.0), 90: loss(1 + 1e-14)}, BOOT)
    assert basis.cadence_choice({1: loss(1.0), 90: loss(1.0)}, BOOT) == 90 == basis.cadence_choice({1: loss(1.0), 90: loss(1.01, 0.5)}, {**BOOT, "block_days": "automatic"})


def test_lengths_are_listed_for_the_differences_that_decide():
    losses = {None: loss(5), 4: loss(4.0), 5: loss(4.01, 0.5), 6: loss(4.5), 7: loss(3)}
    made = basis.alert_differences(losses, {4: 1, 5: 1, 6: 1, 7: 0}, BOOT)
    assert list(made) == ["5 against 4", "6 against 4", "5 against none"]
    pd.testing.assert_series_equal(made["5 against 4"], losses[5] - losses[4])
    assert basis.alert_differences(losses, {4: 0, 5: 0}, BOOT) == {}
    made = basis.shadow_differences({0: loss(0.9), 7: loss(0.5), 14: loss(0.4)})
    assert list(made) == ["7 against none", "14 against none", "7 against 14"] and made["7 against 14"].mean() == pytest.approx(0.1)


@pytest.mark.parametrize("name, now, other, used, words", [
    ("short_lags", (2, 3), (2,), ["dev_lag_1"], "because no model uses this group"),
    ("short_lags", (2, 3), (2,), ["dev_lag_2", "dev_lag_3"], "of none of 1 models."),
    ("holiday_side_days", 7, 3, ["week_before_holiday"], "of none of 1 models."),
    ("stage_1_settings", "base", "tuned", ["dev_lag_1"], "Step 1 chooses the same set of predictors for every model"),
])
def test_unused_groups_are_named_only_when_they_are_unused(name, now, other, used, words):
    note = basis.predictor_note(name, now, {(now, "m"): used, (other, "m"): used})
    assert words in note and ("no model uses" in note) == ("no model uses" in words)
    assert "1 of 1 models: m" in basis.predictor_note(name, now, {(now, "m"): used, (other, "m"): ["x"]})


def test_a_new_order_of_the_same_predictors_is_not_another_set():
    now, tuned = {"a": ["x", "y"], "b": ["x", "y"], "c": ["x"]}, {"a": ["y", "x"], "b": ["x", "z"], "c": ["x"]}
    note = basis.predictor_note("stage_1_settings", "base", {**{("base", m): c for m, c in now.items()}, **{("tuned", m): c for m, c in tuned.items()}})
    assert note == "Step 1 with the tuned settings chooses another set of predictors for 1 of 3 models: b. For a only the order of the columns changes."


def test_quantiles_keep_their_names():
    f = pd.DataFrame({0.025: 1.0, 0.5: 2.0, 0.975: 3.0, "y_true": 2.0}, index=DAYS)
    assert {"pinball_q2.5", "pinball_q50", "pinball_q97.5", "coverage"} <= set(made := basis.scores(f, [0.025, 0.5, 0.975], False)) and not {"pinball_q2", "pinball_q98"} & set(made)
    assert basis.scores(f.set_axis([*Q, "y_true"], axis=1), Q, True) == study.score(f.set_axis([*Q, "y_true"], axis=1), Q)


def test_alert_levels_with_the_same_false_alarm_rate():
    rng = np.random.default_rng(0)
    miss = rng.random(400_000) < 0.1
    count = np.convolve(miss, np.ones(28), "valid")
    assert basis.false_alarms(6, 28, 0.1) == pytest.approx(((count[1:] >= 6) & (count[:-1] < 6)).mean(), rel=0.05)
    assert [basis.matching_level(6, 28, w, 0.1) for w in (14, 28, 56)] == [4, 6, 9]  # a year: 2.6 at 6 of 28; 2.8 at 9 and 1.6 at 10 of 56
    assert basis.matching_level(9, 28, 56, 0.1) == 14  # 1 of 56 has the nearest rate, but it is open on nearly every day


def test_ratio_of_an_extreme_value():
    days = pd.date_range("2018-01-01", periods=4)
    demand, level = pd.Series([10.0, 25, 0, 2], days), pd.Series(10.0, days)
    table = basis.extreme_ratios(demand, level, [1.5, 2, 3, 5])
    assert table["false_alarms"].tolist() == [1, 1, 0, 0] and table["typed_zeros"].tolist() == [3] * 4 and table["typed_zeros_caught"].tolist() == [3, 2, 2, 2]
    made = basis.choose_ratio(table, 3)
    assert (made["chosen"], made["verdict"]) == (3, "kept")
    assert basis.choose_ratio(table, 5)["verdict"] == "changed"
    noisy = basis.choose_ratio(table.assign(false_alarms=[4, 3, 2, 1]), 3)
    assert noisy["chosen"] == 1.5 and "every ratio flags" in noisy["reason"]  # the only one that catches every typed zero
    assert basis.choose_ratio(table.assign(false_alarms=1, typed_zeros_caught=0), 3)["verdict"] == "practical choice"


def test_faults_are_caught_or_not():
    demand = pd.Series(50.0, pd.date_range("2018-01-01", periods=60))
    day = pd.Timestamp("2018-02-15")
    found = {f: basis.caught(basis.with_fault(demand, f, day), day, 50.0, 3) for f in basis.FAULTS}
    assert found == {"missing day": (True, True), "duplicated day": (True, True), "negative number": (True, True), "one zero too many": (False, True), "zero instead of empty": (False, True)}


def test_a_fault_that_changes_nothing_is_not_counted():
    demand = pd.Series(50.0, pd.date_range("2018-01-01", "2018-03-31"))
    demand["2018-02-15"] = 0
    table = basis.fault_days(demand, demand * 0 + 50, {"start": "2018-02-01", "end": "2018-03-31"}, [1, 15], 3).set_index(["decision", "option"])
    assert table["times"].to_dict() == {(f, o): 1 if o == 15 and f in ("negative number", "one zero too many", "zero instead of empty") else 2 for f in basis.FAULTS for o in (1, 15)}
    assert (table["found_by_the_list"] == table["times"]).all() and table["nothing_injected"].sum() == 3
    changed = basis.fault_changes(table.reset_index(), 15)
    assert not changed.any()  # 1 of 1 and 2 of 2 are the same share
    assert basis.fault_changes(table.reset_index().assign(found_by_the_list=1), 15).sum() == 3  # the three faults that had one day of two


def test_every_day_with_a_level_is_checked(data):
    raw = basis.load_raw(CFG, "2018-12-31")
    frame = basis.features(CFG, raw)
    level = basis.usual_level(CFG, raw[0], frame)
    assert level.index[0] == pd.Timestamp("2016-01-29") < frame.index[0] and len(level) == 1096 - 28
    assert level.iloc[0] == pytest.approx(raw[0].iloc[:28].mean())
    with pytest.raises(AssertionError, match="level_90"):
        basis.usual_level(CFG, raw[0] + 1, frame)


def test_tolerance_must_lie_between_rounding_and_the_nearest_model():
    a = pd.DataFrame(np.full((5, 3), 50.0), columns=Q)
    first = {"a": a, "b": a + 0.01}
    second = {"a": a + 1e-11, "b": a + 0.01}
    table, entry = basis.agreement(first, second, [1e-6, 1e-8, 1e-12], 1e-8)
    assert (entry["chosen"], entry["verdict"]) == (1e-8, "kept") and table["above_rounding"].dropna().tolist() == [True, True, False]
    assert basis.agreement(first, second, [1e-6, 1e-12], 1e-12)[1]["verdict"] == "changed"
    failed = [basis.agreement({"a": a, "b": a}, {"a": a, "b": a}, [1e-8], 1e-8)[1]]  # nothing between 0 and 0
    zero = a * 0
    exact = lambda low, high: basis.agreement({"a": zero, "b": zero + high}, {"a": zero + low, "b": zero + high}, [0.25, 0.5], 0.5)[1]  # noqa: E731
    assert exact(0.25, 0.75)["chosen"] == 0.5
    failed += [exact(0.5, 0.75), exact(0.25, 0.5)]  # a tolerance equal to a bound is not between the bounds
    holed = a.copy()
    holed.iloc[2, 1] = np.nan
    for other in (holed, a.iloc[1:], a.set_axis(a.index + 1)):
        failed += [basis.agreement(first, {**second, "a": other}, [1e-6, 1e-8], 1e-8)[1], basis.agreement({**first, "b": other}, second, [1e-6, 1e-8], 1e-8)[1]]
    failed += [basis.agreement(first, {"a": a}, [1e-8], 1e-8)[1]]
    assert all(e["chosen"] is None and e["verdict"] == "failed" and "The check failed" in e["reason"] for e in failed)


def test_one_day_at_a_time_gives_the_forecasts_of_the_study(data):
    raw = basis.load_raw(CFG, "2017-02-20")
    period = {"start": "2017-01-01", "end": "2017-02-20"}
    columns = ["dev_lag_1", "dev_roll_mean_7", "week_before_holiday", "exog_rainy"]
    for model in ("ridge", "xgboost"):
        job = basis.trial_job(context(), model, basis.features(CFG, raw), columns, {}, period, "t", "level_90")
        made, nightly = study.fit_trial(job)["forecasts"][Q], basis.one_day_at_a_time(CFG, raw, [job])[model]
        assert made.index.equals(nightly.index) and (made - nightly).abs().max(axis=None) < 1e-10


def test_equal_inputs_are_one_trial_and_a_changed_number_is_another(data):
    raw = basis.load_raw(CFG, "2017-12-31")
    frame, period = basis.features(CFG, raw), BASIS["choose_on"]
    job = lambda f, anchor="level_90": basis.trial_job(context(), "ridge", f, ["dev_lag_1"], {}, period, "t", anchor)  # noqa: E731
    kept = basis.inputs_version(job(frame))
    assert basis.inputs_version(job(basis.features(CFG, raw, rolling_windows=[7, 14, 28]))) == kept
    changed = frame.copy()
    changed.iloc[5, changed.columns.get_loc("dev_lag_1")] += 1e-9
    first = frame.copy()
    first.iloc[0, first.columns.get_loc("dev_lag_1")] += 1e-9
    days = frame.index.to_series()
    days.iloc[5] += pd.Timedelta(hours=1)
    assert kept not in {basis.inputs_version(job(changed)), basis.inputs_version(job(first)), basis.inputs_version(job(frame.set_axis(pd.DatetimeIndex(days)))), basis.inputs_version(job(frame.iloc[1:])), basis.inputs_version(job(frame, None))}


# --- every stage ----------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    """Synthetic data taken through steps 2 to 4 of the study for two models, and then through every stage of the basis study."""
    tmp, patch = tmp_path_factory.mktemp("basis"), pytest.MonkeyPatch()
    patch.setattr(study, "DATA", tmp / "d.csv")
    demand_file(study.DATA)
    for module, out in ((study, tmp / "out"), (thresholds, tmp / "out"), (basis, tmp / "out/basis")):
        patch.setattr(module, "OUT", out)
    (tmp / "out").mkdir()
    cfg = {**CFG, "bootstrap": BOOT, "windows": [90, 0], "development_refit_days": 90, "models": {m: CFG["models"][m] for m in ("ridge", "elasticnet")}}
    cfg["predictors"] = {**cfg["predictors"], "candidates": {k: cfg["predictors"]["candidates"][k] for k in ("weekday", "short_lags")}}
    rules = {**RULES, "bootstrap": BOOT, "shadow": {"days": [0, 14]}, "alert": {"start_from": 14, "levels": [4, 6]}, "margin": {"percent": [0, 5]}}
    rules["injected"] = {**RULES["injected"], "always_shift_percent": [10], "live_shift_percent": [10]}
    small = copy.deepcopy(BASIS)
    for name, options in {"level_window": ["none", 90], "level_min_periods": [28, 56], "recent_mean_days": ["none", 7], "short_lags": [[2], [2, 3]], "medium_lags": [[7], [7, 14, 28]], "holiday_side_days": [3, 7], "interval_percent": [50, 80]}.items():
        small["foundation"][name]["options"] = options
    small |= {"grid_edges": {"elasticnet": {"alpha": [3], "l1_ratio": [0.1]}}, "development_refit_days": {"current": 90, "options": [90]}}
    for name, options in {"calibration_days": ["none", 56], "calibration_gamma": [0, 0.05], "monitor_days": [14, 28], "compare_days": [28, 84], "recheck_days": [14, 28]}.items():
        small["policy"][name]["options"] = options
    small["statistics"] |= {"block_days": {"current": 14, "options": [1, 14, "automatic"]}, "draws": {"current": 200, "options": [100, 200]}, "seeds": [42, 1], "confidence_percent": {"current": 95, "options": [90, 95]}, "origin_every_days": {"current": 7, "options": [7, 28]}, "natural_truth_days": {"current": 90, "options": [30, 90]}}
    small["checks"]["fault_day_of_month"]["options"] = [1, 15]
    columns = [*cfg["predictors"]["initial"], *cfg["predictors"]["candidates"]["short_lags"], "week_before_holiday"]
    (tmp / "out/2_selected_models.yaml").write_text(yaml.safe_dump({"study_version": "v2", "data_dvc_md5": "d", "tuned_on": ["2017-01-01", "2017-12-31"], "scored_on": list(cfg["score"].values()), "starting_model": "ridge",
                                                                  "pool": {"ridge": {"columns": columns, "params": {"alpha": 300}}, "elasticnet": {"columns": columns, "params": {"alpha": 1, "l1_ratio": 0.2}}}}))
    identity = {"commit": "c", "data_dvc_md5": "d", "data_sha256": "s", "code_sha256": "x", "policy_sha256": "p", "study_code_sha256": "k", "features": {}}
    uri, frame, asked = f"sqlite:///{tmp / 'm.db'}", study.load_frame(cfg), []
    real = basis.sources.load
    with ThreadPoolExecutor(1) as pool:
        study.stage_cadence(pool, study.Book(uri, "thesis-v2-3-cadence", identity, cfg, frame), cfg, frame)
        thresholds.run_study(pool, thresholds.ThresholdBook(uri, "thesis-v2-4-thresholds", identity, cfg, frame), cfg, rules, frame)
        ctx = basis.make_context(pool, basis.BasisBook(uri, "thesis-v2-basis", identity, cfg, None), cfg, small, rules)
        written = lambda: set(yaml.safe_load(p.read_text())["values"]) if (p := basis.OUT / "verdicts.yaml").is_file() else set()  # noqa: E731
        patch.setattr(basis.sources, "load", lambda c: asked.append((c["nrows"], written())) or real(c))
        for stage in basis.STAGES:
            basis.run_stage(ctx, stage)
        yield ctx, asked, tmp / "out/basis"
    patch.undo()


def test_every_value_has_a_table_and_an_entry(finished):
    ctx, _, out = finished
    doc = yaml.safe_load((out / "verdicts.yaml").read_text())
    assert list(doc["values"]) == basis.names(ctx.basis) and doc["comparisons_made"] == sum(v["comparisons"] for v in doc["values"].values())
    for name, entry in doc["values"].items():
        assert (out / f"{name}.csv").is_file()
        assert {"current", "options", "chosen", "verdict", "intervals", "reason", "comparisons", "commit", "data_dvc_md5", "study_code_sha256"} <= set(entry) and entry["verdict"] in {"kept", "changed", "practical choice", "no effect"}
    assert doc["values"]["medium_lags"]["verdict"] == "no effect" and "no model uses this group" in doc["values"]["medium_lags"]["reason"]
    assert "28 days: 2016-01-30, 56 days: 2016-02-26" in doc["values"]["level_min_periods"]["reason"]
    assert pd.read_csv(out / "origin_every_days.csv").set_index("option")["origins_per_block"].to_dict() == {7: 6, 28: 2}  # 42 days
    assert all("Model comparisons opened over all starting models:" in doc["values"][n]["reason"] for n in ("monitor_days", "compare_days", "recheck_days"))
    assert "28: 0, 84: 56" in doc["values"]["compare_days"]["reason"] and set(pd.read_csv(out / "compare_days.csv")["days_scored"]) == {365}


def test_foundation_chose_before_reading_2018(finished):
    ctx, asked, out = finished
    assert asked[0] == (731, set()) and {rows for rows, _ in asked} == {731, 1096}  # never a row of 2019
    assert all(set(ctx.basis["foundation"]) <= verdicts for rows, verdicts in asked if rows > 731)
    look = pd.read_csv(out / "look_2018/level_window.csv")
    assert set(look["role"]) == {"look at 2018, decides nothing"}


def test_statistics_repeats_every_decision_that_an_interval_decides(finished):
    ctx, _, out = finished
    policy_c = ["cadence_days", "alert_level", "alert_level_rechecked_every_14_days", "minimum_margin_percent", "shadow_days", "shadow_days_without_missing_level"]
    wanted = {*ctx.basis["foundation"], *map(basis.edge_name, ctx.basis["grid_edges"]), *ctx.basis["policy"], *policy_c}
    for name in ("block_days", "draws", "seeds"):
        assert set(pd.read_csv(out / f"{name}.csv")["decision"]) == wanted
    lengths = pd.read_csv(out / "block_days.csv").drop_duplicates("decision").set_index("decision")["automatic_lengths"]
    assert "50: " in lengths["interval_percent"] and "14 against none: " in lengths["shadow_days_without_missing_level"]


def test_values_of_other_data_or_code_are_refused(finished):
    ctx, _, out = finished
    path, other = out / "verdicts.yaml", copy.copy(ctx)
    text, other.book = path.read_text(), copy.copy(ctx.book)
    other.book.identity = {**ctx.book.identity, "data_dvc_md5": "e"}
    for work in (lambda: basis.run_stage(other, "cadence"), lambda: basis.write(other, "edges", "seeds", pd.DataFrame(), {"comparisons": 0})):
        with pytest.raises(SystemExit, match="other data than e"):
            work()
    other.book.identity = {**ctx.book.identity, "study_code_sha256": "new"}
    with pytest.raises(SystemExit, match="made by other code: level_window.*grid_edge_elasticnet"):
        basis.run_stage(other, "statistics")
    assert path.read_text() == text
    code = basis.study_code()
    assert code == basis.study_code() and {p.name for p in basis.STUDY_CODE} >= {"run_thesis_study.py", "run_threshold_study.py", "run_basis_study.py", "features.py", "block_length.py"}


@pytest.mark.parametrize("old, new, words", [("alert_level", 7, "alert_level: 7"), ("shadow_days", 21, "shadow_days: 21"), ("minimum_margin_percent", 3, "minimum_margin_percent: 3")])
def test_thresholds_that_were_not_offered_are_refused(finished, old, new, words):
    ctx, _, _ = finished
    path = study.OUT / "4_selected_thresholds.yaml"
    text = path.read_text()
    doc = yaml.safe_load(text)
    doc["thresholds"][old]["chosen"] = new
    path.write_text(yaml.safe_dump(doc))
    try:
        with pytest.raises(SystemExit, match=words):
            basis.replay_inputs(ctx)
    finally:
        path.write_text(text)


def test_options_share_their_first_day_and_the_days_scored(finished):
    ctx, _, out = finished
    for name in ctx.basis["foundation"]:
        table = pd.read_csv(out / f"{name}.csv")
        single = table[table["role"] == "reference"]
        assert single["trained_from"].nunique() == (2 if name == "level_min_periods" else 1) and set(single["days"]) == {365}
    runs = ctx.book.client.search_runs([ctx.book.experiment_id], "tags.kind = 'trial'", max_results=5000)
    keys = [r.data.tags["trial_key"] for r in runs]
    assert len(keys) == len(set(keys))
    assert {r.data.tags["verdict"] for r in ctx.book.client.search_runs([ctx.book.experiment_id], "tags.kind = 'decision' and tags.stage = 'basis'")} <= {"kept", "changed", "practical choice", "no effect"}


@pytest.mark.parametrize("stage", list(basis.STAGES))
def test_a_finished_stage_fits_nothing_again(finished, stage):
    ctx, _, out = finished
    files = {p: p.read_bytes() for p in out.rglob("*.*")}
    count = lambda: len(ctx.book.client.search_runs([ctx.book.experiment_id], max_results=5000))  # noqa: E731
    before, again = count(), copy.copy(ctx)

    class Nightly(basis.NoFits):  # the second way of computing in stage F is no trial and is done anew
        def submit(self, work, *args):
            return ctx.pool.submit(work, *args) if work is basis.one_day_at_a_time else super().submit(work, *args)

    again.pool, again.raw = Nightly(), {}
    basis.run_stage(again, stage)
    assert [p.name for p in out.rglob("*.*") if files.get(p) != p.read_bytes()] == [] and count() == before


def test_stages_that_fit_nothing_say_what_is_missing(finished, monkeypatch):
    ctx, _, _ = finished
    with pytest.raises(SystemExit, match="fits nothing"):
        basis.NoFits().submit(None, {"name": "x"})
    wrong = copy.copy(ctx)
    wrong.basis = {**ctx.basis, "grid_edges": {"ridge": {"alpha": [3000]}}}
    with pytest.raises(SystemExit, match="end of the range"):
        basis.edges(wrong)
    path = study.OUT / "4_selected_thresholds.yaml"
    text = path.read_text()
    path.write_text(text.replace("cadence_days: 90", "cadence_days: 30"))
    with pytest.raises(SystemExit, match="cadence_days"):
        basis.replay_inputs(ctx)
    path.write_text(text)


def test_uncommitted_code_is_refused(monkeypatch):
    monkeypatch.setattr(study, "git", lambda *_: " M tools/run_basis_study.py")
    monkeypatch.setattr(sys, "argv", ["x", "--stage", "edges", "--tracking-uri", "sqlite://"])
    with pytest.raises(SystemExit, match="Commit these"):
        basis.main()


# --- every forecast -------------------------------------------------------------------------------------------------
def spoiled(f, how):
    f = f.copy()
    if how == "a day of 2019":
        f.loc[pd.Timestamp("2019-01-01")] = f.iloc[-1]
    elif how == "a day twice":
        f = pd.concat([f, f.iloc[-1:]])
    elif how == "a day too few":
        f = f.iloc[:-1]
    elif how == "another order":
        f = f.iloc[::-1]
    elif how == "no number":
        f.iloc[3, 1] = np.nan
    elif how == "other demand":
        f.iloc[3, f.columns.get_loc("y_true")] += 1
    return f


@pytest.mark.parametrize("cached", [True, False])
@pytest.mark.parametrize("how, words", [("nothing", None), ("a day of 2019", "every day from 2018-12-01 to 2018-12-31"), ("a day twice", "once and in order"), ("a day too few", "once and in order"),
                                        ("another order", "once and in order"), ("no number", "not a number"), ("other demand", "other demand")])
def test_forecasts_with_other_days_or_numbers_stop_the_run(monkeypatch, cached, how, words):
    days, kept = pd.date_range("2018-01-01", "2018-12-31"), []
    frame = pd.DataFrame({"y": np.arange(365.0), "level_90": 60.0, "dev_lag_1": 1.0}, days)
    given = spoiled(pd.DataFrame({q: 50 + 10 * q for q in Q}, days[-31:]).assign(y_true=frame["y"]), how)

    class Book:
        def find(self, _):
            return {"forecasts": given, "run_id": "r"} if cached else None

        def trial(self, *_):
            kept.append("stored")
            return "r"

    Book.identity = {"data_dvc_md5": "d", "data_sha256": "s", "code_sha256": "x"}
    monkeypatch.setattr(study, "fit_trial", lambda _: {"forecasts": given})
    with ThreadPoolExecutor(1) as pool:
        ctx = basis.Context(pool, Book(), CFG, BASIS, RULES, {})
        job = basis.trial_job(ctx, "ridge", frame, ["dev_lag_1"], {"alpha": 1}, {"start": "2018-12-01", "end": "2018-12-31"}, "x", "level_90")
        if words is None:
            assert basis.run_trials(ctx, [job], {})[0]["forecasts"] is given and len(kept) == (not cached)
        else:
            with pytest.raises(SystemExit, match=words):
                basis.run_trials(ctx, [job], {})
            assert kept == []


def test_replays_and_cadences_check_the_forecasts_of_other_experiments(finished, monkeypatch):
    ctx, *_ = finished
    real = thresholds.stored

    def damaged(*a):
        found = real(*a)
        found[0]["forecasts"].iloc[5, 0] = np.nan
        return found

    monkeypatch.setattr(thresholds, "stored", damaged)
    for work in (lambda: basis.replay_inputs(ctx), lambda: basis.cadence_losses(ctx, [90])):
        with pytest.raises(SystemExit, match="not a number"):
            work()
