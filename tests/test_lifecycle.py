"""The rules of docs/dac-ta-vong-doi.md, one test per rule. n is 10 here and not 28, and the first version is old enough for the gate on
night 15. The numbers in brackets are those of the acceptance list in that document."""

import itertools
import json

import numpy as np
import pandas as pd
import pytest
from test_config_driven import RULE, demand, passes, refuses, system  # noqa: F401
from test_policies import START, day, empty_mlflow, happened, make, nights  # noqa: F401  (fixtures)

from bloodcast.ops import lifecycle, longer, policies, signals

COUNT = itertools.count()
N, OLD_ENOUGH = RULE["periods"], 15


@pytest.fixture
def play(system, monkeypatch):  # noqa: F811
    """play(until, V=nights with that signal, K=…, gate=…, better=…) -> a history in which only the signals and the scores are given."""
    def run(until, V=(), K=(), gate=refuses, better=False, trial=None, cadence=200, y=None, **more):
        monkeypatch.setattr(signals, "misses", lambda issued, version, periods: 9 if len(issued) and (issued.index[-1] - START).days + 1 in V else 0) if V is not None else None
        monkeypatch.setattr(signals, "look", lambda ctx, T, version, issued, limit, before: {"date": str(T.date()), "version": version, "unexplained": ["weekday"] if (T - START).days in K else [],
                                                                                            "strongest": {"weekday": "monday"}, "p": {}, "open": ["weekday"] if (T - START).days in K else []})
        monkeypatch.setattr(lifecycle, "judge", lambda rule, learn, T, lag, old, spec, since, *rest: gate() if lifecycle.judge_possible(rule, learn, T, lag, since) else (None, {}))
        monkeypatch.setattr(lifecycle, "rivals", lambda ctx, rows, learn, window, lag, back, active, *now: {
            (m, "all"): {"losses": np.full(len(window), 0.0 if better else 99.0), "errors": [1.0] * back} for m in ctx.ops["policy"]["models"] if m != active})
        ctx = system(f"play{next(COUNT)}", until, y, horizons=more.pop("horizons", False), cadence=cadence, **more)
        if trial is not None:  # who wins it
            real = policies._end_shadow
            monkeypatch.setattr(policies, "_end_shadow", lambda ctx, T, s: (s.shadow_scores.__setitem__(slice(None), [(2.0, 1.0 if trial else 2.0)] * len(s.shadow_scores)), real(ctx, T, s)))
        nights(ctx, until)
        assert not happened(ctx, "life_cycle_failed")
        return ctx
    return run


def told(ctx, *names):
    return [(e, n) for e, n, _ in happened(ctx, *names)]


def test_a_signal_updates_first_and_a_refusal_opens_the_comparison_the_same_night(play):  # (1)
    ctx = play(20, V=[16])
    assert told(ctx, "signal", "update_refused", "comparison") == [("signal", 16), ("update_refused", 16), ("comparison", 16)]
    found = happened(ctx, "comparison")[0][2]
    assert (found["opened_by"], found["signals"], found["decision"]) == ("update_refused", ["upper_misses"], "no better model")


def test_what_is_open_before_the_gate_can_judge(play):  # (4)
    young = play(OLD_ENOUGH, V=[12], K=[14])
    assert told(young, "signal", "update_refused", "comparison") == [("comparison", 12)] and happened(young, "comparison")[0][2]["opened_by"] == "cannot_judge"
    assert not told(play(OLD_ENOUGH, K=[14]), "signal", "comparison", "update_refused")
    assert not told(play(N, V=range(N)), "signal", "comparison")  # the first days only tell people
    assert told(play(22, K=[21]), "signal", "comparison") == [("signal", 21), ("comparison", 21)]


def test_a_problem_that_nothing_solves_is_looked_at_again_but_not_every_night(play):  # (3)
    ctx = play(60, V=range(60), K=range(60))
    when = [n for _, n in told(ctx, "comparison")]
    assert when[0] == N and all(b - a >= N for a, b in zip(when, when[1:])) and len(when) >= 4
    second = play(40, V=[16], K=[28])  # another signal after the rest still acts by itself
    assert [d["signals"] for _, _, d in happened(second, "comparison")] == [["upper_misses"], ["weekday"]]
    inside = play(40, V=[23, 24, 31, 32], K=[21, 28])  # V inside the rest of K acts, then both are quiet
    assert [(n, d["signals"]) for _, n, d in happened(inside, "comparison")] == [(21, ["weekday"]), (23, ["upper_misses"])]


