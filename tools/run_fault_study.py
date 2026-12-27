#!/usr/bin/env python3
"""Put faults into copies of a finished policy study and see what policies A, B and C do (docs/giao-thuc-2019-v2.md, section 4).

    .venv/bin/python tools/run_fault_study.py --policy-study DIR --output NEW_DIR            # faults on the 15th
    .venv/bin/python tools/run_fault_study.py --policy-study DIR --output NEW_DIR_8 --day 8  # is the day important?
    .venv/bin/python tools/run_fault_study.py ... --jobs 3                                    # three policies at the same time

DIR is a finished output of tools/run_policy_study.py. It is the run without faults and is only read: its content is
hashed before and after. Public Zenodo data only, from committed code only; 2019 also needs the tag of the protocol.

1. Snapshots. B and C are run once more, without faults, in NEW_DIR/work. After the night before each fault day their
   store, MLflow database and data folder are copied. This extra pass must give the forecasts of DIR within the tolerance
   of the protocol and must end with the same memory; otherwise nothing is measured. After every night the pass also
   keeps a hash of everything a later night reads (`memory`).
2. Cases. Each starts from its snapshot and goes on, one evening at a time, with the data file as it stood that evening.
   - B and C are the nightly loop itself, and so are S1 and S2, which are treated like them everywhere (protocol, change
     56). When it stops, the person corrects the row and runs the night again the same evening. Only the
     data check that belongs to the injected fault, for the injected day, is a detection (`is_the_fault`); a stop about real data is answered as in the clean run, and any other error ends the study.
     A fault the loop does not notice stays in the file. That case is run a second time with a person who goes through
     the checklist every Monday, corrects the row and makes the forecast of that Monday again with
     tools/restore_night.py: the loop itself never runs a day twice.
   - A is `traditional_night` below: one script, one saved model, no check, no DVC, no catching up. The one error a fault
     can cause in it is the loader's, when rows entered twice move over the end of a month: then there is no forecast, and
     that is a result. The person corrects at the next daily, weekly or monthly check.
   - The person sees the file as it is and never the right one. A day on the checklist is held against its source, so a
     wrong number is found there also when the real one is on the list too.
   - Outage: the night runs in a child process, which is killed after the model has forecast and before anything is
     committed. The run of the next evening takes place as scheduled. If nothing was killed the study ends. An outage is
     noticed only if something says so: the log of attempts, the schedule, or no forecast on the list of A.
   A check takes place in the morning (protocol, change 4), so it sees the rows up to the day before and the forecast
   that was made the evening before.
   - Secondary scenarios (protocol, change 44), marked in the column `scenario`. The fault stands in the file from the evening
     of its day, the 15th, on. A with the check "evening, before the forecast" goes through the same list on that evening, so
     what the list shows is seen on the 15th and corrected before the forecast of the 16th is computed; nothing is run again.
     The outage hits the evening of the 15th after the check, so it is seen on the evening of the 16th. Of B and C, "answered
     the next morning" and "answered the next Monday morning" are derived from the recorded cases by `answered_late`.
3. How long a case is followed: until the memory equals that of the pass on the same evening, because equal memory and
   equal data make every later night equal; otherwise to the end of the year, and then it is "chưa khôi phục đến hết năm".
   The main recovery time, `recovery_days`, runs from the first wrong or missing forecast to the end of the last one. Beside
   it, `days_to_first_right` runs to the first right one. They differ when a corrected number still has an effect weeks
   later. `largest_error_after_correction` and `difference_ends_on` say how much a correction still differs, and until when.
4. Manual work. Only actions that the fault causes are counted per case: looking when the system stops, correcting, running
   again (`reruns`), confirming a real day that the fault made look unusual, and running again after that
   (`reruns_after_confirmation`; change 56). The routine checks of A take place with or without a fault. They are counted for the whole year, in a column of their own, and never added to the others.
   The morning check of the last day of the year takes place too. No evening of the year follows it, so a fault found only
   then is corrected and still not recovered.
5. Tables: cases.csv (one row per case and kind of check), wrong_days.csv (every forecast that was wrong or missing),
   summary.csv (per policy, check and fault: a mean recovery time is only over the cases that recovered, so it stands
   beside the wrong and missing days and the total deviation of every injection), verdicts.csv (B and C against the weekly
   check of A, by the rule of protocol change 33), controls.csv (which controls that recommends, and whether it still holds
   in the secondary scenarios: change 46), real_gaps.csv (a day the source really lacks, by when B and C are answered: change
   52; no injected fault, so it is in no other table) and script_time.csv (what the script of A takes in the year without faults).
6. Evidence for the table "Tiêu chí đạt" of the protocol: faults.csv (one row per injected fault, with the main check of
   A), outages.csv (the whole store after each killed night against the moment before it, and after catching up against the
   clean run, with its hash at each moment), false_stops.csv, nights.csv (last training day of every model of every night,
   shadow and compared ones included, and whether MLflow has the run of that night), restored.csv (two nights of every
   policy made again from their DVC version, the first after the first fault day and the last of the year) and
   criteria.csv, which says passed or failed only where the protocol says "Đạt" and gives counts where it says
   "Báo". If a month, an outage or a night is missing or there twice, it says "incomplete" for every policy of that criterion, and "chưa đủ" for the whole table. How many there must be is in policy_study.yaml. A
   fault that is not there is accepted only if the original data of its day cannot have it. study.yaml holds commit, data
   version and every setting.
7. The 15th is the main result. The files of any other day of the month say "secondary", and have only the policies of
   `secondary_fault_day_policies` in policy_study.yaml (protocol, change 58). These days may run at the same time as each
   other, each in its own folder, once the 15th is finished; their script_time.csv is then no measurement to report.
8. --jobs changes only how long it takes. The script of A is timed before any other policy starts.

The policy study must come from the same commit, data and settings. A session that was stopped goes on where it stopped,
after checking that the finished cases are whole and belong to this study. Copies are deleted as soon as their cases are finished.
A finished study is sealed and only shows its results, as in tools/run_policy_study.py. It counts as finished only if every
table is, to the last byte, what the case files, DIR and the folder `measured` give when it is made again (`incomplete_tables`).
That folder has the numbers that nothing else can give again, with their hash: seconds, and the difference of each
restored night. For 2019 the ledger has every finished case, and days 1, 8 and 22 begin only when the 15th of the same policy study is finished.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import functools
import hashlib
import io
import itertools
import json
import multiprocessing
import os
import pickle
import re
import shutil
import signal
import sqlite3
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_policy_study as nightly  # first: it sets the thread limits and the path to src

import numpy as np
import pandas as pd
import restore_night
import yaml

from bloodcast import sources
from bloodcast.features import build_features
from bloodcast.models import make_model
from bloodcast.ops import policies, received
from bloodcast.pipeline import fill_missing
from bloodcast.policy import beyond_rounding
from bloodcast.validate import DataValidationError

study, read = nightly.study, nightly.read
BASIS = ROOT / "configs/public/basis_study.yaml"
FAULTS, MISSING, TWICE, NEGATIVE, TEN_TIMES, ZERO = nightly.FAULTS, nightly.MISSING, nightly.TWICE, nightly.NEGATIVE, nightly.TEN_TIMES, nightly.ZERO
CHECKS, checklist, write = nightly.CHECKS, nightly.checklist, nightly.write
not_complete, expected = nightly.not_complete, nightly.expected
# The secondary scenarios (protocol, change 44). Of A: the same checklist every evening, on the file just received, before the
# forecast is computed. Of B and C: when the person acts after the system has stopped, by the check days of A.
EVENING = "evening, before the forecast"
A_CHECKS = {**CHECKS, EVENING: CHECKS["daily"]}
NEXT_MORNING, NEXT_MONDAY = "system, answered the next morning", "system, answered the next Monday morning"
ANSWERED = {NEXT_MORNING: CHECKS["daily"], NEXT_MONDAY: CHECKS[nightly.MAIN_CHECK]}
MAIN_RUN, SECONDARY = "main run", "secondary (protocol, change 44)"
OUTAGE = "outage"
SYSTEM = "system"  # B and C: a person looks only when the system stops
ONE_DAY = pd.Timedelta(days=1)
WEEK = len(sources.WEEKDAYS) * ONE_DAY
NOT_RECOVERED = "chưa khôi phục đến hết năm"
NOT_ENOUGH = "chưa đủ"
EQUAL = "equal"  # written out, because an empty cell cannot be told from evidence that is gone
LESS, MORE, SAME, MIXED = "ít thiệt hại hơn", "nhiều thiệt hại hơn", "như nhau", "mỗi chỉ số một hướng"  # protocol, change 33
IN_TIME, LATE = "before the forecast was issued", "after a forecast was issued"


# --- the data file, evening by evening ------------------------------------------------------------------------------
class Feed:
    """The original file by day. `evening` gives what has arrived by that evening, with or without the fault."""

    def __init__(self, s: dict):
        self.header, self.rows = received.merged({**s["source"], "nrows": s["source_rows"]}, {})
        names = self.header.decode("utf-8-sig").strip().split(",")
        self.demand = names.index("D1"), names.index("D2")

    def broken(self, day: pd.Timestamp, fault: str) -> list[bytes]:
        """The lines that stand in the file instead of the line of `day`."""
        line = self.rows[day]
        if fault == MISSING:
            return []
        if fault == TWICE:
            return [line, line]
        cells = line.rstrip(b"\r\n").decode().split(",")
        for i in self.demand:  # the forecast is about the sum, so the slip is in both parts of it
            number = int(float(cells[i]))
            cells[i] = str({NEGATIVE: -number, TEN_TIMES: int(f"{number}0"), ZERO: 0}[fault])
        return [",".join(cells).encode() + line[len(line.rstrip(b"\r\n")) :]]

    def can_have(self, day: pd.Timestamp, fault: str) -> bool:
        """A day the source does not have cannot be broken, and a real 0 stays 0 whatever is done to its sign or length."""
        return fault == OUTAGE or (day in self.rows and (fault in (MISSING, TWICE) or self.number(day) != 0))

    def why_not(self, day: pd.Timestamp) -> str:
        """Of a fault that the day cannot have."""
        return "the real demand of the day is 0" if day in self.rows else "the source has no row for the day"

    def number(self, day: pd.Timestamp) -> float:
        """The real demand of the day."""
        cells = self.rows[day].decode().split(",")
        return sum(float(cells[i]) for i in self.demand)

    def evening(self, day: pd.Timestamp, broken_day: pd.Timestamp | None = None, fault: str | None = None) -> bytes:
        lines = []
        for d, line in self.rows.items():
            if d <= day:
                lines += self.broken(d, fault) if d == broken_day else [line]
        return self.header + b"".join(lines)


# --- policy A -------------------------------------------------------------------------------------------------------
def traditional_setup(home: Path, s: dict, feed: Feed) -> None:
    """Before the year begins: fit the starting model once on all data up to then, and save it."""
    from bloodcast.ops.registry import FeatureModel

    home.mkdir(parents=True, exist_ok=True)
    first = pd.Timestamp(s["start"])
    (home / "data.csv").write_bytes(feed.evening(first - ONE_DAY))
    (home / "script.yaml").write_text(yaml.safe_dump({k: s[k] for k in ("source", "target_series", "features", "holidays_file")}), encoding="utf-8")
    frame, missing = traditional_frame(home, first)
    model = make_model(s["specs"][s["starting_model"]]).fit(frame[(frame.index < first) & ~frame.index.isin(missing)])
    (home / "model.pkl").write_bytes(pickle.dumps(FeatureModel(model, columns=list(getattr(model, "required_columns", [])))))


def traditional_frame(home: Path, tomorrow: pd.Timestamp) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    s = read(home / "script.yaml")
    raw = sources.load({**s["source"], "path": str(home / "data.csv")})
    y = raw.demand[raw.demand["series"] == s["target_series"]].set_index("date")["y"]
    y = y.reindex(pd.date_range(y.index[0], tomorrow - ONE_DAY, name="date"))
    missing = y.index[y.isna()]
    y = fill_missing(y)
    y.loc[tomorrow] = np.nan
    return build_features(y, raw.exog, {**s["features"], "holidays": read(s["holidays_file"])["holidays"]}), missing


def traditional_night(home: Path, tomorrow: pd.Timestamp, before_writing=None) -> None:
    """The whole nightly script of policy A: read the file as it is, make the inputs of tomorrow, forecast with the saved
    model, write its line to forecasts.csv. A line that is there for the day already is replaced, and kept in history.csv: one
    forecast a day is in use (protocol, change 43). It knows the date from the calendar and fills a day without a number by the
    rule of every policy (protocol, section 1 and change 29). Nothing is checked and no error is caught."""
    frame, _ = traditional_frame(home, tomorrow)
    model = pickle.loads((home / "model.pkl").read_bytes())
    forecast = model.predict(None, frame.loc[[tomorrow]])[0]
    if before_writing:
        before_writing()
    lines, mine = script_record(home).splitlines(keepends=True), f"{tomorrow.date()},"
    with open(home / "history.csv", "a", encoding="utf-8") as history:
        history.writelines(line for line in lines if line.startswith(mine))
    write(home / "forecasts.csv", "".join(line for line in lines if not line.startswith(mine)) + script_line(tomorrow, forecast))


def traditional_forecast(home: Path, day: pd.Timestamp) -> list[float] | None:
    """The numbers of one day in the columns of the study: this policy shows its raw interval."""
    found = [list(map(float, values)) for text, *values in (line.split(",") for line in script_record(home).splitlines()) if text == str(day.date())]
    if len(found) > 1:
        raise RuntimeError(f"The script of policy A has {len(found)} forecasts in use for {day.date()}")
    return found[0] * 2 if found else None


# --- policies B and C -----------------------------------------------------------------------------------------------
def store_path(config: Path) -> Path:
    return config.parent / f"{read(config)['store_name']}.db"


def place(home: Path) -> Path:
    """Make the configuration and MLflow of a copied folder point to the folder it is in now, so that nothing new is
    written anywhere else. Models that exist already are read from where they are. MLflow keeps the address it was given
    last in the environment, where the loop and its child processes look first, so it is set here for every folder."""
    import mlflow

    ops, pipeline = read(home / "ops.yaml"), read(home / "pipeline.yaml")
    old = Path(ops["store_dir"])
    pipeline["source"]["path"] = str(home / "data.csv")
    ops |= {"pipeline_config": str(home / "pipeline.yaml"), "store_dir": str(home), "mlflow_tracking_uri": f"sqlite:///{home / 'mlflow.db'}"}
    for name, content in (("pipeline.yaml", pipeline), ("ops.yaml", ops)):
        write(home / name, yaml.safe_dump(content, sort_keys=False, allow_unicode=True))
    if (home / "mlflow.db").exists():
        with contextlib.closing(sqlite3.connect(home / "mlflow.db")) as con, con:
            con.execute("UPDATE experiments SET artifact_location = replace(artifact_location, ?, ?)", (old.as_uri() + "/", home.as_uri() + "/"))
    mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
    return home / "ops.yaml"


def copy_home(source: Path, target: Path) -> Path:
    """A policy with everything its next night reads. Left out: fitted models, which stay readable where they are, and
    the earlier DVC versions of the data file, which no night opens. Before a night runs in a copy, `place` it."""
    partial = target.with_name(target.name + ".part")
    partial.parent.mkdir(parents=True, exist_ok=True)
    for old in (partial, target):
        shutil.rmtree(old, ignore_errors=True)
    shutil.copytree(source, partial, ignore=lambda folder, names: {n for n in names if n.startswith("artifacts") or (n == "cache" and Path(folder).name == ".dvc")})
    partial.replace(target)
    return target


def memory(config: Path) -> dict[str, str]:
    """Hashes of everything in the store that a later night reads to decide or to forecast, by kind. Models go by name,
    training day and data version, because the numbers of versions also count attempts that failed."""
    state, window = nightly.store_state(config), read(config)["monitoring"]["window_days"]
    last = state["last_run_day"]
    data = {r["model_version"]: json.loads(r["details"]) for r in nightly.query(config, "SELECT model_version, details FROM model_events WHERE event = 'train'")}

    def model(version):
        return version and [data[version]["model"], state["runs"][version]["as_of"], data[version]["data_dvc_md5"]]

    def rows(sql):
        return [{k: v for k, v in r.items() if k not in ("recorded_at", "model_version")} for r in nightly.query(config, sql)]

    kept = {
        "data received": rows("SELECT * FROM received_days ORDER BY date"),
        "models": [model(state["champion"]), model(state["challenger"]), *(state.get(k) for k in ("champion_trained_until", "last_train", "shadow_start"))],
        "errors that move the interval": [state.get(k) for k in ("cal_alpha", "cal_scores", "challenger_cal_alpha", "challenger_cal_scores")],
        "days in the count of misses": rows(f"SELECT * FROM monitoring ORDER BY date DESC LIMIT {window - 1}"),
        "shadow and last comparison": [state["shadow_scores"], state.get("last_comparison")],
        "open alerts": [state["active_alerts"], state["incidents"], state["psi_demand"], state["psi_checked_date"]],
        "forecast that waits for its day": rows(f"SELECT role, lower, forecast, upper, served_lower, served_upper FROM forecasts WHERE target_date = '{last}' ORDER BY role"),
    }
    return {"evening": last, **{k: hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest() for k, v in kept.items()}}


def loop_forecast(config: Path, day: pd.Timestamp) -> list[float] | None:
    """The numbers of one day as the user sees them, in the order of the study's columns."""
    rows = nightly.query(config, f"SELECT * FROM forecasts WHERE role = 'champion' AND target_date = '{day.date()}'")
    if not rows:
        return None
    f, = rows
    lower, upper = (f[k] if f[f"served_{k}"] is None else f[f"served_{k}"] for k in ("lower", "upper"))
    return [f["lower"], f["forecast"], f["upper"], lower, f["forecast"], upper]


