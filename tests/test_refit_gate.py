"""Gate G2 (docs/giao-thuc-2019-v2.md, change 60): a scheduled refit too far from the copy before it is not used. Small studies
on synthetic days, whose tolerance is low enough to block some refits."""

import copy
import json
import os
import shutil
import sys
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import FIRST, LEVELS, POOL, START, Q, day, demand, empty_mlflow, make, write  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import mlflow_versions as past  # noqa: E402
import run_fault_study as faults  # noqa: E402
import run_policy_study as tool  # noqa: E402

from bloodcast import policy  # noqa: E402
from bloodcast.models import quantile_model_spec  # noqa: E402
from bloodcast.ops import policies, received  # noqa: E402

GATE = {"tolerance": 0.15, "window_days": 6}
TIMES = {"at", "fit_seconds", "warm_up_seconds", "gate_fit_seconds", "step_seconds", "compute_seconds"}


def world(tmp: Path, nights: int = 40, gate: dict | None = GATE, **changed) -> dict:
    """In 40 nights policy C has a refit blocked of the model in use, of one in shadow, of one on the very day it is
    proposed and of models that are only compared. Day 3 has no demand."""
    tmp.mkdir(exist_ok=True)
    write(tmp / "data.csv", demand(nights), missing=[day(3)])
    (tmp / "holidays.yaml").write_text("holidays: []\n")
    rows = len(pd.date_range(FIRST, day(nights - 1))) - 1
    return {
        "year": 2018, "chosen_on_year": 2019, "start": str(START.date()), "end": str(day(nights - 1).date()), "source_rows": rows, "warm_up_days": 20, "starting_model": "weekly", "cadence_days": 3,
        "calendar": {"forecast_days": nights, "missing_dates": [str(day(3).date())], "scored_days": nights - 1, "real_rows": rows, "months": len(pd.date_range(START, day(nights - 1)).to_period("M").unique())},
        "alert_level": 1, "extreme_value_ratio": 2.1, "miss_window_days": 4, "comparison_days": 6, "recheck_days": 5, "shadow_days": 5, "margin_percent": 1, "calibration_days": 12, "calibration_gamma": 0.0,
        **({"refit_gate": gate} if gate else {}), "policies": {"A": "once", "B": "scheduled", "C": "pool"}, "comparisons": [["C", "A"], ["B", "A"], ["C", "B"]],
        "agreement_tolerance": 1e-8, "fill_from_days_before": 7, "still_better_days": 5, "plain_average_days": 7, "independence": {"permutations": 50, "seed": 1},
        "arima": {"season_days": 7, "skipped_days": 14}, "refit_comparison_days": 3, "bootstrap": {"block_days": 3, "sensitivity_block_days": [2], "draws": 20, "seed": 1}, "quantiles": Q, "average_lookback_days": None,
        "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], **LEVELS}, "holidays_file": str(tmp / "holidays.yaml"),
        "source": {"name": "zenodo_platelet", "path": str(tmp / "data.csv"), "start_date": str(FIRST.date())}, "target_series": "platelet_total",
        "specs": {m: quantile_model_spec(copy.deepcopy(v), Q) for m, v in POOL.items()}, **changed,
    }


@pytest.fixture(scope="module")
def quick():
    """Without what takes seconds and is not asked about here."""
    patch, old = pytest.MonkeyPatch(), mlflow.get_tracking_uri()
    patch.setattr("mlflow.utils.environment._infer_requirements", lambda *a, **k: ["mlflow"])
    patch.setattr(received, "add_version", lambda home, path, sha256, cache=None: {"dvc_md5": sha256[:32], "size": 1, "sha256": sha256, "file": "received.csv"})
    for name in [k for k in os.environ if k.startswith(tool.OVERRIDES)]:
        patch.delenv(name)
    yield
    patch.undo()
    mlflow.set_tracking_uri(old)


@pytest.fixture(scope="module")
def databases(quick, empty_mlflow):  # noqa: F811
    def place(out: Path, names) -> Path:
        for name in names:
            (out / "runs" / name).mkdir(parents=True)
            shutil.copyfile(empty_mlflow, out / "runs" / name / "mlflow.db")
        return out
    return place


@pytest.fixture(scope="module")
def ran(tmp_path_factory, databases):
    tmp = tmp_path_factory.mktemp("gate")
    s, out = world(tmp), databases(tmp / "out", "ABC")
    return out, s, tool.run_study(out, s)


