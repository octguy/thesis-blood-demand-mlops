"""The configuration decides and the system does it: the first model, the training window, the way of updating by kind of model, an update
when a feature changes, and models for longer periods in the same night. Synthetic data only."""

import copy
import json

import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import FIRST, START, day, empty_mlflow, happened, make, nights  # noqa: F401  (fixtures)
from test_verify_pool import MODELS, ROOT  # noqa: F401

from bloodcast.models import finetuned, make_model, quantile_model_spec
from bloodcast.ops import change, design, longer, policies, starting
from bloodcast.ops.daily import _train, bootstrap, load_context
from bloodcast.run_tags import rule_words

Q = [0.1, 0.5, 0.9]
USED = {k: MODELS[k] for k in ("ridge", "quantile_regression", "lightgbm")}
RULE = {"every_days": 7, "error": {"window_days": 28, "p": 0.02, "rest_days": 28}, "rise": {"window_days": 14, "ratio": 1.5, "rest_days": 14}}
WATCH = {"error_ratio": 1.3, "window_periods": 10, "compare_periods": 30, "trial_periods": 6, "rest_days": 30}
NEW = {"starting_model": "auto", "starting_days": 60, "training_window": "all", "update": {"linear": "refit", "trees": "fine-tune", "trees_added": 3}, "retrain_on_change": RULE, "update_gate": {"holdout_days": 14, "margin_percent": 0}, "compare_on": "shown"}


def demand(until, *, busy_from=None, seed=1):
    """A steady level with a weekly pattern. From night `busy_from` on, Mondays and Tuesdays are busier and weekends quieter."""
    days = pd.date_range(FIRST, day(until))
    weekly = np.array([4, 0, 2, -2, 0, -3, -1])[days.day_of_week]
    extra = np.array([14, 14, 0, 0, 0, -14, -14])[days.day_of_week] * (0 if busy_from is None else (days >= day(busy_from)))
    return pd.Series(np.round(70 + weekly + extra + np.random.default_rng(seed).normal(0, 3, len(days))), days)


@pytest.fixture
def system(make, monkeypatch):  # noqa: F811
    monkeypatch.setattr(starting, "LEAST", 60)  # these histories are short

    def run(name, until, y=None, horizons=True, start=True, cadence=60, **more):
        path = make.config("pool", until, name=name, y=demand(until) if y is None else y, models=copy.deepcopy(USED), cadence_days=cadence)
        ops = yaml.safe_load(open(path))
        del ops["model"]
        ops["initial_validation"]["refit_every_days"] = cadence
        ops["policy"] |= {**copy.deepcopy(NEW), **more}
        ops["policy"]["models"]["lightgbm"]["params"]["min_child_samples"] = 2
        ops["policy"] = {k: v for k, v in ops["policy"].items() if v is not None}
        if horizons:
            ops["horizons"] = {"week": {"days": 3, "model": "auto"}, "month": {"days": 6, "model": "lightgbm"}}
            ops["horizon_rules"] = dict(WATCH)
        open(path, "w").write(yaml.safe_dump(ops, sort_keys=False))
        pipe = yaml.safe_load(open(ops["pipeline_config"]))
        pipe["features"]["weekday_indicators"] = True
        open(ops["pipeline_config"], "w").write(yaml.safe_dump(pipe))
        ctx = load_context(path)
        ctx.defer_outcomes, ctx.data_version = True, {"dvc_md5": "d" * 32, "size": 1, "sha256": "s", "file": "f"}
        ctx.path = path
        if start:
            bootstrap(ctx, START)
        return ctx
    return run