def confirmed_days(config: Path) -> set[pd.Timestamp]:
    return {pd.Timestamp(json.loads(r["details"])["day"]) for r in nightly.query(config, "SELECT details FROM model_events WHERE event = 'value_confirmed'")}


# --- 1. the extra pass ----------------------------------------------------------------------------------------------
def extra_pass(work: Path, name: str, original: Path, s: dict, feed: Feed, wanted: dict[pd.Timestamp, bool]) -> None:
    """One year of B or C without faults. `wanted`: fault day -> is its snapshot still needed?"""
    home, log = work / "pass" / name, work / f"memory-{name}.json"
    if not home.exists():
        partial = home.with_name(f"{name}.part")
        shutil.rmtree(partial, ignore_errors=True)
        partial.mkdir(parents=True)
        for file in ("ops.yaml", "pipeline.yaml"):
            shutil.copyfile(original / file, partial / file)
        partial.replace(home)
    config, begins, ends = place(home), pd.Timestamp(s["start"]), pd.Timestamp(s["end"])
    kept = json.loads(log.read_text()) if log.exists() else {}
    if not (state := nightly.store_state(config)):
        (home / "data.csv").write_bytes(feed.evening(begins - ONE_DAY))
        state = nightly.begin(config)
    nightly.note_lost_time(config)

    def remember(day):
        kept[str(day.date())] = memory(config)
        write(log, json.dumps(kept))
        if wanted.get(day):  # `day` has a forecast and its number has not come in yet
            copy_home(home, work / "snapshots" / f"{day.date()}-{name}")
        if day - 2 * ONE_DAY in wanted:  # the evening on which an outage has been made up for
            write(work / f"store-{name}-{day.date()}.json", json.dumps(store_content(config, same_run=False)))

    done = state["last_run_day"] and pd.Timestamp(state["last_run_day"])
    if done and str(done.date()) not in kept:  # stopped between the night and its record
        remember(done)
    elif done and (wanted.get(done) and not (work / "snapshots" / f"{done.date()}-{name}").exists() or done - 2 * ONE_DAY in wanted):
        remember(done)
    for day in pd.date_range(done + ONE_DAY if done else begins, ends):
        may_go_on(work)
        (home / "data.csv").write_bytes(feed.evening(day - ONE_DAY))
        nightly.confirmed_night(config, day)
        remember(day)
        if day.is_month_end:
            print(f"without faults, {name}: {day.date()}", flush=True)


def check_pass(work: Path, name: str, original: Path, s: dict) -> None:
    mine, theirs = work / "pass" / name / "ops.yaml", original / "ops.yaml"
    (a, _), (b, _) = nightly.loop_results(mine), nightly.loop_results(theirs)
    apart = (a[nightly.SHOWN] - b[nightly.SHOWN]).abs().max(axis=None)
    ends = [{k: v for k, v in memory(c).items()} for c in (mine, theirs)]
    other = [k for k in ends[0] if ends[0][k] != ends[1][k]]
    if not a.index.equals(b.index) or not apart <= s["agreement_tolerance"] or a["model"].tolist() != b["model"].tolist() or other:
        raise SystemExit(f"The extra pass of policy {name} is not the finished run (largest difference {apart}; memory that differs: {other}). Nothing was measured")
    print(f"policy {name}: the extra pass equals the finished run on {len(a)} days (largest difference {apart:g}) and in its memory", flush=True)


def check_script(home: Path, s: dict, feed: Feed, clean: pd.DataFrame) -> dict:
    """The script of policy A must give the forecasts of the finished run on every day of the undisturbed year. Returns
    what its nights took, which is the machine time of the real process of A (protocol, change 38)."""
    for name in ("forecasts.csv", "history.csv"):
        (home / name).unlink(missing_ok=True)
    apart = seconds = 0.0
    for day, row in zip(clean.index, clean.to_numpy(dtype=float)):
        (home / "data.csv").write_bytes(feed.evening(day - ONE_DAY))
        began = time.perf_counter()
        traditional_night(home, day)
        seconds += time.perf_counter() - began
        apart = max(apart, difference(traditional_forecast(home, day), row))
    if not apart <= s["agreement_tolerance"]:
        raise SystemExit(f"The script of policy A does not give the forecasts of the finished run (largest difference {apart}). Nothing was measured")
    print(f"policy A: the script gives the forecasts of the finished run on {len(clean)} days (largest difference {apart:g})", flush=True)
    return {"nights": len(clean), "night_seconds": seconds}


# --- the outage -----------------------------------------------------------------------------------------------------
def _hold_loop(config: str, day: str, reached) -> None:
    """Runs in the child: a night that stops for ever once its forecasts are in the open transaction."""
    from bloodcast.ops.store import Store

    insert = Store.insert

    def hold(self, table, row, replace=False):
        if table == "night_details":  # written after the forecasts and the state, in the same transaction
            reached.set()
            signal.pause()
        insert(self, table, row, replace)

    Store.insert = hold
    nightly.one_night(Path(config), pd.Timestamp(day))


def _hold_script(home: str, day: str, reached) -> None:
    def hold():
        reached.set()
        signal.pause()

    traditional_night(Path(home), pd.Timestamp(day), before_writing=hold)


def killed(target, place_: Path, day: pd.Timestamp) -> signal.Signals:
    """Start the night in a process of its own and kill it at the point where the model has forecast. Returns what ended it."""
    context = multiprocessing.get_context("spawn")
    reached = context.Event()
    child = context.Process(target=target, args=(str(place_), str(day.date()), reached))
    child.start()
    try:
        while not reached.wait(timeout=1):  # only how often to look whether the child still lives
            if not child.is_alive():
                raise RuntimeError(f"The night of {day.date()} ended before it could be killed (exit status {child.exitcode})")
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(child.pid, signal.SIGKILL)
        child.join()
    if child.exitcode != -signal.SIGKILL:
        raise RuntimeError(f"The night of {day.date()} was not killed (exit status {child.exitcode})")
    return signal.SIGKILL


def lose_the_night(target, place_: Path, day: pd.Timestamp) -> None:
    """An outage counts only if the process was really killed (protocol, change 26)."""
    if killed(target, place_, day) != signal.SIGKILL:
        raise RuntimeError(f"The night of {day.date()} was not killed: there was no outage to study")


def signs_of_a_lost_night(config: Path, night: pd.Timestamp) -> str | None:
    """What a person can read in the store of the loop the evening after: an attempt that did not end, or a night the schedule
    has passed and the store does not have. Nothing to read is no detection."""
    found = []
    if nightly.query(config, f"SELECT 1 FROM night_runs WHERE forecast_date = '{night.date()}' AND status IN ('started', 'interrupted')"):
        found.append("night log: unfinished attempt")
    if pd.Timestamp(nightly.store_state(config)["last_run_day"]) < night:
        found.append("schedule: no such night")
    return "; ".join(found) or None


# The two records the loop keeps of attempts that came to nothing. They are counted (`attempts`), not compared. Of the
# first one, the attempts that succeeded are compared like everything else (protocol, change 25).
ATTEMPT_LOG, LOST_FITS = "night_runs", "abandoned_versions"
# Clock readings, random ids and folder names (the hashed configurations hold them): two runs of the same night never share
# the value, but where one has a value the other has one too. A link to MLflow must also lead to a run there.
LINKS, NO_RUN = {"mlflow_run_id", "run_id"}, "a run that MLflow does not have"
OWN = LINKS | {"recorded_at", "issued_at", "trace_id", "flow_run_id", "experiment_id", "at", "step_seconds", "fit_seconds", "gate_fit_seconds", "warm_up_seconds", "config_sha256", "pipeline_config_sha256", "path", "entered_at"}
VERSIONS = {"model_version", "version", "champion", "challenger", "against", "replaced", "kept", "replaces", "active_version", "initial_version"}


