"""The Decisions table and the section "Shadow model" (ops/lineage.py, ops/shadow.py) against the events and forecasts of real
nights on synthetic demand: the pool policy with a refit, an alert that proposes, a lost trial and a comparison without a
better model, and the usual loop with its gate, trials and an operator."""

import json
import re

import numpy as np
import pandas as pd
import pytest
from test_operator_page import GRAFANA, OPS, edited, run, sql_of, store  # noqa: F401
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
    assert not table["quality check"].str.contains("too few for an interval").any()
    kept = table[table["outcome"].str.startswith("kept v")]
    assert len(kept) and set(kept["candidate"]) == {"none"} and kept["quality check"].str.startswith("none better").all() and kept["why"].str.startswith("alert: ").all()
    assert (table[table["why"] == "schedule"]["shadow trial"] == "not used for a refit").any()


def test_a_refused_refit_of_a_candidate_leaves_its_trial_with_the_version_that_forecast(make):  # noqa: F811
    ctx = make("pool", LONG, refit_gate={"window_days": 4, "tolerance": 0.0})  # no refit is close enough
    nights(ctx, LONG)
    records, events = lineage.build(ctx.store), ctx.store.query("SELECT event, model_version, details FROM model_events ORDER BY rowid")
    assert_one_story(ctx, records)
    refused = {e["model_version"]: json.loads(e["details"]) for e in events if e["event"] == "refit_blocked"}
    assert any("challenger" in d["role"] for d in refused.values())
    by_version = {v: r for r in records for v in r["versions"]}
    for version, d in refused.items():
        assert by_version[version]["versions"] == [version] and by_version[version]["compared_with"] == d["kept"]
        assert by_version[version]["outcome"] == "discarded at the quality check" and not by_version[version]["service"]
    ended = [e["model_version"] for e in events if e["event"] in ("promote", "reject") and "shadow_days" in json.loads(e["details"])]
    assert ended and all(by_version[v]["versions"] == [v] and by_version[v]["check"]["verdict"] == "passed" for v in ended)


def test_the_first_model_replaces_nothing_on_the_charts(make, monkeypatch):  # noqa: F811
    monkeypatch.syspath_prepend(str(GRAFANA))
    import generate_operations  # noqa: PLC0415

    ctx = make("pool", LONG)
    nights(ctx, LONG)
    text = run(ctx.store.path, generate_operations.one_line(generate_operations.SWITCHES), last="2030-01-01")["text"]
    assert len(text) and not text.str.contains("first model|no version|none").any() and text.str.match(r"v\d+ goes into service, replaces v\d+ \(").all()


@pytest.mark.parametrize("kind", ["once", "checked", "scheduled"])
def test_policies_without_a_trial(make, kind):  # noqa: F811
    ctx = make(kind, 40)
    nights(ctx, 40)
    records = lineage.build(ctx.store)
    assert_one_story(ctx, records)
    assert shadow.trials(ctx.store, records) == [] and ctx.store.get_state()["shadow_flag"]["text"] == "no · this system does not use shadow trials"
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
    assert records[-1]["why"] == "first model" and records[-1]["check"]["text"].startswith("no version to compare with · pinball ")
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
    assert (paused["outcome"], paused["why"], lineage.shown(paused)["candidate"]) == ("automatic changes paused", "manual · Lan · holiday", "none")
    shown = lineage.shown(failed)
    assert shown["outcome"] == "discarded at the quality check" and shown["candidate"] == "not registered · Ridge" and shown["quality check"] == "failed, limit +50 % · +5.0 % · 28 nights before it"
    assert shown["why"].startswith("alert: demand often above the range, tried again after the decision of 2019-")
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
        assert len(rows["Shadow · nights (${note_unit})"]) == len(t["nights"])
        assert len(rows["Shadow · demand and both forecasts${shadow_none}"]) == len(t["axis"]) >= len(t["nights"])  # every planned night
        assert rows["Shadow · performance on the same nights (${note_unit})"]["measure"].is_unique and not pd.isna(rows["Shadow · who"]).any().any()
        if t["nights"]:
            assert rows["Shadow · nights (${note_unit})"]["day"].is_monotonic_decreasing
            scores = rows["Shadow · performance on the same nights (${note_unit})"].set_index("measure")
            if scores.loc["nights inside the range", "difference"] != "0":
                assert scores.loc[scores.index.str.startswith("average width"), "better"].item() == "not comparable"
    assert all(v["skipUrlSync"] for v in OPS["templating"]["list"])
    day = str((pd.Timestamp(trials[0]["to"]) + pd.Timedelta(days=1)).date())
    if day < trials[1]["from"]:
        assert run(store, title, first=day, last=day).iloc[0, 0] == "No trial in this range"
    first = min(t["from"] for t in trials)
    before = str((pd.Timestamp(first) - pd.Timedelta(days=1)).date())
    none = next(v for v in OPS["templating"]["list"] if v["name"] == "shadow_none")["query"]
    assert run(store, none, last=trials[-1]["to"]).iloc[0, 0] == "" and run(store, none, last=before).iloc[0, 0] == " · No trial in this range"
    for p in OPS["trial"]:  # a table says in its first cell why it is empty, and has nothing in the others
        said = run(store, p["targets"][0]["rawQueryText"], last=before)
        assert said.empty if p["type"] != "table" else said.iloc[0, 0] == "No trial in this range" and said.iloc[0, 1:].isna().all() and len(said) == 1