def test_an_update_that_passed_is_watched(play):  # (6)
    again = play(30, V=[16, 20], gate=passes)
    assert told(again, "signal", "comparison") == [("signal", 16), ("comparison", 20)] and happened(again, "comparison")[0][2]["opened_by"] == "still_wrong"
    healed = play(30, V=[16], gate=passes)
    assert told(healed, "signal", "comparison") == [("signal", 16)] and healed.store.get_state()["life"]["watch"] is None
    assert [d["reason"] for _, _, d in happened(healed, "train")] == ["initial", "alert:upper_misses"]


def test_an_update_with_a_high_error_after_its_first_days_opens_a_comparison(play, monkeypatch):  # (6)
    monkeypatch.setattr(signals, "high", lambda losses, periods, limit: (True, 9.9))
    ctx = play(30, V=[16], gate=passes)
    assert told(ctx, "comparison") == [("comparison", 16 + N)] and happened(ctx, "comparison")[0][2]["signals"] == ["upper_misses"]


def test_a_signal_on_a_day_of_the_calendar_counts_as_the_signal(play):  # (1)
    ctx = play(20, V=[17], cadence=17)
    assert happened(ctx, "update_refused")[0][2]["reason"] == "alert:upper_misses" and told(ctx, "comparison") == [("comparison", 17)] and len(told(ctx, "update_refused")) == 1


@pytest.mark.parametrize("won", [True, False])
def test_during_a_trial_no_version_learns_and_the_calendar_waits(play, won):  # (5)
    ctx = play(30, V=[12, 15, 16], K=[14, 21], better=True, trial=won, cadence=17, gate=passes)
    begun, ended = 12, 12 + N
    assert told(ctx, "comparison", "proposal") == [("comparison", begun), ("proposal", begun)] and told(ctx, "promote", "reject")[1:] == [("promote" if won else "reject", ended)]
    trained = [(n, d["reason"]) for _, n, d in happened(ctx, "train")]
    # The day of the calendar was night 17. The old version catches up as soon as the trial is over; a new one makes that needless.
    assert trained == [(0, "initial"), (begun, "alert:upper_misses"), *([] if won else [(ended, "calendar")])]


def test_a_tie_changes_nothing(play, monkeypatch):  # (8)
    scores = lifecycle.choose("ridge", np.array([2.0, 2.0]), {("lasso", "all"): {"losses": np.array([1.0, 3.0])}, ("xgboost", "all"): {"losses": np.array([3.0, 3.0])}}, ("ridge", "lasso", "xgboost"))
    assert scores == ({"scores": {"ridge": 2.0, "lasso": 2.0, "xgboost": 3.0}}, ("lasso", "all"), False)
    assert told(play(30, V=[12], better=True, trial=False), "promote", "reject")[1:] == [("reject", 12 + N)]


def test_a_fault_in_the_life_cycle_costs_no_forecast_and_leaves_no_trace_but_its_record(system, monkeypatch):  # noqa: F811  (15)
    monkeypatch.setattr(signals, "misses", lambda issued, version, periods: 9)
    monkeypatch.setattr(lifecycle, "judge", refuses)
    monkeypatch.setattr(lifecycle, "rivals", lambda *a: 1 / 0)
    ctx = system("fault", 18, horizons=False, cadence=200)
    nights(ctx, 12)
    assert told(ctx, "signal", "update_refused", "comparison") == [] and [n for _, n in told(ctx, "life_cycle_failed")] == [10, 11]
    assert happened(ctx, "life_cycle_failed")[0][2]["fault"] == "ZeroDivisionError"
    assert ctx.store.query("SELECT COUNT(*) AS n FROM forecasts WHERE role = 'champion'")[0]["n"] == 12 and ctx.store.get_state()["champion"] == "1"
    from bloodcast.ops import lineage

    assert len(lineage.build(ctx.store)) == 1  # a step that was taken back is no decision


def test_the_longer_periods_hear_the_signal_and_go_their_own_way(play):  # (7)
    ctx = play(45, V=[16], horizons=True)
    for name, days in (("week", 3), ("month", 6)):
        lane = ctx.store.get_state()["horizons_in_use"][name]
        when = [((pd.Timestamp(d["date"]) - START).days, d["event"]) for d in lane["decisions"]]
        can = N + RULE["new_days"] + days - 1  # its first version can be held against another from this age on
        assert when == [(max(16, can), "update_refused"), (max(16, can), "comparison")] and lane["request"] is None
        assert lane["decisions"][1]["opened_by"] == "update_refused" and lane["decisions"][1]["last_day"] == str(day(max(16, can) - 1).date())


