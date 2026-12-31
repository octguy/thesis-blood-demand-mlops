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
from bloodcast.ops import design, lifecycle, longer, policies, starting
from bloodcast.ops.daily import _train, bootstrap, load_context

Q = [0.1, 0.5, 0.9]
USED = {k: MODELS[k] for k in ("ridge", "quantile_regression", "lightgbm")}
RULE = {"periods": 10, "new_days": 5, "signals": {"every_days": 7, "rest_days": 10, "depends": {"window_days": 28, "p": 0.02, "rest_days": 28}}}  # periods: WINDOW of test_policies
NEW = {"starting_model": "auto", "starting_days": 60, "training_window": "all", "update": {"linear": "refit", "trees": "fine-tune", "trees_added": 3}, "life_cycle": RULE}
NUMBERS = ("comparison_days", "recheck_days", "shadow_days", "margin_percent")  # follow from `periods`


def demand(until, *, busy_from=None, seed=1):
    """A steady level with a weekly pattern. From night `busy_from` on, Mondays and Tuesdays are busier and weekends quieter."""
    days = pd.date_range(FIRST, day(until))
    weekly = np.array([4, 0, 2, -2, 0, -3, -1])[days.day_of_week]
    extra = np.array([14, 14, 0, 0, 0, -14, -14])[days.day_of_week] * (0 if busy_from is None else (days >= day(busy_from)))
    return pd.Series(np.round(70 + weekly + extra + np.random.default_rng(seed).normal(0, 3, len(days))), days)


@pytest.fixture
def system(make, monkeypatch):  # noqa: F811
    monkeypatch.setattr(starting, "LEAST", 60)  # these histories are short

    def run(name, until, y=None, horizons=True, start=True, cadence=60, misses=5, rules=None, **more):
        path = make.config("pool", until, name=name, y=demand(until) if y is None else y, models=copy.deepcopy(USED), cadence_days=cadence)
        ops = yaml.safe_load(open(path))
        del ops["model"]
        ops["monitoring"]["rules"]["upper_misses"] = misses
        ops["monitoring"]["rules"] |= rules or {}
        ops["initial_validation"]["refit_every_days"] = cadence
        ops["policy"] |= {**copy.deepcopy(NEW), **more}
        ops["policy"]["models"]["lightgbm"]["params"]["min_child_samples"] = 2
        ops["policy"] = {k: v for k, v in ops["policy"].items() if v is not None and k not in NUMBERS}
        if ops["policy"].get("kind") == "scheduled":
            ops["policy"]["life_cycle"] = {k: v for k, v in RULE.items() if k != "signals"}
        if horizons:
            ops["horizons"] = {"week": {"days": 3, "model": "auto"}, "month": {"days": 6, "model": "lightgbm"}}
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
    assert set(new.pop("horizons")) == {"week", "month"}
    gone = {k: old["policy"].pop(k) for k in ("refit_gate", *NUMBERS)}  # the gate of the life cycle and its one number stand in their place
    rule = new["policy"]["life_cycle"]
    assert {gone[k] for k in NUMBERS[:3]} == {rule["periods"]} and gone["margin_percent"] == 0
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


def passes(*a, **k):
    return True, {"new_loss": 1.0, "loss_in_use": 2.0, "holdout_days": 10, "holdout_from": "2018-06-02", "holdout_until": "2018-06-11"}


def refuses(*a, **k):
    return False, {"new_loss": 2.0, "loss_in_use": 1.0, "holdout_days": 10, "holdout_from": "2018-06-02", "holdout_until": "2018-06-11"}


def test_the_models_for_longer_periods_go_on_after_a_restart_and_have_their_own_versions(system, monkeypatch):
    ctx = system("restart", 20, cadence=17)
    monkeypatch.setattr(lifecycle, "judge", passes)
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
    for key, value, said in (("training_window", 70, "learns from"), ("life_cycle", {**RULE, "new_days": 6}, "by other rules"), ("update", {"linear": "refit", "trees": "refit"}, "fine-tunes")):
        assert any(said in d for d in design.differences(state, {**ops, "policy": {**ops["policy"], key: value}}))
    assert any("longer periods" in d for d in design.differences(state, {k: v for k, v in ops.items() if k != "horizons"}))
    won = {**state, "horizons_in_use": {k: {**v, "model": "ridge"} for k, v in state["horizons_in_use"].items()}}
    assert design.differences(won, ops) == []  # another model won its trial: still the same design, also for the one that was named
    longer_month = {**ops["horizons"], "month": {"days": 7, "model": "lightgbm"}}
    assert any("longer periods" in d for d in design.differences(state, {**ops, "horizons": longer_month}))