def test_the_new_configuration_is_the_old_one_and_the_new_choices():
    old, new = (yaml.safe_load((ROOT / "configs/public" / f"ops_zenodo_{n}2019.yaml").read_text(encoding="utf-8")) for n in ("prod", "auto"))
    policies.check(copy.deepcopy(new))
    longer.check({**new, "policy": {**new["policy"]}})
    assert old.pop("model") == old["policy"]["models"]["quantile_regression"] and "model" not in new
    assert set(new.pop("horizons")) == {"week", "month"} and set(new.pop("horizon_rules")) == set(WATCH)
    old["policy"].pop("refit_gate")  # update_gate stands in its place
    assert new["policy"].pop("level") == "C" and old["policy"].pop("kind") == "pool"  # the full system, said in one word
    assert "túi" in new["display"].pop("counts")  # says on the page what the number counts
    chosen = {k: new["policy"].pop(k) for k in NEW}
    assert chosen["starting_model"] == "auto" and chosen["update"] == {"linear": "refit", "trees": "fine-tune", "trees_added": 10}
    assert new == old


def test_the_way_of_updating_follows_the_kind_of_model():
    ops = {"policy": {"models": copy.deepcopy(MODELS), "update": dict(NEW["update"])}, "model": MODELS["ridge"]}
    policies.resolve(ops)
    assert ops["policy"]["finetune"] == dict.fromkeys(("hist_gbdt", "lightgbm", "xgboost"), 3)
    for wrong in ({"linear": "fine-tune", "trees": "refit"}, {"linear": "refit", "trees": "fine-tune"}, {"linear": "refit", "trees": "refit", "trees_added": 3}, {"trees": "refit"}):
        with pytest.raises(ValueError, match="policy.update"):
            policies.resolve({"policy": {"models": MODELS, "update": wrong}, "model": MODELS["ridge"]})


@pytest.mark.parametrize("kind", ["lightgbm", "xgboost", "gradient_boosting"])
def test_every_model_of_trees_keeps_what_it_has_and_learns_the_new_days(kind):
    rng, days = np.random.default_rng(3), pd.date_range("2018-01-01", periods=240)
    x = pd.DataFrame({"a": rng.normal(size=240), "b": rng.normal(size=240), "level": 50.0}, days)
    x = x.assign(y=50 + 5 * x["a"] + rng.normal(size=240) + np.where(days >= days[150], 6.0, 0) * x["b"])
    count = {"gradient_boosting": {"max_iter": 20}}.get(kind, {"n_estimators": 20})
    old = make_model(quantile_model_spec({"name": kind, "kind": kind, "params": count, "columns": ["a", "b"], "target_anchor": "level"}, Q)).fit(x[:150])
    before, new = old.predict(x), x[150:]
    once = finetuned(old, new, 5)
    twice = finetuned(once, new, 5)
    np.testing.assert_array_equal(old.predict(x), before)
    loss = [np.abs(m.predict(new)[:, 1] - new["y"]).mean() for m in (old, once, twice)]
    assert loss[2] < loss[1] < loss[0]
    wrong = x.assign(y=np.where(x.index < x.index[150], 0.0, x["y"]))
    np.testing.assert_array_equal(finetuned(old, wrong[150:], 5).predict(x), once.predict(x))  # old days are not read again


def test_a_window_limits_what_every_fit_learns_from(system):
    ctx = system("window", 3, training_window=70, horizons=False)
    assert len(_train(ctx, START)) == 70 and _train(ctx, START).index[0] == START - pd.Timedelta(days=70)
    trained = ctx.store.get_state()["runs"]["1"]
    assert trained["train_start"] == str((START - pd.Timedelta(days=70)).date())
    ops = {**ctx.ops, "policy": {**ctx.ops["policy"], "training_window": 20}}
    with pytest.raises(ValueError, match="training_window"):
        policies.check(ops)