def loop_of(databases, out: Path, s: dict, name: str) -> tuple:
    config = tool.write_config(databases(out, [name]) / "runs" / name, name, s)
    tool.run_policy(config, s)
    return config, tool.loop_results(config)


def apart(loop: tuple, out: Path, s: dict, name: str) -> pd.DataFrame:
    """The loop of one policy against a replay made for it in `out`."""
    replays, average, *_ = tool.independent(out, s)
    (table, events), (theirs, expected, held) = loop, replays[name]
    table = table.assign(y_true=theirs["y_true"])  # the last day is scored by no night
    return tool.differences(table, events, theirs, expected, s["agreement_tolerance"], None, held)[lambda d: d["what"] != "confirmation"]


def blocked(events: pd.DataFrame) -> list[tuple]:
    """(day, model, role) of every blocked refit, as the loop recorded them."""
    return [((d - START).days, m, json.loads(x)["role"]) for d, e, m, x in zip(*(events[c] for c in ("date", "event", "model", "details"))) if e == "refit_blocked"]


# --- the rule ------------------------------------------------------------------------------------------------------------
def test_the_loop_and_the_replay_block_the_same_refits(ran):
    """run_study refuses to end with a difference, so every day, decision, measure and forecast was the same."""
    out, s, results = ran
    assert results["differences"].empty
    events, metrics = results["events"], results["metrics"].set_index("policy")
    c, b = (blocked(events[events["policy"] == name]) for name in "CB")
    proposals = {((d - START).days, m) for d, m in events.loc[(events["event"] == "proposal") & (events["policy"] == "C"), ["date", "model"]].itertuples(index=False)}
    assert b and {role for *_, role in b} == {"champion"} and {role for *_, role in c} == {"champion", "challenger (shadow)"}
    assert {(n, m) for n, m, _ in c} & proposals  # one that was blocked on the day it was proposed: an older copy came into shadow
    assert (metrics.loc["B", "blocked_refits"], metrics.loc["C", "blocked_refits"], metrics.loc["A", "blocked_refits"]) == (len(b), len(c), 0)
    # Models that were only compared had blocked refits too, and the comparison names them.
    compared = [json.loads(d) for d in events.loc[(events["event"] == "comparison") & (events["policy"] == "C"), "details"]]
    assert len({k.split()[0] for d in compared for k in d.get("blocked", {})}) > 1 and all(x > GATE["tolerance"] for d in compared for x in d.get("blocked", {}).values())
    # The fits that only the gate needs are counted beside the others, and never added to them.
    assert metrics.loc["C", "gate_fits"] == sum(d["gate_fits"] for d in map(json.loads, events["details"]) if "gate_fits" in d) > 0 == metrics.loc["B", "gate_fits"]
    replayed = results["replay_events"]
    assert (replayed["event"] == "blocked refit").groupby(replayed["policy"]).sum().to_dict() == {"B": len(b), "C": len(c)}


def test_a_blocked_copy_never_serves_and_the_next_refit_is_held_against_the_last_accepted_one(ran):
    out, s, results = ran
    for name in "BC":
        config = out / "runs" / name / "ops.yaml"
        events = [{**json.loads(r["details"]), "event": r["event"], "version": r["model_version"]} for r in tool.query(config, "SELECT * FROM model_events ORDER BY rowid")]
        stopped = [e for e in events if e["event"] == "refit_blocked"]
        issued = {r["model_version"] for r in tool.query(config, "SELECT DISTINCT model_version FROM forecasts")}
        assert stopped and not issued & {e["version"] for e in stopped}
        refits = [e for e in events if e["event"] == "train" and "distance" in e]
        for first, second in zip(refits, refits[1:]):
            if first["role"] == second["role"] and first["model"] == second["model"]:
                before = first["kept"] if "kept" in first else first["version"]
                assert (second.get("kept") or second.get("replaced")) == before
        for e in stopped:
            assert e["distance"] > e["tolerance"] == GATE["tolerance"] and e["window_days"] == GATE["window_days"] and e["kept"] != e["version"]


