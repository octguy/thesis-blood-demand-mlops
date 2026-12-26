"""The Decisions table and the section "Shadow model" (ops/lineage.py, ops/shadow.py) against the events and forecasts of real
nights on synthetic demand: the pool policy with a refit, an alert that proposes, a lost trial and a comparison without a
better model, and the usual loop with its gate, trials and an operator."""

import json

import numpy as np
import pandas as pd
import pytest
from test_operator_page import OPS, run, sql_of, store  # noqa: F401
from test_policies import LONG, day, empty_mlflow, make, nights  # noqa: F401
from test_run_tags import assert_one_story

from bloodcast.ops import decisions, lineage, shadow
from bloodcast.ops.store import Store


def against_the_decisions(kept, found, records):
    """The section gives the means and the verdict of the decision that was really taken."""
    events = [{**e, "d": json.loads(e["details"])} for e in kept.query("SELECT * FROM model_events ORDER BY rowid")]
    ended = [e for e in events if e["event"] in ("promote", "reject") and "challenger_pinball" in e["d"]]
    by = {r["id"]: r for r in records}
    finished = {t["version"]: t for t in found if not t["running"]}
    assert ended and {e["model_version"] for e in ended} <= set(finished)
    for e in ended:
        t = finished[e["model_version"]]
        np.testing.assert_allclose(t["means"], [e["d"]["challenger_pinball"], e["d"]["champion_pinball"]], rtol=1e-9)
        assert len(t["nights"]) == e["d"]["shadow_days"] and t["would_win"] == (e["event"] == "promote")
        assert by[t["id"]]["status"] == {"promote": "promoted", "reject": "discarded"}[e["event"]] and t["nights"][-1]["running"] == pytest.approx(
            sum(n["pinball_candidate"] - n["pinball_in_service"] for n in t["nights"]))
    return ended


@pytest.mark.parametrize("changed, outcome", [({}, "promote"), ({"margin_percent": 95}, "reject")])
def test_pool(make, changed, outcome):  # noqa: F811
    ctx = make("pool", LONG, **changed)
    nights(ctx, LONG)
    records = lineage.build(ctx.store)
    assert_one_story(ctx, records)
    found = shadow.trials(ctx.store, records)
    assert outcome in {e["event"] for e in against_the_decisions(ctx.store, found, records)}
    table = run(ctx.store.path, sql_of("Decisions"), last="2030-01-01")
    assert list(table["started"]) == [r["started"] for r in records] and "—" not in table.to_numpy()
    kept = table[table["outcome"].str.startswith("kept v")]
    assert len(kept) and set(kept["candidate"]) == {""} and kept["quality check"].str.startswith("none better").all() and kept["why"].str.startswith("alert: ").all()
    assert (table[table["why"] == "schedule"]["shadow trial"] == "not used for a refit").any()


@pytest.mark.parametrize("kind", ["once", "checked", "scheduled"])
def test_policies_without_a_trial(make, kind):  # noqa: F811
    ctx = make(kind, 40)
    nights(ctx, 40)
    records = lineage.build(ctx.store)
    assert_one_story(ctx, records)
    assert shadow.trials(ctx.store, records) == [] and ctx.store.get_state()["shadow_flag"]["text"] == "no · this setup does not use shadow trials"
    assert (len(records) == 1) == (kind != "scheduled")


def test_a_running_trial_says_how_it_stands(make):  # noqa: F811
    ctx, n = make("pool", LONG), 0
    while len(ctx.store.get_state()["shadow_scores"] or []) < 2:
        nights(ctx, n + 1, since=n)
        n += 1
    state, trial = ctx.store.get_state(), shadow.trials(ctx.store)[-1]
    np.testing.assert_allclose(trial["means"], np.mean(state["shadow_scores"], axis=0)[::-1])  # the means kept for the decision
    assert trial["running"] and trial["title"] == f"v{trial['version']} on trial beside v{trial['against']}, night 2 of {state['shadow_days']}"
    said = {p["what"]: p["said"] for p in trial["progress"]}
    assert "if the trial ended today" in said["where it stands"] and "provisional" in said["where it stands"]
    assert state["shadow_flag"]["active"] and lineage.build(ctx.store)[0]["outcome"] == f"on trial, night 2 of {state['shadow_days']}"


def test_the_usual_loop(store, tmp_path):  # noqa: F811
    import shutil
    from types import SimpleNamespace

    copy = shutil.copy(store, tmp_path / "copy.db")
    kept = Store(copy)
    records = lineage.build(kept)
    assert_one_story(SimpleNamespace(store=kept), records)
    against_the_decisions(kept, shadow.trials(kept, records), records)
    assert records[-1]["why"] == "first model" and records[-1]["check"]["text"] == "no version to compare with"
    # What may still come: a check that failed after one that was tried again, a stopped trial, a person.
    served, last = kept.get_state()["champion"], "2019-03-01"
    for event, version, details in (
        ("gate_fail", "candidate", {"reason": "alert:upper_misses", "retry": True, "candidate_pinball": 4.2, "champion_pinball": 4.0, "gate_days": 28, "champion_version": served, "model_kind": "ridge"}),
        ("pause", served, {"reason": "holiday", "operator": "Lan"}), ("value_confirmed", served, {}), ("weather_filled", served, {}),
    ):
        kept.event(last, event, version, **details)
    new = lineage.build(kept)
    assert len(new) == len(records) + 2
    paused, failed = new[0], new[1]
    assert (paused["outcome"], paused["why"], lineage.shown(paused)["candidate"]) == ("automatic changes paused", "manual · Lan · holiday", "")
    shown = lineage.shown(failed)
    assert shown["outcome"] == "discarded at the quality check" and shown["candidate"] == "not registered · ridge" and shown["quality check"] == "failed · +5.0 % · 28 nights before it"
    assert shown["why"].startswith("alert: upper_misses, tried again after the decision of 2019-")
    decisions.store_records(kept)
    kept.close()
    assert run(copy, sql_of("Decisions")).iloc[0]["outcome"] == "automatic changes paused"


def test_the_section_shows_the_trial_of_the_day_viewed(store):  # noqa: F811
    kept = Store(store, readonly=True)
    trials = kept.get_state()["shadow_trials"]
    kept.conn.close()
    title = next(v for v in OPS["templating"]["list"] if v["name"] == "shadow")["query"]
    for t in trials:
        assert run(store, title, last=t["to"]).iloc[0, 0] == t["title"]
        rows = {p["title"]: run(store, p["targets"][0]["rawQueryText"], last=t["to"]) for p in OPS["trial"]}
        assert len(rows["Shadow · nights"]) == len(t["nights"]) == len(rows["Shadow · real demand and both forecasts"])
        assert rows["Shadow · performance on the same nights"]["measure"].is_unique and not pd.isna(rows["Shadow · who"]).any().any()
    first = min(t["from"] for t in trials)
    before = str((pd.Timestamp(first) - pd.Timedelta(days=1)).date())
    assert run(store, OPS["trial"][0]["targets"][0]["rawQueryText"], last=before).empty