def test_the_system_chooses_the_first_models_from_the_days_before_it_begins(system):
    y = demand(5)
    ctx = system("one", 5, y)
    made = ctx.store.get_state()["starting_models"]
    assert set(made) == {"day", "week", "month"} and made["month"] == {"model": "lightgbm", "chosen_by": "configuration"}
    for name, days in (("day", 1), ("week", 3)):
        assert made[name]["model"] == min(made[name]["scores"], key=made[name]["scores"].get) and set(made[name]["scores"]) == set(USED)
        assert made[name]["last_day"] == str(day(-1).date()), days
    assert ctx.store.get_state()["champion_spec"]["name"] == made["day"]["model"] == happened(ctx, "train")[0][2]["model"]
    later = y.copy()
    later[later.index >= START] = 500.0
    other = system("two", 5, later)
    assert other.store.get_state()["starting_models"] == made  # what comes later cannot change the choice
    again = load_context(ctx.path)
    assert again.ops["model"]["name"] == made["day"]["model"] and again.ops["horizons"]["week"]["model"] == made["week"]["model"]
    again.store.close()


def test_a_named_first_model_is_used_as_it_is(system):
    ctx = system("named", 2, starting_model="lightgbm", starting_days=None, horizons=False)
    assert ctx.store.get_state()["starting_models"] == {"day": {"model": "lightgbm", "chosen_by": "configuration"}}
    assert ctx.store.get_state()["champion_spec"]["name"] == "lightgbm"


def test_a_changed_week_is_found_named_and_learned_by_all_three_models(system):
    until = 75
    # Without the gate every alarm ends in an update, so this shows the way from the alarm to all three models.
    ctx = system("change", until, demand(until, busy_from=20), cadence=200, update_gate=None)  # the calendar would not come before the end
    nights(ctx, until)
    found = happened(ctx, "feature_change")
    named = next(e for e in found if e[2]["group"] == "weekday")
    night = named[1]
    assert 28 <= night <= 62 and named[2]["feature"] in ("monday", "tuesday", "saturday", "sunday")  # the days that did change
    trained = [d for _, n, d in happened(ctx, "train") if n == night]
    from bloodcast.ops import lineage

    told = next(d for d in lineage.build(ctx.store) if d["started"] == str(day(night).date()) and d["first"] == "feature_change")
    assert (told["status"], told["trigger"], told["why"]) == ("promoted", "feature change", "feature change: day of the week") and told["versions"]
    assert trained and {d["reason"] for d in trained} == {"change:weekday"}
    for lane in ctx.store.get_state()["horizons_in_use"].values():
        mine = next(e for e in lane["log"] if e["date"] == str(day(night).date()))
        assert mine["reason"] == "change:weekday" and mine["update"] == ("fine-tuned" if mine["model"] == "lightgbm" else "fitted again")
    plan = json.loads(ctx.store.query("SELECT outlook FROM night_details WHERE forecast_date = ?", (str(day(night).date()),))[0]["outlook"])
    assert [m["days"] for m in plan["models"]] == [1, 3, 6] and {m["reason"] for m in plan["models"]} == {"change:weekday"}
    assert plan["change"]["strongest"]["weekday"] == named[2]["feature"] and rule_words("weekday", 1) == "thứ trong tuần"


def test_a_steady_demand_starts_no_update_by_itself(system):
    ctx = system("steady", 60, cadence=200)
    nights(ctx, 60)
    assert not happened(ctx, "feature_change") and not any(d["reason"].startswith("change") for _, _, d in happened(ctx, "train"))
    assert len(ctx.store.get_state()["change_checks"]) == 9 and not any(c["update"] for c in ctx.store.get_state()["change_checks"])


def test_the_three_forecasts_agree_and_use_no_later_day(system):
    y = demand(30)
    ctx = system("first", 30, y, cadence=15)
    nights(ctx, 12)
    plan = json.loads(ctx.store.query("SELECT outlook FROM night_details ORDER BY forecast_date DESC LIMIT 1")[0]["outlook"])
    totals = [plan["periods"][str(d)]["total"] for d in (3, 6)]
    assert plan["daily"][0] <= totals[0] <= totals[1] and [sum(plan["daily"][:3]), sum(plan["daily"][:6])] == totals
    assert all(plan["periods"][str(d)]["lower"] <= plan["periods"][str(d)]["total"] <= plan["periods"][str(d)]["upper"] for d in (3, 6))
    later = y.copy()
    later[later.index >= day(11)] = 150.0  # the last night has not seen its own day
    other = system("second", 30, later, cadence=15)
    nights(other, 12)
    same = json.loads(other.store.query("SELECT outlook FROM night_details ORDER BY forecast_date DESC LIMIT 1")[0]["outlook"])
    assert same == plan