def test_the_version_that_was_blocked_is_kept_in_mlflow_with_its_reason(ran):
    out, s, results = ran
    config = out / "runs/C/ops.yaml"
    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{config.parent / 'mlflow.db'}")
    e = tool.query(config, "SELECT * FROM model_events WHERE event = 'refit_blocked' ORDER BY rowid")[0]
    d, known = json.loads(e["details"]), client.get_model_version("policy-C", e["model_version"])
    assert known.tags["status"] == "rejected" and known.tags["role"] == "challenger" and f"Bản {d['kept']} được giữ" in known.description and "quá mức cho phép 0,15" in known.description
    text = " ".join(r.data.tags.get("mlflow.note.content", "") for x in client.search_experiments() for r in client.search_runs([x.experiment_id], "tags.decision_type = 'refit_blocked'"))
    assert text.count("bị giữ lại") == results["metrics"].set_index("policy").at["C", "blocked_refits"]
    assert client.get_model_version("policy-C", tool.store_state(config)["champion"]).tags["status"] == "in use"


def test_the_pages_never_show_a_blocked_version_as_one_that_was_used(ran):
    import mlflow_versions as past
    import organize_mlflow as pages

    out, s, _ = ran
    f = past.find(out, s, tool, tool.usage)
    stopped = {r["model_version"]: r["date"] for r in tool.query(out / "runs/C/ops.yaml", "SELECT date, model_version FROM model_events WHERE event = 'refit_blocked'")}
    assert {v.number for v in f.versions if v.blocked} == {*stopped} and not any(v.in_use for v in f.versions if v.blocked)
    assert not {*stopped} & {n for r in f.retrainings for n in (r["new_version"], r["old_version"])}
    assert all(len(f.pairs[n]) and len(f.inputs[n]) for n in stopped)  # what it would have said is there to look at
    assert {*stopped.values()} <= {n["night"] for n in f.nights if any(p["what"] == "refit_blocked" for p in n["problems"])}
    text = tool.read(ROOT / "configs/public/mlflow_pages.yaml")["versions"]
    assert text["fits"]["blocked"] and "{model}" in text["short_fits"]["blocked"] and text["problems"]["refit_blocked"] and pages.past is past


def test_both_copies_are_scored_and_the_table_says_which_was_in_use(ran):
    out, s, results = ran
    t, daily = results["refits"], results["daily_scores"].set_index(["policy", "date"])["raw_pinball"]
    stopped = {(p, str((START + pd.Timedelta(days=n)).date())) for p in "BC" for n, _, role in blocked(results["events"].query("policy == @p")) if role == "champion"}
    assert {(p, str(d)) for p, d, u in t[["policy", "refit_on", "in_use"]].itertuples(index=False) if u == "old"} == stopped and set(t["in_use"]) == {"old", "new"}
    for r in t.itertuples():  # the copy that the table calls the one in use is the one that made the forecasts of those days
        served = daily.loc[r.policy].loc[pd.Timestamp(r.refit_on) : pd.Timestamp(r.until)]
        if len(set(results["daily_scores"].set_index(["policy", "date"]).loc[r.policy].loc[served.index, "model"])) == 1:
            assert getattr(r, f"{r.in_use}_pinball") == pytest.approx(served.mean(), abs=1e-9)
            assert r.in_use == "new" or r.new_pinball != r.old_pinball


def test_the_report_in_mlflow_compares_each_retraining_on_the_days_of_the_study(ran):
    """A blocked refit ends the comparison before it: without that, the days of two or three periods were taken as one."""
    out, s, results = ran
    study = results["refits"][lambda t: (t["policy"] == "C") & (t["in_use"] == "new")]
    assert (results["refits"].query("policy == 'C'")["in_use"] == "old").any()
    found = past.find(out, s, tool, tool.usage).retrainings
    assert [(str(r["retrained_on"]), str(r["until"]), r["new_model"]) for r in found] == [(str(a), str(b), m) for a, b, m in study[["refit_on", "until", "model"]].itertuples(index=False)]


@pytest.mark.parametrize("changed", [{"shadow_days": 0}, {"cadence_days": 4, "alert_level": 3}])
def test_they_also_agree_without_a_shadow_and_on_another_calendar(databases, tmp_path, changed):
    s = world(tmp_path, **changed)
    _, loop = loop_of(databases, tmp_path / "out", s, "C")
    assert blocked(loop[1]) and apart(loop, tmp_path / "out", s, "C").empty


# --- the two computations are separate -------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["B", "C"])
def test_a_replay_without_the_gate_does_not_agree(ran, tmp_path, name):
    out, s, _ = ran
    loop = tool.loop_results(out / "runs" / name / "ops.yaml")
    shutil.copytree(out / "forecasts", tmp_path / "forecasts")
    assert apart(loop, tmp_path, s, name).empty
    found = apart(loop, tmp_path / "open", {**s, "refit_gate": None}, name)
    assert {"decisions", "refits", "raw_upper"} <= set(found["what"])