@pytest.mark.parametrize("flag, says", [("no · this system does not use shadow trials", "This system does not use shadow trials"), ("no · this setup does not use shadow trials", "This system does not use shadow trials"),
                                        ("no · no candidate has been on trial yet", "No candidate has been on trial yet")])
def test_a_system_without_trials_says_so_in_every_panel(store, tmp_path, flag, says):  # noqa: F811
    db = edited(store, tmp_path, shadow_trials=[], shadow_flag={"active": False, "text": flag})
    for p in OPS["trial"]:
        said = run(db, p["targets"][0]["rawQueryText"])
        assert (said.iloc[0, 0] == says) if p["type"] == "table" else (said.empty and p["title"].endswith("${shadow_none}"))


def test_what_a_model_learned_is_one_number_a_row():
    inputs = [f"input_{n}" for n in range(21)]
    ridge = {"alpha": 300.0, "intercept": -0.4, "coefficients": dict.fromkeys(inputs, 0.012345), "added": {"10 %": -16.8, "50 %": 0.5, "90 %": 17.3}, "anchor": "level_90"}
    state = lambda mine, theirs: {"champion": "1", "runs": {"1": {"learned": theirs}, "2": {"learned": mine}}}  # noqa: E731
    rows = lambda *sides: [r for r in shadow._side_by_side(state(*sides), {"kind": "x"}, "2", "1", {}) if r["what"].startswith("learned")]  # noqa: E731
    both = rows(ridge, {**ridge, "alpha": 10.0, "coefficients": {"input_0": 0.5}})
    assert len(both) == 3 + 21 + 3 and all(len(r[side]) < 25 for r in both for side in ("candidate", "in service"))
    assert both[1] == {"what": "learned · alpha", "candidate": "300", "in service": "10", "differs": "yes"} and both[4]["in service"] == "not an input"
    tree = rows(None, ridge)  # HistGBDT, LightGBM, XGBoost keep no such numbers
    assert len(tree) == 27 and {r["candidate"] for r in tree} == {shadow.NO_NUMBERS}
    assert rows(None, None) == [{"what": "learned", "candidate": shadow.NO_NUMBERS, "in service": shadow.NO_NUMBERS, "differs": "not compared"}]


def test_a_difference_is_only_called_clear_when_enough_nights_say_so():
    from bloodcast.ops import baseline

    days, rng = pd.date_range("2019-01-01", periods=60), np.random.default_rng(0)
    noise = rng.normal(0, 0.2, 60)
    active = np.full(60, 5.0)
    assert baseline.certainty(days, active - 1 + noise, active)["verdict"] == "clearly better" and baseline.certainty(days, active + 1 + noise, active)["verdict"] == "clearly worse"
    same = baseline.certainty(days, active + noise, active)
    assert same["verdict"] == "not certain" and same["low"] < 0 < same["high"]
    assert re.fullmatch(r"95 % interval −\d\.\d % to \+\d\.\d %: not certain", baseline.said(same, 5.0))  # in percent, as the difference beside it
    few = baseline.certainty(days[:14], (active - 1)[:14], active[:14])
    assert few["low"] is None and baseline.said(few, 5.0) == "14 nights are too few for an interval: not certain"


