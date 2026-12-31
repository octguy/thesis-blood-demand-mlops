"""A choice of memories in `policy.training_window`: every step that trains tries each on days none had learned, and an update changes the
memory only if another was better for longer.
docs/dac-ta-vong-doi.md, 3.6. Synthetic data only."""

import copy
import json

import numpy as np
import pandas as pd
import pytest
from test_config_driven import Q, USED, demand, refuses, system  # noqa: F401
from test_lifecycle import play  # noqa: F401
from test_policies import START, day, empty_mlflow, happened, make, nights  # noqa: F401

from bloodcast.models import make_model, quantile_model_spec
from bloodcast.ops import controls, design, lifecycle, longer, policies, signals, starting
from bloodcast.ops.daily import _train, load_context, training_window
from bloodcast.ops.registry import days_learned

BOTH = ["all", 70]
CHOICE = {"any_of": BOTH, "changes_after": 30}  # three times `periods` of these tests
SPEC = quantile_model_spec({"name": "ridge", "kind": "quantile_regression", "params": {"alpha": 0.001}, "columns": ["a"], "target_anchor": "level"}, Q)
TREES = quantile_model_spec({"name": "lightgbm", "kind": "lightgbm", "params": {"n_estimators": 60, "min_child_samples": 5, "learning_rate": 0.1, "n_jobs": 1, "verbose": -1}, "columns": ["a"], "target_anchor": "level"}, Q)


def table(changes_at=None, n=400):
    """The effect of `a` turns round on day `changes_at`."""
    rng, days = np.random.default_rng(4), pd.date_range("2018-01-01", periods=n)
    rows = pd.DataFrame({"a": rng.normal(size=n), "level": 50.0}, days)
    turned = np.zeros(n, bool) if changes_at is None else np.arange(n) >= changes_at
    return rows.assign(y=50 + np.where(turned, -8, 8) * rows["a"] + rng.normal(size=n))


def learner(rows):
    def learn(before, memory=None):
        known = rows[rows.index < before]
        return known if memory in (None, "all") else known[known.index >= before - pd.Timedelta(days=memory)]
    return learn


def gate(rows, spec=SPEC, trees=None, now="all", after=84, since=330, any_of=("all", 90)):
    used = make_model(spec).fit(learner(rows)(rows.index[since], now))
    memory = {"now": now, "any_of": list(any_of) if after else [now], "after": after}
    return lifecycle.judge({"periods": 28, "new_days": 14}, learner(rows), rows.index[-1] + pd.Timedelta(days=1), 1, used, spec, rows.index[since], trees, Q, memory)


def test_after_a_change_an_update_moves_to_the_short_memory_and_says_what_it_tried():
    won, told = gate(table(changes_at=280))
    assert won and told["chosen"] == {"update": "fitted again", "learns_from": 90}
    seen = {t["learns_from"]: t["loss"] for t in told["memories"]}
    assert list(seen) == ["all", 90] and seen[90] < seen["all"]
    assert [(t["update"], t["learns_from"]) for t in told["tried"]] == [("fitted again", 90)] and told["new_loss"] == told["tried"][0]["loss"] < told["loss_in_use"]


def test_it_moves_back_when_the_long_memory_is_better_again():
    rows = table()
    rows["y"] = 50 + 8 * rows["a"] + np.random.default_rng(0).normal(0, 12, len(rows))  # nothing changes and there is much noise
    _, told = gate(rows, now=90)
    seen = {t["learns_from"]: t["loss"] for t in told["memories"]}
    assert seen["all"] < seen[90] and told["chosen"]["learns_from"] == "all"


def test_the_loss_of_a_memory_is_that_of_three_stretches_each_forecast_by_a_model_fitted_before_it():
    rows = table(changes_at=280)
    _, told = gate(rows)
    for t in told["memories"]:
        parts = []
        for k in range(3):
            block = rows.iloc[400 - 84 + 28 * k:][:28]
            known = rows[: 400 - 84 + 28 * k]
            f = make_model(SPEC).fit(known if t["learns_from"] == "all" else known[-90:]).predict(block)
            parts += lifecycle.loss(block["y"], f, Q).tolist()
        assert len(parts) == 84 and t["loss"] == pytest.approx(np.mean(parts), abs=1e-12)


