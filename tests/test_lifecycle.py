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
        monkeypatch.setattr(lifecycle, "rivals", lambda ctx, rows, learn, window, lag, back, active: {
            m: {"losses": np.full(len(window), 0.0 if better else 99.0), "errors": [1.0] * back} for m in ctx.ops["policy"]["models"] if m != active})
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
    assert ctx.store.get_state()["life"]["again"] == str(day(16 + RULE["signals"]["rest_days"]).date())  # (17)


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
    second = play(40, V=[16], K=[28])  # another signal soon after the first one still acts by itself
    assert [d["signals"] for _, _, d in happened(second, "comparison")] == [["upper_misses"], ["weekday"]]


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
    scores = lifecycle.choose("ridge", np.array([2.0, 2.0]), {"lasso": {"losses": np.array([1.0, 3.0])}, "xgboost": {"losses": np.array([3.0, 3.0])}})
    assert scores == ({"ridge": 2.0, "lasso": 2.0, "xgboost": 3.0}, "lasso", False)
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
