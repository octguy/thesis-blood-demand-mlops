"""The fault study on one small synthetic world: 24 nights, faults on 8 June 2018 (a Friday), so Monday is the 11th.

The starting model is the average of the last seven days, so a wrong number of the 8th is in the forecasts of 9 to 15
June by construction, and the expected results below are worked out by hand. The longest window is 14 days."""

import hashlib
import io
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import FIRST, POOL, START, day, empty_mlflow, write  # noqa: F401  (fixture)
from test_policy_study import damaged

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import engineer_table as engineer  # noqa: E402
import run_fault_study as tool  # noqa: E402
import run_policy_study as nightly  # noqa: E402

from bloodcast.models import quantile_model_spec  # noqa: E402
from bloodcast.ops import policies, received  # noqa: E402
from bloodcast.pipeline import _git_head  # noqa: E402
from bloodcast.validate import DataValidationError  # noqa: E402

SCRIPT = {"nights": 24, "night_seconds": 1.0, "setup_seconds": 1.0}
FAULT_DAY, NIGHTS, Q, GAP = day(7), 24, [0.1, 0.5, 0.9], day(16)
IDENTITY = {"commit": _git_head(), "data_dvc_md5": "m", "data_dvc_folder_md5": "f", "data_sha256": "s"}
STOPPED_AT_ONCE = {tool.MISSING: "a day without a number", tool.TWICE: "a row for a day to come", tool.NEGATIVE: "validation: non_negative", tool.TEN_TIMES: "check of the newest value", tool.ZERO: "check of the newest value"}


def world(tmp, gap=GAP):
    rng, days = np.random.default_rng(4), pd.date_range(FIRST, day(NIGHTS - 1))
    weekly = np.array([0, 25, 5, 30, 10, 20, -10])
    y = pd.Series([60.0 + weekly[d.day_of_week] + max(d - START, pd.Timedelta(0)).days * 6 for d in days], days) + np.round(rng.normal(0, 2, len(days)))
    y.loc[day(10)] = 0  # real: every run has to confirm it
    write(tmp / "data.csv", y, missing=[gap])  # real too: every run has to be told that nothing is known
    raw = pd.read_csv(tmp / "data.csv")
    raw["D1"], raw["D2"] = 10 * (raw["D2"] > 0), raw["D2"] - 10 * (raw["D2"] > 0)  # both parts of the demand are used
    raw.to_csv(tmp / "data.csv", index=False)
    (tmp / "holidays.yaml").write_text("holidays: []\n")
    return {
        "year": 2018, "chosen_on_year": 2019, "start": str(START.date()), "end": str(days[-1].date()), "source_rows": len(days) - 1,
        "calendar": {"forecast_days": NIGHTS, "missing_dates": [str(gap.date())], "scored_days": NIGHTS - 1, "real_rows": len(days) - 1, "months": 1}, "warm_up_days": 20, "starting_model": "average", "cadence_days": 6,
        "alert_level": 2, "extreme_value_ratio": 3, "miss_window_days": 4, "comparison_days": 5, "recheck_days": 5, "shadow_days": 3, "margin_percent": 1,
        "calibration_days": 12, "calibration_gamma": 0.0, "policies": {"A": "once", "B": "scheduled", "C": "pool"}, "comparisons": [["C", "A"], ["B", "A"], ["C", "B"]],
        "agreement_tolerance": 1e-8, "fill_from_days_before": 7, "still_better_days": 5,
        "plain_average_days": 7, "independence": {"permutations": 50, "seed": 1}, "arima": {"season_days": 7, "skipped_days": 14}, "refit_comparison_days": 5,
        "bootstrap": {"block_days": 3, "sensitivity_block_days": [2], "draws": 20, "seed": 1}, "quantiles": Q, "average_lookback_days": None,
        "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], "level_window": 14, "level_min_periods": 10}, "holidays_file": str(tmp / "holidays.yaml"),
        "source": {"name": "zenodo_platelet", "path": str(tmp / "data.csv"), "start_date": str(FIRST.date())}, "target_series": "platelet_total",
        "specs": {m: quantile_model_spec(v, Q) for m, v in POOL.items()},
    }


def about(error, **failed):
    error.failed = failed
    return error