@pytest.mark.parametrize("name", ["B", "C"])
def test_a_loop_without_the_gate_does_not_agree(databases, ran, tmp_path, monkeypatch, name):
    out, s, _ = ran
    monkeypatch.setattr(policies, "_blocked", lambda ctx, distance: False)  # it measures, and stops nothing
    _, loop = loop_of(databases, tmp_path / "out", s, name)
    shutil.copytree(out / "forecasts", tmp_path / "forecasts")
    assert not blocked(loop[1]) and {"decisions", "refits", "raw_upper"} <= set(apart(loop, tmp_path, s, name)["what"])


def test_one_wrong_measure_is_a_difference_also_when_the_refit_was_accepted(ran):
    out, s, _ = ran
    table, events = tool.loop_results(out / "runs/B/ops.yaml")
    theirs, expected, held = tool.independent(out, s)[0]["B"]
    table = table.assign(y_true=theirs["y_true"])
    check = lambda held: tool.differences(table, events, theirs, expected, 1e-8, None, held).query("what != 'confirmation'")[["date", "what"]].values.tolist()  # noqa: E731
    n = next(i for i, x in enumerate(held) if not x[3])
    d, m, x, _ = held[n]
    assert check(held) == [] and check([*held[:n], (d, m, x + 1e-6, False), *held[n + 1 :]]) == [[d, "refits"]] == check([*held[:n], *held[n + 1 :]])


# --- without a gate, and with one that blocks nothing ------------------------------------------------------------------------
def test_a_tolerance_that_nothing_reaches_gives_what_the_loop_gives_without_a_gate(databases, tmp_path):
    made = {}
    for name, gate in (("open", None), ("endless", {"tolerance": 1e9, "window_days": 6})):
        s = world(tmp_path / name, 34, gate)
        made[name] = databases(tmp_path / name / "out", "ABC"), tool.run_study(tmp_path / name / "out", s)
    (a, plain), (b, gated) = made["open"], made["endless"]
    for f in sorted((a / "forecasts").glob("*.csv")):
        assert f.read_bytes() == (b / "forecasts" / f.name).read_bytes(), f.name
    seconds = [c for c in plain["metrics"] if "seconds" in c or c == "gate_fits"]
    for name, table in plain.items():
        mine, theirs = table, gated[name][[*table]]
        if name == "metrics":
            mine, theirs = mine.drop(columns=seconds), theirs.drop(columns=seconds)
        if name == "events":
            mine, theirs = (t.assign(details=[json.dumps({k: v for k, v in json.loads(d).items() if k not in TIMES | {"distance", "gate_fits", "gate_learned"}}) for d in t["details"]]) for t in (mine, theirs))
        assert mine.to_csv(index=False) == theirs.to_csv(index=False), name
    assert gated["metrics"]["blocked_refits"].dropna().eq(0).all() and set(gated["refits"]["in_use"]) == {"new"} and "in_use" not in plain["refits"]


def test_the_setting_is_optional_and_has_no_number_of_its_own(make):  # noqa: F811
    path = Path(make.config("pool", 20))
    ops = yaml.safe_load(path.read_text())
    policies.check(ops)
    with_gate = lambda gate, kind="pool": {**ops, "policy": {**ops["policy"], "refit_gate": gate}} if kind == "pool" else {**ops, "calibration": None, "policy": {"kind": kind, "refit_gate": gate}}  # noqa: E731
    policies.check(with_gate(GATE))
    for wrong in ({}, {"tolerance": 1}, {"window_days": 5}, {**GATE, "more": 1}, {**GATE, "tolerance": -1}, {**GATE, "tolerance": float("nan")}, {**GATE, "tolerance": float("inf")}, {**GATE, "window_days": 0}, {**GATE, "window_days": 2.5}):
        with pytest.raises(ValueError, match="refit_gate"):
            policies.check(with_gate(wrong))
    with pytest.raises(ValueError):
        policies.check(with_gate(GATE, "once"))