def test_a_trial_of_a_longer_period_counts_periods_that_are_over(play):  # (7)
    ctx = play(45, V=[16], horizons=True, better=True, trial=False)
    for name, days, begun in (("week", 3, 17), ("month", 6, 20)):
        lane = ctx.store.get_state()["horizons_in_use"][name]
        ended = next(d for d in lane["decisions"] if d["event"] in ("promote", "reject"))
        assert (pd.Timestamp(ended["date"]) - START).days == begun + N + days - 1 and ended["periods"] == N


def test_a_sudden_rise_is_acted_on_the_night_it_shows(system):  # noqa: F811  (2, 7)
    y = demand(40)
    y[y.index >= day(20)] += 40
    ctx = system("rise", 40, y, cadence=200)
    nights(ctx, 40)
    first = next(n for _, n, d in happened(ctx, "signal", "comparison") if "upper_misses" in d["signals"])
    assert 21 <= first <= 21 + 5 and not happened(ctx, "life_cycle_failed")
    later = y.copy()
    later[later.index >= day(30)] = 5000.0  # what has not come yet changes no decision
    other = system("later", 40, later, cadence=200)
    nights(other, 30)
    said = lambda c: [[{k: v for k, v in d.items()} for d in lane["decisions"] if d["date"] < str(day(30).date())] for lane in c.store.get_state()["horizons_in_use"].values()]  # noqa: E731
    assert said(ctx) == said(other) and any(said(ctx))
    upto = lambda c: [(e, n, {k: v for k, v in d.items() if "seconds" not in k and "dvc" not in k}) for e, n, d in happened(c) if n < 30]  # noqa: E731
    assert json.dumps(upto(ctx), default=str) == json.dumps(upto(other), default=str)


def test_the_error_that_people_are_told_is_high_is_the_one_the_system_acts_on(system):  # noqa: F811
    y = demand(30)
    y[y.index >= day(12)] += np.where(np.arange((y.index >= day(12)).sum()) % 2, 25, -25)
    ctx = system("one", 30, y, horizons=False, cadence=200, rules={"score_ratio_critical": "validation_max"})
    nights(ctx, 30)
    issued, limit = lifecycle.issued_days(ctx, day(30)), ctx.store.get_state()["error_limit"]
    for n in range(N, 30):
        said = {r["rule"] for r in json.loads(ctx.store.query("SELECT incidents FROM incident_history WHERE forecast_date = ?", (str(day(n).date()),))[0]["incidents"])}
        assert ("error_too_high" in said) == (issued["loss"][: day(n - 1)].tail(N).mean() > limit), n


def test_the_longer_models_keep_who_forecast_what(play):
    ctx = play(20, V=[], horizons=True)
    lane = ctx.store.get_state()["horizons_in_use"]["week"]
    assert len(lane["done"]) == 17 and {x["version"] for x in lane["done"]} == {"1"} and longer.DONE >= 2 * 28


def test_a_rival_is_fitted_before_what_it_is_compared_on_and_by_the_calendar_before_that(system):  # noqa: F811  (1)
    ctx = system("rivals", 2, horizons=False, cadence=34)
    rows, asked = ctx.frame, []
    window = pd.date_range(end=day(1), periods=N)

    def learn(before):
        asked.append(before)
        return rows[rows.index < before]
    made = lifecycle.rivals(ctx, rows, learn, window, 1, 21, "ridge")
    assert set(made) == {("quantile_regression", "all"), ("lightgbm", "all")} and {len(m["errors"]) for m in made.values()} == {21} and {len(m["losses"]) for m in made.values()} == {N}
    assert sorted(set(asked)) == [window[0] - pd.Timedelta(days=34), window[0]]