def digest(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture(scope="module")
def ran(tmp_path_factory, empty_mlflow):  # noqa: F811
    """The policy study, then the fault study, which is stopped in the middle once and started again."""
    tmp, patch, old = tmp_path_factory.mktemp("faults"), pytest.MonkeyPatch(), mlflow.get_tracking_uri()
    patch.setattr("mlflow.utils.environment._infer_requirements", lambda *a, **k: ["mlflow"])
    tmp_study, add = tmp / "study", received.add_version

    def version(home, path, sha256, cache=None):
        """A real DVC version takes two seconds, so only the two nights that are restored later have one."""
        content = Path(path).read_bytes()
        if home.is_relative_to(tmp_study) and content.splitlines()[-1] in newest:
            return add(home, path, sha256, cache)
        return {"dvc_md5": hashlib.md5(content).hexdigest(), "size": len(content), "sha256": sha256, "file": "received.csv"}

    patch.setattr(received, "add_version", version)
    for name in [k for k in os.environ if k.startswith(nightly.OVERRIDES)]:
        patch.delenv(name)
    s, study, out = world(tmp), tmp_study, tmp / "out"
    newest = {received.file_until({**s["source"], "nrows": s["source_rows"]}, {}, night).splitlines()[-1] for night in tool.nights_to_restore(s, FAULT_DAY)}
    for name in "ABC":
        (study / "runs" / name).mkdir(parents=True)
        shutil.copyfile(empty_mlflow, study / "runs" / name / "mlflow.db")
    (study / "study.yaml").write_text(yaml.safe_dump({"values": s}, sort_keys=False))
    (study / nightly.LIBRARIES).write_text(json.dumps(nightly.installed()))
    nightly.run_study(study, s)
    before, calls, real, night, nights = digest(study), [], tool.loop_case, nightly.one_night, []
    addresses = set()

    def stops_once(snapshot, home, case, kept, clean, caught_up):
        if len(calls) == 3:
            calls.append("stopped")
            shutil.copytree(snapshot, tmp / "snapshot")  # for the tests that need one
            shutil.copyfile(out / "work" / "memory-B.json", tmp / "memory.json")
            shutil.copyfile(caught_up, tmp / "store.json")
            shutil.copytree(out / "work" / "pass" / "B" / "artifacts", tmp / "artifacts")
            raise RuntimeError("the machine went down")
        calls.append((case.policy, case.check, case.fault))
        if case.policy == "C" and not (tmp / "snapshot-C").exists():
            shutil.copytree(snapshot, tmp / "snapshot-C")
            shutil.copyfile(out / "work" / "memory-C.json", tmp / "memory-C.json")
            shutil.copytree(out / "work" / "pass" / "C" / "artifacts", tmp / "artifacts-C")
        return real(snapshot, home, case, kept, clean, caught_up)

    def counted(config, d, arrived=None):
        nights.append((config.parent.parent.name, config.parent.name, d))
        night(config, d, arrived)
        addresses.add((mlflow.get_tracking_uri(), os.environ["MLFLOW_TRACKING_URI"], f"sqlite:///{config.parent / 'mlflow.db'}"))

    patch.setattr(tool, "loop_case", stops_once)
    patch.setattr(nightly, "one_night", counted)
    with pytest.raises(RuntimeError, match="went down"):
        tool.run_study(out, study, s, FAULT_DAY.day, IDENTITY, own_process=False)
    summary = tool.run_study(out, study, s, FAULT_DAY.day, IDENTITY, own_process=False)
    patch.setattr(tool, "loop_case", real)
    cases = pd.read_csv(out / "cases.csv").set_index(["policy", "check", "fault"]).sort_index()
    yield {"tmp": tmp, "s": s, "study": study, "out": out, "before": before, "calls": calls, "addresses": addresses, "nights": nights, "summary": summary, "cases": cases}
    patch.undo()
    mlflow.set_tracking_uri(old)


@pytest.fixture
def follow(ran, tmp_path):
    """follow(fault, check=…, prepare=…) -> (row, case) of one more case of policy B, from the snapshot of the run."""
    clean = ran["study"] / "runs/B/ops.yaml"
    shown, feed, kept = nightly.loop_results(clean)[0][nightly.SHOWN], tool.Feed(ran["s"]), json.loads((ran["tmp"] / "memory.json").read_text())
    # The models of the pass were kept for this in another place than the one MLflow knows.
    link = ran["out"] / "work" / "pass" / "B"
    link.mkdir(parents=True)
    (link / "artifacts").symlink_to(ran["tmp"] / "artifacts")

    def one(fault, check=tool.SYSTEM, prepare=None, case=None):
        snapshot = shutil.copytree(ran["tmp"] / "snapshot", tmp_path / "snapshot", dirs_exist_ok=True)
        if prepare:
            ops = yaml.safe_load((snapshot / "ops.yaml").read_text())
            prepare(ops)
            (snapshot / "ops.yaml").write_text(yaml.safe_dump(ops))
        case = case or tool.Case(ran["s"], feed, shown, "B", check, fault, FAULT_DAY)
        return tool.loop_case(snapshot, tmp_path / f"case-{fault}-{check}", case,  # MLflow keeps a database open by its path
                              kept, clean, ran["tmp"] / "store.json")

    one.case = lambda fault, check=tool.SYSTEM: tool.Case(ran["s"], feed, shown, "B", check, fault, FAULT_DAY)
    yield one
    shutil.rmtree(ran["out"] / "work")


def answered_for_real(config, s, feed, clean, kept, fault, broken_day, acts):
    """The true loop with nobody there in the evening: one attempt every evening, which goes on with the first night that has
    no forecast, as flows.nightly_flow does; on the morning of `acts` the row is corrected and the system catches up."""
    home, one_day, days, late = config.parent, tool.ONE_DAY, [], {}

    def attempt(until, arrived, in_file, there):
        (home / "data.csv").write_bytes(feed.evening(arrived, broken_day if in_file else None, fault))
        first, made = pd.Timestamp(nightly.store_state(config)["last_run_day"]) + one_day, []
        for night in pd.date_range(first, until):
            while True:
                try:
                    nightly.one_night(config, night, arrived=arrived)
                    break
                except (policies.UnusualValue, policies.UnknownDays) as stop:
                    if not there:
                        raise
                    nightly.answer(config, stop)  # about real data
            made.append(night)
        return made

    for today in pd.date_range(broken_day, acts - one_day):
        with pytest.raises((DataValidationError, policies.UnusualValue, policies.UnknownDays, received.LaterRow, ValueError)):
            attempt(today + one_day, today, in_file=True, there=False)
        assert tool.loop_forecast(config, today + one_day) is None
        days.append({"date": str((today + one_day).date()), "status": "missing"})
    for night in attempt(acts, acts - one_day, in_file=False, there=True):
        late[str(night.date())] = tool.difference(tool.loop_forecast(config, night), clean.loc[night])
    for today in pd.date_range(acts, pd.Timestamp(s["end"]) - one_day):
        tomorrow = today + one_day
        attempt(tomorrow, today, in_file=False, there=True)
        error = tool.difference(tool.loop_forecast(config, tomorrow), clean.loc[tomorrow])
        days.append({"date": str(tomorrow.date()), "status": "right" if error <= s["agreement_tolerance"] else "wrong"})
        if tool.memory(config) == kept[str(tomorrow.date())]:
            return days, tomorrow, late
    return days, None, late


# --- the run as a whole -----------------------------------------------------------------------------------------------
def test_the_finished_study_is_untouched_and_the_copies_are_gone(ran):
    assert digest(ran["study"]) == ran["before"]
    assert sorted(p.name for p in ran["out"].iterdir()) == sorted(["cases", "measured", nightly.SEAL, *(f"{n}.csv" for n in ("cases", "controls", "criteria", "false_stops", "faults", "nights", "outages", "real_gaps", "restored", "script_time", "summary", "verdicts", "wrong_days"))])


class Patched:
    """A step in the spawned process, with what the fixture changes in this one. While the file `sudden` is there, the cases of C fail or die."""

    def __init__(self, name, sudden):
        self.__name__, self.sudden = name, sudden

    def __call__(self, out, original, s, identity, policy, *more):
        mlflow.utils.environment._infer_requirements = lambda *a, **k: ["mlflow"]
        received.add_version = lambda home, path, sha256, cache=None: {"dvc_md5": hashlib.md5(Path(path).read_bytes()).hexdigest(), "size": Path(path).stat().st_size, "sha256": sha256, "file": "received.csv"}
        if self.__name__ == "cases_of" and policy == "C" and self.sudden.exists():
            if self.sudden.read_text() == "dies":
                os._exit(1)
            raise RuntimeError("no more disk")
        getattr(tool, self.__name__)(out, original, s, identity, policy, *more)


@pytest.mark.parametrize("how, says", [("fails", "no more disk"), ("dies", "cases_of of policy C was killed")])
def test_policies_side_by_side_give_the_same_tables_also_after_a_stop(ran, tmp_path, monkeypatch, how, says):
    out, sudden, real, processes = tmp_path / "out", tmp_path / "sudden", tool.in_own_process, []

    def spawned(step, *args):
        processes.append((step.__name__, args[4]))
        real(Patched(step.__name__, sudden), *args)

    monkeypatch.setattr(tool, "in_own_process", spawned)
    monkeypatch.setattr(nightly, "ledger", lambda: tmp_path / "ledger.jsonl")
    run = lambda: tool.run_study(out, ran["study"], ran["s"], FAULT_DAY.day, IDENTITY, jobs=3)  # noqa: E731
    sudden.write_text(how)
    with pytest.raises((RuntimeError, SystemExit), match=says):
        run()
    assert not (out / nightly.SEAL).exists() and not list(out.glob("*.csv"))
    kept = {p: p.stat().st_mtime_ns for p in (out / "cases").iterdir()}
    sudden.unlink()
    run()
    assert {p: p.stat().st_mtime_ns for p in kept} == kept and not (out / "work").exists()  # finished cases are not made again
    assert sorted(set(processes)) == sorted([("pass_of", "B"), ("pass_of", "C"), ("cases_of", "A"), ("cases_of", "B"), ("cases_of", "C")])
    theirs = {p.name: p.read_bytes() for p in ran["out"].glob("*.csv")}
    mine = {p.name: p.read_bytes() for p in out.glob("*.csv")}
    assert mine.keys() == theirs.keys()
    unlike = {}
    for name in sorted(n for n in mine if mine[n] != theirs[n]):
        one, two = (pd.read_csv(io.BytesIO(files[name]), dtype=str, keep_default_na=False) for files in (mine, theirs))
        assert list(one) == list(two) and len(one) == len(two), name
        unlike[name] = {(r["policy"] if "policy" in one else "A", r["goal"] if name == "criteria.csv" else c) for c in one for (_, r), x, y in zip(one.iterrows(), one[c], two[c]) if x != y}
    # The times of the script of A. The hash of a whole store of B or C also covers its own MLflow ids and times, so no two runs share it, one after another or not.
    hashes = {(policy, c) for policy in "BC" for c in tool.SHA256}
    assert unlike.pop("criteria.csv", None) in (None, {("A", "Thời gian khôi phục, thao tác thủ công, chi phí")})  # it quotes those times rounded, which can be the same twice
    assert unlike == {"script_time.csv": {("A", "setup_seconds"), ("A", "night_seconds")}, "cases.csv": hashes, "outages.csv": hashes}


FIVE = {"year": 2018, "policies": {"A": "once", "S1": "checked", "S2": "adjusted", "B": "scheduled", "C": "pool"}, "comparisons": [["C", "A"], ["B", "A"], ["C", "B"], ["S1", "A"], ["S2", "S1"], ["B", "S2"]]}


@pytest.mark.parametrize("day, names, jobs", [(15, ["A", "S1", "S2", "B", "C"], 3), (1, list("ABC"), 1), (8, list("ABC"), 3), (22, list("ABC"), 2)])
def test_the_secondary_days_have_three_policies_and_the_main_day_all(tmp_path, monkeypatch, day, names, jobs):
    """Through main(), with the real settings: what study.yaml says and what is run are the same values."""
    seen, out = {}, tmp_path / "out"
    for name in ("same_origin", "main_day_first"):
        monkeypatch.setattr(tool, name, lambda *a: None)
    monkeypatch.setattr(tool, "known_study", lambda folder: {"commit": "c", "values": FIVE})
    monkeypatch.setattr(tool, "content_hash", lambda folder: "x")
    monkeypatch.setattr(tool.study, "data_version", dict)
    monkeypatch.setattr(nightly, "check_commit", lambda *a: "c")
    for name in ("check_seal", "refuse_other_libraries", "refuse_incomplete", "incomplete_tables"):
        monkeypatch.setattr(nightly, name, lambda *a: None)

    def run(folder, original, s, day_of_month, identity, jobs):
        seen.update(run=s, day=day_of_month, jobs=jobs)
        for name in ("summary", "criteria"):
            nightly.write(folder / f"{name}.csv", "a\n1\n")

    monkeypatch.setattr(nightly, "start", lambda folder, plan, *more: seen.update(plan=plan["values"]))
    monkeypatch.setattr(tool, "run_study", run)
    monkeypatch.setattr(sys, "argv", ["x", "--policy-study", str(tmp_path / "study"), "--output", str(out), "--day", str(day), "--jobs", str(jobs)])
    tool.main()
    assert seen["plan"] == seen["run"] and list(seen["run"]["policies"]) == names and (seen["day"], seen["jobs"]) == (day, jobs)
    assert seen["run"] == FIVE if day == tool.main_day() else seen["run"]["comparisons"] == [["C", "A"], ["B", "A"], ["C", "B"]]


def test_a_secondary_day_needs_the_policies_it_names():
    with pytest.raises(SystemExit, match=r"does not have: \['B'\]"):
        tool.of_day({**FIVE, "policies": {"A": "once", "C": "pool"}}, 8)


@pytest.mark.parametrize("jobs", [1, 3])
def test_the_script_of_a_is_timed_before_any_other_work(tmp_path, monkeypatch, jobs):
    """C comes first here: the order of the settings does not decide it."""
    did, s = [], {"year": 2018, "end": "2018-12-31", "policies": {"C": "pool", "A": "once", "B": "scheduled"}}
    for name, answer in {"Feed": None, "fault_days": [FAULT_DAY], "content_hash": "same", "finished": None, "restored": {"largest_difference": 0.0}, "derived": {"summary": None}}.items():
        monkeypatch.setattr(tool, name, lambda *a, answer=answer: answer)
    monkeypatch.setattr(tool, "traditional_setup", lambda *a: did.append("setup"))
    monkeypatch.setattr(tool, "check_script", lambda *a: did.append("script") or {"night_seconds": 1.0})
    monkeypatch.setattr(tool.nightly, "loop_results", lambda store: (pd.DataFrame(columns=nightly.SHOWN),))
    monkeypatch.setattr(tool, "in_own_process", lambda step, *args: did.append((step.__name__, args[4])))
    monkeypatch.setattr(tool, "pass_of", lambda *args: did.append(("pass_of", args[4])))
    if jobs > 1:
        monkeypatch.setattr(tool.pass_of, "__name__", "pass_of")
    monkeypatch.setattr(nightly, "finish", lambda *a: None)
    monkeypatch.setattr(nightly, "as_text", lambda made: {})
    tool.run_study(tmp_path / "o", tmp_path, s, FAULT_DAY.day, IDENTITY, jobs=jobs)
    assert did[:2] == ["setup", "script"] and sorted(did[2:]) == [("cases_of", "A"), ("cases_of", "B"), ("cases_of", "C"), ("pass_of", "B"), ("pass_of", "C")]
    for name in "BC":
        assert did.index(("pass_of", name)) < did.index(("cases_of", name))


def test_a_policy_that_another_process_still_works_on_is_refused(tmp_path):
    mine = tool.alone(lambda out, original, s, identity, name, *more: tool.alone(lambda *a: "inner")(out, original, s, identity, more[0]))
    assert mine(tmp_path, None, None, None, "B", "C") == "inner"  # another policy goes on
    with pytest.raises(SystemExit, match="still works on policy B"):
        mine(tmp_path, None, None, None, "B", "B")
    assert mine(tmp_path, None, None, None, "B", "C") == "inner"  # and the lock is gone with its owner


def test_the_others_stop_before_their_next_night_when_a_policy_fails(tmp_path):
    did = []

    def whole_policy(name):
        if name == "B":
            raise ValueError("no more disk")
        with pytest.raises(SystemExit, match="another policy failed"):
            for _ in range(500):
                tool.may_go_on(tmp_path)
                did.append(name)
                time.sleep(0.02)
        raise SystemExit("stopped")

    with pytest.raises(ValueError, match="no more disk"):
        tool.side_by_side(whole_policy, ["A", "B", "C"], 2, tmp_path)
    assert (tmp_path / tool.STOP).exists() and len(did) < 500  # C may begin, and stops the same way


@pytest.mark.parametrize("at_work", [True, False])
def test_a_process_ends_with_the_study_that_started_it(tmp_path, at_work):
    """A killed study left processes that waited for ever, each with its memory. `at_work`: in its step, or waiting for one."""
    said = tmp_path / "pid"
    step = f"['sh', '-c', 'echo $PPID > {said}.new; mv {said}.new {said}; exec sleep {8 if at_work else 0}']"
    then = f"tool.in_own_process(subprocess.run, {step})" if at_work else f"pool = tool.ProcessPoolExecutor(1, mp_context=tool.multiprocessing.get_context('spawn'), initializer=tool.end_with_the_study); pool.submit(subprocess.run, {step}).result(); time.sleep(60)"
    study = subprocess.Popen([sys.executable, "-c", f"import subprocess, sys, time; sys.path.insert(0, 'tools'); import run_fault_study as tool; {then}"], cwd=tool.ROOT)
    for _ in range(600):
        if said.exists():
            break
        time.sleep(0.1)
    worker = Path("/proc") / said.read_text().strip()
    assert worker.exists() and int(worker.name) != study.pid
    study.kill()
    study.wait()
    for _ in range(50):  # before its step is over
        if not worker.exists():
            break
        time.sleep(0.1)
    assert not worker.exists()


def test_notes_of_several_days_at_the_same_time_are_whole_lines(tmp_path, monkeypatch):
    """The secondary days run beside each other and write into one ledger."""
    monkeypatch.setattr(nightly, "ledger", lambda: tmp_path / "ledger.jsonl")
    monkeypatch.setattr(nightly, "locked", lambda year: True)
    with ThreadPoolExecutor(3) as pool:
        for one in [pool.submit(nightly.note_once, tmp_path / f"day-{d}", tool.kind_of(d), 2019, part=f"case-{i}", sha256="x" * 64) for i in range(40) for d in (1, 8, 22)]:
            one.result()
    assert Counter(r["study"] for r in nightly.ledger_lines()) == {tool.kind_of(d): 40 for d in (1, 8, 22)}


def test_tables_edited_after_the_end_are_refused(ran, tmp_path):
    """A deviation, a confirmation or an outage column taken out of a finished table left a study that looked whole."""
    nightly.check_seal(ran["study"], 2018)
    nightly.check_seal(ran["out"], 2018)
    out = shutil.copytree(ran["out"], tmp_path / "out")
    for name, column in (("cases", "total_deviation"), ("outages", "store_after_kill"), ("summary", "total_deviation")):
        kept = (out / f"{name}.csv").read_bytes()
        pd.read_csv(out / f"{name}.csv").assign(**{column: None}).to_csv(out / f"{name}.csv", index=False)
        with pytest.raises(SystemExit, match=f"changed: 1 files, e.g. {name}.csv"):
            nightly.check_seal(out, 2018)
        (out / f"{name}.csv").write_bytes(kept)
    nightly.check_seal(out, 2018)
    study = shutil.copytree(ran["study"], tmp_path / "study", ignore=shutil.ignore_patterns("runs"))
    with pytest.raises(SystemExit, match="gone: .* runs/A"):
        nightly.check_seal(study, 2018)


def test_a_stopped_session_goes_on_where_it_stopped(ran):
    calls = [c for c in ran["calls"] if c != "stopped"]
    assert ran["calls"][3] == "stopped" and len(calls) == len(set(calls)) == 2 * (len(tool.FAULTS) + 1)  # nothing is left for a Monday to find
    passed = [n for n in ran["nights"] if n[0] == "pass"]
    # 24 nights for each of B and C, and two more, for the real 0 and the real gap: none was repeated by the second session
    assert len(passed) == 2 * (NIGHTS + 2)


def test_every_copy_has_an_mlflow_of_its_own(ran):
    assert all(len(set(three)) == 1 for three in ran["addresses"])
    assert len(ran["addresses"]) == 2 + 2 * (len(tool.FAULTS) + 1)  # the pass and each case


def test_every_fault_meets_every_policy(ran):
    kinds = ran["cases"].reset_index().groupby("policy")["fault"].agg(set)
    assert all(kinds[p] == {*tool.FAULTS, tool.OUTAGE} for p in "ABC")
    first = ran["summary"].set_index(["policy", "check", "fault"])["days_to_first_right_mean"]
    assert first["A", "weekly", tool.ZERO] == 3 and np.isnan(first["A", "monthly", tool.ZERO])  # not detected is not recovered
    assert ran["summary"]["injected"].tolist() == [1] * len(ran["summary"])
    # June 2018 of this world has the Mondays 4, 11 and 18, one first day of a month, and nobody looks at B and C by habit.
    routine = ran["summary"].groupby(["policy", "check"])["routine_checks_in_the_year"].agg(set)
    assert routine.to_dict() == {("A", "daily"): {NIGHTS}, ("A", tool.EVENING): {NIGHTS}, ("A", "weekly"): {3}, ("A", "monthly"): {1}, **{(p, check): {0} for p in "BC" for check in (tool.SYSTEM, *tool.ANSWERED)}}
    marked = ran["summary"].groupby("scenario")["check"].agg(set).to_dict()
    assert marked == {tool.MAIN_RUN: {*tool.CHECKS, tool.SYSTEM}, tool.SECONDARY: {tool.EVENING, *tool.ANSWERED}}


# --- the secondary scenarios (protocol, change 44) --------------------------------------------------------------------
def test_policy_a_that_checks_before_the_forecast(ran):
    a = ran["cases"].loc["A", tool.EVENING]
    data = a.loc[list(tool.FAULTS)]
    assert (data["detected_on"] == str(FAULT_DAY.date())).all() and (data["corrected"] == tool.IN_TIME).all() and (data["next_day_forecast"] == "right").all()
    assert data[["wrong_days", "missing_days", "recovery_days", "checks", "corrections", "reruns", "manual_actions", "routine_checks_while_open"]].values.tolist() == [[0, 0, 0, 0, 1, 0, 1, 1]] * 5
    assert (data["memory_clean_again_on"] == "2018-06-09").all() and data["rerun_error"].isna().all()
    # The wrong value was removed before the forecast was issued: that is "blocked" (protocol, section 4), so nobody missed it.
    assert data["blocked"].eq(True).all() and data["real_demand_of_missed"].isna().all()
    later = ran["cases"].loc["A"].loc[["weekly", "monthly", "daily"]]
    assert later.loc[(slice(None), list(tool.FAULTS)), "blocked"].eq(False).all()
    assert later.xs(tool.TEN_TIMES, level="fault")["real_demand_of_missed"].eq(tool.Feed(ran["s"]).number(FAULT_DAY)).all()
    assert ran["summary"].set_index(["policy", "check", "fault"]).loc[("A", tool.EVENING), "blocked"].dropna().tolist() == [1] * 5
    # After the check of the 8th: the next one sees that there is no forecast for the 9th, and makes it late.
    lost = a.loc[tool.OUTAGE]
    assert (lost["detected_on"], lost["missing_days"], lost["wrong_days"], lost["corrections"], lost["reruns"], lost["rerun_error"], lost["outcome"]) == ("2018-06-09", 1, 0, 0, 1, 0, "recovered")


def test_what_the_list_does_not_show_the_evening_check_does_not_show_either(ran, tmp_path):
    s, feed = {**ran["s"], "extreme_value_ratio": 99}, tool.Feed(ran["s"])
    tool.traditional_setup(tmp_path / "script", s, feed)
    clean = nightly.loop_results(ran["study"] / "runs/A/ops.yaml")[0][nightly.SHOWN]
    row = tool.traditional_case(tmp_path / "script", tool.Case(s, feed, clean, "A", tool.EVENING, tool.TEN_TIMES, FAULT_DAY))
    assert not row["blocked"] and row["real_demand_of_missed"] == feed.number(FAULT_DAY)
    assert not row["detected"] and row["wrong_days"] == 7 and row["outcome"] == tool.NOT_RECOVERED and row["wrong_number_in_data_at_the_end"]


def test_a_stop_that_is_answered_late_is_missing_days(ran):
    for name in "BC":
        for check, missing, acts in ((tool.NEXT_MORNING, 1, "2018-06-09"), (tool.NEXT_MONDAY, 3, "2018-06-11")):
            t, main = ran["cases"].loc[name, check], ran["cases"].loc[name, tool.SYSTEM]
            data = t.loc[list(tool.FAULTS)]
            assert (data["missing_days"] == missing).all() and (data["wrong_days"] == 0).all() and (data["recovery_days"] == missing).all()
            assert (data["corrected_on"] == acts).all() and (data["corrected"] == tool.LATE).all() and (data["detected_on"] == str(FAULT_DAY.date())).all()
            same = ["checks", "corrections", "reruns", "confirmations", "manual_actions", "rerun_error"]
            assert data[same].equals(main.loc[list(tool.FAULTS), same])
            pd.testing.assert_series_equal(t.loc[tool.OUTAGE].drop("scenario"), main.loc[tool.OUTAGE].drop("scenario"), check_names=False)  # the scheduled run makes it up


@pytest.mark.parametrize("fault, check", [(tool.MISSING, tool.NEXT_MONDAY)])
def test_the_real_loop_gives_what_is_derived_for_a_late_answer(ran, follow, tmp_path, fault, check):
    case = follow.case(fault)
    derived = tool.answered_late({"row": follow(fault, case=case), "days": case.days}, check, ran["s"])
    acts = pd.Timestamp(derived["row"]["corrected_on"])
    config = tool.place(tool.copy_home(tmp_path / "snapshot", tmp_path / "late"))
    days, same_again, late = answered_for_real(config, ran["s"], case.feed, case.clean, json.loads((ran["tmp"] / "memory.json").read_text()), fault, FAULT_DAY, acts)
    assert [(d["date"], d["status"]) for d in derived["days"]] == [(d["date"], d["status"]) for d in days]
    assert derived["row"]["memory_clean_again_on"] == str(same_again.date())
    assert list(late) == ["2018-06-09", "2018-06-10", "2018-06-11"] and max(late.values()) <= 1e-8


def test_the_real_loop_of_c_gives_what_is_derived_for_a_late_answer(ran, tmp_path):
    main, = json.loads(tool.case_file(ran["out"], FAULT_DAY, "C", tool.ZERO).read_text())["cases"]
    derived = tool.answered_late(main, tool.NEXT_MONDAY, ran["s"])
    models = ran["out"] / "work" / "pass" / "C"  # the models of the pass, where MLflow looks for them
    models.mkdir(parents=True)
    (models / "artifacts").symlink_to(ran["tmp"] / "artifacts-C")
    clean = nightly.loop_results(ran["study"] / "runs/C/ops.yaml")[0][nightly.SHOWN]
    try:
        config = tool.place(tool.copy_home(ran["tmp"] / "snapshot-C", tmp_path / "late"))
        days, same_again, late = answered_for_real(config, ran["s"], tool.Feed(ran["s"]), clean, json.loads((ran["tmp"] / "memory-C.json").read_text()), tool.ZERO, FAULT_DAY, day(10))
        made = {r["event"] for r in nightly.query(config, f"SELECT event FROM model_events WHERE date > '{day(8).date()}'")}
    finally:
        shutil.rmtree(ran["out"] / "work")
    assert [(d["date"], d["status"]) for d in derived["days"]] == [(d["date"], d["status"]) for d in days]
    assert derived["row"]["memory_clean_again_on"] == str(same_again.date()) and len(late) == 3 and max(late.values()) <= 1e-8
    assert made & {"comparison", "proposal", "promote", "reject", "train"}, made  # it caught up through a decision of C


def stops_on(*gaps, end="2021-12-31"):
    found = pd.DataFrame([{"policy": name, "night": str((pd.Timestamp(d) + tool.ONE_DAY).date()), "day": d, "why": why} for name in "BC" for d, why in gaps], columns=["policy", "night", "day", "why"])
    return tool.real_gaps(found, {"policies": {"A": "once", "B": "scheduled", "C": "pool"}, "end": end}).set_index(["policy", "check"])


def test_a_day_the_source_lacks_is_counted_apart_by_when_it_is_answered():
    """Protocol, change 52: a Friday without a number, in a made-up year."""
    t = stops_on(("2021-07-02", "real gap"), ("2021-08-06", "real 0"))
    assert set(t["fault"]) == {tool.REAL_GAP} and (t["days"] == 1).all() and sorted(set(t.index.get_level_values("policy"))) == ["B", "C"]
    for name in "BC":
        assert t.loc[(name, tool.SYSTEM), ["missing_days", "scenario"]].tolist() == [0, tool.MAIN_RUN] and pd.isna(t.loc[(name, tool.SYSTEM), "missing_dates"])
        assert t.loc[(name, tool.NEXT_MORNING), ["missing_days", "missing_dates", "scenario"]].tolist() == [1, "2021-07-03", tool.SECONDARY]
        assert t.loc[(name, tool.NEXT_MONDAY), ["missing_days", "missing_dates"]].tolist() == [3, "2021-07-03; 2021-07-04; 2021-07-05"]


def test_a_year_that_lacks_no_day_has_rows_of_0_and_no_day_is_counted_twice():
    t = stops_on(("2021-08-06", "high demand"))
    assert len(t) == 6 and (t[["days", "stops", "missing_days"]] == 0).all(axis=None) and t["missing_dates"].isna().all()
    # The Saturday after the Friday is lacking too: nobody was there, so it is the same wait until Monday.
    t = stops_on(("2021-07-02", "real gap"), ("2021-07-03", "real gap"))
    assert t.loc["B", "missing_days"].to_dict() == {tool.SYSTEM: 0, tool.NEXT_MORNING: 2, tool.NEXT_MONDAY: 3}
    assert stops_on(("2021-07-02", "real gap"), end="2021-07-04").loc[("B", tool.NEXT_MONDAY), "missing_days"] == 2  # no forecast after the year


@pytest.mark.parametrize("check, missing", [(tool.NEXT_MORNING, 1), (tool.NEXT_MONDAY, 3)])
def test_the_real_loop_waits_for_the_answer_about_a_day_the_source_lacks(tmp_path, empty_mlflow, monkeypatch, check, missing):  # noqa: F811
    monkeypatch.setattr("mlflow.utils.environment._infer_requirements", lambda *a, **k: ["mlflow"])
    monkeypatch.setattr(received, "add_version", lambda home, path, sha256, cache=None: {"dvc_md5": "0", "size": 0, "sha256": sha256, "file": "received.csv"})
    old, s = mlflow.get_tracking_uri(), world(tmp_path, gap=FAULT_DAY)
    feed, last = tool.Feed(s), day(12)

    def started(name):
        home = tmp_path / name / "runs" / "B"
        home.mkdir(parents=True)
        shutil.copyfile(empty_mlflow, home / "mlflow.db")
        config = nightly.write_config(home, "B", s)
        (home / "data.csv").write_bytes(feed.evening(START - tool.ONE_DAY))
        nightly.begin(config)
        return config

    def night(config, d, arrived):
        (config.parent / "data.csv").write_bytes(feed.evening(arrived))
        nightly.one_night(config, d, arrived=arrived)

    def answered(config, d, arrived):
        while True:
            try:
                return night(config, d, arrived)
            except (policies.UnusualValue, policies.UnknownDays) as stop:
                nightly.answer(config, stop)

    try:
        main = started("main")
        for d in pd.date_range(START, last):
            answered(main, d, d - tool.ONE_DAY)
        late, stopped, acts = started("late"), FAULT_DAY + tool.ONE_DAY, tool.first_check(check, FAULT_DAY)
        for d in pd.date_range(START, FAULT_DAY):
            answered(late, d, d - tool.ONE_DAY)
        for today in pd.date_range(FAULT_DAY, acts - tool.ONE_DAY):  # every evening until then: nobody is there
            with pytest.raises(policies.UnknownDays):
                night(late, stopped, today)
        lost = [d for d in pd.date_range(START, acts) if tool.loop_forecast(late, d) is None]
        for d in pd.date_range(stopped, acts):
            answered(late, d, acts - tool.ONE_DAY)
        for d in pd.date_range(acts + tool.ONE_DAY, last):
            answered(late, d, d - tool.ONE_DAY)
        assert all(tool.loop_forecast(main, d) is not None for d in pd.date_range(START, last))
        assert max(tool.difference(tool.loop_forecast(late, d), tool.loop_forecast(main, d)) for d in pd.date_range(START, last)) <= s["agreement_tolerance"]
    finally:
        mlflow.set_tracking_uri(old)
    row = stops_on((str(FAULT_DAY.date()), "real gap"), end=s["end"]).loc[("B", check)]
    assert len(lost) == missing == row["missing_days"] and "; ".join(str(d.date()) for d in lost) == row["missing_dates"]


def second_c_against_a(t):
    lost, other = (t.index[(t["policy"] == "C") & t["detail"].str.startswith(f"against {x}")][0] for x in "BA")
    t.loc[lost] = t.loc[other]
    return t


REVIEWED = {  # what an outside reviewer got through: table, what was left of it
    "controls without their verdict": ("controls", lambda t: t.drop(columns="verdict")),
    "controls without the advice": ("controls", lambda t: t.drop(columns="recommended_in_main_run")),
    "cases without their scenario": ("cases", lambda t: t.drop(columns="scenario")),
    "summary without its scenario": ("summary", lambda t: t.drop(columns="scenario")),
    "one wrong day for another": ("wrong_days", lambda t: pd.concat([t.iloc[:-1], t.iloc[[-2]]])),
    "C against A for C against B": ("criteria", second_c_against_a),
}


def test_a_part_of_the_results_is_not_a_finished_study(ran, tmp_path, monkeypatch):
    s = ran["s"]
    out = shutil.copytree(ran["out"], tmp_path / "out", ignore=shutil.ignore_patterns(nightly.SEAL))
    write = nightly.write
    monkeypatch.setattr(tool, "write", lambda path, text: write(path, "".join(text.splitlines(True)[:-1]) if path.name == "controls.csv" else text))
    with pytest.raises(SystemExit, match="controls.csv: line 50 .*49 lines, expected 50|controls.csv: line 49 .*48 lines, expected 49"):
        tool.run_study(out, ran["study"], s, FAULT_DAY.day, IDENTITY, own_process=False)
    assert not (out / nightly.SEAL).exists()
    shutil.copyfile(ran["out"] / "controls.csv", out / "controls.csv")
    look = lambda: tool.incomplete_tables(out, ran["study"], s, FAULT_DAY.day, IDENTITY)  # noqa: E731
    assert look() == ""
    made = nightly.as_text(tool.derived(out, ran["study"], s, FAULT_DAY.day, IDENTITY))
    assert set(made) == {p.stem for p in out.glob("*.csv")}  # so every table is held against its evidence
    for name, text in made.items():
        path = out / f"{name}.csv"
        for way, left in damaged(text).items():
            path.unlink() if left is None else path.write_text(left)
            assert path.name in nightly.unlike(out, made), (name, way)
        path.write_text(text)
    for what, (name, change) in REVIEWED.items():
        path = out / f"{name}.csv"
        t = change(pd.read_csv(path))
        t.to_csv(path, index=False)
        assert path.name in nightly.unlike(out, made), what
        path.write_text(made[name])
    # What was measured has files of its own: without them, or with another number in them, nothing can be said.
    for name in ("restored", "script_time"):
        path = out / "measured" / f"{name}.json"
        kept = path.read_text()
        for left in (None, "", kept[: len(kept) // 2], kept.replace("0.", "1.", 1), kept.replace(": ", ": -", 2)):
            path.unlink() if left is None else path.write_text(left)
            assert left != kept and f"{path} is not there, or not as it was measured" in look()
        path.write_text(kept)
    # A case file that is gone, and the command itself on a study that was sealed without a table.
    case = tool.case_file(out, FAULT_DAY, "C", tool.ZERO)
    case.rename(tmp_path / "away")
    assert f"{case} is not there" in look()
    (tmp_path / "away").rename(case)
    (out / "controls.csv").unlink()
    write(out / "study.yaml", "a: 1\n")
    write(out / nightly.LIBRARIES, json.dumps(nightly.installed()))
    write(out / nightly.SEAL, json.dumps(nightly.digests(out)))
    for where, name, answer in ((nightly, "check_commit", IDENTITY["commit"]), (tool, "same_origin", None), (tool, "known_study", {"values": s, "commit": "c"}), (nightly, "same_study", None)):
        monkeypatch.setattr(where, name, lambda *a, answer=answer: answer)
    monkeypatch.setattr(nightly.study, "data_version", lambda: {k: v for k, v in IDENTITY.items() if k != "commit"})
    monkeypatch.setattr(sys, "argv", ["x", "--policy-study", str(ran["study"]), "--output", str(out), "--day", "8"])
    with pytest.raises(SystemExit, match="controls.csv is not there"):
        tool.main()
    # The same of the run without faults: a table that its own seal does not miss.
    study = shutil.copytree(ran["study"], tmp_path / "study", ignore=shutil.ignore_patterns("runs", "hospital.csv"))
    (study / "runs").symlink_to(ran["study"] / "runs")
    nightly.finish(study, nightly.KIND, 2018)
    monkeypatch.setattr(sys, "argv", ["x", "--policy-study", str(study), "--output", str(tmp_path / "other")])
    with pytest.raises(SystemExit, match="hospital.csv is not there"):
        tool.main()
    assert not (tmp_path / "other").exists()


def test_a_failed_restoration_that_was_cut_while_it_was_written_does_not_pass(ran, tmp_path, monkeypatch):
    """0.123 was cut to "0." in the first write, read back as 0 and sealed."""
    out = shutil.copytree(ran["out"], tmp_path / "out", ignore=shutil.ignore_patterns(nightly.SEAL, "restored.json"))  # not measured yet
    real, real_write = tool.restored, tool.write
    monkeypatch.setattr(tool, "restored", lambda work, original, commit, name, night: {**real(work, original, commit, name, night), "largest_difference": 0.123 if name == "C" else 0.0})
    monkeypatch.setattr(tool, "write", lambda path, text: real_write(path, text[: text.rindex("0.123") + 2] if path.name.startswith("restored") and "0.123" in text else text))
    with pytest.raises(SystemExit, match="restored.json is not there, or not as it was measured"):
        tool.run_study(out, ran["study"], ran["s"], FAULT_DAY.day, IDENTITY, own_process=False)
    assert not (out / nightly.SEAL).exists()


@pytest.mark.parametrize("values", [{"night_seconds": -1.0}, {"night_seconds": np.nan}, {"night_seconds": np.inf}, {"night_seconds": None}, {"night_seconds": "1"}, {}])
def test_a_measured_number_must_be_one(tmp_path, values):
    with pytest.raises(SystemExit, match="script_time.*night_seconds"):
        tool.keep_measured(tmp_path, "script_time", {"setup_seconds": 1.0, **values}, ("setup_seconds", "night_seconds"))
    assert not list(tmp_path.iterdir())


def test_only_a_night_that_stopped_at_once_can_be_answered_late(ran):
    kept = json.loads(tool.case_file(ran["out"], FAULT_DAY, "B", tool.ZERO).read_text())["cases"][0]
    unseen = {"row": {**kept["row"], "detected": False}, "days": kept["days"]}
    assert tool.answered_late(unseen, tool.NEXT_MONDAY, ran["s"]) == {"row": {**unseen["row"], "check": tool.NEXT_MONDAY}, "days": kept["days"]}
    with pytest.raises(RuntimeError, match="stopped before its forecast"):
        tool.answered_late({"row": {**kept["row"], "blocked": False}, "days": kept["days"]}, tool.NEXT_MONDAY, ran["s"])
    with pytest.raises(RuntimeError, match="Nobody could answer"):
        tool.answered_late(kept, tool.NEXT_MONDAY, {**ran["s"], "end": "2018-06-11"})


@pytest.mark.parametrize("column", ["outcome", "wrong_days", "missing_days", "total_deviation"])
def test_a_case_without_a_number_of_the_verdict_is_refused(ran, column):
    """An empty total deviation was added as 0, and the fault then did less harm."""
    cases, feed = pd.read_csv(ran["out"] / "cases.csv"), tool.Feed(ran["s"])
    row = cases.index[(cases["policy"] == "C") & (cases["check"] == tool.SYSTEM) & (cases["fault"] == tool.ZERO)]
    cases[column] = cases[column].astype(object)
    cases.loc[row, column] = None
    for judge in (tool.verdicts, tool.controls):
        with pytest.raises(SystemExit, match=f"without a number that the verdict needs: .*'C', 'system', '{tool.ZERO}'"):
            judge(cases, ran["s"], feed, FAULT_DAY.day)


def test_the_controls_to_recommend_and_whether_that_still_holds(ran):
    t = pd.read_csv(ran["out"] / "controls.csv").set_index(["policy", "check", "check_of_A", "fault"]).sort_index()
    assert len(t) == 2 * 4 * 6
    data = list(tool.FAULTS)
    for name in "BC":
        main = t.loc[name, tool.SYSTEM, "weekly"]
        assert (main.loc[data, "verdict"] == tool.LESS).all() and main.loc[data, "recommended_in_main_run"].eq(True).all() and not main.loc[tool.OUTAGE, "recommended_in_main_run"] and main["still_holds"].isna().all()
        evening = t.loc[name, tool.SYSTEM, tool.EVENING]
        assert (evening["verdict"] == tool.SAME).all() and evening.loc[data, "still_holds"].eq(False).all() and pd.isna(evening.loc[tool.OUTAGE, "still_holds"])
        assert t.loc[name, tool.NEXT_MORNING, "weekly"].loc[data, "still_holds"].eq(True).all()
        monday = t.loc[name, tool.NEXT_MONDAY, "weekly"].loc[tool.ZERO]  # three missing days against three wrong ones: apart, and no weights
        assert monday[["wrong_days", "missing_days", "wrong_days_of_A", "missing_days_of_A", "verdict"]].tolist() == [0, 3, 3, 0, tool.LESS]
    cases = pd.read_csv(ran["out"] / "cases.csv")
    less = tool.controls(cases[~((cases["check"] == tool.EVENING) & (cases["fault"] == tool.ZERO))], ran["s"], tool.Feed(ran["s"]), FAULT_DAY.day)
    assert less.loc[less["verdict"] == tool.NOT_ENOUGH, ["check_of_A", "fault"]].values.tolist() == [[tool.EVENING, tool.ZERO]] * 2


# --- policy A ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("fault", [tool.MISSING, tool.NEGATIVE, tool.TEN_TIMES, tool.ZERO])
def test_policy_a_is_wrong_until_the_next_check(ran, fault):
    a = ran["cases"].loc["A"].xs(fault, level="fault").loc[list(tool.CHECKS)]
    assert a["next_day_forecast"].tolist() == ["wrong"] * 3 and not a["blocked"].any()
    assert a["wrong_days"].to_dict() == {"daily": 1, "weekly": 3, "monthly": 7}  # 9 June; 9 to 11 June; the whole week the average remembers
    assert a.loc["daily", "recovery_days"] == 1 and a.loc["weekly", "recovery_days"] == 3
    assert a.loc["weekly", "detected_on"] == "2018-06-11" and fault in a.loc["weekly", "detected_by"]
    assert a.loc[["daily", "weekly"], ["checks", "corrections", "reruns", "confirmations", "manual_actions"]].values.tolist() == [[0, 1, 1, 0, 2]] * 2  # the check itself is one of the routine
    assert a.loc[["daily", "weekly"], "routine_checks_while_open"].tolist() == [1, 1] and a.loc[["daily", "weekly"], "rerun_error"].tolist() == [0, 0]
    assert a.loc[["daily", "weekly"], "equal_after_correction"].tolist() == [True, True]
    # 1 July is after the end: nobody finds it. The forecasts agree again, and that is still not a recovery.
    assert not a.loc["monthly", "detected"] and np.isnan(a.loc["monthly", "recovery_days"])
    assert a.loc["monthly", ["outcome", "followed_until"]].tolist() == [tool.NOT_RECOVERED, ran["s"]["end"]] and a.loc["weekly", "outcome"] == "recovered"


def test_the_errors_of_policy_a_are_the_wrong_number_over_seven(ran):
    a, y = ran["cases"].loc["A", "weekly"], tool.Feed(ran["s"]).rows[FAULT_DAY].decode().strip().split(",")
    real = int(y[-1]) + int(y[-2])
    assert a.loc[tool.TEN_TIMES, "largest_error_median"] == pytest.approx(9 * real / 7)
    assert a.loc[tool.NEGATIVE, "largest_error_median"] == pytest.approx(2 * real / 7)
    assert a.loc[tool.ZERO, "largest_error_median"] == pytest.approx(real / 7)


def test_a_day_entered_twice_moves_every_later_row_of_policy_a(ran):
    a = ran["cases"].loc["A"].xs(tool.TWICE, level="fault").loc[list(tool.CHECKS)]
    # The second row is read as the 15th, so the 8th is right; from the 9th on every row stands a week too late.
    assert a["next_day_forecast"].tolist() == ["right"] * 3 and not a["blocked"].any()  # right by luck: nothing stopped it
    assert a.loc["daily", ["wrong_days", "recovery_days"]].tolist() == [0, 0]
    assert a.loc["weekly", ["wrong_days", "first_bad_day", "recovery_days"]].tolist() == [2, "2018-06-10", 2]


def test_a_script_that_fails_is_a_missing_forecast_and_not_an_error_of_the_study(ran, tmp_path, monkeypatch):
    s, feed = ran["s"], tool.Feed(ran["s"])
    tool.traditional_setup(tmp_path / "script", s, feed)
    clean = nightly.loop_results(ran["study"] / "runs/A/ops.yaml")[0][nightly.SHOWN]
    real = tool.sources.load

    def fails(cfg):  # what the loader does when the moved rows reach the end of the month
        lines = Path(cfg["path"]).read_bytes().splitlines()
        if any(a == b for a, b in zip(lines, lines[1:])):
            cells = lines[-1].split(b",")
            may, june = (lines[0].split(b",").index(m) for m in (b"May", b"June"))
            cells[may], cells[june] = cells[june], cells[may]
            Path(cfg["path"]).write_bytes(b"\n".join([*lines[:-1], b",".join(cells)]) + b"\n")
        return real(cfg)

    monkeypatch.setattr(tool.sources, "load", fails)
    row = tool.traditional_case(tmp_path / "script", tool.Case(s, feed, clean, "A", "weekly", tool.TWICE, FAULT_DAY))
    assert (row["missing_days"], row["wrong_days"], row["recovery_days"]) == (3, 0, 3) and row["next_day_forecast"].startswith("script failed: ValueError")
    assert "no forecast" in row["detected_by"] and row["blocked"] and row["detected_on"] == "2018-06-11"  # nobody was told before

    monkeypatch.setattr(tool.sources, "load", lambda cfg: (_ for _ in ()).throw(ValueError("unrelated bug")))
    with pytest.raises(ValueError, match="unrelated bug"):
        tool.traditional_case(tmp_path / "script", tool.Case(s, feed, clean, "A", "weekly", tool.TWICE, FAULT_DAY))


def test_a_wrong_number_is_found_also_when_the_real_one_is_on_the_list(ran):
    """The person sees one warning about a high number and holds it against the source. They do not know that the real
    number raises the same warning."""
    s, feed = {**ran["s"], "extreme_value_ratio": 1.1}, tool.Feed(ran["s"])
    monday, yesterday = day(10), day(9)
    assert (tool.TEN_TIMES, FAULT_DAY) in tool.checklist(feed.evening(yesterday), yesterday, s)
    case = tool.Case(s, feed, None, "A", "weekly", tool.TEN_TIMES, FAULT_DAY)
    assert case.look(monday, has_forecast=True) and case.detected_by == "checklist: one zero too many"
    assert case.work == {"checks": 0, "corrections": 1, "reruns": 1} and case.routine == 1
    assert not tool.Case(s, feed, None, "A", "weekly", tool.OUTAGE, FAULT_DAY).look(monday, has_forecast=True)  # that number is right


def test_moved_rows_end_in_an_error_at_the_end_of_the_month(ran, tmp_path):
    feed = tool.Feed(ran["s"])
    tool.traditional_setup(tmp_path / "script", ran["s"], feed)
    (tmp_path / "script" / "data.csv").write_bytes(feed.evening(day(NIGHTS - 1), FAULT_DAY, tool.TWICE))
    with pytest.raises(ValueError, match="tháng/năm"):
        tool.traditional_night(tmp_path / "script", day(NIGHTS))
    assert not (tmp_path / "script" / "forecasts.csv").exists()


# --- policies B and C -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("policy", ["B", "C"])
def test_the_loop_stops_the_same_evening_and_its_store_is_clean_the_next(ran, policy):
    for fault, check in STOPPED_AT_ONCE.items():
        row = ran["cases"].loc[(policy, tool.SYSTEM, fault)]
        assert row["detected_on"] == str(FAULT_DAY.date()) and row["detected_by"] == check and row["blocked"]
        assert row[["wrong_days", "missing_days", "recovery_days", "checks", "corrections", "reruns", "confirmations"]].tolist() == [0, 0, 0, 1, 1, 1, 0]
        assert row["memory_clean_again_on"] == "2018-06-09" and row["nights_run"] == 1 and row["outcome"] == "recovered"
        assert (policy, "weekly", fault) not in ran["cases"].index  # nothing left for a weekly check to find


def test_an_extra_zero_that_the_limit_lets_through_is_followed_to_the_end(ran, follow):
    """The loop gets a limit that ten times the demand does not reach. The person keeps the usual one, to have something to find."""
    def lenient(ops):
        ops["policy"]["extreme_value_ratio"] = 99

    alone, monday = (follow(tool.TEN_TIMES, check, lenient) for check in (tool.SYSTEM, "weekly"))
    assert not alone["detected"] and alone["blocked"] is False and alone["recovery_days"] is None and alone["correct_again_on"] is None
    assert alone["manual_actions"] == 0 and alone["next_day_forecast"] == "wrong" and alone["real_demand_of_missed"] == tool.Feed(ran["s"]).number(FAULT_DAY)
    assert alone["wrong_number_in_data_at_the_end"] and alone["wrong_number_in_model_at_the_end"] and not (monday["wrong_number_in_data_at_the_end"] or monday["wrong_number_in_model_at_the_end"])
    assert (alone["outcome"], alone["followed_until"], alone["nights_run"]) == (tool.NOT_RECOVERED, ran["s"]["end"], NIGHTS - 8)
    assert (monday["detected_on"], monday["detected_by"], monday["corrections"], monday["checks"], monday["routine_checks_while_open"]) == ("2018-06-11", "checklist: one zero too many", 1, 0, 1)
    # The row is right again. The errors made with the wrong number are kept, and move the interval for as long as they count.
    assert monday["wrong_days_after_correction"] > 0 and not monday["equal_after_correction"]
    # Twelve scores move the interval. The last wrong one is that of the 11th and the gap of the 17th has none, so every
    # wrong score has left before the forecast of the 25th at the latest. Here the last one that counts leaves a day earlier.
    assert monday["largest_error_after_correction"] >= monday["rerun_error"]
    assert (monday["last_bad_day"], monday["difference_ends_on"]) == ("2018-06-23", "2018-06-24")
    # The forecast of that Monday was made again from the right file: the middle is right, the interval still has the old errors.
    assert (monday["reruns"], monday["reruns_right"]) == (1, 0) and 0 < monday["rerun_error"] < alone["largest_error"]


def test_the_forecast_made_again_comes_from_the_model_of_that_night(ran, follow, monkeypatch):
    asked, real = [], tool.restore_night.forecast_again

    def again(recipe, path):
        asked.append((recipe["forecast_date"], path.read_bytes()))
        return real(recipe, path)

    monkeypatch.setattr(tool.restore_night, "forecast_again", again)
    # The night itself saw nothing, so the only wrong thing is what the person corrects.
    row = follow(tool.TEN_TIMES, "weekly", lambda ops: ops["policy"].update(extreme_value_ratio=99))
    assert asked == [("2018-06-11", tool.Feed(ran["s"]).evening(day(9)))] and row["reruns"] == 1


@pytest.mark.parametrize("error", [ValueError("unrelated bug"), TypeError("unrelated bug"), ArithmeticError("unrelated bug"), policies.InvalidForecast("unrelated bug"), DataValidationError("- schema: unrelated bug"),
                                   about(DataValidationError("unrelated bug"), non_negative=[FAULT_DAY], schema=[]), about(DataValidationError("unrelated bug"), non_negative=[day(6)])])
@pytest.mark.parametrize("fault", [tool.TWICE, tool.NEGATIVE])
def test_a_bug_of_the_loop_is_not_a_detected_fault(follow, monkeypatch, error, fault):
    def broken(*args, **kwargs):
        raise error

    monkeypatch.setattr(nightly, "one_night", broken)
    case = follow.case(fault)
    with pytest.raises(type(error), match="unrelated bug"):
        follow(fault, case=case)
    assert not case.detected_on and not case.blocked and not case.days


def test_only_the_check_of_this_fault_on_this_day_is_a_detection(ran, tmp_path):
    d, other = FAULT_DAY, day(3)
    right = {tool.MISSING: policies.UnknownDays([d]), tool.TWICE: received.LaterRow([d + tool.WEEK], d), tool.NEGATIVE: about(DataValidationError("x"), non_negative=[d]),
             tool.TEN_TIMES: policies.UnusualValue(d, 700, 70, 5), tool.ZERO: policies.UnusualValue(d, 0, 70, 5)}
    for fault in tool.FAULTS:
        assert [f for f, error in right.items() if tool.is_the_fault(error, fault, d)] == [fault]
    for fault, error in ((tool.MISSING, policies.UnknownDays([other])), (tool.MISSING, policies.UnknownDays([other, d])), (tool.TWICE, received.LaterRow([d + tool.WEEK, d + 8 * tool.ONE_DAY], d)),
                         (tool.NEGATIVE, about(DataValidationError("x"), non_negative=[d - tool.ONE_DAY])), (tool.NEGATIVE, about(DataValidationError("x"), non_negative=[other, d])),
                         (tool.NEGATIVE, about(DataValidationError("x"), non_negative=[d], unique=[])), (tool.TWICE, received.LaterRow([d + 8 * tool.ONE_DAY], d)), (tool.TEN_TIMES, policies.UnusualValue(other, 700, 70, 5))):
        assert not tool.is_the_fault(error, fault, d)
    # A row entered twice within a week of the end of the month is read as a day of the next one: the loader says so.
    feed, end = tool.Feed(ran["s"]), pd.Timestamp("2018-05-29")
    (tmp_path / "data.csv").write_bytes(feed.evening(end, end, tool.TWICE))
    with pytest.raises(ValueError) as refused:
        received.refuse_later({**ran["s"]["source"], "path": str(tmp_path / "data.csv")}, end)
    assert tool.is_the_fault(refused.value, tool.TWICE, end) and not tool.is_the_fault(refused.value, tool.TWICE, d)
    assert not tool.is_the_fault(ValueError(str(refused.value)), tool.TWICE, end)  # the same words from elsewhere


# --- the outage -------------------------------------------------------------------------------------------------------
def test_the_killed_night_leaves_nothing_and_the_next_evening_goes_on(ran):
    for policy, check in (("A", "weekly"), ("A", "monthly"), ("B", tool.SYSTEM), ("C", tool.SYSTEM)):
        row = ran["cases"].loc[(policy, check, tool.OUTAGE)]
        assert row["next_day_forecast"] == "process killed"
        assert row[["missing_days", "wrong_days", "recovery_days", "manual_actions"]].tolist() == [1, 0, 1, 0]
        assert row["memory_clean_again_on"] == "2018-06-10"
        assert row[["store_after_kill", "store_after_catching_up"]].tolist() == [tool.EQUAL] * 2 and not row["forecast_same_evening"]
        before, after, later = row[tool.SHA256]
        assert before == after != later and len(before) == len(later) == 64
        # Only the loop makes up the lost night, too late to be used.
        assert (str(row["late_forecast_right"]) == "True") == (policy != "A") and row["detected"] == (policy != "A")
        assert policy == "A" or (row["unfinished_attempts"], row["reads_given_up"], row["mlflow_left_over"]) == (1, 1, 0)
    daily = ran["cases"].loc[("A", "daily", tool.OUTAGE)]
    assert daily["detected_by"] == "checklist: no forecast" and daily[["checks", "reruns", "corrections", "recovery_days"]].tolist() == [0, 1, 0, 1]


@pytest.mark.parametrize("left", ["a row of a day to come", "an alert twice", "a changed number"])
def test_whatever_a_killed_night_leaves_in_the_store_is_seen(follow, monkeypatch, left):
    def leaves(target, config, d):
        con = sqlite3.connect(tool.store_path(config))
        with con:
            if left == "an alert twice":
                con.executemany("INSERT INTO alerts (date, rule, level) VALUES (?, 'upper_misses', 'WARNING')", [(str(FAULT_DAY.date()),)] * 2)
            elif left == "a changed number":
                con.execute("UPDATE monitoring SET score = score + 1 WHERE date = '2018-06-03'")
            else:
                con.execute("INSERT INTO night_details (forecast_date) VALUES ('2018-06-20')")
            con.execute("INSERT INTO night_runs (attempt_id, forecast_date, status) VALUES ('x', '2018-06-09', 'started')")  # the log of attempts
        con.close()
        return signal.SIGKILL

    monkeypatch.setattr(tool, "killed", leaves)
    row = follow(tool.OUTAGE)
    table, many = {"a row of a day to come": ("night_details", 1), "an alert twice": ("alerts", 2), "a changed number": ("monitoring", 1)}[left]
    for moment in ("store_after_kill", "store_after_catching_up"):
        assert row[moment].startswith(f"{table}: {many} too many") and ";" not in row[moment]
    assert row["store_sha256_before_kill"] != row["store_sha256_after_kill"]


def test_a_script_record_that_is_not_the_clean_one_is_seen(tmp_path):
    clean = pd.DataFrame([[1.0, 2, 3, 1, 2, 3]] * 3, pd.date_range("2018-06-01", periods=3))
    one, two, three = (f"2018-06-0{n},1.0,2.0,3.0\n" for n in (1, 2, 3))
    for text, found in ((one + three, ""), (one + two + three, ""), (one + three[:-1], "a half-made line"), (one * 2 + three, "a day twice"), (one + three.replace("3.0", "3.1"), "other forecasts"),
                        (one + two, "no forecast of 1 days"), ("", "no forecast of 2 days")):  # only the night of the 2nd was lost
        (tmp_path / "forecasts.csv").write_text(text)
        assert tool.script_differences(tmp_path, clean, 1e-8, clean.index[-1], clean.index[1]) == found


def test_the_script_of_a_that_loses_its_file_is_not_robust(ran, tmp_path, monkeypatch):
    s, feed = ran["s"], tool.Feed(ran["s"])
    clean = nightly.loop_results(ran["study"] / "runs/A/ops.yaml")[0][nightly.SHOWN]
    tool.traditional_setup(tmp_path / "script", s, feed)

    def empties(target, home, d):
        (home / "forecasts.csv").write_text("")
        return signal.SIGKILL

    monkeypatch.setattr(tool, "killed", empties)
    row = tool.traditional_case(tmp_path / "script", tool.Case(s, feed, clean, "A", "weekly", tool.OUTAGE, FAULT_DAY))
    assert row["store_after_kill"] == "forecasts.csv has changed" and row["store_after_catching_up"] == "no forecast of 8 days"  # 1 to 8 June


@pytest.mark.parametrize("policy", ["A", "B"])
def test_a_night_that_was_not_killed_is_no_outage(ran, follow, tmp_path, monkeypatch, policy):
    monkeypatch.setattr(tool, "killed", lambda *a: None)
    with pytest.raises(RuntimeError, match="not killed"):
        if policy == "B":
            follow(tool.OUTAGE)
        s, feed = ran["s"], tool.Feed(ran["s"])
        tool.traditional_setup(tmp_path / "script", s, feed)
        tool.traditional_case(tmp_path / "script", tool.Case(s, feed, nightly.loop_results(ran["study"] / "runs/A/ops.yaml")[0][nightly.SHOWN], "A", "weekly", tool.OUTAGE, FAULT_DAY))


def test_an_outage_is_detected_only_by_what_can_be_read(ran, follow, monkeypatch):
    row = ran["cases"].loc[("B", tool.SYSTEM, tool.OUTAGE)]
    assert row["detected_by"] == "night log: unfinished attempt; schedule: no such night" and row["detected_on"] == "2018-06-09"
    monkeypatch.setattr(tool, "signs_of_a_lost_night", lambda *a: None)
    row = follow(tool.OUTAGE)
    assert (row["detected"], row["detected_on"], row["detected_by"]) == (False, None, None) and row["store_after_kill"] == tool.EQUAL


def test_a_killed_night_is_settled_as_the_real_flow_does(ran, follow, tmp_path):  # follow: the models of the pass are readable
    """The same killed night, settled by the tool and by the start of flows.nightly_flow."""
    from bloodcast import flows

    feed, lost, logs = tool.Feed(ran["s"]), FAULT_DAY + tool.ONE_DAY, []
    config = tool.place(shutil.copytree(ran["tmp"] / "snapshot", tmp_path / "killed"))
    (config.parent / "data.csv").write_bytes(feed.evening(FAULT_DAY))
    tool.lose_the_night(tool._hold_loop, config, lost)
    with received.owned(tool.store_path(config)) as mine:
        assert mine  # the system took the lock back from the dead process
        with pytest.raises(RuntimeError, match="Another process"):
            nightly.one_night(config, lost)
    for name in ("tool", "flow"):
        copy = tool.place(shutil.copytree(config.parent, tmp_path / name))
        if name == "flow":
            with received.owned(tool.store_path(copy)):
                flows._load.fn(str(copy), recover=True).store.close()
        else:
            nightly.one_night(copy, lost)
        with sqlite3.connect(received.folder(tool.store_path(copy)) / "entries.db") as con:
            given_up = con.execute("SELECT last_read, night, after_entry, last_entry FROM recoveries").fetchall()
            left = con.execute(f"SELECT COUNT(*) FROM {received.OPEN_READS} WHERE night = ? AND id <= (SELECT MAX(last_read) FROM recoveries)", (str(lost.date()),)).fetchone()
        con.close()
        old = [{k: v for k, v in r.items() if k != "finished_at"} for r in nightly.query(copy, f"SELECT * FROM night_runs WHERE forecast_date = '{lost.date()}' AND status <> 'ok'")]
        logs.append((given_up, left, old))
        assert (received.folder(tool.store_path(copy)) / "night.lock").stat().st_size == 0  # nothing to compare in it
    assert logs[0] == logs[1] and logs[0][0][0][1] == "2018-06-09" and [r["status"] for r in logs[0][2]] == ["interrupted"]


def test_an_entry_that_another_night_may_use_is_a_difference_and_the_log_of_reads_is_not(ran, tmp_path):
    config = tool.place(shutil.copytree(ran["study"] / "runs" / "B", tmp_path / "B"))
    one, two = (tool.store_content(config, same_run=False) for _ in range(2))
    assert len(one["entries"]) == 2 and "recoveries" not in one and "reads" not in one and one == two
    log = received.folder(tool.store_path(config)) / "entries.db"

    def change(sql):
        with sqlite3.connect(log) as con:
            con.execute(sql)
        con.close()
        return tool.store_differences(tool.store_content(config, same_run=False), one)

    assert change("INSERT INTO recoveries (last_read, night, after_entry, last_entry, at) VALUES (99, '2018-06-20', 9, 9, 'x')") == ""
    # Saved while a night was open that then died: that night may use it after all, so it is as good as saved before.
    assert change("UPDATE entries SET used_from = date(used_from, '+1 day') WHERE id = 1").startswith("entries: 1 too many")
    assert change("INSERT INTO recoveries (last_read, night, after_entry, last_entry, at) SELECT 99, date(used_from, '-1 day'), 0, 1, 'x' FROM entries WHERE id = 1") == ""


def test_no_sign_is_found_where_there_is_none(ran):
    assert tool.signs_of_a_lost_night(ran["study"] / "runs/B/ops.yaml", FAULT_DAY) is None


@pytest.mark.parametrize("damage, table", [
    ("INSERT INTO night_runs (attempt_id, forecast_date, status) VALUES ('x', '2018-06-09', 'ok')", "night_runs: 1 too many"),
    ("UPDATE data_versions SET mlflow_run_id = NULL WHERE forecast_date = '2018-06-05'", "data_versions: 1 too many"),
    ("UPDATE data_versions SET mlflow_run_id = 'gone' WHERE forecast_date = '2018-06-05'", "data_versions: 1 too many"),
    ("INSERT INTO night_runs (attempt_id, forecast_date, status) VALUES ('x', '2018-06-09', 'interrupted')", "")])
def test_successful_attempts_and_links_belong_to_the_comparison(ran, tmp_path, damage, table):
    home = shutil.copytree(ran["study"] / "runs" / "B", tmp_path / "B")
    config = tool.place(home)
    before = tool.store_content(config, same_run=False)
    assert tool.lost_links(config) == ""
    with sqlite3.connect(tool.store_path(config)) as con:
        con.execute(damage)
    con.close()
    after = tool.store_content(config, same_run=False)
    assert tool.store_differences(after, before).startswith(table) and bool(tool.store_differences(after, before)) == bool(table)
    assert ("2018-06-05" in tool.lost_links(config)) == ("data_versions" in damage)


# --- evidence for the criteria of the protocol ------------------------------------------------------------------------
@pytest.mark.parametrize("asked, confirmed", [(6, 1), (10, 0)])
def test_a_night_run_again_for_a_real_day_is_counted_only_if_the_fault_caused_it(follow, monkeypatch, asked, confirmed):
    """The night asks about a real day once more than its data makes it. About day 10 the clean run was asked too."""
    real, answer, left = nightly.one_night, nightly.answer, [policies.UnusualValue(day(asked), 66.0, 60.0, 2.0)]
    mine = left[0]

    def asks(config, night, arrived=None):
        if left:
            raise left.pop()
        return real(config, night, arrived)

    monkeypatch.setattr(nightly, "one_night", asks)
    monkeypatch.setattr(nightly, "answer", lambda config, stop: [stop.day] if stop is mine else answer(config, stop))
    row = follow(tool.NEGATIVE)
    assert not left and (row["confirmations"], row["reruns_after_confirmation"]) == (confirmed, confirmed)
    assert (row["checks"], row["corrections"], row["reruns"], row["reruns_right"], row["manual_actions"]) == (1, 1, 1, 1, 3 + 2 * confirmed)


def test_every_forecast_made_again_is_compared(ran, follow, monkeypatch):
    for policy in "BC":
        rows = ran["cases"].loc[(policy, tool.SYSTEM)].loc[list(tool.FAULTS)]
        assert rows["reruns"].tolist() == rows["reruns_right"].tolist() == [1] * 5 and rows["rerun_error"].tolist() == [0] * 5
    detail = pd.read_csv(ran["out"] / "criteria.csv").set_index(["goal", "policy"]).loc["Dự báo đúng trở lại sau khi sửa", "detail"]
    assert "that are right: 10/10" in detail["A"] and all("that are right: 5/5" in detail[p] for p in "BC")  # A: daily and weekly
    # Before the forecast was issued, and late, are two numbers (protocol, change 35).
    assert "issued: right again 0/0; corrected after a forecast was issued: right again 10/10" in detail["A"]
    assert all("issued: right again 5/5; corrected after a forecast was issued: right again 0/0" in detail[p] for p in "BC")
    monkeypatch.setattr(tool.Case, "made_again", lambda *a: None)
    with pytest.raises(RuntimeError, match="1 forecasts were made again and 0 compared"):
        follow(tool.ZERO)


def test_the_criteria_say_what_happened_and_judge_only_where_the_protocol_does(ran):
    c = pd.read_csv(ran["out"] / "criteria.csv").set_index(["goal", "policy"]).sort_index()
    got = {key: tuple(row) for key, row in c.loc[c.index.get_level_values(0) != "Độ chính xác", ["result", "hits", "of"]].iterrows()}
    for name in "ABC":
        for goal in ("Hai cách tính cho cùng kết quả", "Không dùng số liệu tương lai"):
            assert got[goal, name] == ("passed", NIGHTS, NIGHTS)
        assert got["Chịu được ngắt giữa chừng", name] == ("passed", 1, 1) and got["Tái lập được", name] == ("passed", 2, 2)
        assert "same evening: 0/1" in c.loc[("Chịu được ngắt giữa chừng", name), "detail"]
        cost = ("Thời gian khôi phục, thao tác thủ công, chi phí", name)
        assert got[cost] == ("report", 6, 6)
        for text in ("main recovery time", "beside it, to the first right one", "caused by the faults is not included", "among recovered cases only", "over every injection", "training in the year", "first training 1 fits", "extra fits of the warm-up", f"{NIGHTS} whole evenings "):
            assert text in c.loc[cost, "detail"]
        assert (f"the script of A itself: {NIGHTS} nights" in c.loc[cost, "detail"]) == (name == "A") and f"nights run again for them {0 if name == 'A' else 2};" in c.loc[cost, "detail"]
        assert ("routine checks in the year {'daily': 24, 'weekly': 3, 'monthly': 1}" if name == "A" else "routine checks in the year 0;") in c.loc[cost, "detail"]
    for name in "BC":
        assert got["Chặn thiếu ngày, trùng ngày, số âm (B, C)", name] == ("passed", 3, 3)
        assert got["Chặn số 0 thay cho ô trống (B, C)", name] == ("passed", 1, 1)
        assert got["Chặn gõ thừa một số 0 (B, C)", name] == ("report", 1, 1)
        assert got["Báo nhầm (B, C)", name] == ("report", 2, NIGHTS) and "days a person had to confirm 2 (high demand 0, real 0 1, real gap 1)" in c.loc[("Báo nhầm (B, C)", name), "detail"]
        assert "2018-05-31 to 2018-06-23" in c.loc[("Báo nhầm (B, C)", name), "detail"]  # the newest day of each night
    assert [got["Dự báo đúng trở lại sau khi sửa", name][0] for name in "ABC"] == ["passed"] * 3
    assert set(c.loc["Độ chính xác", "result"]) == {"report"} and got["Cả bảng", "all"] == ("passed", 19, 19)
    # The 8th is not the day of the protocol, and every file says so.
    for path in ran["out"].glob("*.csv"):
        t = pd.read_csv(path)
        assert t.empty or set(t["day_of_the_month"]) == {"secondary (day 8)"}, path.name
    assert (tool.role_of(15), tool.role_of(22)) == ("main (day 15)", "secondary (day 22)")


def test_the_evidence_has_one_row_per_injection_and_per_outage(ran):
    faults, outages, stops, nights, again = (pd.read_csv(ran["out"] / f"{n}.csv") for n in ("faults", "outages", "false_stops", "nights", "restored"))
    assert len(faults) == 3 * len(tool.FAULTS) and not faults.duplicated(["policy", "fault", "fault_day"]).any() and len(outages) == 3
    rows = faults.set_index(["policy", "fault"])
    assert rows.loc[("A", tool.ZERO), ["check", "correct_again_on"]].tolist() == ["weekly", "2018-06-12"]
    assert set(rows.loc[["B", "C"], "correct_again_on"]) == {"2018-06-09"}
    real = tool.Feed(ran["s"]).number(FAULT_DAY)
    assert rows.loc[("A", tool.TEN_TIMES), "real_demand_of_missed"] == real and rows["real_demand_of_missed"].notna().sum() == 1  # B and C caught it
    assert stops.astype({"value": object}).fillna({"value": "unknown"})[["policy", "day", "value", "why"]].values.tolist() == [[name, str(d.date()), value, why] for name in "BC" for d, value, why in ((day(10), 0, "real 0"), (GAP, "unknown", "real gap"))]
    gaps = pd.read_csv(ran["out"] / "real_gaps.csv")  # 17 June is a Sunday, so the next morning is the Monday
    assert gaps[["policy", "check", "days", "missing_days"]].values.tolist() == [[name, check, 1, n] for name in "BC" for check, n in ((tool.SYSTEM, 0), (tool.NEXT_MORNING, 1), (tool.NEXT_MONDAY, 1))]
    assert tool.REAL_GAP not in {f for n in ("cases", "summary", "verdicts", "controls") for f in pd.read_csv(ran["out"] / f"{n}.csv")["fault"].dropna()}
    assert len(nights) == 3 * NIGHTS and (nights["last_data_day"] < nights["date"]).all() and nights.groupby("policy")["last_training_day"].nunique()["A"] == 1
    assert again[["policy", "night", "largest_difference"]].values.tolist() == [[name, night, 0] for name in "ABC" for night in ("2018-06-09", ran["s"]["end"])] and again[["data_dvc_md5", "mlflow_night_run", "mlflow_model_run"]].notna().all(axis=None)


def test_false_stops_count_a_night_once_and_every_confirmation(ran):
    out, s = ran["out"], ran["s"]
    cases, stops, nights, again = (pd.read_csv(out / f"{n}.csv") for n in ("cases", "false_stops", "nights", "restored"))
    two = pd.concat([stops, stops[stops["policy"] == "B"].iloc[:1].assign(day="2018-06-01", why="high demand")])
    row = tool.criteria(s, tool.Feed(s), [FAULT_DAY], cases, two, nights, again, ran["study"], SCRIPT).set_index(["goal", "policy"]).loc[("Báo nhầm (B, C)", "B")]
    assert row["hits"] == 2 and "had to confirm 3 (high demand 1," in row["detail"]


def test_criteria_count_what_was_not_injected_and_fail_on_one_wrong_night(ran):
    out, s, original = ran["out"], ran["s"], ran["study"]
    cases, stops, nights, again = (pd.read_csv(out / f"{n}.csv") for n in ("cases", "false_stops", "nights", "restored"))

    days = [day(10)]  # its real number is 0, so three kinds of faults cannot be made
    at = cases.assign(fault_day=str(day(10).date()))
    impossible = at["fault"].isin([tool.NEGATIVE, tool.TEN_TIMES, tool.ZERO])
    none = at[impossible].drop_duplicates(["policy", "fault"])[["policy", "fault", "fault_day"]].assign(not_injected="its number is 0")
    row = tool.criteria(s, tool.Feed(s), days, pd.concat([at[~impossible], none]), stops, nights, again, original, SCRIPT).set_index(["goal", "policy"]).loc[("Chặn thiếu ngày, trùng ngày, số âm (B, C)", "B")]
    assert (row["result"], row["hits"], row["of"]) == ("passed", 2, 2) and "could be injected 2 of 3 times" in row["detail"] and "2018-06-11" in row["detail"]
    days = [FAULT_DAY]

    def judged(goal, name="B", cases=cases, nights=nights, again=again):
        return tool.criteria(s, tool.Feed(s), days, cases, stops, nights, again, original, SCRIPT).set_index(["goal", "policy"]).loc[(goal, name)]

    zero = "Chặn số 0 thay cho ô trống (B, C)"
    let_in = cases.assign(blocked=cases["blocked"].where(cases["policy"] != "B", False), real_demand_of_missed=66.0)
    assert judged(zero, cases=let_in)["result"] == "failed"
    missed = judged("Chặn gõ thừa một số 0 (B, C)", cases=let_in)
    assert missed["result"] == "report" and missed["hits"] == 0 and "[['2018-06-08', 66.0]]" in missed["detail"]
    one = nights.index[nights["policy"] == "B"][3]
    assert judged("Không dùng số liệu tương lai", nights=nights.assign(past_only=nights.index != one))["result"] == "failed"
    assert judged("Chịu được ngắt giữa chừng", cases=cases.assign(store_after_kill="alerts: 1 too many", store_sha256_after_kill="other"))["result"] == "failed"
    assert judged("Tái lập được", nights=nights.assign(run_problem=np.where(nights.index == one, "another night", None)))["result"] == "failed"
    assert judged("Dự báo đúng trở lại sau khi sửa", "A", cases=cases.assign(equal_after_correction=cases["check"] != "daily"))["result"] == "failed"
    assert judged("Tái lập được", again=again.assign(largest_difference=2 * s["agreement_tolerance"]))["result"] == "failed"
    row = judged("Tái lập được", again=again.assign(problem="DVC does not have the data", largest_difference=np.nan))
    assert row["result"] == "failed" and "DVC does not have" in row["detail"]


def test_incomplete_evidence_gives_no_verdict(ran):
    out, s, original = ran["out"], ran["s"], ran["study"]
    tables = {n: pd.read_csv(out / f"{n}.csv") for n in ("cases", "false_stops", "nights", "restored")}

    def results(name, change=None, s=s):
        t = {**tables, **({name: change(tables[name])} if change else {})}
        c = tool.criteria(s, tool.Feed(s), [FAULT_DAY], t["cases"], t["false_stops"], t["nights"], t["restored"], original, SCRIPT)
        missing = c[c["result"] == "incomplete"]
        whole, = c.loc[c["goal"] == "Cả bảng", "result"]
        assert whole == ("passed" if missing.empty else tool.NOT_ENOUGH)
        # Nobody passes a criterion for which the evidence of one policy is not there.
        assert not (c["goal"].isin(missing["goal"]) & c["result"].eq("passed")).any()
        return set(missing.loc[~missing["detail"].str.startswith("evidence of another policy"), ["goal", "policy"]].itertuples(index=False, name=None))

    assert results("cases") == set()
    # A month taken from the injection days and from the evidence alike: how many there must be is in the configuration.
    goals = {g for g in pd.read_csv(out / "criteria.csv")["goal"] if g not in ("Độ chính xác", "Cả bảng")}
    for calendar in ({"months": 2}, {"forecast_days": NIGHTS + 1}):
        assert {g for g, _ in results("cases", s={**s, "calendar": {**s["calendar"], **calendar}})} >= goals
    outage = lambda t: (t["policy"] == "C") & (t["fault"] == tool.OUTAGE)  # noqa: E731
    lost = {("Chịu được ngắt giữa chừng", "C"), ("Thời gian khôi phục, thao tác thủ công, chi phí", "C")}
    assert results("cases", lambda t: t[~outage(t)]) == lost == results("cases", lambda t: pd.concat([t, t[outage(t)]]))
    nights = {("Hai cách tính cho cùng kết quả", "B"), ("Không dùng số liệu tương lai", "B"), ("Báo nhầm (B, C)", "B"), ("Tái lập được", "B")}
    one = lambda t: t.index == t.index[t["policy"] == "B"][5]  # noqa: E731
    assert results("nights", lambda t: t[~one(t)]) == nights == results("nights", lambda t: pd.concat([t, t[one(t)]]))
    assert results("restored", lambda t: t[t["policy"] != "A"]) == {("Tái lập được", "A")}
    for night in ("2018-06-09", ran["s"]["end"]):  # one of the two nights is not enough
        assert results("restored", lambda t, night=night: t[(t["policy"] != "C") | (t["night"] != night)]) == {("Tái lập được", "C")}

    # A row that says "could not be made" excuses nothing: the demand of the 8th is not 0, and a night can always be lost.
    def excused(fault):
        def change(t):
            hit = (t["policy"] == "C") & (t["fault"] == fault)
            return pd.concat([t[~hit], pd.DataFrame([{"policy": "C", "fault": fault, "fault_day": str(FAULT_DAY.date()), "not_injected": "so it says"}])])
        return change

    after, costs, zero = (("Dự báo đúng trở lại sau khi sửa", "C"), ("Thời gian khôi phục, thao tác thủ công, chi phí", "C"), ("Chặn số 0 thay cho ô trống (B, C)", "C"))
    assert results("cases", excused(tool.OUTAGE)) == lost and results("cases", excused(tool.ZERO)) == {after, costs, zero}
    # Missed by the system: then a person must have looked on the Monday, as a case of its own.
    unseen = lambda t: t.assign(detected_on=t["detected_on"].where(~((t["policy"] == "C") & (t["fault"] == tool.ZERO))))  # noqa: E731
    assert results("cases", unseen) == {after, costs, zero}
    weekly = lambda t: t[~((t["policy"] == "A") & (t["check"] == "monthly") & (t["fault"] == tool.ZERO))]  # noqa: E731
    assert {p for _, p in results("cases", weekly)} == {"A"}
    for name, check in (("A", tool.EVENING), ("B", tool.NEXT_MONDAY)):  # a secondary row that is gone (protocol, change 44)
        assert {p for _, p in results("cases", lambda t: t[~((t["policy"] == name) & (t["check"] == check) & (t["fault"] == tool.ZERO))])} == {name}
    assert ("Dự báo đúng trở lại sau khi sửa", "B") in results("cases", lambda t: t.assign(rerun_error=t["rerun_error"].where(t["policy"] != "B")))
    # Neither the number of reruns nor what they gave: the two were equal, 0 and 0, and nobody missed them.
    def silent(t):
        hit = (t["policy"] == "C") & (t["fault"] == tool.ZERO)
        return t.assign(reruns=t["reruns"].where(~hit, 0), rerun_error=t["rerun_error"].where(~hit))
    assert results("cases", silent) == {after}
    # An outage without its evidence, and one whose late forecast is wrong although its store is that of the clean run.
    lost_store = {("Chịu được ngắt giữa chừng", "C")}
    for column in ("store_after_kill", "store_after_catching_up", "forecast_same_evening", "late_forecast_right", *tool.SHA256):
        assert results("cases", lambda t: t.assign(**{column: t[column].astype(object).where(~outage(t))})) == lost_store, column
    for column, value in (("late_forecast_right", "False"), ("store_sha256_after_kill", "other")):
        assert results("cases", lambda t: t.assign(**{column: t[column].astype(object).where(~outage(t), value)})) == lost_store, column


def test_a_shadow_or_a_compared_model_of_the_future_is_seen(ran, tmp_path):
    """Only the model in use was checked: a shadow model trained up to the end of the year passed."""
    s, original = ran["s"], tmp_path / "study"
    shutil.copytree(ran["study"], original, ignore=shutil.ignore_patterns("artifacts*", ".dvc"))
    home = original / "runs" / "C"
    clean = tool.nights_log(original, s, IDENTITY["commit"]).query("policy == 'C'").set_index("date")
    shadow, compared = clean["shadow_version"].dropna(), clean.index[clean["compared_fits"] > 0]
    assert clean["past_only"].all() and len(shadow) and len(compared) and clean["run_problem"].isna().all() and clean["models_fitted"].sum() > 1

    def bad(where, sql, *values):
        path = home / where
        kept = path.read_bytes()
        with sqlite3.connect(path) as con:
            assert con.execute(sql, values).rowcount
        con.close()
        found = tool.nights_log(original, s, IDENTITY["commit"]).query("policy == 'C'").set_index("date")
        path.write_bytes(kept)
        return found

    run = nightly.store_state(home / "ops.yaml")["runs"][shadow.iloc[0]]["run_id"]
    found = bad("mlflow.db", "UPDATE params SET value = ? WHERE key = 'train_end' AND run_uuid = ?", s["end"], run)
    assert set(shadow.index[shadow == shadow.iloc[0]]) <= set(found.index[~found["past_only"]])
    for change in ("json_set(details, '$.learned[0][2]', '2018-06-24')", "json_set(details, '$.learned[0][1]', '2018-06-24')", "json_remove(details, '$.learned[0]')", "json_remove(details, '$.learned')"):
        found = bad("C.db", f"UPDATE model_events SET details = {change} WHERE event = 'comparison' AND date = ?", compared[0])
        assert found.index[~found["past_only"]].tolist() == [compared[0]], change

    # What the replay has and the store lacks: nobody can say what those models learned from.
    assert clean["not_in_store"].isna().all()
    for sql, on, says in (("DELETE FROM forecasts WHERE role = 'challenger' AND target_date = ?", shadow.index[0], "the forecast of the model in shadow"),
                          ("DELETE FROM model_events WHERE event = 'comparison' AND date = ?", compared[0], "the comparison")):
        found = bad("C.db", sql, on)
        assert found["not_in_store"].dropna().to_dict() == {on: says}
        t = {n: pd.read_csv(ran["out"] / f"{n}.csv") for n in ("cases", "false_stops", "nights", "restored")}
        nights = t["nights"].assign(not_in_store=t["nights"]["date"].map({on: says}).where(t["nights"]["policy"] == "C"))
        c = tool.criteria(s, tool.Feed(s), [FAULT_DAY], t["cases"], t["false_stops"], nights, t["restored"], original, SCRIPT).set_index(["goal", "policy"])["result"]
        assert c["Không dùng số liệu tương lai"].tolist() == ["incomplete"] * 3 and c["Cả bảng", "all"] == tool.NOT_ENOUGH


def test_a_night_with_the_mlflow_run_of_another_night_is_seen(ran, tmp_path):
    """The run is finished, so its link was not lost: it is only the run of the night before."""
    home = shutil.copytree(ran["study"] / "runs" / "B", tmp_path / "B", ignore=shutil.ignore_patterns("artifacts*", ".dvc"))
    config, last = home / "ops.yaml", str(day(NIGHTS - 1).date())
    assert tool.lost_links(config) == "" and tool.lost_nights(config, IDENTITY["commit"]) == {} and len(tool.lost_nights(config, "f" * 40)) == NIGHTS
    with sqlite3.connect(tool.store_path(config)) as con:
        con.execute("UPDATE data_versions SET mlflow_run_id = (SELECT mlflow_run_id FROM data_versions WHERE forecast_date = ?) WHERE forecast_date = ?", (str(day(NIGHTS - 2).date()), last))
    con.close()
    assert list(tool.lost_nights(config)) == [last] and last in tool.lost_links(config)


def test_a_recipe_that_was_changed_is_seen_for_every_night(ran, tmp_path):
    home = shutil.copytree(ran["study"] / "runs" / "B", tmp_path / "B", ignore=shutil.ignore_patterns("artifacts*", ".dvc"))
    config, night = home / "ops.yaml", str(day(3).date())  # not the one that is made again
    row, = nightly.query(config, f"SELECT recipe FROM data_versions WHERE forecast_date = '{night}'")
    path = received.recipe_path(received.folder(tool.store_path(config)), tool.sha256(row["recipe"]))
    path.chmod(0o644)
    path.write_text(row["recipe"] + " ")
    assert tool.lost_nights(config, IDENTITY["commit"]) == {night: "the file of the recipe is gone or was changed"}


def test_another_day_of_a_locked_year_comes_after_the_main_one(monkeypatch, tmp_path):
    lines = [{"event": "start", "study": "fault study, day 15", "year": 2019, "policy_study": None}]
    monkeypatch.setattr(nightly, "ledger_lines", lambda: lines)
    tool.main_day_first(2018, 8, "x")  # no tag, no order
    tool.main_day_first(2019, 15, "x")
    for more in ({}, {"policy_study": "another"}, {"policy_study": "x", "study": "fault study, day 1"}, {"policy_study": "x", "year": 2018}):
        lines.append({"event": "finished", "study": "fault study, day 15", "year": 2019, **more})
        for d in (1, 8, 22):
            with pytest.raises(SystemExit, match=f"Day {d} of 2019 comes after day 15"):
                tool.main_day_first(2019, d, "x")
    lines.append({"event": "finished", "study": "fault study, day 15", "year": 2019, "policy_study": "x"})
    tool.main_day_first(2019, 8, "x")


def test_a_skipped_fault_says_why(ran):
    feed = tool.Feed(ran["s"])
    assert not feed.can_have(GAP, tool.TEN_TIMES) and feed.why_not(GAP) == "the source has no row for the day"
    assert not feed.can_have(day(10), tool.TEN_TIMES) and feed.why_not(day(10)) == "the real demand of the day is 0"


def accepted(folder):
    """What the command asks of the run without faults, after commit, data and settings."""
    s = tool.known_study(folder)["values"]
    nightly.check_seal(folder, s["year"])
    nightly.refuse_incomplete(folder, nightly.incomplete_tables(folder, s))


def test_a_policy_study_with_an_emptied_table_is_not_finished(ran, tmp_path):
    """daily_scores.csv cut down to its header was finished, and the agreement passed on every day."""
    for path in (p for p in ran["study"].iterdir() if p.is_file()):
        shutil.copyfile(path, tmp_path / path.name)
    for evidence in ("runs", "forecasts"):
        (tmp_path / evidence).symlink_to(ran["study"] / evidence)
    nightly.finish(tmp_path, nightly.KIND, 2018)
    accepted(tmp_path)
    for name in ("daily_scores", "metrics", "monthly", "events", "comparisons"):
        kept = (tmp_path / f"{name}.csv").read_text()
        for lines in (kept.splitlines(True)[:1], kept.splitlines(True)[:-1]):
            (tmp_path / f"{name}.csv").write_text("".join(lines))
            nightly.finish(tmp_path, nightly.KIND, 2018)  # a study that wrote it so itself
            with pytest.raises(SystemExit, match=f"{name}.csv: line"):
                accepted(tmp_path)
        (tmp_path / f"{name}.csv").write_text(kept)
    t = {n: pd.read_csv(ran["out"] / f"{n}.csv") for n in ("cases", "false_stops", "nights", "restored")}
    pd.read_csv(tmp_path / "daily_scores.csv").iloc[:0].to_csv(tmp_path / "daily_scores.csv", index=False)
    c = tool.criteria(ran["s"], tool.Feed(ran["s"]), [FAULT_DAY], t["cases"], t["false_stops"], t["nights"], t["restored"], tmp_path, SCRIPT)
    assert set(c.loc[c["goal"] == "Hai cách tính cho cùng kết quả", "result"]) == {"incomplete"}


# --- what a fault costs, over every injection --------------------------------------------------------------------------
def test_the_table_of_a_fault_counts_also_the_cases_that_did_not_recover(ran):
    t = ran["summary"].set_index(["policy", "check", "fault"])
    wrong = pd.read_csv(ran["out"] / "wrong_days.csv")
    monthly, weekly = (t.loc[("A", check, tool.TEN_TIMES)] for check in ("monthly", "weekly"))
    assert monthly[["injected", "recovered", tool.NOT_RECOVERED, "wrong_days", "missing_days", "last_bad_day", "wrong_number_in_data_at_the_end", "wrong_number_in_model_at_the_end"]].tolist() == [1, 0, 1, 7, 0, "2018-06-15", 1, 0]
    assert weekly[["injected", "recovered", tool.NOT_RECOVERED, "wrong_days", "missing_days", "last_bad_day", "wrong_number_in_data_at_the_end"]].tolist() == [1, 1, 0, 3, 0, "2018-06-11", 0]
    real = tool.Feed(ran["s"]).number(FAULT_DAY)
    assert monthly["total_deviation"] == pytest.approx(7 * 9 * real / 7) and weekly["total_deviation"] == pytest.approx(3 * 9 * real / 7)  # each day is off by nine times the number, over seven
    assert t["total_deviation"].sum() == pytest.approx(wrong.loc[wrong["status"] == "wrong", "error_median"].sum())
    assert np.isnan(monthly["main_recovery_days_mean_among_recovered_cases"]) and weekly["main_recovery_days_mean_among_recovered_cases"] == 3
    assert t.loc[("A", "weekly", tool.OUTAGE), ["missing_days", "total_deviation"]].tolist() == [1, 0]  # a missing day has no deviation


def test_the_rule_for_reading_the_faults():
    def said(mine, theirs):
        return tool.verdict(*(dict(zip(("recovered", "wrong_and_missing", "total_deviation"), x)) for x in (mine, theirs)))

    base = (11, 40, 100.0)
    assert said(base, base) == said((11, 40, 100.0 * (1 + 1e-15)), base) == "như nhau"
    for better in ((12, 40, 100.0), (11, 39, 100.0), (11, 40, 99.0), (12, 0, 0.0)):
        assert (said(better, base), said(base, better)) == ("ít thiệt hại hơn", "nhiều thiệt hại hơn")
    for mixed in ((11, 319, 9.0), (10, 0, 0.0), (12, 41, 100.0)):
        assert said(mixed, base) == said(base, mixed) == "mỗi chỉ số một hướng"


def test_the_verdicts_are_per_fault_against_the_weekly_check(ran):
    v = pd.read_csv(ran["out"] / "verdicts.csv").set_index(["policy", "fault"])
    assert len(v) == 2 * 7 and set(v["against"]) == {"A, weekly check"}
    for name in "BC":
        assert v.loc[name, "verdict"].loc[list(tool.FAULTS)].tolist() == ["ít thiệt hại hơn"] * 5 and v.loc[(name, tool.OUTAGE), "verdict"] == "như nhau"
        assert pd.isna(v.loc[(name, "total"), "verdict"]) and v.loc[(name, "total"), ["injected", "recovered", "wrong_and_missing"]].tolist() == [6, 6, 1]
    cases, s = pd.read_csv(ran["out"] / "cases.csv"), ran["s"]
    look = lambda c, s=s: tool.verdicts(c, s, tool.Feed(s), FAULT_DAY.day).set_index(["policy", "fault"])["verdict"]  # noqa: E731
    less = look(cases[~((cases["policy"] == "A") & (cases["fault"] == tool.ZERO))])
    assert less[less == tool.NOT_ENOUGH].index.tolist() == [("B", tool.ZERO), ("C", tool.ZERO)]
    assert set(look(cases, {**s, "calendar": {**s["calendar"], "months": 2}}).dropna()) == {tool.NOT_ENOUGH}


def test_the_corrected_forecast_of_a_replaces_the_first_one(ran, tmp_path):
    s, feed = ran["s"], tool.Feed(ran["s"])
    tool.traditional_setup(tmp_path / "script", s, feed)
    clean = nightly.loop_results(ran["study"] / "runs/A/ops.yaml")[0][nightly.SHOWN]
    for _ in range(2):  # the folder is used by one case after another
        row = tool.traditional_case(tmp_path / "script", tool.Case(s, feed, clean, "A", "weekly", tool.TEN_TIMES, FAULT_DAY))
        used, kept = ([line.split(",") for line in (tmp_path / "script" / name).read_text().splitlines()] for name in ("forecasts.csv", "history.csv"))
        days = [d for d, *_ in used]
        assert len(days) == len(set(days)) and [d for d, *_ in kept] == ["2018-06-11"] and row["reruns_right"] == 1
        again = next(list(map(float, v)) for d, *v in used if d == "2018-06-11")
        assert again == pytest.approx(clean.loc["2018-06-11"].iloc[:3].tolist()) and float(kept[0][2]) > again[1]
    with (tmp_path / "script" / "forecasts.csv").open("a") as out:
        out.write("2018-06-11,1.0,2.0,3.0\n")
    with pytest.raises(RuntimeError, match="2 forecasts in use"):
        tool.traditional_forecast(tmp_path / "script", day(10))


def test_the_check_of_the_last_morning_takes_place(ran, follow, tmp_path):
    """As with a fault on 28 December 2018, whose only Monday is the 31st: found and corrected, without a night after it."""
    s, feed, last = ran["s"], tool.Feed(ran["s"]), day(10)  # a Monday
    tool.traditional_setup(tmp_path / "script", s, feed)
    clean = nightly.loop_results(ran["study"] / "runs/A/ops.yaml")[0][nightly.SHOWN]
    a, b = tool.Case(s, feed, clean, "A", "weekly", tool.TEN_TIMES, FAULT_DAY), follow.case(tool.TEN_TIMES, "weekly")
    a.last = b.last = last
    rows = [tool.traditional_case(tmp_path / "script", a), follow(tool.TEN_TIMES, "weekly", lambda ops: ops["policy"].update(extreme_value_ratio=99), case=b)]
    for row in rows:
        assert (row["detected_on"], row["corrections"], row["reruns"], row["routine_checks_while_open"], row["corrected"]) == ("2018-06-11", 1, 1, 1, tool.LATE)
        assert (row["followed_until"], row["nights_run"], row["outcome"]) == ("2018-06-11", 3, tool.NOT_RECOVERED) and not row["wrong_number_in_data_at_the_end"]
    assert rows[0]["reruns_right"] == 1 and (tmp_path / "script" / "forecasts.csv").read_text().splitlines()[-1].startswith("2018-06-11,")


@pytest.mark.parametrize("corrected, known", [(None, True), ("2018-06-13", True), ("2018-06-12", False)])
def test_a_model_fitted_before_the_correction_knows_the_wrong_number(ran, follow, monkeypatch, corrected, known):
    case = follow.case(tool.TEN_TIMES)
    case.corrected_on = corrected and pd.Timestamp(corrected)
    monkeypatch.setattr(nightly, "store_state", lambda c: {"champion": "2", "challenger": None, "runs": {"2": {"as_of": "2018-06-13"}}})
    monkeypatch.setattr(nightly, "query", lambda *a: [{"model_version": "2", "date": "2018-06-13"}])  # made on the evening of the 12th
    assert tool.learned_from_it(None, case) == known
    case.fault = tool.OUTAGE
    assert not tool.learned_from_it(None, case)


@pytest.mark.parametrize("damage, says", [
    ("UPDATE data_versions SET dvc_md5 = NULL", "different data"), ("UPDATE data_versions SET recipe = NULL", "no recipe"), ("UPDATE data_versions SET mlflow_run_id = 'gone'", "run of this night"),
    ("UPDATE forecasts SET git_head = 'other'", "another commit"), ("UPDATE forecasts SET model_version = '99'", "run of the model"), ("UPDATE forecasts SET forecast = forecast + 1", "different forecasts"),
    ("mlflow: DELETE FROM params", "says something else"), ("mlflow: UPDATE runs SET lifecycle_stage = 'deleted'", "run of the model"), ("cache", "DVC does not have"), ("commit", "another commit"), ("nights", "its file is gone"), ("edited", "or was changed")])
def test_a_night_whose_origin_is_lost_is_not_made_again(ran, tmp_path, damage, says):
    night = FAULT_DAY + tool.ONE_DAY
    original = tmp_path / "study"
    shutil.copytree(ran["study"] / "runs" / "B", original / "runs" / "B", ignore=shutil.ignore_patterns("artifacts*"))
    home = original / "runs" / "B"
    config = home / "ops.yaml"
    ops = yaml.safe_load(config.read_text())
    config.write_text(yaml.safe_dump({**ops, "store_dir": str(home), "mlflow_tracking_uri": f"sqlite:///{home / 'mlflow.db'}"}))
    commit = "f" * 40 if damage == "commit" else IDENTITY["commit"]
    assert damage == "commit" or tool.lost_origin(home, night, commit) == ""
    if damage == "cache":
        shutil.rmtree(received.folder(tool.store_path(config)) / ".dvc")
    elif damage in ("nights", "edited"):  # the recipe is still in SQLite, but restoring a night reads the file
        recipe, = nightly.query(config, f"SELECT recipe FROM data_versions WHERE forecast_date = '{night.date()}'")
        path = received.recipe_path(received.folder(tool.store_path(config)), hashlib.sha256(recipe["recipe"].encode()).hexdigest())
        path.chmod(0o644)
        path.unlink() if damage == "nights" else path.write_text(recipe["recipe"] + " ")
    elif damage != "commit":
        with sqlite3.connect(home / "mlflow.db" if damage.startswith("mlflow") else tool.store_path(config)) as con:
            con.execute(damage.removeprefix("mlflow: "))
        con.close()
    row = tool.restored(tmp_path / "work", original, commit, "B", night)
    assert says in row["problem"] and row["largest_difference"] is None


@pytest.mark.parametrize("damage, says", [
    (lambda k: k["identity"].update(commit="other"), "something else"), (lambda k: k["identity"].update(data_sha256="other"), "something else"), (lambda k: k["cases"].pop(), "not every check"),
    (lambda k: k["cases"][0]["row"].update(policy="B"), "another case"), (lambda k: k["cases"][1]["days"].pop(1), "days are missing"), (lambda k: k["cases"][1]["row"].update(wrong_days=0), "wrong_days not those"),
    (lambda k: k["cases"][1]["row"].update(first_bad_day=None), "first_bad_day not those"), (lambda k: k["cases"][1]["days"][0].update(status="right"), "wrong_days"),
    *((lambda k, c=c, v=v: k["cases"][1]["row"].update({c: v}), f"{c} not those of its days") for c, v in (
        ("total_deviation", 0.0), ("recovery_days", 1), ("days_to_first_right", 1), ("outcome", tool.NOT_RECOVERED), ("equal_after_correction", False), ("nights_run", 99))),
    (lambda k: k["cases"][1]["row"].update(rerun_error=1.0), "equal_after_correction"), (lambda k: k["cases"][1]["row"].update(rerun_error=None), "contradict"),
    (lambda k: k["cases"][1]["row"].update(reruns_right=0), "contradict")])
def test_a_finished_case_that_is_not_whole_is_not_used(ran, tmp_path, damage, says):
    s, feed, path = ran["s"], tool.Feed(ran["s"]), tool.case_file(ran["out"], FAULT_DAY, "A", tool.ZERO)
    identity, kept = tool.identity_of(IDENTITY, "A", tool.ZERO, FAULT_DAY), json.loads(path.read_text())
    assert len(tool.finished(path, identity, s, feed)) == len(tool.A_CHECKS) and tool.finished(tmp_path / "none.json", identity, s, feed) is None
    damage(kept)
    (tmp_path / "case.json").write_text(json.dumps(kept))
    with pytest.raises(SystemExit, match=says):
        tool.finished(tmp_path / "case.json", identity, s, feed)


# --- the parts --------------------------------------------------------------------------------------------------------
def test_the_checklist_finds_each_fault_on_its_day_and_the_real_zero_on_its_own(ran):
    feed, s = tool.Feed(ran["s"]), ran["s"]
    clean = tool.checklist(feed.evening(day(NIGHTS - 1)), day(NIGHTS - 1), s)
    assert clean == {(tool.ZERO, day(10)), (tool.MISSING, GAP)}
    ten = feed.evening(FAULT_DAY, FAULT_DAY, tool.TEN_TIMES)  # the list has no limit of its own, only the one of the loop
    assert tool.checklist(ten, FAULT_DAY, {**s, "extreme_value_ratio": 99}) == set()
    for fault in tool.FAULTS:
        assert tool.checklist(feed.evening(day(9), FAULT_DAY, fault), day(9), s) == {(fault, FAULT_DAY)}
    assert tool.checklist(feed.evening(FAULT_DAY, FAULT_DAY, tool.MISSING), FAULT_DAY, s) == {(tool.MISSING, FAULT_DAY)}  # as the last row


def test_faults_that_change_nothing_are_not_faults(ran):
    feed = tool.Feed(ran["s"])
    assert [f for f in tool.FAULTS if feed.can_have(day(10), f)] == [tool.MISSING, tool.TWICE]  # the real number is 0
    assert all(feed.can_have(FAULT_DAY, f) for f in tool.FAULTS)
    del feed.rows[FAULT_DAY]
    assert not any(feed.can_have(FAULT_DAY, f) for f in tool.FAULTS) and feed.can_have(FAULT_DAY, tool.OUTAGE)


def test_the_file_of_an_evening_holds_nothing_later_and_one_broken_row(ran):
    feed, original = tool.Feed(ran["s"]), (ran["tmp"] / "data.csv").read_bytes().splitlines(keepends=True)
    n = (FAULT_DAY - FIRST).days + 2  # the header and every row up to that day
    assert feed.evening(FAULT_DAY) == b"".join(original[:n])
    assert feed.evening(FAULT_DAY - tool.ONE_DAY, FAULT_DAY, tool.ZERO) == b"".join(original[: n - 1])
    cells = lambda fault: list(map(int, feed.evening(FAULT_DAY, FAULT_DAY, fault).splitlines()[-1].split(b",")[-2:]))  # noqa: E731
    a, b = map(int, original[n - 1].split(b",")[-2:])
    assert (cells(tool.NEGATIVE), cells(tool.TEN_TIMES), cells(tool.ZERO)) == ([-a, -b], [10 * a, 10 * b], [0, 0])


def test_a_day_whose_week_before_is_missing_too_gets_the_day_before(ran, tmp_path):
    """The script of A, the loop and the replay fill alike (protocol, change 29)."""
    from bloodcast.pipeline import _series_frame

    raw, gone = pd.read_csv(ran["tmp"] / "data.csv"), [FAULT_DAY, FAULT_DAY - tool.WEEK]
    days = pd.date_range(FIRST, day(NIGHTS - 1)).drop(GAP)
    raw[~days.isin(gone)].to_csv(tmp_path / "data.csv", index=False)
    s = {**ran["s"], "source": {**ran["s"]["source"], "path": str(tmp_path / "data.csv")}, "source_rows": ran["s"]["source_rows"] - 2}
    feed = tool.Feed(s)
    tool.traditional_setup(tmp_path / "script", s, feed)
    (tmp_path / "script" / "data.csv").write_bytes(feed.evening(FAULT_DAY))
    tool.traditional_night(tmp_path / "script", FAULT_DAY + tool.ONE_DAY)
    a, _ = tool.traditional_frame(tmp_path / "script", FAULT_DAY + tool.ONE_DAY)
    replay, _ = nightly.make_frame(s)
    loop, _ = _series_frame(tool.sources.load(s["source"]), s["target_series"])
    before = tool.Feed(ran["s"]).number(FAULT_DAY - tool.ONE_DAY)
    assert a.at[FAULT_DAY + tool.ONE_DAY, "lag_1"] == replay.at[FAULT_DAY + tool.ONE_DAY, "lag_1"] == loop[FAULT_DAY] == before
    assert tool.checklist(feed.evening(day(9)), day(9), s) >= {(tool.MISSING, d) for d in gone}


def test_days_and_checks_follow_the_calendar():
    s = {"start": "2019-01-01", "end": "2019-12-31"}
    days = tool.fault_days(s, 15)
    assert len(days) == 12 and {d.day for d in days} == {15} and days[0] == pd.Timestamp("2019-01-15")
    week = pd.date_range("2019-01-28", periods=7)
    assert [d.day for d in week if tool.CHECKS["weekly"](d)] == [28] and [d.day for d in week if tool.CHECKS["monthly"](d)] == [1]
    assert [tool.routine_checks(s, c) for c in ("weekly", "daily", "monthly", tool.SYSTEM)] == [52, 365, 12, 0]


def test_a_pass_or_a_script_that_is_not_the_finished_run_is_refused(ran, tmp_path):
    s, feed = ran["s"], tool.Feed(ran["s"])
    clean = nightly.loop_results(ran["study"] / "runs/A/ops.yaml")[0][nightly.SHOWN]
    tool.traditional_setup(tmp_path / "script", s, feed)
    took = tool.check_script(tmp_path / "script", s, feed, clean)
    assert took["nights"] == NIGHTS and took["night_seconds"] > 0
    with pytest.raises(SystemExit, match="script of policy A"):
        tool.check_script(tmp_path / "script", s, feed, clean + np.eye(*clean.shape) * 1e-6)
    (tmp_path / "pass").mkdir()
    shutil.copytree(ran["study"] / "runs" / "B", tmp_path / "pass" / "X")
    tool.check_pass(tmp_path, "X", ran["study"] / "runs" / "B", s)
    with pytest.raises(SystemExit, match="extra pass of policy X"):
        tool.check_pass(tmp_path, "X", ran["study"] / "runs" / "C", s)


def test_refusals(ran, tmp_path, monkeypatch):
    def start(study, out, *more):
        monkeypatch.setattr(sys, "argv", ["x", "--policy-study", str(study), "--output", str(out), *more])
        tool.main()

    with pytest.raises(SystemExit, match="outside the policy study"):
        start(ran["study"], ran["study"] / "faults")
    with pytest.raises(SystemExit, match="not a finished policy study"):
        start(tmp_path, tmp_path.parent / "elsewhere")
    with pytest.raises(SystemExit):  # a day that the basis study does not compare
        start(ran["study"], tmp_path / "o", "--day", "3")
    for name in [k for k in os.environ if k.startswith(nightly.OVERRIDES)]:
        monkeypatch.delenv(name)
    unfinished = shutil.copytree(ran["study"], tmp_path / "unfinished", ignore=shutil.ignore_patterns("runs"))
    (unfinished / "runs").symlink_to(ran["study"] / "runs")
    (unfinished / "study.yaml").write_text(yaml.safe_dump({"values": {**ran["s"], "year": 2019}, "data_dvc_md5": "d"}))
    monkeypatch.setattr(nightly, "ledger", lambda: tmp_path / "ledger.jsonl")
    nightly.finish(unfinished, nightly.KIND, 2019)
    monkeypatch.setattr(nightly.study, "git", lambda *args: {"status": "", "ls-files": "", "tag": "", "rev-parse": "abc"}[args[0]])
    with pytest.raises(SystemExit, match="prod2019-protocol-v2"):
        start(unfinished, tmp_path / "o")
    monkeypatch.setattr(nightly.study, "git", lambda *args: {"status": " M src/x.py", "ls-files": ""}[args[0]])
    with pytest.raises(SystemExit, match="Commit these"):
        start(unfinished, tmp_path / "o")
    assert not (tmp_path / "o").exists()


def test_no_table_is_read_before_commit_tag_and_settings_are_checked(tmp_path, monkeypatch):
    (tmp_path / "study.yaml").write_text(yaml.safe_dump({"values": {"year": 2018}}))
    nightly.write(tmp_path / nightly.SEAL, "{}")
    monkeypatch.setattr(sys, "argv", ["x", "--policy-study", str(tmp_path), "--output", str(tmp_path.parent / "o")])
    monkeypatch.setattr(nightly, "digests", lambda *a: pytest.fail("a table was read"))
    monkeypatch.setattr(nightly.study, "data_version", dict)

    def refuse(*a):
        raise SystemExit("not from here")

    with monkeypatch.context() as patch:
        patch.setattr(nightly, "check_commit", refuse)
        with pytest.raises(SystemExit, match="not from here"):
            tool.main()
    monkeypatch.setattr(nightly, "check_commit", lambda *a: "c")
    monkeypatch.setattr(tool, "same_origin", refuse)
    with pytest.raises(SystemExit, match="not from here"):
        tool.main()


def test_a_policy_study_of_other_libraries_is_refused_as_such(tmp_path, monkeypatch):
    then = nightly.installed()
    (tmp_path / "study.yaml").write_text(yaml.safe_dump({"values": {"year": 2018}}))
    (tmp_path / nightly.LIBRARIES).write_text(json.dumps({**then, "packages": {**then["packages"], "scikit-learn": "0.1"}}))
    nightly.finish(tmp_path, nightly.KIND, 2018)
    monkeypatch.setattr(sys, "argv", ["x", "--policy-study", str(tmp_path), "--output", str(tmp_path.parent / "o")])
    monkeypatch.setattr(nightly.study, "data_version", dict)
    monkeypatch.setattr(nightly, "check_commit", lambda *a: "c")
    monkeypatch.setattr(tool, "same_origin", lambda *a: None)
    monkeypatch.setattr(nightly, "incomplete_tables", lambda *a: pytest.fail("the tables were made again"))
    with pytest.raises(SystemExit, match="other library versions than it was started with .scikit-learn 0.1 then"):
        tool.main()


def test_the_policy_study_must_be_of_this_commit_data_and_settings(monkeypatch):
    now = {"year": 2018, "alert_level": 7, "policies": {"A": "once"}}
    monkeypatch.setattr(nightly, "resolve", lambda year, plan, cfg, rules, identity: {**now, "year": year})
    version = {k: v for k, v in IDENTITY.items() if k != "commit"}
    known = {**IDENTITY, "values": now}
    tool.same_origin(known, IDENTITY["commit"], version)
    for changed in ({"commit": "other"}, {"data_dvc_folder_md5": "other"}, {"data_sha256": "other"}, {"data_dvc_md5": "other"}, {"values": {**now, "alert_level": 6}}, {"added": 1}):
        with pytest.raises(SystemExit, match=f"different: {next(iter(changed))}"):
            tool.same_origin({**known, **changed}, IDENTITY["commit"], version)
    pool = {"ridge": {"a": 1}, "lasso": {"a": 2}}
    monkeypatch.setattr(nightly, "resolve", lambda *a: {**now, "specs": pool})
    tool.same_origin({**IDENTITY, "values": {**now, "specs": pool}}, IDENTITY["commit"], version)
    with pytest.raises(SystemExit, match="different: values"):  # the first of two equal models wins (change 40)
        tool.same_origin({**IDENTITY, "values": {**now, "specs": dict(reversed(pool.items()))}}, IDENTITY["commit"], version)
    monkeypatch.setattr(nightly, "resolve", lambda *a: now)
    with pytest.raises(SystemExit, match="different: data_sha256"):
        tool.same_origin({k: v for k, v in known.items() if k != "data_sha256"}, IDENTITY["commit"], version)


@pytest.mark.parametrize("lost", ["metrics", "comparisons", "events", "monthly", "daily_scores", "after_switches", "differences", "replay_events", "recommendation", "interval_adjustment", "hospital", "engineer", "against_references", "refits"])
def test_a_policy_study_without_one_of_its_tables_is_not_finished(ran, tmp_path, lost):
    for path in (p for p in ran["study"].iterdir() if p.is_file()):
        shutil.copyfile(path, tmp_path / path.name)
    for evidence in ("runs", "forecasts"):
        (tmp_path / evidence).symlink_to(ran["study"] / evidence)
    nightly.finish(tmp_path, nightly.KIND, 2018)
    accepted(tmp_path)
    (tmp_path / f"{lost}.csv").unlink()
    nightly.finish(tmp_path, nightly.KIND, 2018)  # a study that was sealed without it
    with pytest.raises(SystemExit, match=f"{lost}.csv is not there"):
        accepted(tmp_path)


def test_a_case_that_an_earlier_session_did_not_note_is_noted_when_the_study_goes_on(tmp_path, monkeypatch):
    monkeypatch.setattr(nightly, "ledger", lambda: tmp_path / "ledger.jsonl")
    monkeypatch.setattr(nightly, "locked", lambda year: True)
    for name, answer in {"Feed": None, "fault_days": [FAULT_DAY], "content_hash": "same", "finished": [], "restored": {"largest_difference": 0.0}, "kept_night": ({}, "recipe"), "derived": {"summary": None}}.items():
        monkeypatch.setattr(tool, name, lambda *a, answer=answer: answer)
    monkeypatch.setattr(nightly, "finish", lambda *a: None)
    monkeypatch.setattr(nightly, "as_text", lambda made: {})
    out, s = tmp_path / "o", {"year": 2019, "end": "2019-12-31", "policies": {"A": "once", "B": "schedule"}}
    paths = [tool.case_file(out, FAULT_DAY, name, fault) for name in s["policies"] for fault in (*tool.FAULTS, tool.OUTAGE)]
    for path in paths:
        nightly.write(path, path.name)
    paths.append(tool.measured_file(out, "restored"))  # measured by the first of these sessions
    for _ in range(2):  # the second time there is nothing to add
        tool.run_study(out, tmp_path, s, FAULT_DAY.day, IDENTITY)
        assert {out / r["part"]: r["sha256"] for r in nightly.ledger_lines()} == {p: nightly.hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        assert len(nightly.ledger_lines()) == len(paths)


def test_what_was_measured_first_is_the_result_also_after_a_stop(tmp_path, monkeypatch):
    """A second measurement took the place of the first: a restored night that failed by 0.123 was sealed as 0."""
    monkeypatch.setattr(nightly, "ledger", lambda: tmp_path / "ledger.jsonl")
    monkeypatch.setattr(nightly, "locked", lambda year: True)
    out, s, prepared = tmp_path / "o", {"year": 2019, "end": "2019-12-31", "policies": {"A": "once"}}, []
    seconds, apart, stops = iter((1.0, 2.0, 3.0)), iter((0.123, 0.0)), ["cases", "seal"]
    for name, answer in {"Feed": None, "fault_days": [FAULT_DAY], "content_hash": "same", "finished": None, "derived": {"summary": None}, "kept_night": ({}, "recipe")}.items():
        monkeypatch.setattr(tool, name, lambda *a, answer=answer: answer)
    monkeypatch.setattr(nightly, "loop_results", lambda store: (pd.DataFrame(columns=nightly.SHOWN),))
    monkeypatch.setattr(nightly, "as_text", lambda made: {})
    monkeypatch.setattr(tool, "traditional_setup", lambda *a: prepared.append(1))
    monkeypatch.setattr(tool, "check_script", lambda *a: {"night_seconds": next(seconds)})
    monkeypatch.setattr(tool, "restored", lambda *a: {"largest_difference": next(apart) if a[-1] == nights[0] else 0.5})
    nights = tool.nights_to_restore(s, FAULT_DAY)

    def until(name):
        if stops[:1] == [name]:
            raise RuntimeError(f"stopped at the {stops.pop(0)}")

    monkeypatch.setattr(tool, "in_own_process", lambda *a: until("cases"))
    monkeypatch.setattr(nightly, "finish", lambda *a: until("seal"))
    for match in ("cases", "seal"):
        with pytest.raises(RuntimeError, match=match):
            tool.run_study(out, tmp_path, s, FAULT_DAY.day, IDENTITY)
    tool.run_study(out, tmp_path, s, FAULT_DAY.day, IDENTITY)
    assert len(prepared) == 3  # the script is there again each time, and its first time counts
    assert tool.read_measured(out, "script_time", tool.SECONDS)["night_seconds"] == 1.0
    keys = [tool.night_key("A", night) for night in nights]
    assert tool.read_measured(out, "restored", keys) == dict(zip(keys, (0.123, 0.5)))
    noted = {r["part"]: r["sha256"] for r in nightly.ledger_lines()}
    assert noted == {f"measured/{n}.json": hashlib.sha256(tool.measured_file(out, n).read_bytes()).hexdigest() for n in ("script_time", "restored")} and len(nightly.ledger_lines()) == 2
    with pytest.raises(SystemExit, match="is not replaced"):
        tool.keep_measured(out, "restored", dict.fromkeys(keys, 0.0), keys)
    tool.measured_file(out, "restored").write_text(tool.measured_file(out, "restored").read_text().replace("0.123", "0.0"))
    with pytest.raises(SystemExit, match="not as it was measured"):
        tool.run_study(out, tmp_path, s, FAULT_DAY.day, IDENTITY)
    assert "restored.json is gone or was changed" in nightly.lost_parts(out, nightly.ledger_lines())


def test_a_stop_while_a_configuration_is_written_leaves_the_old_one(tmp_path, monkeypatch):
    for name, content in {"ops.yaml": {"store_dir": "/old", "store_name": "B"}, "pipeline.yaml": {"source": {}}}.items():
        (tmp_path / name).write_text(yaml.safe_dump(content))
    before, real = digest(tmp_path), Path.write_text

    def half(self, text, **how):
        real(self, text[: len(text) // 2], **how)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(Path, "write_text", half)
        tool.place(tmp_path)
    assert {k: v for k, v in digest(tmp_path).items() if not k.endswith(".part")} == before


def test_a_fault_that_no_day_could_have_says_nothing(ran):
    """Nothing was injected on either side, and 0 against 0 was "no difference"."""
    class Never(tool.Feed):
        def can_have(self, day, fault):
            return fault != tool.TEN_TIMES and super().can_have(day, fault)

    cases, feed = pd.read_csv(ran["out"] / "cases.csv"), Never(ran["s"])
    none = cases[cases["fault"] != tool.TEN_TIMES]
    said = tool.verdicts(none, ran["s"], feed, FAULT_DAY.day).set_index(["policy", "fault"])["verdict"]
    assert all(said[p, tool.TEN_TIMES] == tool.NOT_ENOUGH for p in "BC") and said["B", tool.MISSING] != tool.NOT_ENOUGH
    held = tool.controls(none, ran["s"], feed, FAULT_DAY.day)
    held = held[held["fault"] == tool.TEN_TIMES]
    assert set(held["verdict"]) == {tool.NOT_ENOUGH} and held["recommended_in_main_run"].isna().all()


@pytest.mark.parametrize("lost", [None, float("nan"), float("inf")])
def test_a_wrong_forecast_without_a_deviation_is_refused(lost):
    days = [{"date": "2018-01-09", "status": "wrong", "error": 5.0, "error_median": 5.0, "why": None}, {"date": "2018-01-10", "status": "wrong", "error": 5.0, "error_median": lost, "why": None},
            {"date": "2018-01-11", "status": "missing", "error": None, "error_median": None, "why": "x"}, {"date": "2018-01-12", "status": "right", "error": 0.0, "error_median": 0.0, "why": None}]
    about = (tool.MISSING, pd.Timestamp("2018-01-08"), None, None, None, None, 1e-8)
    with pytest.raises(SystemExit, match=r"without a deviation of the median on \['2018-01-10'\]"):
        tool.from_days(days, *about)
    days[1]["error_median"] = 2.0
    assert tool.from_days(days, *about)["total_deviation"] == 7.0  # a missing day has none, and that is no gap


# --- the table of tools/engineer_table.py -------------------------------------------------------------------------------
@pytest.fixture
def whole(ran, tmp_path, monkeypatch):
    """This study as tools/engineer_table.py sees a finished one of its own commit."""
    policy, fault, identity = ran["study"], tmp_path / "out", {k: v for k, v in IDENTITY.items() if k != "commit"}
    shutil.copytree(ran["out"], fault)
    for table in fault.glob("*.csv"):  # as if the 8th were the main day of the month
        table.write_text(table.read_text(encoding="utf-8").replace("secondary (day 8)", "main (day 8)"), encoding="utf-8")
    (fault / "study.yaml").write_text(yaml.safe_dump({"commit": IDENTITY["commit"], **identity, "values": ran["s"], "fault_day_of_month": FAULT_DAY.day, "policy_study": {"content_sha256": tool.content_hash(policy)}}, sort_keys=False))
    (fault / nightly.LIBRARIES).write_text(json.dumps(nightly.installed()))
    nightly.finish(fault, "x", 2018)
    monkeypatch.setattr(nightly, "check_commit", lambda plan, year: IDENTITY["commit"])
    monkeypatch.setattr(tool.study, "data_version", lambda: identity)
    monkeypatch.setattr(tool, "same_origin", lambda *a: None)  # tested where it is; this study has settings of its own
    monkeypatch.setattr(tool, "main_day", lambda: FAULT_DAY.day)
    monkeypatch.setattr(engineer, "found_again", lambda f, name: (True, "x", "x"))  # only two nights of this study have a real DVC version
    return policy, fault


def test_a_finished_study_is_read_as_its_tools_write_it(whole, ran):
    policy, fault = whole
    before = digest(policy), digest(fault)
    f = engineer.finished(policy, fault)
    t = engineer.aspects(f)
    files = engineer.make(f, trial=False)
    assert "bản thử" not in "".join(files.values()) and nightly.seal_digest(policy) in files["aspects.md"]
    assert not t["note"].str.contains("thiếu tệp|không có số|không đủ").any() and (t[["A", "B", "C"]] != "{}").all(axis=None)
    b = t[t["policy"] == "B"].set_index("row")
    assert set(b.loc[3, "conclusion"]) == {engineer.BETTER} and b.loc[5, "conclusion"] == engineer.SAME
    held = pd.read_csv(fault / "controls.csv").set_index(["policy", "check", "check_of_A", "fault"])
    harms = ("recovered", "wrong_days", "missing_days", "total_deviation")
    for row, situation in (("4a", (tool.NEXT_MONDAY, "weekly")), ("4b", (tool.SYSTEM, tool.EVENING))):
        for said, fault_, cell in zip(b.loc[row, "conclusion"], tool.FAULTS, b.loc[row, "B"]):
            x = held.loc[("B", *situation, fault_)]
            assert list(json.loads(cell).values())[1:] == [x[k] for k in harms] and said == engineer.harm("", [x["injected"], *(x[k] for k in harms)], [x["injected_of_A"], *(x[f"{k}_of_A"] for k in harms)])
    assert engineer.BETTER not in set(b.loc["4a", "conclusion"])  # answered on the same Monday, the forecasts of B are missing where those of A are wrong
    actions, m = ran["summary"].set_index(["policy", "check", "fault"])["manual_actions"], pd.read_csv(policy / "metrics.csv").set_index("policy")
    clean = m.loc["B", ["confirmations", "reruns_of_real_days"]].sum()
    assert list(json.loads(b.loc[8, "B"]).values()) == [clean, actions.loc["B", "system"].loc[list(tool.FAULTS)].sum()]
    trace = pd.read_csv(io.StringIO(files["traceability.csv"])).set_index(["question", "policy"])["answer"]
    assert trace[engineer.QUESTIONS[1]].to_dict() == {"A": "không", "B": "có", "C": "có"}
    assert before == (digest(policy), digest(fault))


def test_what_is_not_a_finished_pair_is_refused(whole):
    policy, fault = whole
    said = nightly.read(fault / "study.yaml")

    def refused(match, **changed):
        (fault / "study.yaml").write_text(yaml.safe_dump({**said, **changed}, sort_keys=False))
        nightly.finish(fault, "x", 2018)
        with pytest.raises(SystemExit, match=match):
            engineer.finished(policy, fault)

    refused("different: commit", commit="another")
    refused("different: fault_day_of_month", fault_day_of_month=15)
    refused("another policy study", policy_study={"content_sha256": "x"})
    text = (fault / "verdicts.csv").read_text()
    (fault / "verdicts.csv").write_text(text.replace(tool.SAME, tool.LESS))
    refused("verdicts.csv: line")  # sealed again after it was edited: the table is still not what its cases give
    (fault / "verdicts.csv").write_text(text)
    (fault / nightly.SEAL).unlink()
    with pytest.raises(SystemExit, match="there is no seal.json"):
        engineer.finished(policy, fault)