def store_content(config: Path, same_run: bool) -> dict[str, list[str]]:
    """Every row of every table of the store, and what people said (entries.db), as sorted text. Left out: attempts
    that did not succeed. `same_run`: to be held against the same store at another moment, so nothing else is left out.
    Otherwise two runs are compared: of the fields of OWN only whether they are filled, and a model goes by its name, training day and data, because the
    numbers of versions also count fits of nights that were lost."""
    with contextlib.closing(sqlite3.connect(f"file:{store_path(config)}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        tables = {name: [dict(r) for r in con.execute(f'SELECT * FROM "{name}"') if name != ATTEMPT_LOG or r["status"] == "ok"] for name in names}
    if (log := received.folder(store_path(config)) / "entries.db").exists():
        # Its tables `reads` and `recoveries` are the log of attempts of the data file (`attempts` counts them). What a
        # recovery changes for a later night is the first forecast that may use an entry, which is in this view.
        with contextlib.closing(sqlite3.connect(f"file:{log}?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            tables["entries"] = [dict(r) for r in con.execute(f"SELECT * FROM {received.ENTRIES}")]
    if same_run:
        return {name: sorted(json.dumps(r, sort_keys=True, default=lambda v: hashlib.sha256(v).hexdigest()) for r in found) for name, found in tables.items()}
    with contextlib.closing(sqlite3.connect(f"file:{config.parent / 'mlflow.db'}?mode=ro", uri=True)) as con:
        in_mlflow = {r[0] for r in con.execute("SELECT run_uuid FROM runs WHERE lifecycle_stage = 'active' AND status = 'FINISHED'")}
    learned = {v: r["as_of"] for v, r in nightly.store_state(config)["runs"].items()}
    models = {r["model_version"]: "{model} {day} {data_dvc_md5}".format(day=learned[r["model_version"]], **json.loads(r["details"])) for r in tables["model_events"] if r["event"] == "train"}

    def own(key, value):
        return value if value in (None, "") else NO_RUN if key in LINKS and value not in in_mlflow else "filled"

    version_token = re.compile(r"\bv(\d+)\b")

    def remap_versions(value):
        if isinstance(value, str):
            return version_token.sub(lambda m: f"v[{models[m.group(1)]}]" if m.group(1) in models else m.group(0), value)
        if isinstance(value, list):
            return [remap_versions(v) for v in value]
        if isinstance(value, dict):
            return {k: remap_versions(v) for k, v in value.items()}
        return value

    def plain(value, key=None):
        if isinstance(value, str) and value[:1] in ("{", "["):
            value = json.loads(value)
        if isinstance(value, dict):
            if key == "configurations":
                return {k: own("config_sha256", v) if k == "sha256" else plain(v, k) for k, v in value.items()}
            if key == "decision_runs":
                return {k: plain(v, "decision_run") for k, v in value.items()}
            if key == "decision_run":
                return {k: own("run_id", v) if k == "run" else own("config_sha256", v) if k in ("key", "sha256") else models.get(v, v) if k == "linked" else plain(v, k) for k, v in value.items()}
            return {models.get(k, k) if key == "runs" else k: own(k, v) if k in OWN else plain(v, k) for k, v in value.items()}
        if isinstance(value, list):
            items = [plain(v, key) for v in value]
            if key == "configurations":
                # Moving a copied store to another folder changes only paths inside ops.yaml (and thus its sha256),
                # which appends a consecutive entry with identical settings; collapse adjacent identical settings only.
                kept, last_sig = [], None
                for item in items:
                    sig = json.dumps({k: v for k, v in item.items() if k != "since"}, sort_keys=True, ensure_ascii=False)
                    if sig != last_sig:
                        kept.append(item)
                        last_sig = sig
                return kept
            return items
        if isinstance(value, bytes):
            return hashlib.sha256(value).hexdigest()
        return models.get(value, value) if key in VERSIONS else value

    for r in tables.get("entries", ()):  # as it was saved, it also says whether a night was open just then
        del r["used_from"]
    tables[ATTEMPT_LOG] = [{"forecast_date": r["forecast_date"], "status": r["status"]} for r in tables[ATTEMPT_LOG]]
    tables["state"] = [
        {
            "key": r["key"],
            "value": remap_versions(plain({r["key"]: json.loads(r["value"])}))
            if r["key"] in ("decision_records", "shadow_trials", "shadow_flag")
            else plain({r["key"]: json.loads(r["value"])}),
        }
        for r in tables["state"]
        if r["key"] != LOST_FITS
    ]
    return {name: sorted(json.dumps(plain(r), sort_keys=True, ensure_ascii=False) for r in found) for name, found in tables.items()}


def store_differences(mine: dict[str, list[str]], theirs: dict[str, list[str]]) -> str:
    """The rows that only one of the two has, by table. A row that is there twice counts twice. Empty when they are equal."""
    found = []
    for name in sorted(mine.keys() | theirs.keys()):
        a, b = Counter(mine.get(name, [])), Counter(theirs.get(name, []))
        if a != b or (name in mine) != (name in theirs):
            found.append(f"{name}: {(a - b).total()} too many, {(b - a).total()} missing, e.g. {next(iter((a - b) + (b - a)), '')[:200]}")
    return "; ".join(found)


def content_digest(content: dict[str, list[str]]) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def in_mlflow(config: Path) -> tuple[set, dict[str, dict]]:
    """The finished runs, and what the runs of the nights say about themselves."""
    with contextlib.closing(sqlite3.connect(f"file:{config.parent / 'mlflow.db'}?mode=ro", uri=True)) as con:
        done, said = {r[0] for r in con.execute("SELECT run_uuid FROM runs WHERE lifecycle_stage = 'active' AND status = 'FINISHED'")}, {}
        for run, key, value in con.execute("SELECT p.run_uuid, p.key, p.value FROM params p JOIN tags t ON t.run_uuid = p.run_uuid AND t.key IN ('run_type', 'origin') AND t.value = 'night'"):
            said.setdefault(run, {})[{"forecast_date": "day", "data_file_sha256": "data_sha256"}.get(key, key)] = value
    return done, said


def own_run(row: dict, commit: str | None, done: set, said: dict) -> str:
    """Is the MLflow run that the store names for a night finished, and is it the run of this very night: its date, commit,
    data and recipe? `commit` None: the one of the recipe."""
    commit = commit or json.loads(row["recipe"])["identity"].get("git_head")
    wanted = {"day": row["forecast_date"], "data_dvc_md5": row["dvc_md5"], "data_sha256": row["file_sha256"], "git_head": commit,
              "night_recipe_sha256": hashlib.sha256(row["recipe"].encode()).hexdigest()}
    run = row["mlflow_run_id"]
    return "" if run in done and all(wanted.values()) and {k: said.get(run, {}).get(k) for k in wanted} == wanted else "MLflow does not have the run of this night, or says something else"


def lost_nights(config: Path, commit: str | None = None) -> dict[str, str]:
    """Night -> why its data version, commit, recipe or MLflow runs cannot be found any more, for those that lost one. Two
    stores that both lost them are equal."""
    (done, said), lost = in_mlflow(config), {}
    for row in nightly.query(config, "SELECT * FROM data_versions ORDER BY forecast_date"):
        if not row["recipe"]:
            lost[row["forecast_date"]] = "no recipe"
            continue
        problems = [own_run(row, commit, done, said)]
        if any(m["run_id"] not in done for m in json.loads(row["recipe"])["models"].values()):
            problems.append("MLflow does not have the run of the model")
        try:
            received.read_recipe(received.folder(store_path(config)), sha256(row["recipe"]))
        except (OSError, RuntimeError):
            problems.append("the file of the recipe is gone or was changed")
        if any(problems):
            lost[row["forecast_date"]] = "; ".join(filter(None, problems))
    return lost


def lost_links(config: Path) -> str:
    lost = lost_nights(config)
    return f"no link to data, commit, recipe or MLflow for {lost}" if lost else ""


def attempts(config: Path, night: pd.Timestamp) -> dict[str, int]:
    """What a killed night leaves on purpose or outside the store: its line in the log, its reading of the data
    file that had to be given up, and its fits in MLflow. `night`: the one that was lost."""
    def count(sql):
        return nightly.query(config, sql)[0]["n"]

    with contextlib.closing(sqlite3.connect(f"file:{config.parent / 'mlflow.db'}?mode=ro", uri=True)) as con:
        versions = con.execute("SELECT COUNT(*) FROM model_versions").fetchone()[0]
        running = con.execute("SELECT COUNT(*) FROM runs WHERE status = 'RUNNING'").fetchone()[0]
    with contextlib.closing(sqlite3.connect(f"file:{received.folder(store_path(config)) / 'entries.db'}?mode=ro", uri=True)) as con:
        given_up = con.execute("SELECT COUNT(*) FROM recoveries WHERE night = ?", (str(night.date()),)).fetchone()[0]
    return {
        "reads_given_up": given_up,
        "unfinished_attempts": count("SELECT COUNT(*) AS n FROM night_runs WHERE status IN ('started', 'interrupted')"),
        "mlflow_left_over": running + versions - count("SELECT COUNT(*) AS n FROM model_events WHERE event = 'train'"),
    }


# --- 2. one case ----------------------------------------------------------------------------------------------------
def difference(shown, clean) -> float:
    return float(np.abs(np.asarray(shown, dtype=float) - np.asarray(clean, dtype=float)).max())


def loader_refused(error: Exception) -> bool:
    """The loader read rows as days of another month or year than they say. Its own code raised that, not a bug elsewhere."""
    raised_in = [frame.filename for frame in traceback.extract_tb(error.__traceback__)][-1:]
    return isinstance(error, ValueError) and "tháng/năm" in str(error) and raised_in == [sources.__file__]


def is_the_fault(error: Exception, fault: str, day: pd.Timestamp) -> bool:
    """Did the data check for this fault stop the night, about this day? Nothing else is a detection."""
    if fault == MISSING:
        return isinstance(error, policies.UnknownDays) and error.days == [day]
    if fault == TWICE:  # the second row is read as the same weekday of the next week, which may be in the next month
        return isinstance(error, received.LaterRow) and error.days == [day + WEEK] or loader_refused(error) and str((day + WEEK).date()) in str(error)
    if fault == NEGATIVE:
        return isinstance(error, DataValidationError) and error.failed == {"non_negative": [day]}
    return isinstance(error, policies.UnusualValue) and error.day == day and (error.value == 0) == (fault == ZERO)


def about_real_data(error: Exception, case: Case) -> bool:
    """A question the person can answer without correcting anything: a day the source lacks, or a number that is right."""
    if isinstance(error, policies.UnknownDays):
        return not any(d in case.feed.rows for d in error.days)
    return isinstance(error, policies.UnusualValue) and not (case.in_file and error.day == case.day)


def from_days(days: list[dict], fault: str, day: pd.Timestamp, detected_on, corrected_on, same_again, rerun_error: float | None, tolerance: float) -> dict:
    """Everything a case says that follows from its days, from when the person knew and corrected, from when the memory was that
    of the clean run again, and from the largest difference of a forecast that was made again."""
    t = pd.DataFrame(days).assign(date=lambda x: pd.to_datetime(x["date"]))
    bad, first = t[t["status"] != "right"], t["date"].iloc[0]
    if len(unknown := bad[(bad["status"] == "wrong") & ~np.isfinite(bad["error_median"].astype(float))]):  # a sum would take it as 0
        raise SystemExit(f"{fault} of {day.date()}: wrong forecasts without a deviation of the median on {unknown['date'].dt.date.astype(str).tolist()}")
    # An outage is over with the next scheduled evening. A wrong number in the file never leaves by itself.
    over = fault == OUTAGE or corrected_on is not None
    recovery = back = None
    if same_again is not None:  # everything the policy remembers is that of the clean run again
        recovery = (bad["date"].iloc[-1] + ONE_DAY - bad["date"].iloc[0]).days if len(bad) else 0
    if over:
        right = t[(t["date"] > bad["date"].iloc[0]) & (t["status"] == "right")]["date"] if len(bad) else t["date"].iloc[:1]
        back = None if right.empty else (right.iloc[0] - (bad["date"].iloc[0] if len(bad) else first)).days
    after = t[t["date"] > (corrected_on or day + ONE_DAY)] if over else t.iloc[:0]
    errors, again_right = t["error"].dropna(), rerun_error is None or rerun_error <= tolerance
    off, ends = after.loc[after["status"] != "right", "date"], None
    if over and not (off.empty and again_right):
        last = off.iloc[-1] if len(off) else detected_on  # without a wrong day it is the forecast made again that differs
        ends = NOT_RECOVERED if last == t["date"].iloc[-1] else str((last + ONE_DAY).date())
    return {
        "wrong_days": int((t["status"] == "wrong").sum()), "missing_days": int((t["status"] == "missing").sum()),
        "first_bad_day": None if bad.empty else str(bad["date"].iloc[0].date()), "last_bad_day": None if bad.empty else str(bad["date"].iloc[-1].date()),
        "total_deviation": float(t.loc[t["status"] == "wrong", "error_median"].sum()),  # a missing day has none
        "largest_error": errors.max() if len(errors) else None, "largest_error_median": t["error_median"].max() if len(errors) else None,
        "outcome": NOT_RECOVERED if same_again is None else "recovered", "recovery_days": recovery, "days_to_first_right": back,
        "correct_again_on": None if recovery is None else str((bad["date"].iloc[-1] + ONE_DAY if len(bad) else first).date()),
        "wrong_days_after_correction": int((after["status"] != "right").sum()) if over else None,
        # Of a correction that still differs from the clean run: by how much, and the first day without a difference.
        "largest_error_after_correction": max([*after["error"].dropna(), *([] if rerun_error is None else [rerun_error])], default=None) if over else None,
        "difference_ends_on": ends,
        "equal_after_correction": bool(off.empty and again_right) if over else None,
        "followed_until": days[-1]["date"], "nights_run": len(days),
    }


class Case:
    """What happened to one fault under one policy, evening by evening."""

    def __init__(self, s: dict, feed: Feed, clean: pd.DataFrame, policy: str, check: str, fault: str, day: pd.Timestamp):
        self.s, self.feed, self.clean, self.policy, self.check, self.fault, self.day = s, feed, clean, policy, check, fault, day
        self.in_file = fault != OUTAGE
        self.last = pd.Timestamp(s["end"])
        self.detected_on = self.detected_by = self.corrected_on = self.next_day = self.same_again = None
        self.learned = False  # does a model in use at the end know the wrong number?
        self.blocked = None if fault == OUTAGE else False  # was a wrong value kept out of the next forecast (protocol, section 4)?
        self.again = []  # difference between each forecast that the person made again and the clean one
        self.work = dict.fromkeys(("checks", "corrections", "reruns"), 0)
        self.routine = 0  # checks that took place while the fault was there, with or without it
        self.confirmed = set()  # real days that look unusual in this case and did not in the clean run
        self.confirmed_reruns = 0  # nights that ran again only because such a day had stopped them; what they give is what was issued
        self.days, self.extra = [], {}

    def file(self, evening: pd.Timestamp) -> bytes:
        return self.feed.evening(evening, self.day if self.in_file else None, self.fault)

    def found(self, today: pd.Timestamp, how: str, rerun: bool = True) -> None:
        """The person knows, corrects the row if it is wrong and runs the night again, all on the same day. `rerun` False:
        the night has not run yet, so there is nothing to run again."""
        self.detected_on, self.detected_by = today, how
        self.work["reruns"] += rerun
        if self.in_file:
            self.work["corrections"] += 1
            self.in_file, self.corrected_on = False, today

    def look(self, today: pd.Timestamp, has_forecast: bool) -> bool:
        """The checklist on the morning of `today`, or on its evening before the forecast is computed, from the file at hand
        only. The person holds every day on the list against its source, so they find the fault if its day is there for
        whatever reason. True if they found it."""
        newest = today if self.check == EVENING else today - ONE_DAY
        self.routine += 1
        listed = checklist(self.file(newest), newest, self.s)
        about = sorted(kind for kind, d in listed if self.in_file and d == self.day)
        if not has_forecast:
            about.append("no forecast")
        # Our own count, not what the person knows: right numbers that are on the list only because of the fault.
        self.confirmed |= {d for _, d in listed - checklist(self.feed.evening(newest), newest, self.s) if d != self.day}
        if about:
            self.found(today, "checklist: " + ", ".join(about), rerun=self.check != EVENING or not has_forecast)
        return bool(about)

    def made_again(self, day: pd.Timestamp, shown: list[float]) -> None:
        self.again.append(difference(shown, self.clean.loc[day]))

    def issued(self, day: pd.Timestamp, shown: list[float] | None, why: str = "") -> bool:
        """Record what was there for `day` on the evening before it. True if it is the forecast of the clean run."""
        row = {"date": str(day.date()), "status": "missing", "error": None, "error_median": None, "why": why}
        if shown is not None:
            clean = self.clean.loc[day].to_numpy(dtype=float)
            median = nightly.SHOWN.index("served_median")
            row |= {"error": difference(shown, clean), "error_median": abs(shown[median] - clean[median])}
            row["status"] = "right" if row["error"] <= self.s["agreement_tolerance"] else "wrong"
        self.days.append(row)
        return row["status"] == "right"

    def result(self) -> dict:
        tolerance, rerun_error = self.s["agreement_tolerance"], max(self.again, default=None)
        if len(self.again) != self.work["reruns"]:
            raise RuntimeError(f"{self.policy}, {self.fault}, {self.day.date()}: {self.work['reruns']} forecasts were made again and {len(self.again)} compared")
        return {
            "policy": self.policy, "check": self.check, "fault": self.fault, "fault_day": str(self.day.date()),
            "detected": self.detected_on is not None, "detected_on": self.detected_on and str(self.detected_on.date()), "detected_by": self.detected_by,
            "next_day_forecast": self.next_day, "blocked": self.blocked,
            **from_days(self.days, self.fault, self.day, self.detected_on, self.corrected_on, self.same_again, rerun_error, tolerance),
            "wrong_number_in_data_at_the_end": self.in_file, "wrong_number_in_model_at_the_end": self.learned,
            # Late: at least one forecast was already out, or its evening over, when the person knew.
            "corrected": None if self.corrected_on is None else IN_TIME if self.blocked and self.corrected_on == self.day else LATE,
            "corrected_on": self.corrected_on and str(self.corrected_on.date()),
            **self.work, "confirmations": len(self.confirmed), "reruns_after_confirmation": self.confirmed_reruns,
            "manual_actions": sum(self.work.values()) + len(self.confirmed) + self.confirmed_reruns, "routine_checks_while_open": self.routine,
            # The number a person would have had to notice, where the check of the newest value let ten times as much pass.
            "real_demand_of_missed": self.feed.number(self.day) if self.fault == TEN_TIMES and not self.blocked else None,
            "rerun_error": rerun_error, "reruns_right": sum(x <= tolerance for x in self.again),
            "memory_clean_again_on": self.same_again and str(self.same_again.date()), **self.extra,
        }


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def script_record(home: Path) -> str:
    path = home / "forecasts.csv"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def script_line(day: pd.Timestamp, forecast) -> str:
    return ",".join([str(day.date()), *(repr(float(v)) for v in forecast)]) + "\n"


def script_differences(home: Path, clean: pd.DataFrame, tolerance: float, until: pd.Timestamp, lost: pd.Timestamp) -> str:
    """The only record policy A keeps, held against the clean run up to `until`. Every day must be there except `lost`, the
    one whose night was killed: the script never makes one up, and `missing_days` says so."""
    text, found = script_record(home), []
    if text and not text.endswith("\n"):
        found.append("a half-made line")
    lines = [line.split(",") for line in text.splitlines()]
    if len({line[0] for line in lines}) != len(lines):
        found.append("a day twice")
    if absent := {str(d.date()) for d in clean.loc[:until].index if d != lost} - {line[0] for line in lines}:
        found.append(f"no forecast of {len(absent)} days")
    if any(len(v) != 3 or difference([*map(float, v)] * 2, clean.loc[pd.Timestamp(d)]) > tolerance for d, *v in lines):
        found.append("other forecasts")
    return ", ".join(found)


def traditional_case(home: Path, case: Case) -> dict:
    """The fault is in the file from the evening of its day on. The morning checks see it the next morning at the earliest.
    The check EVENING sees it on that same evening, before the forecast. An outage comes after that check, so it is seen on
    the next evening: then the lost forecast is made late and that of the next day in time."""
    before = "".join(script_line(d, case.clean.loc[d, nightly.SHOWN[:3]]) for d in case.clean.loc[: case.day].index)
    (home / "forecasts.csv").write_text(before, encoding="utf-8")  # what the script had issued by then
    (home / "history.csv").unlink(missing_ok=True)
    due, before_forecast = A_CHECKS[case.check], case.check == EVENING
    has_forecast = True  # the evening before the fault was a normal one

    def check(today):
        reruns = case.work["reruns"]
        if (case.in_file or not has_forecast) and due(today) and case.look(today, has_forecast) and case.work["reruns"] > reruns:
            (home / "data.csv").write_bytes(case.file(today - ONE_DAY))
            traditional_night(home, today)  # late: it replaces what was there for today, after the evening it was needed
            case.made_again(today, traditional_forecast(home, today))

    for today in pd.date_range(case.day, case.last - ONE_DAY):
        tomorrow, why = today + ONE_DAY, ""
        if before_forecast or today > case.day:
            check(today)
        (home / "data.csv").write_bytes(case.file(today))
        if case.fault == OUTAGE and today == case.day:
            lose_the_night(_hold_script, home, tomorrow)
            why = "process killed"
            now = script_record(home)
            case.extra = {"store_after_kill": EQUAL if now == before else "forecasts.csv has changed", "store_sha256_before_kill": sha256(before), "store_sha256_after_kill": sha256(now)}
        else:
            try:
                traditional_night(home, tomorrow)
            except ValueError as error:  # nobody is told that the script failed
                if not (case.in_file and case.fault == TWICE and loader_refused(error)):
                    raise
                why = f"script failed: {type(error).__name__}: {str(error).splitlines()[0]}"
        shown = traditional_forecast(home, tomorrow)
        if case.fault == OUTAGE and today == case.day:
            case.extra["forecast_same_evening"] = shown is not None
        has_forecast = shown is not None
        right = case.issued(tomorrow, shown, why)
        if today == case.day:
            case.next_day = why or ("right" if right else "wrong")
            if case.fault != OUTAGE:
                case.blocked = shown is None or case.corrected_on == case.day  # no forecast, or the value removed before it (check EVENING)
        if right and not case.in_file and (today > case.day or case.corrected_on is not None):
            case.same_again = tomorrow  # its only memory is the file, and that is the original again
            break
    else:
        if not before_forecast:
            check(case.last)  # the last check of the year; its evening would forecast a day outside it
    if case.fault == OUTAGE:
        late = traditional_forecast(home, case.day + ONE_DAY)
        case.extra |= {"store_after_catching_up": script_differences(home, case.clean, case.s["agreement_tolerance"], pd.Timestamp(case.days[-1]["date"]), case.day + ONE_DAY) or EQUAL,
                       "store_sha256_after_catching_up": sha256(script_record(home)),
                       "late_forecast_right": late and difference(late, case.clean.loc[case.day + ONE_DAY]) <= case.s["agreement_tolerance"]}
    return case.result()


def what_stopped(error: Exception) -> str:
    """The data check that stopped the night."""
    if isinstance(error, policies.UnusualValue):
        return "check of the newest value"
    if isinstance(error, policies.UnknownDays):
        return "a day without a number"
    if isinstance(error, received.LaterRow):
        return "a row for a day to come"
    return "validation: " + ", ".join(error.failed) if isinstance(error, DataValidationError) else "a row of another month"


def loop_again(config: Path, night: pd.Timestamp, content: bytes) -> list[float]:
    """The forecast for `night` made again from `content`, as tools/restore_night.py does it: with the model and the interval
    offset of that night. The store keeps what was issued."""
    row, = nightly.query(config, f"SELECT recipe FROM data_versions WHERE forecast_date = '{night.date()}'")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "data.csv"
        path.write_bytes(content)
        f = restore_night.forecast_again(json.loads(row["recipe"]), path)["champion"]
    lower, upper = (f[k] if f[f"served_{k}"] is None else f[f"served_{k}"] for k in ("lower", "upper"))
    return [f["lower"], f["forecast"], f["upper"], lower, f["forecast"], upper]


def learned_from_it(config: Path, case: Case) -> bool:
    """Was the model in use, or the one in shadow, fitted on the fault day while its wrong number stood in the file?"""
    state = nightly.store_state(config)
    fitted = {r["model_version"]: pd.Timestamp(r["date"]) for r in nightly.query(config, "SELECT model_version, date FROM model_events WHERE event = 'train'")}
    return case.fault != OUTAGE and any(pd.Timestamp(state["runs"][v]["as_of"]) > case.day and (case.corrected_on is None or fitted[v] <= case.corrected_on)
                                        for v in (state["champion"], state["challenger"]) if v)


def blocked_refits(config: Path, until: str) -> set[str]:
    """The scheduled refits up to one day that the gate did not let into use (protocol, change 60)."""
    return {f"{r['date']} {json.loads(r['details'])['model']}" for r in nightly.query(config, f"SELECT date, details FROM model_events WHERE event = 'refit_blocked' AND date <= '{until}'")}


def loop_case(snapshot: Path, home: Path, case: Case, kept: dict, clean_config: Path, caught_up: Path) -> dict:
    """`caught_up`: the content of the clean store on the evening after next, for an outage."""
    from bloodcast.ops import entry

    config, already = place(copy_home(snapshot, home)), confirmed_days(clean_config)

    def evening(today: pd.Timestamp, tomorrow: pd.Timestamp) -> str:
        """The night for `tomorrow`, run on the evening of `today` with a person at hand, who is told when it stops."""
        stopped, asked = "", set()
        while True:
            (home / "data.csv").write_bytes(case.file(today))
            try:
                nightly.one_night(config, tomorrow, arrived=today)
                if stopped:
                    case.made_again(tomorrow, loop_forecast(config, tomorrow))
                return stopped
            except (DataValidationError, ValueError) as error:  # the checks and the loader; what is not about data is raised again below
                if case.in_file and is_the_fault(error, case.fault, case.day):
                    stopped = what_stopped(error)
                    if today == case.day:
                        case.blocked = loop_forecast(config, tomorrow) is None
                    case.work["checks"] += 1  # the person looks because the system stopped
                    case.found(today, stopped)
                    continue
                if str(error) in asked or not about_real_data(error, case):  # the answer changed nothing, or there is none
                    raise
                asked.add(str(error))
                about = {*nightly.answer(config, error)}  # real data that needs a person
                case.confirmed |= about - already
                case.confirmed_reruns += not about & already  # with such a day the night of the clean run stopped too

    def morning(today):
        if case.check != SYSTEM and case.in_file and today > case.day and CHECKS[case.check](today) and case.look(today, has_forecast=True):
            case.made_again(today, loop_again(config, today, case.file(today - ONE_DAY)))

    try:
        for today in pd.date_range(case.day, case.last - ONE_DAY):
            tomorrow = today + ONE_DAY
            morning(today)
            if case.fault == OUTAGE and today == case.day:
                (home / "data.csv").write_bytes(case.file(today))
                if today in already:  # the person spoke about this day, as in the clean run, before the night was lost
                    if today in case.feed.rows:
                        entry.confirm(config, today, by=nightly.PERSON)
                    else:
                        entry.save(config, today.date(), unknown=True, by=nightly.PERSON)
                before = store_content(config, same_run=True)
                lose_the_night(_hold_loop, config, tomorrow)
                shown, after = loop_forecast(config, tomorrow), store_content(config, same_run=True)
                case.extra = {"forecast_same_evening": shown is not None, "store_after_kill": store_differences(after, before) or EQUAL,
                              "store_sha256_before_kill": content_digest(before), "store_sha256_after_kill": content_digest(after)}
                case.issued(tomorrow, shown, "process killed")
                case.next_day = "process killed"
                continue
            if case.fault == OUTAGE and today == case.day + ONE_DAY:  # the scheduled run also makes up the lost night
                if signs := signs_of_a_lost_night(config, today):
                    case.detected_on, case.detected_by = today, signs
                evening(today, today)  # the file already holds the number of today
                late = loop_forecast(config, today)
                case.extra["late_forecast_right"] = difference(late, case.clean.loc[today]) <= case.s["agreement_tolerance"]
            stopped = evening(today, tomorrow)
            right = case.issued(tomorrow, loop_forecast(config, tomorrow))
            if case.fault == OUTAGE and today == case.day + ONE_DAY:
                content = store_content(config, same_run=False)
                case.extra["store_after_catching_up"] = "; ".join(filter(None, [store_differences(content, json.loads(caught_up.read_text(encoding="utf-8"))), lost_links(config)])) or EQUAL
                case.extra["store_sha256_after_catching_up"] = content_digest(store_content(config, same_run=True))
            if today == case.day:
                case.next_day = f"stopped by {stopped}, then {'right' if right else 'wrong'}" if stopped else "right" if right else "wrong"
            now, then = memory(config), kept[str(tomorrow.date())]
            if not case.in_file and now == then:
                case.same_again = tomorrow
                break
        else:
            morning(case.last)  # the last check of the year; its evening would forecast a day outside it
        case.learned = learned_from_it(config, case)
        case.extra["memory_still_different"] = "; ".join(k for k in then if now[k] != then[k]) or None
        alerts = "SELECT date, rule, level FROM alerts WHERE date < '{}'".format(max(d["date"] for d in case.days))  # an alert is about the day before the night
        case.extra["alerts_that_differ"] = len({tuple(r.values()) for r in nightly.query(config, alerts)} ^ {tuple(r.values()) for r in nightly.query(clean_config, alerts)})
        here, clean = (blocked_refits(c, max(d["date"] for d in case.days)) for c in (config, clean_config))
        case.extra |= {"refits_blocked_by_the_fault": "; ".join(sorted(here - clean)) or None, "refits_blocked_without_it_only": "; ".join(sorted(clean - here)) or None}
        if case.fault == OUTAGE:
            case.extra |= attempts(config, case.day + ONE_DAY)
        return case.result()
    finally:
        shutil.rmtree(home, ignore_errors=True)


def answered_late(main: dict, check: str, s: dict) -> dict:
    """The case `main` of B or C if nobody acts on the evening of the stop, but first on a morning of `check` (protocol, change
    44). It is derived, not simulated again: the night stays stopped, so on every evening until then no forecast exists when
    the evening ends. Each of those days is one missing forecast, also when it is made up later, and none is wrong. Then the
    person corrects the row once and runs the nights again once, as in `main`, and the system catches up. After that every
    evening is that of `main`, or of the clean run where the memory of `main` was that of the clean run already. The tests and
    the trial of the protocol drive the real loop through such cases and find the same.
    A fault that the system did not notice stops nothing, so there is nothing to answer. An outage does not stop the system
    either: the run of the next evening takes place by itself and makes up for the lost night, whoever is there."""
    row, kept = main["row"], main["days"]
    if row["fault"] == OUTAGE or not row["detected"]:
        return {"row": {**row, "check": check}, "days": kept}
    if not row["blocked"] or row["detected_on"] != row["fault_day"] or row["corrected_on"] != row["detected_on"]:
        raise RuntimeError(f"{row['policy']}, {row['fault']}, {row['fault_day']}: only a night that stopped before its forecast and was answered at once can be derived")
    day, end = pd.Timestamp(row["fault_day"]), pd.Timestamp(s["end"])
    acts = first_check(check, day)
    if acts >= end:
        raise RuntimeError(f"Nobody could answer the stop of {day.date()} before the last evening of the year")
    same_again = row["memory_clean_again_on"] and max(pd.Timestamp(row["memory_clean_again_on"]), acts + ONE_DAY)
    of_main, days = {d["date"]: d for d in kept}, []
    for d in pd.date_range(day + ONE_DAY, same_again or end):
        nothing = {"date": str(d.date()), "status": "missing", "error": None, "error_median": None, "why": "the system had stopped and nobody had acted"}
        equal = {"date": str(d.date()), "status": "right", "error": 0.0, "error_median": 0.0, "why": "equal memory and data"}
        days.append(nothing if d <= acts else of_main.get(str(d.date()), equal))
    return {"days": days, "row": {
        **row, "check": check, "next_day_forecast": f"stopped by {row['detected_by']}, and nobody acted before {acts.date()}",
        **from_days(days, row["fault"], day, day, acts, same_again, row["rerun_error"], s["agreement_tolerance"]),
        "corrected": LATE, "corrected_on": str(acts.date()), "memory_clean_again_on": same_again and str(same_again.date())}}


# --- the study ------------------------------------------------------------------------------------------------------
def routine_checks(s: dict, check: str) -> int:
    """How often the person goes through the checklist in the whole year, fault or no fault."""
    return 0 if check not in A_CHECKS else sum(map(A_CHECKS[check], pd.date_range(s["start"], s["end"])))


def fault_days(s: dict, day_of_month: int) -> list[pd.Timestamp]:
    return [first + pd.Timedelta(days=day_of_month - 1) for first in pd.date_range(s["start"], s["end"], freq="MS")]


def case_file(out: Path, day: pd.Timestamp, name: str, fault: str) -> Path:
    return out / "cases" / f"{day.date()}-{name}-{fault.replace(' ', '-')}.json"


def wanted_checks(s: dict, feed: Feed, name: str, fault: str, day: pd.Timestamp, detected_on: pd.Timestamp | None) -> list[str]:
    """The cases that one fault must have. "none": the day cannot have this fault, which only its real demand decides.
    `detected_on`: when the system of B or C noticed the fault. If that was not before the first Monday, a person looks too."""
    if not feed.can_have(day, fault):
        return ["none"]
    if s["policies"][name] == "once":
        return list(A_CHECKS)
    monday = next(d for d in pd.date_range(day + ONE_DAY, day + WEEK) if CHECKS["weekly"](d))
    return [SYSTEM, "weekly"] if fault != OUTAGE and (detected_on is None or detected_on >= monday) else [SYSTEM]


def finished(path: Path, identity: dict, s: dict, feed: Feed) -> list[dict] | None:
    """The cases of an earlier session, if they belong to this study, are whole and say what follows from their days. None if they are still to be made."""
    if not path.exists():
        return None
    kept, day, problems = json.loads(path.read_text(encoding="utf-8")), pd.Timestamp(identity["fault_day"]), []
    if kept.get("identity") != identity:
        problems.append("made for something else")
    cases = kept.get("cases") or []
    rows = [c["row"] for c in cases]
    seen = next((r["detected_on"] for r in rows if r.get("check") == SYSTEM), None)
    if [r["check"] or "none" for r in rows] != wanted_checks(s, feed, identity["policy"], identity["fault"], day, seen and pd.Timestamp(seen)):
        problems.append("not every check is there")
    for row, days in ((c["row"], c["days"]) for c in cases):
        if any(row[k] != identity[k] for k in ("policy", "fault", "fault_day")):
            problems.append("a row of another case")
        if row["check"] is None:
            continue
        end = row["memory_clean_again_on"] or s["end"]
        if [d["date"] for d in days] != [str(d.date()) for d in pd.date_range(day + ONE_DAY, end)]:
            problems.append("days are missing")
            continue
        found, same_again = row["detected_on"] and pd.Timestamp(row["detected_on"]), row["memory_clean_again_on"] and pd.Timestamp(row["memory_clean_again_on"])
        again = from_days(days, row["fault"], day, found, found if row["corrections"] else None, same_again, row["rerun_error"], s["agreement_tolerance"])
        if wrong := [k for k, v in again.items() if row.get(k, "absent") != v]:
            problems.append(f"{', '.join(wrong)} not those of its days")
        if (row["reruns"] == 0) != (row["rerun_error"] is None) or (row["reruns_right"] == row["reruns"]) != (row["rerun_error"] is None or row["rerun_error"] <= s["agreement_tolerance"]):
            problems.append("the forecasts made again contradict their largest difference")
    if problems:
        raise SystemExit(f"{path} cannot be used ({', '.join(dict.fromkeys(problems))}): put it back as it was written, or use a new folder")
    return cases


def identity_of(identity: dict, name: str, fault: str, day: pd.Timestamp) -> dict:
    return {**identity, "policy": name, "fault": fault, "fault_day": str(day.date())}


STOP = "stop"  # in the work folder: a policy failed, so the others stop too


def may_go_on(work: Path) -> None:
    """Asked between two nights and between two faults."""
    if (work / STOP).exists():
        raise SystemExit("Stopped, because another policy failed")


def alone(work_of_policy):
    """Only one process at a time works on a policy of a study, also when two sessions are started by mistake."""
    @functools.wraps(work_of_policy)
    def inner(out: Path, original: Path, s: dict, identity: dict, name: str, *more):
        path = Path(out) / "work" / f"{name}.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w") as held:
            try:
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit(f"Another process still works on policy {name} in {out}: wait until it has stopped, then start again") from None
            return work_of_policy(out, original, s, identity, name, *more)
    return inner


@alone
def pass_of(out: Path, original: Path, s: dict, identity: dict, name: str, wanted: dict[pd.Timestamp, bool]) -> None:
    work, clean = Path(out) / "work", Path(original) / "runs" / name
    extra_pass(work, name, clean, s, Feed(s), wanted)
    check_pass(work, name, clean, s)


@alone
def cases_of(out: Path, original: str, s: dict, identity: dict, name: str, day: str) -> None:
    """Every fault of one policy on one day. Finished ones are kept."""
    out, original, day, feed = Path(out), Path(original), pd.Timestamp(day), Feed(s)
    clean_config, work = original / "runs" / name / "ops.yaml", out / "work"
    clean = nightly.loop_results(clean_config)[0][nightly.SHOWN]
    for fault in (*FAULTS, OUTAGE):
        path, mine = case_file(out, day, name, fault), identity_of(identity, name, fault, day)
        if finished(path, mine, s, feed) is not None:
            continue
        may_go_on(work)
        results = []

        def follow(check: str) -> Case:
            case = Case(s, feed, clean, name, check, fault, day)
            if s["policies"][name] == "once":
                row = traditional_case(work / "script", case)
            else:
                kept = json.loads((work / f"memory-{name}.json").read_text())
                caught_up = work / f"store-{name}-{(day + 2 * ONE_DAY).date()}.json"
                row = loop_case(work / "snapshots" / f"{day.date()}-{name}", work / "cases" / path.stem / check, case, kept, clean_config, caught_up)
            results.append({"row": row, "days": case.days})
            return case

        if not feed.can_have(day, fault):
            results.append({"row": {"policy": name, "check": None, "fault": fault, "fault_day": str(day.date()), "not_injected": feed.why_not(day)}, "days": []})
        elif s["policies"][name] == "once":
            for check in A_CHECKS:
                follow(check)
        elif "weekly" in wanted_checks(s, feed, name, fault, day, follow(SYSTEM).detected_on):
            follow("weekly")
        write(path, json.dumps({"identity": mine, "cases": results}, default=lambda v: v.item()))
        nightly.note(out, kind_of(day.day), s["year"], "progress", part=path.relative_to(out).as_posix(), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        print(f"{day.date()} {name} {fault}: " + "; ".join(f"{r['row']['check']}: wrong {r['row'].get('wrong_days')}, missing {r['row'].get('missing_days')}" for r in results), flush=True)


def scenario_of(check: str | None) -> str:
    return SECONDARY if check == EVENING or check in ANSWERED else MAIN_RUN


def summary(cases: pd.DataFrame, s: dict) -> pd.DataFrame:
    rows = []
    for (policy, check, fault), c in cases[cases["not_injected"].isna()].groupby(["policy", "check", "fault"], sort=False):
        days = c["recovery_days"].dropna()
        rows.append({
            "policy": policy, "check": check, "scenario": scenario_of(check), "fault": fault, "injected": len(c), "detected": int(c["detected"].sum()),
            "blocked": None if fault == OUTAGE else int(c["blocked"].sum()), "recovered": len(days),
            NOT_RECOVERED: int(c["outcome"].eq(NOT_RECOVERED).sum()), "wrong_days": int(c["wrong_days"].sum()), "missing_days": int(c["missing_days"].sum()),
            "total_deviation": c["total_deviation"].sum(), "last_bad_day": max(c["last_bad_day"].dropna(), default=None),
            "wrong_number_in_data_at_the_end": int(c["wrong_number_in_data_at_the_end"].sum()), "wrong_number_in_model_at_the_end": int(c["wrong_number_in_model_at_the_end"].sum()),
            "main_recovery_days_mean_among_recovered_cases": days.mean(), "main_recovery_days_max_among_recovered_cases": days.max(), "days_to_first_right_mean": c["days_to_first_right"].mean(),
            "corrected_before_issue": int(c["corrected"].eq(IN_TIME).sum()), "corrected_late": int(c["corrected"].eq(LATE).sum()),
            "largest_error": c["largest_error"].max(), "largest_error_median": c["largest_error_median"].max(),
            **{k: int(c[k].sum()) for k in ("checks", "confirmations", "corrections", "reruns", "reruns_after_confirmation", "manual_actions")},
            "routine_checks_in_the_year": routine_checks(s, check), "reruns_right": int(c["reruns_right"].sum()),
            "equal_after_correction": int(c["equal_after_correction"].eq(True).sum()), "wrong_days_after_correction": int(c["wrong_days_after_correction"].fillna(0).sum()),
            "largest_error_after_correction": c["largest_error_after_correction"].max(), "difference_ends_on": "; ".join(c["difference_ends_on"].dropna()) or None,
        })
    return pd.DataFrame(rows)


def verdict(mine: pd.Series, theirs: pd.Series) -> str:
    """The rule of protocol change 33 on three numbers of one kind of fault: cases that recovered (more is better), wrong
    and missing forecasts, and total deviation (less is better)."""
    better = [mine["recovered"] > theirs["recovered"], *(beyond_rounding(theirs[k] - mine[k], mine[k], theirs[k]) for k in ("wrong_and_missing", "total_deviation"))]
    worse = [mine["recovered"] < theirs["recovered"], *(beyond_rounding(mine[k] - theirs[k], mine[k], theirs[k]) for k in ("wrong_and_missing", "total_deviation"))]
    if any(better) and any(worse):
        return MIXED
    return LESS if any(better) else MORE if any(worse) else SAME


NUMBERS = ["injected", "recovered", "wrong_and_missing", "total_deviation"]


def per_fault(cases: pd.DataFrame, s: dict, feed: Feed, day_of_month: int, policy: str, check: str) -> pd.DataFrame:
    """What every kind of fault did to one policy with one check. `gap`: not every injection of the year is there, once, or
    there was no day that could have this fault: then nothing was seen, which is not the same as no difference."""
    c, days = cases[cases["not_injected"].isna() & (cases["policy"] == policy) & (cases["check"] == check)], fault_days(s, day_of_month)
    if len(empty := c[c[["outcome", "wrong_days", "missing_days", "total_deviation"]].isna().any(axis=1)]):  # a sum would take it as 0
        raise SystemExit(f"cases without a number that the verdict needs: {empty[['policy', 'check', 'fault', 'fault_day']].values.tolist()}")
    c = c.assign(injected=1, recovered=c["outcome"].eq("recovered"), wrong_and_missing=c["wrong_days"] + c["missing_days"])
    found = c.groupby("fault")[[*NUMBERS, "wrong_days", "missing_days"]].sum().reindex([*FAULTS, OUTAGE], fill_value=0)
    return found.assign(gap=[len(days) != s["calendar"]["months"] or c.loc[c["fault"] == fault, "fault_day"].tolist() != [str(d.date()) for d in days if feed.can_have(d, fault)] or not found.loc[fault, "injected"] for fault in found.index])


# Scenario, how B and C are answered, and the check of A it is held against.
SITUATIONS = ((MAIN_RUN, SYSTEM, nightly.MAIN_CHECK), (SECONDARY, SYSTEM, EVENING), *((SECONDARY, check, nightly.MAIN_CHECK) for check in ANSWERED))


def controls(cases: pd.DataFrame, s: dict, feed: Feed, day_of_month: int) -> pd.DataFrame:
    """The second half of change 46: the controls of B and C to recommend, by kind of fault. `recommended_in_main_run` if that says
    LESS (change 33). `still_holds`: is that also so in a scenario of change 44, where one side at a time is another one?
    Empty where nothing was recommended. The controls work without fitting again and without changing the model."""
    a, rows = next(name for name, kind in s["policies"].items() if kind == "once"), []
    for name in (n for n in s["policies"] if n != a):
        main = {}
        for scenario, check, check_of_a in SITUATIONS:
            mine, theirs = per_fault(cases, s, feed, day_of_month, name, check), per_fault(cases, s, feed, day_of_month, a, check_of_a)
            for fault in mine.index:
                x, y = mine.loc[fault], theirs.loc[fault]
                said = NOT_ENOUGH if x["gap"] or y["gap"] else verdict(x, y)
                advice = main.setdefault(fault, None if said == NOT_ENOUGH else said == LESS)
                rows.append({"policy": name, "fault": fault, "scenario": scenario, "check": check, f"check_of_{a}": check_of_a,
                             **{k: v for n in ("injected", "recovered", "wrong_days", "missing_days", "total_deviation") for k, v in ((n, x[n]), (f"{n}_of_{a}", y[n]))},
                             "verdict": said, "recommended_in_main_run": advice, "still_holds": None if scenario == MAIN_RUN or not advice or said == NOT_ENOUGH else said == LESS})
    return pd.DataFrame(rows)


def verdicts(cases: pd.DataFrame, s: dict, feed: Feed, day_of_month: int) -> pd.DataFrame:
    """B and C against A with its weekly check, per kind of fault. The totals are only shown: how often each fault occurs
    was set by the study, so they conclude nothing. Without every injection of the year there is no verdict."""
    rows = []
    for name, reference in ((b, a) for b, x in s["policies"].items() if x != "once" for a, y in s["policies"].items() if y == "once"):
        mine, theirs = (per_fault(cases, s, feed, day_of_month, p, main_check(s, p)) for p in (name, reference))
        gaps = mine.pop("gap") | theirs.pop("gap")
        for fault in [*mine.index, "total"]:
            a, b = (t.sum() if fault == "total" else t.loc[fault] for t in (mine, theirs))
            rows.append({"policy": name, "against": f"{reference}, {nightly.MAIN_CHECK} check", "fault": fault, **{k: v for n in NUMBERS for k, v in ((n, a[n]), (f"{n}_of_{reference}", b[n]))},
                         "verdict": None if fault == "total" else NOT_ENOUGH if gaps[fault] else verdict(a, b)})
    return pd.DataFrame(rows).astype({k: int for n in NUMBERS[:3] for k in rows[0] if k.startswith(n)})


def with_late_answers(cases: list[dict], s: dict) -> list[dict]:
    """The cases of one fault, and those that change 44 derives from what the system of B or C noticed."""
    return [*cases, *(answered_late(c, check, s) for c in cases if c["row"]["check"] == SYSTEM for check in ANSWERED)]


def tables(out: Path, s: dict, feed: Feed, identity: dict, days: list[pd.Timestamp]) -> dict[str, pd.DataFrame]:
    """The tables of the cases, from the case files."""
    kept = []
    for fault, name, day in itertools.product((*FAULTS, OUTAGE), s["policies"], days):
        if (cases := finished(path := case_file(out, day, name, fault), identity_of(identity, name, fault, day), s, feed)) is None:
            raise SystemExit(f"{path} is not there")
        kept += with_late_answers(cases, s)
    cases = pd.DataFrame([{**r["row"], "scenario": scenario_of(r["row"]["check"])} for r in kept])
    if "not_injected" not in cases:
        cases["not_injected"] = None
    columns = ["policy", "check", "scenario", "fault", "fault_day", "date", "status", "error", "error_median", "why"]
    wrong = [{**r["row"], "scenario": scenario_of(r["row"]["check"]), **d} for r in kept for d in r["days"] if d["status"] != "right"]
    return {"cases": cases, "wrong_days": pd.DataFrame(wrong, columns=columns), "summary": summary(cases, s)}


# --- 3. evidence for the criteria of the protocol -------------------------------------------------------------------
def false_stops(original: Path, s: dict) -> pd.DataFrame:
    """Nights of the run without faults that stopped on real data: a number that is right, or a day the source lacks."""
    rows = []
    for name in s["policies"]:
        for r in nightly.query(original / "runs" / name / "ops.yaml", "SELECT date, details FROM model_events WHERE event = 'value_confirmed' ORDER BY date"):
            d = json.loads(r["details"])
            rows.append({"policy": name, "night": r["date"], **{k: d[k] for k in ("day", "value", "level", "ratio")}, "why": "real gap" if d["value"] is None else "real 0" if d["value"] == 0 else "high demand"})
    return pd.DataFrame(rows, columns=["policy", "night", "day", "value", "level", "ratio", "why"])


REAL_GAP = "ngày thật bị thiếu"


def first_check(check: str, evening: pd.Timestamp) -> pd.Timestamp:
    """The first morning after `evening` on which the person of `check` acts."""
    return next(d for d in pd.date_range(evening + ONE_DAY, evening + WEEK) if ANSWERED[check](d))


def real_gaps(stops: pd.DataFrame, s: dict) -> pd.DataFrame:
    """Protocol, change 52: the stops of B and C on days that the source really lacks, by when the person answers. In the main
    run that is the same evening, so no forecast is missing. Answered late, the system stays stopped, so there is none for
    every day from the night that stopped to the day of the answer; then the nights run again and catch up. A year
    without such a day has rows of 0. This is counted apart: no injected fault, and no other table has it."""
    rows, end = [], pd.Timestamp(s["end"])
    for name in (n for n, kind in s["policies"].items() if kind != "once"):
        mine = stops[(stops["policy"] == name) & (stops["why"] == "real gap")]
        nights = sorted(set(pd.to_datetime(mine["night"])))
        for check in (SYSTEM, *ANSWERED):
            late = {} if check == SYSTEM else {night: min(first_check(check, night - ONE_DAY), end) for night in nights}
            missing = sorted({d for night, acts in late.items() for d in pd.date_range(night, acts)})
            rows.append({"policy": name, "fault": REAL_GAP, "scenario": scenario_of(check), "check": check, "days": len(mine), "stops": len(nights),
                         "missing_days": len(missing), "missing_dates": "; ".join(str(d.date()) for d in missing) or None})
    return pd.DataFrame(rows)


def nights_log(original: Path, s: dict, commit: str) -> pd.DataFrame:
    """What every night of the finished run was made from: the last day each model learned from, as its training run in
    MLflow recorded it, and the last day of the data file. `past_only` is about every model of the night: the one in use, the one in
    shadow, any fitted in it, and all those of a comparison. `run_problem`: the MLflow run is not that of this night.
    `not_in_store`: a shadow or a comparison that the replay has in this night and the store does not, so that nobody can say
    what it learned from."""
    parts, replayed = [], pd.read_csv(original / "replay_events.csv")
    for name in s["policies"]:
        config = original / "runs" / name / "ops.yaml"
        with contextlib.closing(sqlite3.connect(f"file:{config.parent / 'mlflow.db'}?mode=ro", uri=True)) as con:
            learned = dict(con.execute("SELECT run_uuid, value FROM params WHERE key = 'train_end'"))
        runs = {version: r["run_id"] for version, r in nightly.store_state(config)["runs"].items()}
        in_shadow = {r["target_date"]: r["model_version"] for r in nightly.query(config, "SELECT target_date, model_version FROM forecasts WHERE role = 'challenger'")}
        fitted, compared, gate, lost = {}, {}, {}, lost_nights(config, commit)
        for r in nightly.query(config, "SELECT date, event, model_version, details FROM model_events"):
            d = json.loads(r["details"])
            if r["event"] == "train":
                fitted.setdefault(r["date"], []).append(learned.get(runs.get(r["model_version"])))
            elif r["event"] in ("comparison", "proposal"):  # a fit that says nothing about its days is not known to be of the past
                for kind, rows in (("", compared), ("gate_", gate)):
                    known = d.get(f"{kind}learned", [])
                    rows.setdefault(r["date"], []).extend([*known, *[[None, None, None]] * (d.get(f"{kind}fits", 0) - len(known))])

        decided, running, expected_shadow = replayed[replayed["policy"] == name], False, set()
        for d in (str(d.date()) for d in pd.date_range(s["start"], s["end"])):
            for event in decided.loc[decided["date"] == d, "event"]:  # in their order: one may end and another begin
                running = {"shadow start": True, "switch": False, "rejection": False}.get(event, running)
            if running:
                expected_shadow.add(d)
        held = {r["date"] for r in nightly.query(config, "SELECT date FROM model_events WHERE event = 'comparison'")}
        absent = {d: ["the forecast of the model in shadow"] for d in expected_shadow - in_shadow.keys()}
        for d in set(decided.loc[decided["event"] == "comparison", "date"]) - held:
            absent.setdefault(d, []).append("the comparison")

        def past(t):
            day, shadow = t["date"], t["shadow_last_training_day"]
            good = [last is not None and last < day for last in fitted.get(day, [])] + [last is not None and last < first <= day for _, first, last in [*compared.get(day, []), *gate.get(day, [])]]
            return isinstance(t["last_training_day"], str) and t["last_training_day"] < day and isinstance(t["last_data_day"], str) and t["last_data_day"] < day and (
                day not in in_shadow or isinstance(shadow, str) and shadow < day) and all(good)

        rows = nightly.query(config, "SELECT f.target_date AS date, f.model_version, d.last_data_date AS last_data_day FROM forecasts f LEFT JOIN data_versions d ON d.forecast_date = f.target_date WHERE f.role = 'champion' ORDER BY f.target_date")
        parts.append(pd.DataFrame(rows).assign(policy=name, last_training_day=lambda t: t["model_version"].map(runs).map(learned), shadow_version=lambda t: t["date"].map(in_shadow),
                                              shadow_last_training_day=lambda t: t["shadow_version"].map(runs).map(learned), models_fitted=lambda t: t["date"].map(lambda d: len(fitted.get(d, []))),
                                              compared_fits=lambda t: t["date"].map(lambda d: len(compared.get(d, []))),
                                              gate_fits=lambda t: t["date"].map(lambda d: len(gate.get(d, []))), run_problem=lambda t: t["date"].map(lost),
                                              not_in_store=lambda t: t["date"].map({d: ", ".join(x) for d, x in absent.items()})).assign(past_only=lambda t: t.apply(past, axis=1)))
    return pd.concat(parts)[["policy", "date", "model_version", "last_training_day", "last_data_day", "shadow_version", "shadow_last_training_day", "models_fitted", "compared_fits", "gate_fits", "past_only", "run_problem", "not_in_store"]]


def lost_origin(home: Path, night: pd.Timestamp, commit: str) -> str:
    """Why the night cannot be made again from what was kept: its data version, its commit, its MLflow run and that of its
    model must all be there and say the same thing. Empty if they do."""
    config, found = home / "ops.yaml", []
    row = next(iter(nightly.query(config, f"SELECT * FROM data_versions WHERE forecast_date = '{night.date()}'")), None)
    if row is None or not row["recipe"]:
        return "the store has no recipe of this night"
    (done, said), state = in_mlflow(config), nightly.store_state(config)
    try:  # as tools/restore_night.py does: the file that the MLflow run names
        recipe = received.read_recipe(received.folder(store_path(config)), said.get(row["mlflow_run_id"], {})["night_recipe_sha256"])
    except (OSError, KeyError, RuntimeError) as problem:
        found.append(f"MLflow names no recipe, or its file is gone or was changed ({type(problem).__name__})")
        recipe = json.loads(row["recipe"])
    issued = {f["role"]: f for f in nightly.query(config, f"SELECT * FROM forecasts WHERE target_date = '{night.date()}'")}
    if not row["dvc_md5"] or (row["dvc_md5"], row["file_sha256"]) != (recipe["data"]["dvc_md5"], recipe["data"]["sha256"]):
        found.append("the store and the recipe name different data")
    elif not received._cached(received.folder(store_path(config)) / ".dvc" / "cache", row["dvc_md5"]).is_file():
        found.append("DVC does not have the data")
    if {recipe["identity"].get("git_head"), *(f["git_head"] for f in issued.values())} != {commit}:
        found.append("another commit, or none")
    if problem := own_run(row, commit, done, said):
        found.append(problem)
    if set(recipe["models"]) != set(issued) or any(
            m["version"] != issued[role]["model_version"] or m["run_id"] not in done or m["run_id"] != state["runs"].get(m["version"], {}).get("run_id") for role, m in recipe["models"].items()):
        found.append("MLflow does not have the run of the model, or the recipe names another model")
    numbers = ("lower", "forecast", "upper", "served_lower", "served_upper")
    if {role: {k: f[k] for k in numbers} for role, f in issued.items()} != {role: {k: f.get(k) for k in numbers} for role, f in recipe["forecasts"].items()}:
        found.append("the store and the recipe have different forecasts")
    return "; ".join(found)


def kept_night(original: Path, commit: str, name: str, night: pd.Timestamp) -> tuple[dict, dict | None]:
    """What was kept of one night, as restored.csv says it, and its recipe. Without a recipe: why it cannot be made again."""
    home, about = original / "runs" / name, {"policy": name, "night": str(night.date())}
    if problem := lost_origin(home, night, commit):
        return {**about, "problem": problem}, None
    row, = nightly.query(home / "ops.yaml", f"SELECT dvc_md5, mlflow_run_id FROM data_versions WHERE forecast_date = '{night.date()}'")
    recipe = received.read_recipe(received.folder(store_path(home / "ops.yaml")), in_mlflow(home / "ops.yaml")[1][row["mlflow_run_id"]]["night_recipe_sha256"])
    return {**about, "problem": None, "data_dvc_md5": row["dvc_md5"], "data_sha256": recipe["data"]["sha256"], "commit": commit, "mlflow_night_run": row["mlflow_run_id"],
            "mlflow_model_run": recipe["models"]["champion"]["run_id"], "numbers_compared": sum(v is not None for issued in recipe["forecasts"].values() for v in issued.values())}, recipe


def nights_to_restore(s: dict, first_fault: pd.Timestamp) -> list[pd.Timestamp]:
    """One night before the first refit of the year, and the last one, after every refit (protocol, change 56)."""
    return [first_fault + ONE_DAY, pd.Timestamp(s["end"])]


def night_key(name: str, night) -> str:
    """The name of one restored night in measured/restored.json."""
    return f"{name}, {pd.Timestamp(night).date()}"


def restored(work: Path, original: Path, commit: str, name: str, night: pd.Timestamp) -> dict:
    """One night made again as tools/restore_night.py does it: the data file by its DVC hash, the model by its MLflow
    run, the interval offset of the recipe. MLflow and the one version needed are copied, so DIR is only read."""
    import mlflow

    home, (about, recipe) = original / "runs" / name, kept_night(original, commit, name, night)
    if recipe is None:
        return {**about, "largest_difference": None}
    copy = work / "restored" / f"{name}-{night.date()}"  # MLflow keeps a database open by its path
    shutil.rmtree(copy, ignore_errors=True)
    kept = received._cached(copy / ".dvc" / "cache", about["data_dvc_md5"])
    kept.parent.mkdir(parents=True)
    shutil.copyfile(received._cached(received.folder(store_path(home / "ops.yaml")) / ".dvc" / "cache", about["data_dvc_md5"]), kept)
    shutil.copyfile(home / "mlflow.db", copy / "mlflow.db")
    mlflow.set_tracking_uri(f"sqlite:///{copy / 'mlflow.db'}")
    again = restore_night.forecast_again(recipe, received.restore_version(copy, recipe["data"], copy / "data.csv"))
    pairs = [(value, again[role][k]) for role, issued in recipe["forecasts"].items() for k, value in issued.items() if value is not None]
    shutil.rmtree(copy)
    return {**about, "largest_difference": difference(*zip(*pairs))}


def main_check(s: dict, policy: str) -> str:
    """The weekly check is the main result of A (protocol, section 4). B and C tell the person themselves."""
    return nightly.MAIN_CHECK if s["policies"][policy] == "once" else SYSTEM


def wanted_cases(cases: pd.DataFrame, s: dict, feed: Feed, days: list[pd.Timestamp], name: str, faults) -> pd.DataFrame:
    """The keys of all cases that one policy must have, "none" where a fault could not be made. Whether it could, and whether a
    person had to look as well, follows from the original data and from when the system noticed the fault, not from what the
    cases say about themselves."""
    c = cases[(cases["policy"] == name) & (cases["check"] == SYSTEM)]
    noticed, wanted = c.drop_duplicates(["fault", "fault_day"]).set_index(["fault", "fault_day"])["detected_on"], []
    for fault, day in itertools.product(faults, days):
        on = noticed.get((fault, str(day.date())))
        simulated = wanted_checks(s, feed, name, fault, day, pd.Timestamp(on) if pd.notna(on) else None)
        wanted += [(name, fault, str(day.date()), check) for check in [*simulated, *(ANSWERED if SYSTEM in simulated else ())]]
    return pd.DataFrame(wanted, columns=["policy", "fault", "fault_day", "check"])


def criteria(s: dict, feed: Feed, days: list[pd.Timestamp], cases: pd.DataFrame, stops: pd.DataFrame, nights: pd.DataFrame, again: pd.DataFrame, original: Path, script: dict | None = None) -> pd.DataFrame:
    """The table of the protocol, row by row and policy by policy, under the names it has there. The evidence is held
    against the calendar of policy_study.yaml first: with a night, a month or an outage missing or there twice, no policy
    passes that criterion, and the last row says that the whole table is not enough (protocol, change 37). `script`: what the
    script of A took. Of `days` only the day of the month counts."""
    rows, checked = [], [name for name, kind in s["policies"].items() if kind != "once"]
    metrics, compared, differs, scores = (pd.read_csv(original / f"{n}.csv") for n in ("metrics", "comparisons", "differences", "daily_scores"))
    calendar, days = pd.date_range(s["start"], s["end"]), fault_days(s, days[0].day)
    found = {"forecast_days": len(calendar), "months": len(days)}
    short = "; ".join(f"{k} {v}, expected {s['calendar'][k]}" for k, v in found.items() if v != s["calendar"][k])

    def add(goal, policy, hits, of, passed=None, detail="", gap=""):
        gap = "; ".join(filter(None, [short, gap]))
        result = "incomplete" if gap else "report" if passed is None else "passed" if passed else "failed"
        rows.append({"goal": goal, "policy": policy, "hits": hits, "of": of, "result": result, "detail": f"{gap}; {detail}" if gap else detail})

    def every(goal, policy, hit: pd.Series, detail="", gap=""):
        add(goal, policy, int(hit.sum()), len(hit), bool(hit.all()), detail, gap or ("" if len(hit) else "nothing to judge"))

    def of_policy(name, faults):
        """The cases with the main check, those that could not be made, and what is missing of all that should be there."""
        c = cases[(cases["policy"] == name) & cases["fault"].isin(faults)]
        c = c.assign(check=c["check"].where(c["not_injected"].isna(), "none"))
        gap = not_complete(c, wanted_cases(c, s, feed, days, name, faults))
        return c[c["check"] == main_check(s, name)], c[c["check"] == "none"], gap

    for name in s["policies"]:
        mine = nights[nights["policy"] == name]
        gap = not_complete(mine, expected(date=calendar))
        compared_days = scores[scores["policy"] == name]
        unscored = compared_days["served_median"].isna().sum() or abs(int(compared_days["pinball"].notna().sum()) - s["calendar"]["scored_days"])
        every("Hai cách tính cho cùng kết quả", name, ~mine["date"].isin(differs.loc[differs["policy"] == name, "date"]), "",
              gap or not_complete(compared_days, expected(date=calendar)) or (f"{unscored} days without a forecast or a score" if unscored else ""))
        absent = mine.loc[mine["not_in_store"].notna(), ["date", "not_in_store"]].values.tolist()
        every("Không dùng số liệu tương lai", name, mine["past_only"], "", gap or (f"the replay has what the store lacks: {absent}" if absent else ""))
    for goal, faults in (("Chặn thiếu ngày, trùng ngày, số âm (B, C)", (MISSING, TWICE, NEGATIVE)), ("Chặn số 0 thay cho ô trống (B, C)", (ZERO,)), ("Chặn gõ thừa một số 0 (B, C)", (TEN_TIMES,))):
        for name in checked:
            c, skipped, gap = of_policy(name, faults)
            stopped = c["blocked"].eq(True)
            by_fault = {fault: f"{int(x.sum())}/{len(x)}" for fault, x in stopped.groupby(c["fault"], sort=False)}
            detail = f"{by_fault}; could be injected {len(c)} of {len(faults) * len(days)} times, the others would change nothing: {skipped[['fault', 'fault_day']].values.tolist()}"
            if faults == (TEN_TIMES,):
                missed = c.loc[~stopped, ["fault_day", "real_demand_of_missed"]].values.tolist()
                add(goal, name, int(stopped.sum()), len(c), None, f"{detail}; missed, with the real demand of the day: {missed}", gap)
            else:
                every(goal, name, stopped, detail, gap)
    for name in checked:
        mine, gap = stops[stops["policy"] == name], not_complete(nights[nights["policy"] == name], expected(date=calendar))
        kinds = ", ".join(f"{why} {int((mine['why'] == why).sum())}" for why in ("high demand", "real 0", "real gap"))
        add("Báo nhầm (B, C)", name, mine["night"].nunique(), len(calendar), None, f"nights that stopped; days a person had to confirm {len(mine)} ({kinds}); days checked: the newest one of each night, {(calendar[0] - ONE_DAY).date()} to {(calendar[-1] - ONE_DAY).date()}", gap)
    for name in s["policies"]:
        _, _, gap = of_policy(name, FAULTS)
        c = cases[(cases["policy"] == name) & (cases["fault"] != OUTAGE) & cases["detected"].eq(True) & cases["check"].isin([SYSTEM, *CHECKS])]  # with the additional weekly check, without change 44
        equal, made, compared_again = c["equal_after_correction"].eq(True), int(c["reruns"].sum()), int(c["rerun_error"].notna().sum())
        silent = int((c["reruns"].ne(1) | c["rerun_error"].isna() | c["corrections"].ne(1) | c["corrected"].isna()).sum())  # each one is a row corrected and a forecast made again
        gap = gap or (f"{silent} of {len(c)} corrections do not say how the forecast that was made again compares" if silent else f"{made} forecasts were made again and {compared_again} compared" if made != compared_again else "")
        when = "; ".join(f"corrected {k}: right again {int((equal & c['corrected'].eq(k)).sum())}/{int(c['corrected'].eq(k).sum())}" for k in (IN_TIME, LATE))
        every("Dự báo đúng trở lại sau khi sửa", name, equal, f"{when}; forecasts made again that are right: {int(c['reruns_right'].sum())}/{made}; not equal, with the days, the largest difference and the first day without one: "
              + str(c.loc[~equal, ["check", "fault", "fault_day", "wrong_days_after_correction", "largest_error_after_correction", "difference_ends_on"]].values.tolist()), gap)
    for name in s["policies"]:
        c, _, gap = of_policy(name, (OUTAGE,))
        same, late = c["store_after_kill"].eq(EQUAL) & c["store_after_catching_up"].eq(EQUAL), c["late_forecast_right"].astype(str)
        whole = c[["store_after_kill", "store_after_catching_up", "forecast_same_evening", *SHA256]].notna().all(axis=1) & (c["store_after_kill"].eq(EQUAL) == c[SHA256[0]].eq(c[SHA256[1]]))
        whole &= ~(same & late.eq("False")) & (late.isin(["True", "False"]) | (s["policies"][name] == "once"))  # an equal store has the right forecast; A makes none up
        gap = gap or ("" if whole.all() else f"{int((~whole).sum())} of {len(c)} outages without their evidence, or with evidence that contradicts itself")
        every("Chịu được ngắt giữa chừng", name, same, f"forecast of the next day out on the same evening: {int(c['forecast_same_evening'].eq(True).sum())}/{len(c)}; "
              + str(c.loc[~same, ["fault_day", "store_after_kill", "store_after_catching_up"]].values.tolist()), gap)
    for name in s["policies"]:
        mine, logged = again[again["policy"] == name], nights[nights["policy"] == name]
        lost = logged.loc[logged["run_problem"].notna(), ["date", "run_problem"]].values.tolist()
        every("Tái lập được", name, mine["problem"].isna() & (mine["largest_difference"] <= s["agreement_tolerance"]) & (not lost), "; ".join([*mine["problem"].dropna(), *([f"nights whose own run, model or recipe is not there: {lost}"] if lost else [])]),
              not_complete(mine, expected(night=nights_to_restore(s, days[0]))) or not_complete(logged, expected(date=calendar)))
    for name in s["policies"]:
        c, _, gap = of_policy(name, (*FAULTS, OUTAGE))
        m, late, once = metrics.set_index("policy").loc[name], c["outcome"].eq(NOT_RECOVERED), s["policies"][name] == "once"
        lost = len(calendar) - int(m["evenings_timed"])  # known to be lost: each is one of the attempts without a time
        add("Thời gian khôi phục, thao tác thủ công, chi phí", name, int((~late).sum()), len(c), None,
            f"recovered; {NOT_RECOVERED}: {int(late.sum())}; over every injection: wrong forecasts {int(c['wrong_days'].sum())}, missing {int(c['missing_days'].sum())}, total deviation {c['total_deviation'].sum():.2f}; "
            f"among recovered cases only, main recovery time, from the first wrong or missing forecast to the end of the last: mean {c['recovery_days'].mean():.2f} days; beside it, to the first right one: "
            f"mean {c['days_to_first_right'].mean():.2f} days; actions caused by the faults {int(c['manual_actions'].sum())}; "
            f"routine checks in the year {({check: routine_checks(s, check) for check in CHECKS} if s['policies'][name] == 'once' else 0)}; "
            f"confirmations of real days in the year {int(m['confirmations'])}, nights run again for them {int(m['reruns_of_real_days'])}; "
            f"cost of the run without faults, in which the machine's work caused by the faults is not included: training in the year {int(m['fits_in_the_year'])} fits, {m['fit_seconds_in_the_year']:.1f} s; "
            f"first training {int(m['first_fits'])} fits, {m['first_fit_seconds']:.1f} s; extra fits of the warm-up {int(m['warm_up_fits'])}, {m['warm_up_seconds']:.1f} s; "
            f"{int(m['evenings_timed'])} whole evenings {m['evening_seconds']:.1f} s, from receiving the data to the end, with their training, stopped attempts and reruns ({int(m['attempts_timed'])} attempts, {int(m['attempts_without_a_time'])} more cut off without a time)"
            + (f"; {lost} of {len(calendar)} nights lost their time, so the real seconds are more" if 0 < lost <= m["attempts_without_a_time"] else "")
            + (f"; the script of A itself: {int(script['nights'])} nights {script['night_seconds']:.1f} s, first training {script['setup_seconds']:.1f} s" if script and once else ""),
            gap or ("no running time of the script of A" if once and not script else "") or ("" if 0 <= lost <= m["attempts_without_a_time"] else f"{int(m['evenings_timed'])} of {len(calendar)} evenings were timed"))
    for c in compared[compared["policy"].isin(s["policies"]) & compared["against"].isin(s["policies"])].itertuples():
        add("Độ chính xác", c.policy, None, None, None, f"against {c.against}: {c.verdict} (gain {c.gain:.4f}, {c.gain_low:.4f} to {c.gain_high:.4f})")
    table = pd.DataFrame(rows)
    # Evidence is shared: where one policy lacks a part of it, nobody passes that criterion.
    part = table["goal"].isin(table.loc[table["result"] == "incomplete", "goal"]) & table["result"].eq("passed")
    table.loc[part, "detail"] = "evidence of another policy is missing; " + table.loc[part, "detail"]
    table.loc[part, "result"] = "incomplete"
    judged = table[table["result"] != "report"]
    whole = NOT_ENOUGH if judged["result"].eq("incomplete").any() else "failed" if judged["result"].eq("failed").any() else "passed"
    table.loc[len(table)] = {"goal": "Cả bảng", "policy": "all", "hits": int(judged["result"].eq("passed").sum()), "of": len(judged), "result": whole, "detail": "rows that passed, of those that are judged"}
    return table


SHA256 = ["store_sha256_before_kill", "store_sha256_after_kill", "store_sha256_after_catching_up"]


def measured_file(out: Path, name: str) -> Path:
    return out / "measured" / f"{name}.json"


def read_measured(out: Path, name: str, keys) -> dict:
    """What `keep_measured` wrote, if all of it is still there."""
    path = measured_file(out, name)
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        whole = kept.pop("sha256") == sha256(json.dumps(kept)) and "values" in kept
    except (OSError, ValueError, KeyError, TypeError):
        whole = False
    if not whole:
        raise SystemExit(f"{path} is not there, or not as it was measured")
    refuse_no_number(name, kept["values"], keys)
    return kept["values"]


def refuse_no_number(name: str, values: dict, keys) -> None:
    """Differences and seconds: finite and not negative, one for every key."""
    if wrong := {k: values.get(k) for k in {**dict.fromkeys(keys), **values} if k not in keys or not isinstance(values.get(k), (int, float)) or not 0 <= values[k] < float("inf")}:
        raise SystemExit(f"{name}: not one measured number each: {wrong}")


def keep_measured(out: Path, name: str, values: dict, keys, **beside) -> None:
    """Two things cannot be made again from what is kept: how far a restored night is from the first one, and seconds. They
    get a file of their own with its hash before any table is written, and it must give back what was measured. `beside`: what
    else belongs to them, the machine of the seconds."""
    refuse_no_number(name, values, keys)
    if not measured_file(out, name).exists():  # the first number that was measured is the result, and no later one takes its place
        write(measured_file(out, name), json.dumps({"values": values, **beside, "sha256": sha256(json.dumps({"values": values, **beside}))}))
    if read_measured(out, name, keys) != values:
        raise SystemExit(f"{name}: {measured_file(out, name)} does not have what was measured now, and is not replaced")


SECONDS = ("setup_seconds", "night_seconds")


def measured(out: Path, original: Path, s: dict, commit: str, nights: list[pd.Timestamp]) -> dict[str, pd.DataFrame]:
    """The two tables with measured numbers; the rest of them is made again."""
    again = [kept_night(original, commit, name, night) for name in s["policies"] for night in nights]
    apart = read_measured(out, "restored", [night_key(about["policy"], about["night"]) for about, recipe in again if recipe is not None])
    seconds = read_measured(out, "script_time", SECONDS)
    return {"restored": pd.DataFrame([{**about, "largest_difference": apart.get(night_key(about["policy"], about["night"]))} for about, _ in again]),
            "script_time": pd.DataFrame([{"setup_seconds": seconds["setup_seconds"], "nights": len(pd.date_range(s["start"], s["end"])), "night_seconds": seconds["night_seconds"]}])}


def derived(out: Path, original: Path, s: dict, day_of_month: int, identity: dict) -> dict[str, pd.DataFrame]:
    """Every table, from the case files, the run without faults and what was measured; writes nothing."""
    days, feed, commit = fault_days(s, day_of_month), Feed(s), identity["commit"]
    made = {**tables(out, s, feed, identity, days), **measured(out, original, s, commit, nights_to_restore(s, days[0]))}
    cases = pd.read_csv(io.StringIO(made["cases"].to_csv(index=False)))  # with the types that a reader of the file sees
    main = cases[[not isinstance(c, str) or c == main_check(s, p) for p, c in zip(cases["policy"], cases["check"])]]
    faults = ["policy", "check", "fault", "fault_day", "not_injected", "blocked", "next_day_forecast", "detected_on", "detected_by", "outcome", "correct_again_on", "recovery_days", "manual_actions", "checks", "corrections", "reruns", "confirmations", "reruns_after_confirmation", "reruns_right", "real_demand_of_missed", "equal_after_correction", "largest_error_after_correction", "difference_ends_on"]
    outages = ["policy", "fault_day", "detected_by", "forecast_same_evening", "store_after_kill", "store_after_catching_up", *SHA256, "unfinished_attempts", "reads_given_up", "mlflow_left_over", "late_forecast_right", "outcome", "correct_again_on", "wrong_days"]
    made |= {"faults": main.loc[main["fault"] != OUTAGE, faults], "outages": main.loc[main["fault"] == OUTAGE, outages], "false_stops": false_stops(original, s),
             "nights": nights_log(original, s, commit), "verdicts": verdicts(cases, s, feed, day_of_month), "controls": controls(cases, s, feed, day_of_month)}
    made["real_gaps"] = real_gaps(made["false_stops"], s)
    made["criteria"] = criteria(s, feed, days, cases, made["false_stops"], made["nights"], made["restored"], original, made["script_time"].iloc[0].to_dict())
    return {name: table.assign(day_of_the_month=role_of(day_of_month)) for name, table in made.items()}


def incomplete_tables(out: Path, original: Path, s: dict, day_of_month: int, identity: dict) -> str:
    """What is wrong with the tables of a sealed study, or nothing: they are all made again from its evidence and compared."""
    try:
        return nightly.unlike(out, nightly.as_text(derived(out, original, s, day_of_month, identity)))
    except SystemExit as problem:  # the evidence itself is not whole
        return str(problem)


def content_hash(folder: Path) -> str:
    return sha256(json.dumps(nightly.digests(folder)))


def known_study(folder: Path) -> dict:
    """What the run without faults was made with. This alone is read before commit, tag and settings are checked."""
    if not (folder / "study.yaml").is_file():
        raise SystemExit(f"{folder} is not a finished policy study")
    return read(folder / "study.yaml")


def same_origin(known: dict, commit: str, version: dict) -> None:
    """The run without faults must come from this commit, this data and the committed settings, like the faults."""
    now = {"commit": commit, **version, "values": nightly.resolve(known["values"]["year"], read(nightly.CONFIG), read(study.CONFIG), read(nightly.THRESHOLDS), version)}
    now = nightly.plain(now)
    if wrong := [k for k in now.keys() | known.keys() if nightly.in_order(known.get(k)) != nightly.in_order(now.get(k))]:
        raise SystemExit(f"The policy study is not one of this commit, data and settings (different: {', '.join(sorted(wrong))}): make it again")


def main_day() -> int:
    return read(BASIS)["checks"]["fault_day_of_month"]["current"]


def role_of(day_of_month: int) -> str:
    """Only one day of the month gives the result; the others show how much the day matters (protocol, change 31)."""
    return f"main (day {day_of_month})" if day_of_month == main_day() else f"secondary (day {day_of_month})"


def kind_of(day_of_month: int) -> str:
    """The name of this study in the ledger."""
    return f"fault study, day {day_of_month}"


def of_day(s: dict, day_of_month: int) -> dict:
    """The values of this study. The secondary days only ask whether the result of B and C against A depends on the day, so
    they have the policies that policy_study.yaml names for them (protocol, change 58)."""
    if day_of_month == main_day():
        return s
    names = read(nightly.CONFIG)["secondary_fault_day_policies"]
    if other := [n for n in names if n not in s["policies"]]:
        raise SystemExit(f"secondary_fault_day_policies names policies that the policy study does not have: {other}")
    return {**s, "policies": {n: kind for n, kind in s["policies"].items() if n in names}, "comparisons": [pair for pair in s["comparisons"] if set(pair) <= set(names)]}


def main_day_first(year: int, day_of_month: int, policy_study: str) -> None:
    """The other days of a year with a tag come after the main one (protocol, change 41). `policy_study`: its content."""
    if nightly.locked(year) and day_of_month != main_day() and not any(
            (r["event"], r["study"], r["year"], r.get("policy_study")) == ("finished", kind_of(main_day()), year, policy_study) for r in nightly.ledger_lines()):
        raise SystemExit(f"Day {day_of_month} of {year} comes after day {main_day()}, which is not finished for this policy study (protocol, change 41)")


def end_with_the_study() -> None:
    """In the new process, before its step. Python leaves it waiting for work, with all its memory, when the study that started
    it is killed. It must end too, at once: the next session goes on from what is whole, as after any other kill."""
    def end():
        multiprocessing.parent_process().join()
        os._exit(1)

    threading.Thread(target=end, daemon=True).start()


def in_own_process(step, *args) -> None:
    """MLflow frees its memory only with its process."""
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn"), initializer=end_with_the_study) as pool:
        try:
            pool.submit(step, *args).result()
        except BrokenProcessPool:
            raise SystemExit(f"The process for {step.__name__} of policy {args[4]} was killed (out of memory?): start again to go on") from None


def side_by_side(whole_policy, names: list[str], jobs: int, work: Path) -> None:
    """One thread per policy, which only waits for the process of its policy. The first failure stops the others before their
    next night or fault, and is the one that is raised."""
    with ThreadPoolExecutor(jobs) as pool:
        waiting = [pool.submit(whole_policy, name) for name in names]
        try:
            for one in as_completed(waiting):
                one.result()
        except BaseException:
            write(work / STOP, "")
            pool.shutdown(wait=False, cancel_futures=True)
            raise


def run_study(out: Path, original: Path, s: dict, day_of_month: int, identity: dict, own_process: bool = True, jobs: int = 1) -> pd.DataFrame:
    """`identity`: the commit and data of this study, kept with every case. `own_process`: give each policy and day a process of
    its own. `jobs`: how many policies at the same time; with more than one, each extra pass has its own process too. Every
    file and folder in `work` belongs to one policy (`pass`/B, memory-B, …; only A has `script`). The ledger is locked by
    whoever writes a line, and only this process writes what was measured."""
    work, days, feed, before = out / "work", fault_days(s, day_of_month), Feed(s), content_hash(original)
    nights = [(name, night) for name in s["policies"] for night in nights_to_restore(s, days[0])]

    def note_file(path):
        nightly.note_once(out, kind_of(day_of_month), s["year"], part=path.relative_to(out).as_posix(), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    def open_cases(name, day):
        return any(finished(case_file(out, day, name, fault), identity_of(identity, name, fault, day), s, feed) is None for fault in (*FAULTS, OUTAGE))

    for name, day, fault in itertools.product(s["policies"], days, (*FAULTS, OUTAGE)):  # an earlier session may have stopped between a case and the ledger
        if finished(path := case_file(out, day, name, fault), identity_of(identity, name, fault, day), s, feed) is not None:
            note_file(path)
    for name, keys in (("script_time", lambda: SECONDS), ("restored", lambda: [night_key(*x) for x in nights if kept_night(original, identity["commit"], *x)[1] is not None])):
        if measured_file(out, name).exists():
            read_measured(out, name, keys())
            note_file(measured_file(out, name))
    (work / STOP).unlink(missing_ok=True)
    to_do = [name for name in s["policies"] if any(open_cases(name, day) for day in days)]
    for name in (n for n in to_do if s["policies"][n] == "once"):  # machine time is a result: nothing of this study runs beside it
        began = time.perf_counter()
        traditional_setup(work / "script", s, feed)
        setup = time.perf_counter() - began
        took = check_script(work / "script", s, feed, nightly.loop_results(original / "runs" / name / "ops.yaml")[0][nightly.SHOWN])
        if not measured_file(out, "script_time").exists():  # an earlier session timed it, and only its working folder is made again
            keep_measured(out, "script_time", {"setup_seconds": setup, "night_seconds": took["night_seconds"]}, SECONDS, machine=nightly.machine())
            note_file(measured_file(out, "script_time"))

    def step(own, f, *args):
        in_own_process(f, *args) if own else f(*args)

    def whole_policy(name):
        if s["policies"][name] != "once":
            step(jobs > 1, pass_of, out, original, s, identity, name, {day: open_cases(name, day) for day in days})
        for day in days:
            if open_cases(name, day):
                step(own_process or jobs > 1, cases_of, out, original, s, identity, name, str(day.date()))
            shutil.rmtree(work / "snapshots" / f"{day.date()}-{name}", ignore_errors=True)
        shutil.rmtree(work / "pass" / name, ignore_errors=True)

    if jobs > 1:
        side_by_side(whole_policy, to_do, jobs, work)
    else:
        for name in to_do:
            whole_policy(name)
    if not measured_file(out, "restored").exists():
        apart = {night_key(*x): restored(work, original, identity["commit"], *x)["largest_difference"] for x in nights}
        apart = {key: x for key, x in apart.items() if x is not None}  # None: that night cannot be made again, and restored.csv says why
        keep_measured(out, "restored", apart, list(apart))
        note_file(measured_file(out, "restored"))
    made = derived(out, original, s, day_of_month, identity)
    texts = nightly.as_text(made)
    for name, text in texts.items():
        write(out / f"{name}.csv", text)
    if content_hash(original) != before:
        raise SystemExit(f"{original} changed while the faults were studied: these results are not valid")
    nightly.refuse_incomplete(out, nightly.unlike(out, texts))
    shutil.rmtree(work, ignore_errors=True)
    nightly.finish(out, kind_of(day_of_month), s["year"])
    return made["summary"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    rule = read(BASIS)["checks"]["fault_day_of_month"]
    ap.add_argument("--policy-study", type=Path, required=True, help="finished output of tools/run_policy_study.py")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--day", type=int, choices=rule["options"], default=rule["current"], help="day of the month that gets the fault")
    ap.add_argument("--reason", help="why a year with a tag is started again in another folder")
    ap.add_argument("--jobs", type=int, default=1, help="policies at the same time (1: one after another); each has a process of its own, with its memory")
    args = ap.parse_args()
    if args.jobs < 1:
        ap.error("--jobs starts at 1")
    original, out = args.policy_study.resolve(), args.output.resolve()
    if out.is_relative_to(original) or original.is_relative_to(out):
        raise SystemExit("The output needs a folder of its own, outside the policy study")
    known = known_study(original)
    s = known["values"]
    commit, version = nightly.check_commit(read(nightly.CONFIG), s["year"]), study.data_version()
    same_origin(known, commit, version)
    nightly.check_seal(original, s["year"])
    nightly.refuse_other_libraries(original)
    nightly.refuse_incomplete(original, nightly.incomplete_tables(original, s))  # only now: this makes its tables again, with this code
    s, content = of_day(s, args.day), content_hash(original)
    main_day_first(s["year"], args.day, content)
    with nightly.held(out):
        done = nightly.start(out, nightly.plain({
            "commit": commit, **version, "fault_day_of_month": args.day, "day_of_the_month": role_of(args.day), "faults": [*FAULTS, OUTAGE], "checks_of_a": list(A_CHECKS), "answers_of_b_and_c": [SYSTEM, *ANSWERED],
            "policy_study": {"folder": str(original), "commit": known["commit"], "content_sha256": content}, "values": s}), kind_of(args.day), s["year"], read(nightly.CONFIG), args.reason,
            lambda: incomplete_tables(out, original, s, args.day, {"commit": commit, **version}))
        if done:
            print(f"The {kind_of(args.day)} in {out} is finished. Nothing was run. Its results:")
        else:
            run_study(out, original, s, args.day, {"commit": commit, **version}, jobs=args.jobs)
    print(pd.read_csv(out / "summary.csv").to_string(index=False))
    print((out / "criteria.csv").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