def test_a_new_signal_is_not_lost_with_an_old_request(system):  # noqa: F811  (7)
    ctx = system("request", 2)
    nights(ctx, 2)
    lane = ctx.store.get_state()["horizons_in_use"]["week"] | {"request": {"since": str(day(0).date()), "signals": ["weekday"]}, "in_use_since": str(day(2).date()), "calendar_done": str(day(2).date())}
    heard = longer.hear(lane, ["upper_misses"], day(2))  # the old one was answered by the version that came into use tonight
    assert heard["request"] == {"since": str(day(2).date()), "signals": ["upper_misses"]}
    assert longer.hear(heard, ["weekday"], day(5))["request"] == {"since": str(day(2).date()), "signals": ["upper_misses", "weekday"]}
    assert longer.hear({**heard, "in_use_since": str(day(3).date())}, None, day(3))["request"] is None


@pytest.mark.parametrize("where", ["act", "_issue"])
def test_a_fault_in_a_longer_period_loses_no_request(play, monkeypatch, where):  # (15)
    ctx = play(17, V=[16], horizons=True, y=demand(24))
    assert all(ctx.store.get_state()["horizons_in_use"][k]["request"] for k in ("week", "month"))  # still too new for the gate
    broken = pytest.MonkeyPatch()
    broken.setattr(longer.Period if where == "act" else longer, where, lambda *a, **k: 1 / 0)
    nights(ctx, 18, since=17)
    broken.undo()
    lanes = ctx.store.get_state()["horizons_in_use"]
    assert all(lane["request"] == {"since": str(day(16).date()), "signals": ["upper_misses"]} for lane in lanes.values())
    row = json.loads(ctx.store.query("SELECT outlook FROM night_details ORDER BY forecast_date DESC LIMIT 1")[0]["outlook"])["periods"]
    assert all(("failed" in p) == (where == "_issue") for p in row.values()) and ctx.store.query("SELECT COUNT(*) AS n FROM forecasts")[0]["n"] == 18
    nights(ctx, 20, since=18)
    assert [d["event"] for d in ctx.store.get_state()["horizons_in_use"]["week"]["decisions"] if d["event"] != "life_cycle_failed"] == ["update_refused", "comparison"]


def test_a_request_waits_until_a_comparison_may_follow(play):  # (3, 7)
    ctx = play(45, V=[16, 27], horizons=True)
    for name, days, begun in (("week", 3, 17), ("month", 6, 20)):
        lane = ctx.store.get_state()["horizons_in_use"][name]
        when = [((pd.Timestamp(d["date"]) - START).days, d["event"]) for d in lane["decisions"]]
        assert when == [(n, e) for n in (begun, begun + N) for e in ("update_refused", "comparison")], days


def test_a_longer_period_that_is_still_wrong_is_compared_and_does_not_ring_again(play, monkeypatch):  # (6)
    monkeypatch.setattr(signals, "high", lambda losses, periods, limit: (True, 9.9))
    ctx = play(50, V=[16], gate=passes, horizons=True)
    assert [d["opened_by"] for _, _, d in happened(ctx, "comparison")] == ["still_wrong"]
    for name, days, begun in (("week", 3, 17), ("month", 6, 20)):
        lane = ctx.store.get_state()["horizons_in_use"][name]
        assert [((pd.Timestamp(d["date"]) - START).days, d["event"], d.get("opened_by")) for d in lane["decisions"]] == [
            (begun, "updated", None), (begun + N + days - 1, "comparison", "still_wrong")] and lane["request"] is None


@pytest.mark.parametrize("won", [True, False])
def test_during_a_trial_of_a_longer_period_nothing_learns(play, monkeypatch, won):  # (5)
    monkeypatch.setattr(longer, "_loss", lambda ctx, low, middle, high, real: 1.0)
    real_end = longer.Period.end_trial
    monkeypatch.setattr(longer.Period, "end_trial", lambda self: (self.lane["trial"].update(pairs=[[2.0, 1.0 if won else 2.0]] * N), real_end(self)))
    ctx = play(40, V=[16], horizons=True, better=True, trial=False, cadence=22)
    lane = ctx.store.get_state()["horizons_in_use"]["week"]
    begun, ended = 17, 17 + N + 2
    told_ = [((pd.Timestamp(d["date"]) - START).days, d["event"]) for d in lane["decisions"]]
    # The day of the calendar was night 22: the old version catches up as soon as it can be judged, a new one makes that needless.
    assert told_ == [(begun, "update_refused"), (begun, "comparison"), (ended, "promote" if won else "reject"), *([] if won else [(ended, "update_refused")])]