def test_the_models_for_longer_periods_go_on_after_a_restart_and_have_their_own_versions(system):
    ctx = system("restart", 20, cadence=15, update_gate=None)
    nights(ctx, 10)
    again = load_context(ctx.path)
    again.defer_outcomes, again.data_version = True, ctx.data_version
    nights(again, 20, since=10)
    lanes = again.store.get_state()["horizons_in_use"]
    assert [e["reason"] for e in lanes["month"]["log"]] == ["initial", "calendar"]
    client = again.registry.client
    for name, days in (("week", 3), ("month", 6)):
        registered = f"{again.registry.name}-{days}d"
        assert str(client.get_model_version_by_alias(registered, "champion").version) == lanes[name]["version"] == "2"
        assert client.get_run(client.get_model_version(registered, "2").run_id).data.params["horizon_days"] == str(days)
    again.store.close()


def test_a_history_goes_on_only_with_the_same_choices(system):
    ctx = system("design", 2)
    state, ops = ctx.store.get_state(), yaml.safe_load(open(ctx.path))
    assert design.differences(state, ops) == []
    for key, value, said in (("training_window", 70, "learns from"), ("retrain_on_change", {**RULE, "every_days": 14}, "changed feature"), ("update", {"linear": "refit", "trees": "refit"}, "fine-tunes")):
        assert any(said in d for d in design.differences(state, {**ops, "policy": {**ops["policy"], key: value}}))
    assert any("longer periods" in d for d in design.differences(state, {k: v for k, v in ops.items() if k != "horizons"}))
    won = {**state, "horizons_in_use": {k: {**v, "model": "ridge"} for k, v in state["horizons_in_use"].items()}}
    assert design.differences(won, ops) == []  # another model won its trial: still the same design, also for the one that was named
    longer_month = {**ops["horizons"], "month": {"days": 7, "model": "lightgbm"}}
    assert any("longer periods" in d for d in design.differences(state, {**ops, "horizons": longer_month}))


def test_no_number_of_the_change_rule_is_guessed():
    change.check(copy.deepcopy(RULE))
    for wrong in ({}, {**RULE, "every_days": 0}, {**RULE, "error": {"window_days": 28, "p": 0.02}}, {**RULE, "error": {**RULE["error"], "window_days": 30}}, {**RULE, "more": 1}):
        with pytest.raises(ValueError, match="retrain_on_change"):
            change.check(wrong)


def test_a_failing_longer_model_never_takes_the_forecast_for_tomorrow_with_it(system, monkeypatch):
    ctx = system("fails", 6, cadence=60)
    nights(ctx, 4)
    kept, real = ctx.store.get_state()["horizons_in_use"]["month"], longer._forecast

    def broken(ctx, name, *rest):
        if name == "month":
            raise RuntimeError("no model")
        return real(ctx, name, *rest)
    monkeypatch.setattr(longer, "_forecast", broken)
    nights(ctx, 5, since=4)
    row = ctx.store.query("SELECT outlook FROM night_details WHERE forecast_date = ?", (str(day(4).date()),))[0]
    periods = json.loads(row["outlook"])["periods"]
    assert periods["6"]["failed"] == "RuntimeError" and "lower" not in periods["6"] and periods["6"]["total"] >= periods["3"]["total"] > 0
    assert ctx.store.query("SELECT COUNT(*) AS n FROM forecasts WHERE role = 'champion'")[0]["n"] == 5
    assert ctx.store.get_state()["horizons_in_use"]["month"] == kept  # it goes on with what it had
    monkeypatch.setattr(longer, "_forecast", real)
    nights(ctx, 6, since=5)
    assert "failed" not in json.loads(ctx.store.query("SELECT outlook FROM night_details WHERE forecast_date = ?", (str(day(5).date()),))[0]["outlook"])["periods"]["6"]