def test_a_memory_that_was_better_for_28_days_only_is_not_taken():
    rule, rows = {"periods": 28, "new_days": 14}, table()

    class Says:
        """Off by `wrong` on every day."""
        def __init__(self, wrong):
            self.wrong = wrong

        def predict(self, block):
            return np.column_stack([block["y"] + self.wrong + x for x in (-1, 0, 1)])
    T, last = rows.index[-1] + pd.Timedelta(days=1), rows.index[-28]
    off = lambda begins, m: Says({"all": 2.0, 90: 0.0 if begins == last else 4.0}[m])  # noqa: E731
    memory = {"now": "all", "any_of": ["all", 90], "after": 84}
    assert lifecycle.remember(rule, learner(rows), T, off, Q, memory)[0] == "all"
    assert lifecycle.remember(rule, learner(rows), T, off, Q, {**memory, "after": 28})[0] == 90
    same = lambda begins, m: Says(1.0)  # noqa: E731
    assert [lifecycle.remember(rule, learner(rows), T, same, Q, {**memory, "now": now})[0] for now in ("all", 90)] == ["all", 90]  # equal: it stays
    few = rows[-250:]  # 166 days before the first stretch: too few to learn from
    assert lifecycle.remember(rule, learner(few), T, off, Q, {**memory, "after": 84}) == ("all", [])


def test_trees_try_more_trees_and_a_new_fit_with_the_memory_that_was_better():
    won, told = gate(table(changes_at=280), TREES, trees=5)
    assert [(t["update"], t.get("learns_from")) for t in told["tried"]] == [("fine-tuned", None), ("fitted again", 90)]
    assert won and told["chosen"] == {"update": "fitted again", "learns_from": 90}


def test_chosen_once_is_the_system_with_that_one_memory():
    rows = table(changes_at=280)
    for now, spec, trees in (("all", SPEC, None), (90, SPEC, None), ("all", TREES, 5)):
        only = lambda before, memory=None: learner(rows)(before, now)  # noqa: B023, E731
        used = make_model(spec).fit(only(rows.index[330]))
        one = lifecycle.judge({"periods": 28, "new_days": 14}, only, rows.index[-1] + pd.Timedelta(days=1), 1, used, spec, rows.index[330], trees, Q)
        assert gate(rows, spec, trees, now=now, after=None) == one and "chosen" not in one[1]


def test_a_memory_without_a_valid_forecast_is_never_taken(monkeypatch):
    real = lifecycle.make_model

    class Broken:
        def fit(self, rows):
            self.good = real(SPEC).fit(rows) if len(rows) > 90 else None
            return self

        def predict(self, rows):
            return self.good.predict(rows) if self.good else np.full((len(rows), 3), np.nan)
    monkeypatch.setattr(lifecycle, "make_model", lambda spec: Broken())
    _, told = gate(table(changes_at=280))
    assert told["memories"][1] == {"learns_from": 90, "loss": None} and told["chosen"]["learns_from"] == "all"


def test_one_memory_changes_nothing(system):  # noqa: F811
    a, b = system("old", 20, cadence=17), system("same", 20, cadence=17, training_window="all")
    for ctx in (a, b):
        nights(ctx, 20)
    said = [[tuple(r.values()) for r in ctx.store.query("SELECT target_date, lower, forecast, upper FROM forecasts ORDER BY target_date, role")] for ctx in (a, b)]
    assert said[0] == said[1] and "learns_from" not in json.dumps(a.store.get_state()) and not any("tried" in d for _, _, d in happened(a, "train"))