# --- a stop, and an invalid refit --------------------------------------------------------------------------------------------
def test_a_night_that_stops_after_a_refit_was_blocked_is_made_again_the_same(databases, tmp_path, monkeypatch):
    """Night 21 blocks the refit of the model in shadow or of the one in use. Its fits stay in MLflow, so later versions have
    other numbers in the second store."""
    s = world(tmp_path, 28)
    whole, (_, events) = loop_of(databases, tmp_path / "whole", s, "C")
    assert 21 in {n for n, *_ in blocked(events)}
    real, stopped = policies.step, []

    def stops_once(ctx, T, *args):
        made = real(ctx, T, *args)
        if T == day(21) and not stopped:
            stopped.append(ctx.store.query("SELECT COUNT(*) AS n FROM model_events WHERE event = 'refit_blocked'")[0]["n"])
            raise RuntimeError("the machine went down")
        return made

    monkeypatch.setattr(policies, "step", stops_once)
    config = tool.write_config(databases(tmp_path / "again", ["C"]) / "runs/C", "C", s)
    with pytest.raises(RuntimeError, match="went down"):
        tool.run_policy(config, s)
    assert stopped[0] > 0 and tool.store_state(config)["last_run_day"] == str(day(20).date())
    tool.run_policy(config, s)
    assert tool.store_state(config)["champion"] != tool.store_state(whole)["champion"]
    mine, theirs = (faults.store_content(c, same_run=False) for c in (config, whole))
    assert faults.store_differences(mine, theirs) == ""


def test_an_invalid_refit_still_ends_the_study(databases, tmp_path, monkeypatch):
    from bloodcast.ops.registry import Registry

    s = world(tmp_path, 12)
    config, real = tool.write_config(databases(tmp_path / "out", ["B"]) / "runs/B", "B", s), Registry.predict
    monkeypatch.setattr(Registry, "predict", lambda self, v, f: real(self, v, f) if int(v) == 1 else np.full((len(f), 3), np.nan))
    for _ in range(2):  # day 3 is the first refit day
        with pytest.raises(SystemExit, match=f"Policy B, {day(3).date()}: a refit .refit_invalid"):
            tool.run_policy(config, s)
    assert not tool.query(config, "SELECT * FROM model_events WHERE event = 'refit_blocked'")


@pytest.mark.parametrize("far", [False, True])
def test_an_invalid_refit_ends_the_replay_also_if_it_would_be_blocked(databases, tmp_path, monkeypatch, far):
    from bloodcast import backtest

    s, real, fits = world(tmp_path, 12), backtest.make_model, []

    class Upside:
        def __init__(self, spec):
            self.model = real(spec)

        def fit(self, train):
            fits.append(train.index.max())
            self.bad = train.index.max() == day(2)
            return self.model.fit(train)

        def predict(self, days):
            f = np.asarray(self.model.predict(days))
            return f if not self.bad else f[:, ::-1] + (1000 if far else 0)

    monkeypatch.setattr(backtest, "make_model", Upside)
    with pytest.raises(SystemExit, match="no valid forecast"):
        tool.independent(tmp_path / "out", s)
    assert day(2) in fits


# --- a wrong number that a refit learned -----------------------------------------------------------------------------------
@pytest.mark.parametrize("cadence, tolerance, by_the_fault, without_it", [(4, 0.6, "2018-06-13 average; 2018-06-17 average", None), (3, 0.4, None, "2018-06-10 average")])
def test_a_case_follows_the_refits_that_its_wrong_number_blocks(databases, tmp_path, monkeypatch, cadence, tolerance, by_the_fault, without_it):
    """Ten times the demand of the 8th stays in the file, and the limit of the loop is too high to see it. With the first
    calendar the gate then blocks two refits that it accepted without the fault; with the second it is the other way round."""
    import test_fault_study as f

    fault, s = faults.TEN_TIMES, {**f.world(tmp_path), "cadence_days": cadence, "refit_gate": {"tolerance": tolerance, "window_days": 7}}
    config, clean = loop_of(databases, tmp_path / "study", s, "B")
    feed, work = faults.Feed(s), tmp_path / "work"
    faults.extra_pass(work, "B", config.parent, s, feed, {f.FAULT_DAY: True})
    faults.check_pass(work, "B", config.parent, s)
    snapshot = work / "snapshots" / f"{f.FAULT_DAY.date()}-B"
    ops = tool.read(snapshot / "ops.yaml")
    ops["policy"]["extreme_value_ratio"] = 99
    (snapshot / "ops.yaml").write_text(yaml.safe_dump(ops))
    learned, seen = faults.learned_from_it, []
    monkeypatch.setattr(faults, "learned_from_it", lambda c, case: seen.append(tool.loop_results(c)) or learned(c, case))
    case = faults.Case(s, feed, clean[0][tool.SHOWN], "B", faults.SYSTEM, fault, f.FAULT_DAY)
    row = faults.loop_case(snapshot, tmp_path / "case", case, json.loads((work / "memory-B.json").read_text()), config, tmp_path / "none")
    assert (row["refits_blocked_by_the_fault"], row["refits_blocked_without_it_only"]) == (by_the_fault, without_it)
    assert not row["detected"] and row["wrong_number_in_data_at_the_end"] and row["wrong_number_in_model_at_the_end"] and row["outcome"] == faults.NOT_RECOVERED
    # The replay of the file as it stands, wrong number included, gives the same forecasts and blocks the same refits.
    (tmp_path / "wrong.csv").write_bytes(feed.evening(pd.Timestamp(s["end"]), f.FAULT_DAY, fault))
    wrong = {**s, "source": {**s["source"], "path": str(tmp_path / "wrong.csv")}, "policies": {"B": "scheduled"}}
    assert apart(seen[0], tmp_path / "again", wrong, "B").empty and not apart(seen[0], tmp_path / "right", {**s, "policies": wrong["policies"]}, "B").empty