def test_a_new_version_serves_only_if_it_would_have_forecast_better():
    days = pd.date_range("2018-01-01", periods=120)
    rng = np.random.default_rng(0)
    rows = pd.DataFrame({"a": rng.normal(size=120), "level": 50.0}, days)
    spec = quantile_model_spec({"name": "ridge", "kind": "quantile_regression", "params": {"alpha": 0.001}, "columns": ["a"], "target_anchor": "level"}, Q)
    gate = {"holdout_days": 14, "margin_percent": 0}

    def asked(y, since=days[60]):
        known = rows.assign(y=y)
        used = make_model(spec).fit(known[:60])
        loss = lambda m, on: float(np.abs(m.predict(known.loc[on])[:, 1] - known.loc[on, "y"]).mean())  # noqa: E731
        return policies.better(gate, used, known, loss, days[-14:], spec=spec, since=since, trees_added=None)
    noise = rng.normal(size=120)
    won, told = asked(50 + 5 * rows["a"] + noise + np.where(np.arange(120) >= 60, 8.0, 0))
    assert won and told["new_loss"] < told["loss_in_use"] and told["holdout_days"] == 14
    worse = 50 + 5 * rows["a"] + noise + np.where((np.arange(120) >= 60) & (np.arange(120) < 106), 60.0, 0)  # what is new is gone again
    assert asked(worse)[0] is False
    assert asked(50 + noise, since=days[110])[0] is None  # it has learned some of the days it would be judged on


def test_a_refused_update_leaves_the_version_in_use_and_says_so(system, monkeypatch):
    monkeypatch.setattr(policies, "better", lambda *a, **k: (False, {"new_loss": 2.0, "loss_in_use": 1.0, "holdout_days": 14, "holdout_from": "2018-06-02", "holdout_until": "2018-06-15"}))
    ctx = system("refused", 20, cadence=15)
    nights(ctx, 20)
    refused = happened(ctx, "update_refused")
    assert refused[0][1] == 15 and refused[0][2]["reason"] == "calendar" and not any(n == 15 for _, n, _ in happened(ctx, "train"))
    from bloodcast.ops import lineage

    told = [d for d in lineage.build(ctx.store) if d["started"] == str(day(15).date())]
    assert [(d["status"], d["outcome"], d["trigger"]) for d in told] == [("kept", "kept v1: the new one did not forecast better", "schedule")] and told[0]["check"]["verdict"] == "failed"
    lanes = ctx.store.get_state()["horizons_in_use"]
    assert all(lane["decisions"][0]["event"] == "update_refused" and lane["version"] == "1" for lane in lanes.values())


def test_a_broken_model_on_trial_ends_its_trial_and_nothing_else(system, monkeypatch):
    ctx = system("trial", 12, horizons=False, cadence=60)
    nights(ctx, 8)
    state = ctx.store.get_state()
    ctx.store.set_state({"challenger": state["champion"] + "9", "challenger_spec": state["champion_spec"], "shadow_start": str(day(7).date()), "shadow_scores": [], "challenger_cal_scores": [], "challenger_cal_alpha": 0.2})
    ctx.store.commit()
    real = ctx.registry.predict

    def predict(version, frame):
        if version == state["champion"] + "9":
            return np.array([[1.0, np.nan, 3.0]])
        return real(version, frame)
    monkeypatch.setattr(ctx.registry, "predict", predict)
    monkeypatch.setattr(policies, "_end_shadow", lambda *a: None)
    nights(ctx, 9, since=8)
    assert [r["role"] for r in ctx.store.query("SELECT role FROM forecasts WHERE target_date = ?", (str(day(8).date()),))] == ["champion"]
    assert happened(ctx, "shadow_abort")[0][2]["reason"] == "no valid forecast" and ctx.store.get_state()["challenger"] is None