def test_the_first_models_are_chosen_with_their_memory(system):  # noqa: F811
    y = demand(3)
    y[y.index < START - pd.Timedelta(days=130)] += np.where(np.arange((y.index < START - pd.Timedelta(days=130)).sum()) % 2, 40, -40)  # long ago it was wild
    ctx = system("first", 3, y, training_window=CHOICE)
    state = ctx.store.get_state()
    for name, made in state["starting_models"].items():
        assert made["learns_from"] in BOTH
        if made["chosen_by"] == "system":
            tried = {(t["model"], t["learns_from"]): t["loss"] for t in made["tried"]}
            assert set(tried) == {(m, w) for m in USED for w in BOTH} and tried[made["model"], made["learns_from"]] == min(tried.values()) == min(made["scores"].values())
    assert state["starting_models"]["month"] == {"model": "lightgbm", "chosen_by": "configuration", "learns_from": "all"}
    day_ = state["starting_models"]["day"]
    assert state["champion_spec"]["learns_from"] == day_["learns_from"] == happened(ctx, "train")[0][2]["learns_from"]
    assert state["runs"]["1"]["learned_days"] == days_learned(_train(ctx, START, day_["learns_from"]))
    week = state["horizons_in_use"]["week"]
    assert week["learns_from"] == state["starting_models"]["week"]["learns_from"]
    assert week["learned_days"] == days_learned(longer._known(ctx, longer.table(ctx, 3), 3, START, week["learns_from"]))


def begins_with(monkeypatch, model):
    monkeypatch.setattr(starting, "compared", lambda ctx, days, start, back: ({(m, w): 0.0 if (m, w) == (model, "all") else 1.0 for m in USED for w in BOTH}, pd.DatetimeIndex([day(-9), day(-days)])))


def versions_learned_what_they_say(ctx):
    state = ctx.store.get_state()
    for _, _, d in happened(ctx, "train"):
        assert d["learns_from"] in BOTH
    version = state["champion"]
    assert state["runs"][version]["learned_days"] == days_learned(_train(ctx, policies._as_of(ctx, version), state["champion_spec"]["learns_from"]))
    for name, lane in state["horizons_in_use"].items():
        days = ctx.ops["horizons"][name]["days"]
        assert lane["learned_days"] == days_learned(longer._known(ctx, longer.table(ctx, days), days, pd.Timestamp(lane["trained"]), lane["learns_from"]))


@pytest.mark.parametrize("way", [{"update": "fitted again", "learns_from": 70}, {"update": "fitted again", "learns_from": "all"}, {"update": "fine-tuned"}])
def test_the_version_that_comes_into_use_is_made_the_way_that_was_best(play, monkeypatch, way):  # noqa: F811
    begins_with(monkeypatch, "lightgbm")
    ctx = play(30, V=[16], horizons=True, cadence=65, training_window=CHOICE, gate=lambda: (True, {"new_loss": 1.0, "loss_in_use": 2.0, "holdout_days": 10, "chosen": way}))
    made = [d for _, n, d in happened(ctx, "train") if n == 16][0]
    before = happened(ctx, "train")[0][2]["learns_from"]
    assert made["update"] == way["update"] and made["learns_from"] == way.get("learns_from", before) and ("because" in made) == (way["update"] != "fine-tuned")
    versions_learned_what_they_say(ctx)
    lane = ctx.store.get_state()["horizons_in_use"]["week"]
    assert lane["version"] != "1" and lane["how"]["update"] == way["update"] and lane["log"][-1]["learns_from"] == lane["learns_from"]
    assert lane["previous"]["learns_from"] == ctx.store.get_state()["starting_models"]["week"]["learns_from"] == "all"