def test_the_simple_average_uses_only_the_days_before():
    from bloodcast.ops import baseline

    days = pd.date_range("2018-01-01", periods=60)
    total = pd.Series(np.arange(60, dtype=float), index=days)
    made = baseline.forecasts(total, {days[20]}, [days[40]], [0.1, 0.5, 0.9])
    assert made.iloc[0].tolist() == [pytest.approx(40.0)] * 3  # the mean of 33 to 39, plus the error of 4 it always made
    total.iloc[40:] = 999
    pd.testing.assert_frame_equal(made, baseline.forecasts(total, {days[20]}, [days[40]], [0.1, 0.5, 0.9]))


def test_every_decision_and_night_has_the_simple_average_beside_it(store):  # noqa: F811
    kept = Store(store, readonly=True)
    records, trials = decisions.records_of(kept)
    nights = kept.query("SELECT forecast_date, baseline FROM night_details")
    kept.conn.close()
    assert all(json.loads(n["baseline"]) for n in nights)
    for r in records:
        assert "7-day average" in r["check"]["text"] and r["check"]["average"] is not None
        if "nights" in r["trial"]:
            assert "too few for an interval" in r["trial"]["text"] and "7-day average" in r["trial"]["text"]
    assert all(row["7-day average"] != "not compared" for t in trials for row in t["performance"][:-1])


def test_what_a_linear_model_learned_gives_back_its_forecast():
    from bloodcast.models import make_model
    from bloodcast.ops import registry

    rng, days = np.random.default_rng(1), pd.date_range("2018-01-01", periods=300)
    train = pd.DataFrame({"a": rng.normal(50, 9, 300), "b": rng.integers(0, 2, 300).astype(float)}, index=days)
    train["y"] = 20 + 0.5 * train["a"] - 3 * train["b"] + rng.normal(0, 1, 300)
    spec = {"kind": "ridge_resq", "name": "ridge_resq", "quantiles": [0.1, 0.5, 0.9], "columns": ["a", "b"], "params": {"cv_splits": 3, "n_alphas": 5, "alpha_min": 0.01, "alpha_max": 10.0}, "lookback_days": 200}
    model = make_model(spec)
    model.fit(train)
    known = registry.learned(model)
    by_hand = known["intercept"] + sum(known["coefficients"][c] * train[c] for c in ("a", "b"))
    np.testing.assert_allclose(model.predict(train)[:, 1], by_hand + known["added"]["50 %"], rtol=1e-9)
    assert " · a 0.49" in registry.in_words(known) and "(was" in registry.in_words(known, {**known, "alpha": 99.0})
    assert "," in registry.in_words(known, vietnamese=True) and "." not in registry.in_words(known, vietnamese=True)


# --- what is announced for the next nights is what then happens ---------------------------------------------------------------
ABOVE = "demand often above the range"


def announced(ctx, kind):
    """(next refit, next comparison or None) as the tile and the table of alerts show them after a night, on both databases."""
    said = run(ctx.store.path, sql_of("Next step")).iloc[0, 0]
    refit = re.search(r"^refit (\S+)", said).group(1)
    comparison = re.search(r"(?:comparison |above the range, from )(\S+)", said)
    alerts = run(ctx.store.path, sql_of("Forecast quality alerts (not job failures)"), last="2030-01-01").set_index("alert")["action"]
    assert not alerts.astype(str).str.contains("Retrain").any()  # neither policy retrains because of an alert
    if kind == "pool" and ABOVE in alerts:
        blocked = ctx.store.get_state()["challenger"]
        assert alerts[ABOVE] == ("Blocked: shadow" if blocked else f"Compare models {comparison.group(1)}")
    return refit, comparison and comparison.group(1), "are compared only after" in said


@pytest.mark.parametrize("kind, refuse", [("scheduled", False), ("scheduled", True), ("pool", False), ("pool", True)])
def test_the_next_dates_shown_are_the_ones_the_policy_keeps(make, monkeypatch, kind, refuse):  # noqa: F811
    """Night by night: before any comparison, after one, inside a trial, and after a refit that was refused."""
    from bloodcast.ops import policies

    ctx, seen = make(kind, LONG), []
    if refuse:
        ctx.ops["policy"]["refit_gate"] = {"window_days": 4, "tolerance": 0.0}
        monkeypatch.setattr(policies, "_blocked", lambda *_: True)
    for n in range(LONG):
        nights(ctx, n + 1, since=n)
        seen.append((str(day(n).date()), *announced(ctx, kind)))
    events = [(e["date"], e["event"], json.loads(e["details"])) for e in ctx.store.query("SELECT * FROM model_events ORDER BY rowid")]
    refits = sorted({d for d, e, x in events if e == "train" and x["reason"] == "calendar"})
    compared = [d for d, e, _ in events if e == "comparison"]
    assert len(refits) >= 2 and (not refuse or any(e == "refit_blocked" for _, e, _ in events))
    for tonight, refit, *_ in seen:  # what is shown after each night is the next refit that really came
        assert refit == next((d for d in refits if d > tonight), refit) and refit > tonight
    if kind == "scheduled":
        return
    assert len(compared) >= 2
    for (tonight, _, first, waiting), later in zip(seen, seen[1:]):
        if first is None:
            continue
        assert first > tonight and not [d for d in compared if tonight < d < first]  # never earlier than announced
        if first == later[0] and not waiting:  # announced for the next night, with the alert open
            still = "upper_misses" in {i["rule"] for i in json.loads(ctx.store.query("SELECT incidents FROM incident_history WHERE forecast_date = ?", (later[0],))[0]["incidents"])}
            assert (later[0] in compared) == still