# --- where the numbers come from -----------------------------------------------------------------------------------------------
PLACE = tool.read(tool.CONFIG)["refit_gate"]
IDENTITY = {"data_dvc_md5": tool.read(tool.study.OUT / PLACE["file"])["study"]["data_dvc_md5"]}


def test_the_tolerance_and_the_window_are_those_the_method_round_chose():
    found = tool.read(tool.study.OUT / PLACE["file"])["gate"]
    assert found["chosen"] == PLACE["gate"] == "G2"
    assert tool.chosen_gate(PLACE, IDENTITY, 90) == {"tolerance": found["tolerance"]["G2"], "window_days": tool.read(tool.REVIEW)["part_II"]["window_days"]}


def test_another_gate_other_data_another_cadence_or_other_settings_are_refused(tmp_path, monkeypatch):
    committed = {PLACE[k]: tool.read(tool.study.OUT / PLACE[k]) for k in ("file", "cadence_file")}
    monkeypatch.setattr(tool.study, "OUT", tmp_path)

    def with_(file=None, **changed):
        for name, doc in committed.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(yaml.safe_dump({**doc, **(changed if name == file else {})}))

    second, first = PLACE["file"], PLACE["cadence_file"]
    with_()
    assert tool.chosen_gate(PLACE, IDENTITY, 90)
    for file, changed, says in ((second, {"gate": {**committed[second]["gate"], "chosen": "G0"}}, "chose gate G0"), (second, {"study": {**committed[second]["study"], "data_dvc_md5": "x"}}, "other data"),
                                (first, {"study": {**committed[first]["study"], "data_dvc_md5": "x"}}, "other data"), (first, {"cadence_days": 30}, "every 30 days, not 90"),
                                (second, {"study": {**committed[second]["study"], "review_settings_sha256": "x"}}, "not the one the gate was chosen with")):
        with_(file, **changed)
        with pytest.raises(SystemExit, match=says):
            tool.chosen_gate(PLACE, IDENTITY, 90)


def test_the_measure_is_the_one_of_the_method_round(tmp_path):
    """The replay against the reference of tools/run_method_review.py, on refits of which some are blocked."""
    import run_method_review as review

    s = world(tmp_path, 40, source_rows=None)
    s["source_rows"] = s["calendar"]["real_rows"]
    frame, missing = tool.make_frame(s)
    frame = frame[~frame.index.isin(missing)] if len(missing) else frame
    frame = frame.asfreq("D").ffill()  # the reference has no days to leave out
    calendar, refits = tool.calendar_of(tmp_path / "out", s, frame, pd.DatetimeIndex([]))
    for m, spec in s["specs"].items():
        warm = calendar[m].loc[: day(-1)]
        issued, decided = review.gated_calendar(spec, frame, warm, {"start": s["start"], "end": s["end"]}, s["cadence_days"], "G2", {"G2": GATE["tolerance"]}, GATE["window_days"], Q)
        assert decided["blocked"].tolist() == refits[m]["blocked"].tolist() and (decided["G2"] - refits[m]["distance"].to_numpy()).abs().max() < 1e-10
        pd.testing.assert_frame_equal(issued[Q], calendar[m].loc[s["start"] :, Q], check_freq=False, check_names=False, rtol=0, atol=1e-9)
    assert any(r["blocked"].any() for r in refits.values()) and policy.beyond_rounding(1, 1)