def test_the_model_that_wins_a_comparison_keeps_the_memory_it_won_with(system, monkeypatch):  # noqa: F811

    monkeypatch.setattr(signals, "misses", lambda issued, version, periods: 9 if len(issued) and (issued.index[-1] - START).days + 1 == 16 else 0)
    monkeypatch.setattr(signals, "look", lambda ctx, T, version, *rest: {"date": str(T.date()), "version": version, "unexplained": [], "strongest": {}, "p": {}, "open": []})
    monkeypatch.setattr(lifecycle, "judge", lambda *a: refuses())
    real, tried = lifecycle.rivals, []

    def rivals(ctx, *rest):
        tried.append(set(found := real(ctx, *rest)))
        return {k: {**v, "losses": np.full_like(v["losses"], 0.0 if k == ("ridge", 70) else 1.0)} for k, v in found.items()}
    monkeypatch.setattr(lifecycle, "rivals", rivals)
    pairs = policies._end_shadow
    monkeypatch.setattr(policies, "_end_shadow", lambda ctx, T, s: (s.shadow_scores.__setitem__(slice(None), [(2.0, 1.0)] * len(s.shadow_scores)), pairs(ctx, T, s)))
    begins_with(monkeypatch, "quantile_regression")
    ctx = system("wins", 40, cadence=65, training_window=CHOICE)
    nights(ctx, 40)
    assert not happened(ctx, "life_cycle_failed") and tried[0] == {(m, w) for m in USED if m != "quantile_regression" for w in BOTH}
    found = happened(ctx, "comparison")[0][2]
    assert len(found["tried"]) == 4 and set(found["scores"]) == set(USED) and found["scores"]["ridge"] == 0.0 and found["decision"] == "propose ridge"
    state = ctx.store.get_state()
    assert happened(ctx, "proposal")[0][2]["learns_from"] == 70 and state["champion_spec"]["name"] == "ridge" and state["champion_spec"]["learns_from"] == 70
    versions_learned_what_they_say(ctx)
    assert any(lane["model"] == "ridge" and lane["learns_from"] == 70 or lane["trial"] or lane["request"] for lane in state["horizons_in_use"].values())
    # A person who goes back gets the version before it, with its own memory.
    controls.rollback(ctx, reason="thử", operator="người trực")
    assert ctx.store.get_state()["champion_spec"] == {**ctx.ops["policy"]["models"]["quantile_regression"], "learns_from": "all"}


def test_the_whole_life_cycle_runs_with_two_memories_and_a_later_night_reads_the_choice(system):  # noqa: F811
    y = demand(45, busy_from=8)
    ctx = system("whole", 45, y, cadence=17, training_window=CHOICE)
    nights(ctx, 25)
    again = load_context(ctx.path)
    again.defer_outcomes, again.data_version = True, ctx.data_version
    nights(again, 45, since=25)
    assert not happened(again, "life_cycle_failed")
    updates = [d for _, _, d in happened(again, "train") if "tried" in d] + [d for _, _, d in happened(again, "update_refused")]
    assert updates and all(d["tried"] and d["chosen"] for d in updates) and any(d["memories"] for d in updates)
    versions_learned_what_they_say(again)


def test_the_first_choice_can_be_kept_for_good(system):  # noqa: F811
    y = demand(45, busy_from=8)
    ctx = system("never", 45, y, cadence=17, training_window={**CHOICE, "changes_after": "never"})
    first = {k: v["learns_from"] for k, v in ctx.store.get_state()["starting_models"].items()}
    nights(ctx, 45)
    assert not happened(ctx, "life_cycle_failed") and len(happened(ctx, "train", "update_refused")) > 1
    state = ctx.store.get_state()
    assert {d["learns_from"] for _, _, d in happened(ctx, "train")} == {first["day"]} and not any("tried" in d or "memories" in d for _, _, d in happened(ctx, "train", "comparison"))
    assert {k: v["learns_from"] for k, v in state["horizons_in_use"].items()} == {k: first[k] for k in ("week", "month")}
    versions_learned_what_they_say(ctx)


def test_what_a_choice_may_say_and_a_history_keeps_it(system):  # noqa: F811
    ctx = system("list", 2, training_window=CHOICE, start=False)
    for wrong in (BOTH, *({"any_of": x, "changes_after": 30} for x in ([], "all", ["all"], ["all", "all"], ["all", 40], ["all", 65], ["all", "365"], [None, 70])),
                  {"any_of": BOTH}, *({"any_of": BOTH, "changes_after": x} for x in (0, 25, True, None, "ever"))):  # 60 days (LEAST here) and the longest period, 6
        ops = copy.deepcopy(ctx.ops)
        ops["policy"]["training_window"] = wrong
        with pytest.raises(ValueError, match="training_window"):
            policies.check(ops)
    assert (training_window(ctx.ops), training_window(ctx.ops, 70), training_window(ctx.ops, "all"), training_window({"policy": {"training_window": {"any_of": [70, 90], "changes_after": 30}}})) == (None, 70, None, 90)
    assert any("all or 70 (changes after: 30)" in d for d in design.differences({"policy": {**ctx.ops["policy"], "training_window": "all"}}, ctx.ops))