def test_a_configuration_that_comes_back_is_a_period_of_its_own():
    from types import SimpleNamespace

    from bloodcast.ops import explained

    kept = {}
    ctx = SimpleNamespace(store=SimpleNamespace(get_state=lambda: kept, set_state=kept.update), pcfg={}, config_file="ops.yaml", save_bundles=True,
                          ops={"quantiles": [0.1, 0.5, 0.9], "monitoring": {"window_days": 28, "rules": {}}, "policy": {"kind": "once"}, "model": {"kind": "ridge_resq"}})
    for since, digest, window in (("2025-01-01", "a", 28), ("2025-01-02", "a", 28), ("2025-02-01", "b", 56), ("2025-03-01", "a", 28)):
        ctx.identity = {"config_sha256": digest}
        ctx.ops["monitoring"] = {"window_days": window, "rules": {}}
        explained.remember(ctx, since)
    assert [(c["since"], c["sha256"]) for c in kept["configurations"]] == [("2025-01-01", "a"), ("2025-02-01", "b"), ("2025-03-01", "a")]
    told = {day_: explained.summary(kept["configurations"], digest, day_) for day_, digest in (("2025-01-20", "a"), ("2025-02-20", "b"), ("2025-03-20", "a"))}
    assert "đầu tiên" in told["2025-01-20"] and "28 → 56" in told["2025-02-20"] and "56 → 28" in told["2025-03-20"]


def test_the_configuration_cell_opens_what_it_names(store, tmp_path):  # noqa: F811
    """After a change of configuration the model in service was still trained with the one before."""
    import shutil
    import sqlite3

    db = shutil.copy(store, tmp_path / "copy.db")
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO data_versions (forecast_date, mlflow_run_id) VALUES ('2019-02-10', 'sameconfig')")
        conn.execute("UPDATE forecasts SET config_sha256 = 'aaaa'")
        conn.execute("UPDATE forecasts SET config_sha256 = 'bbbb' WHERE target_date IN ('2019-02-12', '2019-02-13')")
        conn.execute("INSERT INTO data_versions (forecast_date, dvc_md5, last_data_date, mlflow_run_id) VALUES ('2019-02-12', 'x', '2019-02-11', 'nightrun')")
        conn.execute("INSERT OR REPLACE INTO state VALUES ('nights_experiment', '\"6\"')")
    shown = run(db, sql_of("Flow runs"), first="2019-02-10", last="2019-02-13").query("status == 'ok'").set_index("day")["configuration_link"]
    assert "/experiments/6/runs/sameconfig/artifacts/config.yaml" in shown["2019-02-10"] and "/experiments/6/runs/nightrun/artifacts/config.yaml" in shown["2019-02-12"]
    assert shown["2019-02-13"] == ""  # neither run is there: plain text, never another configuration


def test_the_description_of_a_decision_is_one_language(make):  # noqa: F811
    ctx = make("pool", LONG)
    nights(ctx, LONG)
    for r in decisions.records_of(ctx.store)[0]:
        words = decisions.sentences(r)
        # The test pool has a model literally named "average".
        if r["check"].get("ranked"):
            words["Kiểm tra"] = re.sub(r"\baverage(?= \d+,\d{2}|\. Đã so)", "M", words["Kiểm tra"])
        assert not re.search(r"\b(passed|failed|nights?|not certain|clearly|interval|average|better|alert|schedule|promoted|discarded)\b", " ".join(words.values()))
        assert not re.search(r"\d\.\d", " ".join(words.values()))  # one decimal sign: the comma
        assert "_" not in lineage.shown(r)["why"]
