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
MONITORING = yaml.safe_load((ROOT / PLAN["other_alerts_from"]).read_text(encoding="utf-8"))["monitoring"]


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
                                                   (loss(4.01, 0.9), "no effect", "does not show that they are equal"), (loss(4), "no effect", "the same daily loss")])
def test_a_value_that_is_only_looked_at_is_never_changed(other, verdict, words):
    entry = extra.looked_at(basis.Comparison("x", 0, {0: loss(4), 1: other}), BOOT)
    assert (entry["chosen"], entry["verdict"]) == (0, verdict) and words in entry["reason"] and "Nothing is chosen" in entry["reason"]


def test_every_entry_says_how_much_the_result_moves():
    entry = extra.judged(basis.Comparison("x", 2, {1: loss(4.4), 2: loss(4), 3: loss(3.6)}), BOOT)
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
    assert (good["chosen"], good["verdict"]) == (6, "kept") and good["intervals"]["next days, open against not open"]["gain"] == pytest.approx(1, abs=0.05)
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


def test_a_difference_between_the_years_alone_is_pointed_out():
    late = flagged(STARTS, 30, 0.0, years=(2018,)).assign(value=lambda x: x["value"] + 2)
    entry = entry_of(pd.concat([flagged((), 0, 0.0, years=(2017,)), late], ignore_index=True))
    assert entry["verdict"] == "kept" and "which would decide otherwise" in entry["reason"]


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
    """The same nights through ops/daily.py, with limits low enough that every rule opens and closes."""
    from bloodcast.backtest import rolling_origin_quantiles
    from bloodcast.ops.daily import bootstrap, load_context, model_spec

    path, last = Path(make.config("scheduled", 80)), 80
    ops = yaml.safe_load(path.read_text())
    ops["monitoring"]["rules"] = {"score_ratio_warning": 1.1, "score_ratio_critical": "validation_max", "coverage_drop": 0.1, "coverage_drop_critical": "validation_max", "psi_warning": 0.3, "psi_critical": 1.5, "upper_misses": 3, "lower_misses": 3}
    path.write_text(yaml.safe_dump(ops, sort_keys=False))
    ctx = load_context(str(path))
    try:
        ctx.defer_outcomes, ctx.data_version = True, {"dvc_md5": "d" * 32, "size": 1, "sha256": "s", "file": "f"}
        bootstrap(ctx, START)
        warm_up = rolling_origin_quantiles(ctx.frame, model_spec(ctx), str(day(-WARM_UP).date()), ops["policy"]["cadence_days"], str(day(-1).date()))
        demand = ctx.total.copy()
        nights(ctx, last)
        shown = served(ctx)
        found = {pd.Timestamp(r["forecast_date"]): {(a["rule"], a["level"]) for a in json.loads(r["incidents"])} for r in ctx.store.query("SELECT * FROM incident_history")}
    finally:
        ctx.store.close()
    year = shown[["raw_lower", "raw_median", "raw_upper"]].set_axis(Q, axis=1).assign(y_true=demand)
    f = pd.concat([warm_up, year])
    made = extra.open_alerts(f, shown[["served_lower", "served_median", "served_upper"]].set_axis(Q, axis=1), demand, START, ops["policy"]["cadence_days"], ops["monitoring"])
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
    columns = [*cfg["predictors"]["initial"], "dev_lag_7", "weekday_Saturday", "weekday_Sunday"]
    pool_ = {"ridge": {"columns": columns, "params": {"alpha": 300}}, "lightgbm": {"columns": columns, "params": {"n_estimators": 10, "num_leaves": 3, "learning_rate": 0.03}}}
    (tmp / "out/2_selected_models.yaml").write_text(yaml.safe_dump({"study_version": "v2", "data_dvc_md5": "d", "tuned_on": ["2017-01-01", "2017-12-31"], "scored_on": list(cfg["score"].values()), "starting_model": "ridge", "pool": pool_}))
    identity = {"commit": "c", "data_dvc_md5": "d", "data_sha256": "s", "code_sha256": "x", "policy_sha256": "p", "study_code_sha256": "k", "features": {}}
    uri, frame, asked = f"sqlite:///{tmp / 'm.db'}", study.load_frame(cfg), []
    grid = [{"step": "tuning", "model": m, "settings": ", ".join(f"{k}={v}" for k, v in p.items()), "pinball": 4 + i / 10} for m, v in cfg["models"].items() for i, p in enumerate(study.settings_grid(v["grid"]))]
    scores = [{"step": "score", "model": m, "settings": "", "pinball": 4 + i, "pinball_q10": 3 + i, "pinball_q50": 6 + i, "pinball_q90": 3 - i, "mae": 12 + i} for i, m in enumerate(("ridge", "lightgbm", "ma7"))]
    pd.DataFrame([*grid, *scores]).to_csv(tmp / "out/2_model_trials.csv", index=False)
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
    assert doc["comparisons_made"] == sum(v["comparisons"] for v in doc["values"].values())
    assert {v["stage"] for v in doc["values"].values()} == set(extra.STAGES) and set(doc["values"]) >= {"lightgbm_min_child_samples", "lightgbm_reg_lambda", "lightgbm_random_state", "lightgbm_learning_rate", "lightgbm_num_leaves", "quantile_weights", "schedule_start", "missing_day_fill", "ends_of_lists", *(f"alert_{a}" for a in extra.ALERTS)}
    words = {"kept", "changed", "practical choice", "no effect", "not finished", extra.NOT_ENOUGH}
    for name, v in doc["values"].items():
        assert v["verdict"] in words and v["if_changed"].endswith(".") and v["reason"] and v["data_dvc_md5"] == "d", name
        assert name in set(pd.read_csv(extra.OUT / f"extra_{v['stage']}.csv")["value"])
    assert doc["values"]["lightgbm_random_state"]["verdict"] == "no effect" and doc["values"]["quantile_weights"]["verdict"] == "practical choice"
    assert doc["values"]["lightgbm_reg_lambda"]["options"] == ["none", 5.0]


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
    assert set(table[table["value"] != "lightgbm_random_state"]["year"].dropna()) == {2017}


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
    assert extra.new_end(ctx, "lightgbm", slower) == " The new learning_rate is again the end of what was tried; no further value is added."
    assert "learning_rate and n_estimators is again" in extra.new_end(ctx, "lightgbm", more).replace("n_estimators and learning_rate", "learning_rate and n_estimators")
    assert extra.new_end(ctx, "lightgbm", {"options": options, "chosen": options[0]}) == ""
    assert extra.list_place(ctx, "hist_gbdt.max_leaf_nodes", 2, [3, 7, 2]) == "cannot go further" and extra.list_place(ctx, "lightgbm.num_leaves", 2, [3, 7, 2]) == "end"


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
    assert table.loc["lightgbm.min_child_samples", "place"] == "end" and table.loc["lightgbm.n_estimators", "range_percent"] == pytest.approx(100 * 0.4 / 4.4)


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
    assert yaml.safe_load((tmp_path / "extra_verdicts.yaml").read_text())["comparisons_made"] == 1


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
    assert RULE["missing_day"]["current"] == PLAN["fill_from_days_before"] and RULE["trees"]["seeds"] == BASIS["statistics"]["seeds"]
    names = {"hist_gbdt.max_leaf_nodes", "alert_level", "cadence_days", *BASIS["foundation"], *BASIS["statistics"], *BASIS["checks"], "development_refit_days"}
    assert {x for v in RULE["edges"].values() for x in v} <= names