def test_the_page_says_when_an_open_problem_is_looked_at_again(play):  # (17)
    now = lambda ctx: ctx.store.get_state()["life"]["now"]  # noqa: E731
    from bloodcast.dashboard import _life

    both = now(play(23, V=range(16, 23), K=[14, 21]))  # V rests from its comparison on night 16 until 26, K looks on night 28 and rests 28 nights
    assert both["again"] == str(day(26).date()) and "26" not in _life({"still_open": []}) and "sớm nhất" in _life(both).lower()
    only_k = play(29, V=[23], K=[21, 28])
    assert now(only_k)["still_open"] == ["weekday"] and now(only_k)["again"] == str(day(49).date())
    assert now(play(30, V=[16]))["again"] is None
    running = now(play(14, V=[12], better=True))
    assert running["again"] is None and running["trial"] == {"model": running["trial"]["model"], "since": str(day(12).date()), "nights": 1} and "chạy thử" in _life(running)
    assert "Cảnh báo" in _life({"alert": True}) and "không thấy" in _life({})


def test_the_gate_opens_at_the_ages_that_the_thesis_names():  # (4)
    index = pd.date_range("2018-01-01", periods=400)
    rows, T = pd.DataFrame({"y": 1.0}, index), index[300]
    for lag, age in ((1, 42), (7, 48), (30, 71)):
        can = [a for a in range(1, 120) if lifecycle.judge_possible({"periods": 28, "new_days": 14}, lambda t: rows[rows.index <= t - lag * pd.Timedelta(days=1)], T, lag, T - pd.Timedelta(days=a))]  # noqa: B023
        assert min(can) == age and can == list(range(age, 120))


def test_a_tie_at_the_gate_keeps_the_version_in_use():  # (8)
    class Same:
        def fit(self, rows):
            return self

        def predict(self, rows):
            return np.tile([1.0, 2.0, 3.0], (len(rows), 1))
    rows = pd.DataFrame({"y": 2.0}, pd.date_range("2018-01-01", periods=100))
    was, lifecycle.make_model = lifecycle.make_model, lambda spec: Same()
    try:
        won, told_ = lifecycle.judge({"periods": 10, "new_days": 5}, lambda t: rows[rows.index < t], rows.index[-1], 1, Same(), {}, rows.index[50], None, [0.1, 0.5, 0.9])
    finally:
        lifecycle.make_model = was
    assert won is False and told_["new_loss"] == told_["loss_in_use"]


def test_the_levels_agree_where_they_have_to(system):  # noqa: F811  (10)
    y, made = demand(30), {}
    y[y.index >= day(20)] += 40
    for level in ("S1", "S2", "B", "C"):
        ctx = system(level, 30, y, level=level, kind=None, cadence=17)
        nights(ctx, 30)
        rows = pd.DataFrame(ctx.store.query("SELECT target_date, lower, forecast, upper, served_upper FROM forecasts WHERE role = 'champion' ORDER BY target_date")).set_index("target_date")
        made[level] = rows, ctx.store.get_state()["horizons_in_use"], [n for _, n, _ in happened(ctx, "signal", "comparison")]
    raw = ["lower", "forecast", "upper"]
    pd.testing.assert_frame_equal(made["S1"][0][raw], made["S2"][0][raw])
    for name in ("week", "month"):
        assert [x["raw"] for x in made["S1"][1][name]["done"]] == [x["raw"] for x in made["S2"][1][name]["done"]]
    first = min(made["C"][2])
    assert first < 30 and not made["B"][2]
    pd.testing.assert_frame_equal(made["B"][0].iloc[:first], made["C"][0].iloc[:first])
    for name in ("week", "month"):
        early = lambda level: [x for x in made[level][1][name]["done"] if x["first"] < str(day(first).date())]  # noqa: B023, E731
        assert early("B") == early("C")


def test_after_a_rollback_nothing_is_watched_and_nothing_changes_by_itself(play):  # (19)
    from bloodcast.ops import controls

    ctx = play(20, V=[16], gate=passes, y=demand(26))
    assert ctx.store.get_state()["life"]["watch"]["version"] == "2"
    controls.rollback(ctx, reason="wrong", operator="lan")
    state = ctx.store.get_state()
    assert state["champion"] == "1" and state["life"]["watch"] is None and state["life"]["version"] == "1"
    before = len(happened(ctx))
    nights(ctx, 24, since=20)
    assert len(happened(ctx)) == before and ctx.store.get_state()["champion"] == "1"