def test_no_number_of_the_life_cycle_is_guessed():
    asked = lambda rule, window=10, warm=40, longest=6: lifecycle.check({"kind": "pool", "life_cycle": rule}, {"window_days": window}, warm, longest)  # noqa: E731
    asked(copy.deepcopy(RULE))
    act = RULE["signals"]
    for wrong in ({}, {**RULE, "periods": 0}, {**RULE, "signals": {**act, "depends": {"window_days": 28, "p": 0.02}}}, {**RULE, "signals": {**act, "depends": {**act["depends"], "window_days": 30}}}, {**RULE, "more": 1}, {k: v for k, v in RULE.items() if k != "signals"}):
        with pytest.raises(ValueError, match="life_cycle"):
            asked(wrong)
    for more in ({"window": 11}, {"warm": 14}):  # people and the system look at the same days; what is high has to be measured
        with pytest.raises(ValueError, match="life_cycle"):
            asked(RULE, **more)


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

    def asked(y, since=60, lag=1, tonight=120):
        known, T = rows.assign(y=y), days[0] + pd.Timedelta(days=tonight)
        used = make_model(spec).fit(known[: since - lag + 1])
        return lifecycle.judge({"periods": 14, "new_days": 14}, lambda t: known[known.index <= t - lag * pd.Timedelta(days=1)], T, lag, used, spec, days[since], None, Q)
    noise = rng.normal(size=120)
    better = 50 + 5 * rows["a"] + noise + np.where(np.arange(120) >= 60, 8.0, 0)
    won, told = asked(better)
    assert won and told["new_loss"] < told["loss_in_use"] and told["holdout_days"] == 14
    worse = 50 + 5 * rows["a"] + noise + np.where((np.arange(120) >= 60) & (np.arange(120) < 106), 60.0, 0)  # what is new is gone again
    assert asked(worse)[0] is False
    # 14 periods to judge on, 14 new days, and the days until the last period is over: one day younger and nobody can say.
    for lag, age in ((1, 28), (7, 34), (30, 57)):
        assert asked(better, 120 - age, lag)[0] is not None and asked(better, 120 - age + 1, lag)[0] is None


def test_an_update_by_the_calendar_that_is_refused_keeps_the_version_and_opens_nothing(system, monkeypatch):
    monkeypatch.setattr(lifecycle, "judge", refuses)
    ctx = system("refused", 20, cadence=17)
    nights(ctx, 20)
    refused = happened(ctx, "update_refused")
    assert [(n, d["reason"]) for _, n, d in refused] == [(17, "calendar")] and not any(n == 17 for _, n, _ in happened(ctx, "train")) and not happened(ctx, "comparison")
    from bloodcast.ops import lineage

    told = [d for d in lineage.build(ctx.store) if d["started"] == str(day(17).date())]
    assert [(d["status"], d["outcome"], d["trigger"]) for d in told] == [("kept", "kept v1: the new one did not forecast better", "schedule")] and told[0]["check"]["verdict"] == "failed"
    lanes = ctx.store.get_state()["horizons_in_use"]
    assert all([d["event"] for d in lane["decisions"]] == ["update_refused"] and lane["version"] == "1" for lane in lanes.values())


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


def test_a_person_can_put_the_model_of_a_longer_period_back(system, monkeypatch):
    from bloodcast.ops import controls

    monkeypatch.setattr(lifecycle, "judge", passes)
    ctx = system("back", 24, cadence=17)
    nights(ctx, 19)
    assert ctx.store.get_state()["horizons_in_use"]["week"]["version"] == "2"
    done = controls.rollback(ctx, reason="wrong totals", operator="lan", horizon="week")
    state = ctx.store.get_state()
    assert done["restored"] == "1" and state["horizons_in_use"]["week"]["version"] == "1" and state["horizons_in_use"]["month"]["version"] == "2"
    assert state["automation_paused"]["operator"] == "lan" and state["champion"] == ctx.store.get_state()["champion"]
    nights(ctx, 21, since=19)
    assert json.loads(ctx.store.query("SELECT outlook FROM night_details ORDER BY forecast_date DESC LIMIT 1")[0]["outlook"])["periods"]["3"]["version"] == "1"
    with pytest.raises(ValueError, match="phiên bản trước"):
        controls.rollback(ctx, reason="again", operator="lan", horizon="week")


@pytest.mark.parametrize(("level", "kind"), [("A", "once"), ("S1", "checked"), ("S2", "adjusted"), ("B", "scheduled"), ("C", "pool")])
def test_one_word_in_the_configuration_says_how_much_is_automatic(system, level, kind):
    ctx = system("level", 22, cadence=17, level=level, kind=None)
    assert ctx.ops["policy"]["kind"] == kind and set(ctx.store.get_state()["starting_models"]) == {"day", "week", "month"}
    nights(ctx, 22)
    lanes, state = ctx.store.get_state()["horizons_in_use"], ctx.store.get_state()
    updates = [d["reason"] for _, _, d in happened(ctx, "train", "update_refused") if d["reason"] != "initial"]
    assert bool(updates) == (level in "BC") and all(bool(lane["decisions"]) == (level in "BC") for lane in lanes.values())
    assert ("life" in state) == (level in "BC") and bool((state.get("life") or {}).get("looks")) == (level == "C") and not happened(ctx, "life_cycle_failed")
    shown = [x["raw"][::2] == x["shown"] for x in lanes["month"]["issued"]]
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


def test_the_records_say_what_this_design_does(system):
    from bloodcast.ops import notes, records

    for level, has, lacks in (("C", ("cập nhật trước", "so ba mô hình"), "ngày vượt mức cao thì so"), ("B", ("bản mới chỉ được dùng nếu",), "so ba"), ("S2", ("không bao giờ",), "cập nhật mỗi")):
        ctx = system(f"says{level}", 1, level=level, kind=None, horizons=False)
        said = records.changes_when(ctx.ops)
        assert all(h in said for h in has) and lacks not in said, said
        assert "do hệ thống tự chọn" in records.chosen_because(ctx.ops) and "2018" not in records.chosen_because(ctx.ops)
        told = notes.build(ctx.store.get_state())
        assert ("asks for an update first" in told["misses"]) == (level == "C") and "comparison of all models" not in told["misses"]