def test_a_person_can_put_the_model_of_a_longer_period_back(system):
    from bloodcast.ops import controls

    ctx = system("back", 24, cadence=15, update_gate=None)
    nights(ctx, 17)
    assert ctx.store.get_state()["horizons_in_use"]["week"]["version"] == "2"
    done = controls.rollback(ctx, reason="wrong totals", operator="lan", horizon="week")
    state = ctx.store.get_state()
    assert done["restored"] == "1" and state["horizons_in_use"]["week"]["version"] == "1" and state["horizons_in_use"]["month"]["version"] == "2"
    assert state["automation_paused"]["operator"] == "lan" and state["champion"] == ctx.store.get_state()["champion"]
    nights(ctx, 19, since=17)
    assert json.loads(ctx.store.query("SELECT outlook FROM night_details ORDER BY forecast_date DESC LIMIT 1")[0]["outlook"])["periods"]["3"]["version"] == "1"
    with pytest.raises(ValueError, match="phiên bản trước"):
        controls.rollback(ctx, reason="again", operator="lan", horizon="week")


def test_a_risen_error_makes_another_model_run_beside_the_one_in_use(system, monkeypatch):
    ctx = system("beside", 50, demand(50, busy_from=8), cadence=200, retrain_on_change=None)
    monkeypatch.setattr(starting, "compared", lambda *a: ({"ridge": 1.0, "quantile_regression": 3.0, "lightgbm": 2.0}, None))
    nights(ctx, 50)
    lane = ctx.store.get_state()["horizons_in_use"]["month"]
    told = [d["event"] for d in lane["decisions"]]
    assert told[0] == "comparison" and ("promote" in told or "reject" in told or lane["trial"])
    ended = next((d for d in lane["decisions"] if d["event"] in ("promote", "reject")), None)
    assert ended and ended["periods"] == WATCH["trial_periods"] and (ended["event"] == "promote") == (ended["new_loss"] < ended["loss_in_use"])


@pytest.mark.parametrize(("level", "kind"), [("A", "once"), ("S1", "checked"), ("S2", "adjusted"), ("B", "scheduled"), ("C", "pool")])
def test_one_word_in_the_configuration_says_how_much_is_automatic(system, level, kind):
    ctx = system("level", 20, cadence=15, level=level, kind=None)
    assert ctx.ops["policy"]["kind"] == kind and set(ctx.store.get_state()["starting_models"]) == {"day", "week", "month"}
    nights(ctx, 20)
    lanes, state = ctx.store.get_state()["horizons_in_use"], ctx.store.get_state()
    updates = [d["reason"] for _, _, d in happened(ctx, "train", "update_refused") if d["reason"] != "initial"]
    assert bool(updates) == (level in "BC") and all(bool(lane["decisions"]) == (level in "BC") for lane in lanes.values())
    assert ("change_checks" in state) == (level == "C")
    shown = [x["raw"][::2] == x["shown"][::2] for x in lanes["month"]["issued"]]
    assert all(shown) if level in ("A", "S1") else not all(shown)
    row = ctx.store.query("SELECT lower, served_lower FROM forecasts WHERE role = 'champion' ORDER BY target_date DESC LIMIT 1")[0]
    assert (row["served_lower"] in (None, row["lower"])) == (level in ("A", "S1"))
    assert design_same(ctx)


def design_same(ctx):
    ops = yaml.safe_load(open(ctx.path))
    other = {**ops, "policy": {**ops["policy"], "level": "A" if ops["policy"]["level"] != "A" else "C"}}
    return design.differences(ctx.store.get_state(), ops) == [] and design.differences(ctx.store.get_state(), other) != []


def test_every_level_begins_with_the_same_models(system):
    begun = [system(f"same{level}", 1, level=level, kind=None).store.get_state()["starting_models"] for level in ("A", "S2", "C")]
    assert begun[0] == begun[1] == begun[2]