def test_what_a_live_system_issues_too_late_is_no_evidence(play):
    ctx = play(20, V=[])
    assert len(lifecycle.issued_days(ctx, day(20))) == 20
    ctx.store.set_state({"run_mode": "live"})  # these nights of 2018 were all made today
    assert len(lifecycle.issued_days(ctx, day(20))) == 0


def test_a_warm_up_with_too_few_periods_is_refused():
    assert lifecycle.limit(pd.Series([1.0, 3.0, 5.0]), 2) == 4.0
    with pytest.raises(ValueError, match="warm-up"):
        lifecycle.limit(pd.Series([1.0, np.nan, 5.0]), 2)


def test_a_corrected_day_changes_the_signals_and_makes_trees_learn_again(play, monkeypatch):  # (20)
    from bloodcast.models import TREE_KINDS

    ctx = play(16, V=[], y=demand(26), starting_model="lightgbm", starting_days=None)
    before, issued = lifecycle.issued_days(ctx, day(16)), ctx.store.query("SELECT * FROM forecasts ORDER BY target_date, role")
    ctx.total[day(12)] += 60  # what a person corrected: the night reads it from the received file
    ctx.frame = ctx.frame.assign(y=ctx.total.reindex(ctx.frame.index))
    after = lifecycle.issued_days(ctx, day(16))
    assert ctx.store.query("SELECT * FROM forecasts ORDER BY target_date, role") == issued  # what was said stays as it was
    assert after.loc[day(12), "loss"] > before.loc[day(12), "loss"] and after["y"].drop(day(12)).equals(before["y"].drop(day(12)))
    assert ctx.ops["policy"]["models"]["lightgbm"]["kind"] in TREE_KINDS
    asked = []
    monkeypatch.setattr(lifecycle, "judge", lambda rule, learn, T, lag, old, spec, since, trees, levels, memory: asked.append(trees) or (False, {"why": "asked"}))
    s = policies.InUse(ctx.store.get_state()["champion"], ctx.ops["policy"]["models"]["lightgbm"], START, None, None, None, [], {})
    lifecycle.Tomorrow(ctx, day(16), s, 0.2).update("calendar")  # the wrong day was not learned yet: the trees may stay
    ctx.total[day(-5)] += 60
    ctx.frame = ctx.frame.assign(y=ctx.total.reindex(ctx.frame.index))
    lifecycle.Tomorrow(ctx, day(16), s, 0.2).update("calendar")  # now a day that they did learn
    assert asked == [3, None]


@pytest.mark.parametrize("where", ["_adopt", "event"])
def test_a_night_killed_while_a_model_is_replaced_gives_the_same_when_it_runs_again(play, monkeypatch, where):  # (21)
    whole = play(24, V=[12], better=True, trial=True)

    class Killed(BaseException):
        """The process is gone: nothing may catch this."""
    cut = play(22, V=[12], better=True, trial=True, y=demand(24))
    real, broken = getattr(policies if where == "_adopt" else type(cut.store), where), []

    def dies(*args, **details):
        out = real(*args, **details)
        if where == "_adopt" or "promote" in args:
            broken.append(1)
            raise Killed
        return out
    with monkeypatch.context() as during:
        during.setattr(policies if where == "_adopt" else type(cut.store), where, dies)
        with pytest.raises(Killed):
            nights(cut, 23, since=22)
    assert broken and cut.store.get_state()["champion"] == "1"  # nothing of that night is kept
    nights(cut, 24, since=22)
    said = lambda c: [[(r["target_date"], r["role"], round(r["forecast"], 9), round(r["served_upper"], 9)) for r in c.store.query("SELECT * FROM forecasts ORDER BY target_date, role")], told(c)]  # noqa: E731
    assert said(cut) == said(whole) and [e for e, _ in told(cut, "promote")].count("promote") == 2  # the first model and this one


def test_one_line_tells_why_a_model_was_replaced_with_both_scores_and_days(play):  # (18)
    from bloodcast.ops import lineage

    ctx = play(24, V=[12], better=True, trial=True)
    found = next(d for d in lineage.build(ctx.store) if d["first"] == "comparison")
    line = lineage.shown(found)
    assert "nights above" in line["why"].lower() or "upper" in line["why"].lower() or "above" in line["why"].lower(), line["why"]
    assert "too new" in line["why"] and "models compared" in line["quality check"] and "(in service)" in line["quality check"]
    assert "10 of 10 nights" in line["shadow trial"] and line["outcome"] == f"promoted on {day(22).date()}" and str(day(22).date()) in line["in service"]
