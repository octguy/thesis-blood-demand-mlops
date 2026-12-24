#!/usr/bin/env python3
"""Put faults into copies of a finished policy study and see what policies A, B and C do (docs/giao-thuc-2019-v2.md, section 4).

    .venv/bin/python tools/run_fault_study.py --policy-study DIR --output NEW_DIR            # faults on the 15th
    .venv/bin/python tools/run_fault_study.py --policy-study DIR --output NEW_DIR_8 --day 8  # is the day important?

DIR is a finished output of tools/run_policy_study.py. It is the run without faults and is only read: its content is
hashed before and after. Public Zenodo data only, from committed code only; 2019 also needs the tag of the protocol.

1. Snapshots. B and C are run once more, without faults, in NEW_DIR/work. After the night before each fault day their
   store, MLflow database and data folder are copied. This extra pass must give the forecasts of DIR within the tolerance
   of the protocol and must end with the same memory; otherwise nothing is measured. After every night the pass also
   keeps a hash of everything a later night reads (`memory`).
2. Cases. Each starts from its snapshot and goes on, one evening at a time, with the data file as it stood that evening.
   - B and C are the nightly loop itself. When it stops, the person corrects the row and runs the night again the same
     evening. Only the data check that belongs to the injected fault, for the injected day, is a detection
     (`is_the_fault`); a stop about real data is answered as in the clean run, and any other error ends the study.
     A fault the loop does not notice stays in the file. That case is run a second time with a person who goes through
     the checklist every Monday, corrects the row and makes the forecast of that Monday again with
     tools/restore_night.py: the loop itself never runs a day twice.
   - A is `traditional_night` below: one script, one saved model, no check, no DVC, no catching up. The one error a fault
     can cause in it is the loader's, when rows entered twice move over the end of a month: then there is no forecast, and
     that is a result. The person corrects at the next daily, weekly or monthly check.
   - The person sees the file as it is and never the right one. A day on the checklist is held against its source, so a
     wrong number is found there also when the real one is on the list too.
   - Outage: the night runs in a child process, which is killed after the model has forecast and before anything is
     committed. The run of the next evening takes place as scheduled.
   A check takes place in the morning (protocol, change 4), so it sees the rows up to the day before and the forecast
   that was made the evening before.
3. How long a case is followed: until the memory equals that of the pass on the same evening, because equal memory and
   equal data make every later night equal; otherwise to the end of the year, and then it is "chưa khôi phục đến hết năm".
   For a recovered case `recovery_days` counts to the last wrong forecast, `days_to_first_right` to the first right one.
   They differ when a corrected number still has an effect weeks later.
4. Manual work. Only actions that the fault causes are counted per case: looking when the system stops, correcting, running
   again, confirming a real day that the fault made look unusual. The routine checks of A take place with or without a
   fault. They are counted for the whole year, in a column of their own, and never added to the others.
5. Tables: cases.csv (one row per case and kind of check), wrong_days.csv (every forecast that was wrong or missing),
   summary.csv (per policy, check and fault).
6. Evidence for the table "Tiêu chí đạt" of the protocol: faults.csv (one row per injected fault, with the main check of
   A), outages.csv (the whole store after each killed night against the moment before it, and after catching up against the
   clean run), false_stops.csv, nights.csv (last training day of every night), restored.csv (a night made again from its
   DVC version) and criteria.csv, which says passed or failed only where the protocol says "Đạt" and gives counts where it
   says "Báo". If a month, an outage or a night is missing or there twice, it says "incomplete" and judges nothing.
   study.yaml holds commit, data version and every setting.

A session that was stopped goes on where it stopped. Copies are deleted as soon as their cases are finished.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import multiprocessing
import os
import pickle
import shutil
import signal
import sqlite3
import sys
import tempfile
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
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
from bloodcast.validate import DataValidationError

study, read = nightly.study, nightly.read
BASIS = ROOT / "configs/public/basis_study.yaml"
MISSING, TWICE, NEGATIVE, TEN_TIMES, ZERO = FAULTS = ("missing day", "duplicated day", "negative number", "one zero too many", "zero instead of empty")
OUTAGE = "outage"
# When policy A is checked (protocol, section 4 and change 4).
CHECKS = {"daily": lambda day: True, "weekly": lambda day: day.day_name() == "Monday", "monthly": lambda day: day.is_month_start}
SYSTEM = "system"  # B and C: a person looks only when the system stops
ONE_DAY = pd.Timedelta(days=1)
WEEK = len(sources.WEEKDAYS) * ONE_DAY
NOT_RECOVERED = "chưa khôi phục đến hết năm"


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


def checklist(content: bytes, evening: pd.Timestamp, s: dict) -> set[tuple[str, pd.Timestamp]]:
    """What a person finds who goes through the file by the list of the protocol: days that are missing or there twice,
    negative numbers, 0, and more than the ratio times the usual level. The file has no dates, only the day of the week,
    so the person counts along: the same weekday twice is a day entered twice, a weekday left out is a missing day."""
    header, *lines = content.decode("utf-8-sig").splitlines()
    names, days, found = header.split(","), {}, set()
    weekday, demand = [names.index(w) for w in sources.WEEKDAYS], [names.index(d) for d in ("D1", "D2")]
    day = before = None
    for line in lines:
        cells = line.split(",")
        now = next(i for i, column in enumerate(weekday) if float(cells[column]))
        if day is None:
            day = pd.Timestamp(s["source"]["start_date"])
        elif now == before:
            found.add((TWICE, day))
            continue
        else:
            step = (now - before) % len(weekday)
            found |= {(MISSING, day + n * ONE_DAY) for n in range(1, step)}
            day += step * ONE_DAY
        before, days[day] = now, sum(float(cells[i]) for i in demand)
    found |= {(MISSING, d) for d in pd.date_range(day + ONE_DAY, evening)}
    y = pd.Series(days).asfreq("D")
    y = y.fillna(y.shift(s["fill_from_days_before"]))
    level = y.rolling(s["features"]["level_window"], min_periods=s["features"]["level_min_periods"]).mean().shift(1)
    for kind, hit in ((NEGATIVE, y < 0), (ZERO, y == 0), (TEN_TIMES, y > s["extreme_value_ratio"] * level)):
        found |= {(kind, d) for d in y.index[hit] if d in days}
    return found


# --- policy A -------------------------------------------------------------------------------------------------------
def traditional_setup(home: Path, s: dict, feed: Feed) -> None:
    """Before the year begins: fit the starting model once on all data up to then, and save it."""
    from bloodcast.ops.registry import FeatureModel

    home.mkdir(parents=True, exist_ok=True)
    first = pd.Timestamp(s["start"])
    (home / "data.csv").write_bytes(feed.evening(first - ONE_DAY))
    (home / "script.yaml").write_text(yaml.safe_dump({k: s[k] for k in ("source", "target_series", "fill_from_days_before", "features", "holidays_file")}), encoding="utf-8")
    frame, missing = traditional_frame(home, first)
    model = make_model(s["specs"][s["starting_model"]]).fit(frame[(frame.index < first) & ~frame.index.isin(missing)])
    (home / "model.pkl").write_bytes(pickle.dumps(FeatureModel(model, columns=list(getattr(model, "required_columns", [])))))


def traditional_frame(home: Path, tomorrow: pd.Timestamp) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    s = read(home / "script.yaml")
    raw = sources.load({**s["source"], "path": str(home / "data.csv")})
    y = raw.demand[raw.demand["series"] == s["target_series"]].set_index("date")["y"]
    y = y.reindex(pd.date_range(y.index[0], tomorrow - ONE_DAY, name="date"))
    missing = y.index[y.isna()]
    y = y.fillna(y.shift(s["fill_from_days_before"]))
    y.loc[tomorrow] = np.nan
    return build_features(y, raw.exog, {**s["features"], "holidays": read(s["holidays_file"])["holidays"]}), missing


def traditional_night(home: Path, tomorrow: pd.Timestamp, before_writing=None) -> None:
    """The whole nightly script of policy A: read the file as it is, make the inputs of tomorrow, forecast with the saved
    model, add one line to forecasts.csv. It knows the date from the calendar and fills a day without a number from the
    week before, as section 1 of the protocol does for every policy. Nothing is checked and no error is caught."""
    frame, _ = traditional_frame(home, tomorrow)
    model = pickle.loads((home / "model.pkl").read_bytes())
    forecast = model.predict(None, frame.loc[[tomorrow]])[0]
    if before_writing:
        before_writing()
    with open(home / "forecasts.csv", "a", encoding="utf-8") as out:
        out.write(",".join([str(tomorrow.date()), *(repr(float(v)) for v in forecast)]) + "\n")


def traditional_forecast(home: Path, day: pd.Timestamp) -> list[float] | None:
    """The numbers of one day in the columns of the study: this policy shows its raw interval."""
    path = home / "forecasts.csv"
    lines = [line.split(",") for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    found = [list(map(float, values)) for text, *values in lines if text == str(day.date())]
    return found[-1] * 2 if found else None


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
        (home / name).write_text(yaml.safe_dump(content, sort_keys=False, allow_unicode=True), encoding="utf-8")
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


def check_script(home: Path, s: dict, feed: Feed, clean: pd.DataFrame) -> None:
    """The script of policy A must give the forecasts of the finished run on every day of the undisturbed year."""
    (home / "forecasts.csv").unlink(missing_ok=True)
    apart = 0.0
    for day, row in zip(clean.index, clean.to_numpy(dtype=float)):
        (home / "data.csv").write_bytes(feed.evening(day - ONE_DAY))
        traditional_night(home, day)
        apart = max(apart, difference(traditional_forecast(home, day), row))
    if not apart <= s["agreement_tolerance"]:
        raise SystemExit(f"The script of policy A does not give the forecasts of the finished run (largest difference {apart}). Nothing was measured")
    print(f"policy A: the script gives the forecasts of the finished run on {len(clean)} days (largest difference {apart:g})", flush=True)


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


def killed(target, place_: Path, day: pd.Timestamp) -> None:
    """Start the night in a process of its own and kill it at the point where the model has forecast."""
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


# The two records the loop keeps of attempts that came to nothing. Everything else in the store is compared.
ATTEMPT_LOG, LOST_FITS = "night_runs", "abandoned_versions"
# Clock readings, random ids and folder names (the hashed configurations hold them): two runs of the same night never share them.
OWN = {"recorded_at", "issued_at", "trace_id", "flow_run_id", "mlflow_run_id", "run_id", "experiment_id", "at", "step_seconds", "fit_seconds", "warm_up_seconds", "config_sha256", "pipeline_config_sha256", "path", "entered_at"}
VERSIONS = {"model_version", "version", "champion", "challenger", "replaced", "initial_version"}


def store_content(config: Path, same_run: bool) -> dict[str, list[str]]:
    """Every row of every table of the store, and what people said (entries.db), as sorted text. Left out: the log of
    attempts. `same_run`: to be held against the same store at another moment, so nothing else is left out. Otherwise two
    runs are compared: the fields of OWN are dropped, and a model goes by its name, training day and data, because the
    numbers of versions also count fits of nights that were lost."""
    def rows(path, only=None):
        with contextlib.closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'") if r[0] != ATTEMPT_LOG and (only is None or r[0] in only)]
            return {name: [dict(r) for r in con.execute(f'SELECT * FROM "{name}"')] for name in names}

    tables = rows(store_path(config))
    if (log := received.folder(store_path(config)) / "entries.db").exists():
        tables |= rows(log, only=("entries",))  # its table `reads` is the log of attempts of the data file
    if same_run:
        return {name: sorted(json.dumps(r, sort_keys=True, default=lambda v: hashlib.sha256(v).hexdigest()) for r in found) for name, found in tables.items()}
    learned = {v: r["as_of"] for v, r in nightly.store_state(config)["runs"].items()}
    models = {r["model_version"]: "{model} {day} {data_dvc_md5}".format(day=learned[r["model_version"]], **json.loads(r["details"])) for r in tables["model_events"] if r["event"] == "train"}

    def plain(value, key=None):
        if isinstance(value, str) and value[:1] in ("{", "["):
            value = json.loads(value)
        if isinstance(value, dict):
            return {models.get(k, k) if key == "runs" else k: plain(v, k) for k, v in value.items() if k not in OWN}
        if isinstance(value, list):
            return [plain(v) for v in value]
        if isinstance(value, bytes):
            return hashlib.sha256(value).hexdigest()
        return models.get(value, value) if key in VERSIONS else value

    tables["state"] = [{"key": r["key"], "value": plain({r["key"]: json.loads(r["value"])})} for r in tables["state"] if r["key"] != LOST_FITS]
    return {name: sorted(json.dumps(plain(r), sort_keys=True, ensure_ascii=False) for r in found) for name, found in tables.items()}


def store_differences(mine: dict[str, list[str]], theirs: dict[str, list[str]]) -> str:
    """The rows that only one of the two has, by table. A row that is there twice counts twice. Empty when they are equal."""
    found = []
    for name in sorted(mine.keys() | theirs.keys()):
        a, b = Counter(mine.get(name, [])), Counter(theirs.get(name, []))
        if a != b or (name in mine) != (name in theirs):
            found.append(f"{name}: {(a - b).total()} too many, {(b - a).total()} missing, e.g. {next(iter((a - b) + (b - a)), '')[:200]}")
    return "; ".join(found)


def attempts(config: Path) -> dict[str, int]:
    """What a killed night leaves on purpose or outside the store: its line in the log, and its fits in MLflow."""
    def count(sql):
        return nightly.query(config, sql)[0]["n"]

    with contextlib.closing(sqlite3.connect(f"file:{config.parent / 'mlflow.db'}?mode=ro", uri=True)) as con:
        versions = con.execute("SELECT COUNT(*) FROM model_versions").fetchone()[0]
        running = con.execute("SELECT COUNT(*) FROM runs WHERE status = 'RUNNING'").fetchone()[0]
    return {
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
        return isinstance(error, policies.UnknownDays) and day in error.days
    if fault == TWICE:  # the second row is read as the same weekday of the next week, which may be in the next month
        return isinstance(error, received.LaterRow) and day + WEEK in error.days or loader_refused(error) and str((day + WEEK).date()) in str(error)
    if fault == NEGATIVE:  # the check names no day; the original file has no negative number, or the clean run had stopped
        return isinstance(error, DataValidationError) and failed_checks(error) == ["non_negative"]
    return isinstance(error, policies.UnusualValue) and error.day == day and (error.value == 0) == (fault == ZERO)


def failed_checks(error: Exception) -> list[str]:
    return [line[2:].split(":")[0].split("[")[0] for line in str(error).splitlines() if line.startswith("- ")]


class Case:
    """What happened to one fault under one policy, evening by evening."""

    def __init__(self, s: dict, feed: Feed, clean: pd.DataFrame, policy: str, check: str, fault: str, day: pd.Timestamp):
        self.s, self.feed, self.clean, self.policy, self.check, self.fault, self.day = s, feed, clean, policy, check, fault, day
        self.in_file = fault != OUTAGE
        self.last = pd.Timestamp(s["end"])
        self.detected_on = self.detected_by = self.corrected_on = self.next_day = self.same_again = None
        self.blocked = None if fault == OUTAGE else False  # did the system stop before the next forecast was out?
        self.again = None  # difference between the forecast made again after the correction and the clean one
        self.work = dict.fromkeys(("checks", "corrections", "reruns"), 0)
        self.routine = 0  # checks that took place while the fault was there, with or without it
        self.confirmed = set()  # real days that look unusual in this case and did not in the clean run
        self.days, self.nights, self.extra = [], 0, {}

    def file(self, evening: pd.Timestamp) -> bytes:
        return self.feed.evening(evening, self.day if self.in_file else None, self.fault)

    def found(self, today: pd.Timestamp, how: str) -> None:
        """The person knows, corrects the row if it is wrong and runs the night again, all on the same day."""
        self.detected_on, self.detected_by = today, how
        self.work["reruns"] += 1
        if self.in_file:
            self.work["corrections"] += 1
            self.in_file, self.corrected_on = False, today

    def look(self, today: pd.Timestamp, has_forecast: bool) -> bool:
        """The checklist on the morning of `today`, from the file at hand only. The person holds every day on the list
        against its source, so they find the fault if its day is there for whatever reason. True if they found it."""
        yesterday = today - ONE_DAY
        self.routine += 1
        listed = checklist(self.file(yesterday), yesterday, self.s)
        about = sorted(kind for kind, d in listed if self.in_file and d == self.day)
        if not has_forecast:
            about.append("no forecast")
        # Our own count, not what the person knows: right numbers that are on the list only because of the fault.
        self.confirmed |= {d for _, d in listed - checklist(self.feed.evening(yesterday), yesterday, self.s) if d != self.day}
        if about:
            self.found(today, "checklist: " + ", ".join(about))
        return bool(about)

    def made_again(self, day: pd.Timestamp, shown: list[float]) -> None:
        self.again = difference(shown, self.clean.loc[day])

    def issued(self, day: pd.Timestamp, shown: list[float] | None, why: str = "") -> bool:
        """Record what was there for `day` on the evening before it. True if it is the forecast of the clean run."""
        row = {"date": str(day.date()), "status": "missing", "error": None, "error_median": None, "why": why}
        if shown is not None:
            clean = self.clean.loc[day].to_numpy(dtype=float)
            median = nightly.SHOWN.index("served_median")
            row |= {"error": difference(shown, clean), "error_median": abs(shown[median] - clean[median])}
            row["status"] = "right" if row["error"] <= self.s["agreement_tolerance"] else "wrong"
        self.days.append(row)
        self.nights += 1
        return row["status"] == "right"

    def result(self) -> dict:
        t = pd.DataFrame(self.days).assign(date=lambda x: pd.to_datetime(x["date"]))
        bad, first = t[t["status"] != "right"], t["date"].iloc[0]
        # An outage is over with the next scheduled evening. A wrong number in the file never leaves by itself.
        over = self.fault == OUTAGE or self.corrected_on is not None
        recovery = back = None
        if self.same_again is not None:  # everything the policy remembers is that of the clean run again
            recovery = (bad["date"].iloc[-1] + ONE_DAY - bad["date"].iloc[0]).days if len(bad) else 0
        if over:
            right = t[(t["date"] > bad["date"].iloc[0]) & (t["status"] == "right")]["date"] if len(bad) else t["date"].iloc[:1]
            back = None if right.empty else (right.iloc[0] - (bad["date"].iloc[0] if len(bad) else first)).days
        after = t[t["date"] > (self.corrected_on or self.day + ONE_DAY)] if over else t.iloc[:0]
        errors, tolerance = t["error"].dropna(), self.s["agreement_tolerance"]
        return {
            "policy": self.policy, "check": self.check, "fault": self.fault, "fault_day": str(self.day.date()),
            "detected": self.detected_on is not None, "detected_on": self.detected_on and str(self.detected_on.date()), "detected_by": self.detected_by,
            "next_day_forecast": self.next_day, "blocked": self.blocked,
            "wrong_days": int((t["status"] == "wrong").sum()), "missing_days": int((t["status"] == "missing").sum()),
            "first_bad_day": None if bad.empty else str(bad["date"].iloc[0].date()), "last_bad_day": None if bad.empty else str(bad["date"].iloc[-1].date()),
            "largest_error": errors.max() if len(errors) else None, "largest_error_median": t["error_median"].max() if len(errors) else None,
            "outcome": NOT_RECOVERED if self.same_again is None else "recovered", "recovery_days": recovery, "days_to_first_right": back,
            **self.work, "confirmations": len(self.confirmed), "manual_actions": sum(self.work.values()) + len(self.confirmed), "routine_checks_while_open": self.routine,
            # The number a person would have had to notice, where the check of the newest value let ten times as much pass.
            "real_demand_of_missed": self.feed.number(self.day) if self.fault == TEN_TIMES and not self.blocked else None,
            "correct_again_on": None if recovery is None else str((bad["date"].iloc[-1] + ONE_DAY if len(bad) else first).date()),
            "rerun_error": self.again, "rerun_right": None if self.again is None else self.again <= tolerance,
            "wrong_days_after_correction": int((after["status"] != "right").sum()) if over else None,
            "largest_error_after_correction": after["error"].max() if len(after) else None,
            "equal_after_correction": bool((after["status"] == "right").all() and (self.again is None or self.again <= tolerance)) if over else None,
            "memory_clean_again_on": self.same_again and str(self.same_again.date()), "followed_until": self.days[-1]["date"], "nights_run": self.nights, **self.extra,
        }


def script_record(home: Path) -> str:
    path = home / "forecasts.csv"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def script_differences(home: Path, clean: pd.DataFrame, tolerance: float) -> str:
    """The only record policy A keeps, held against the clean run. A lost day is not in it: the script never makes one up,
    and `missing_days` says so."""
    text, found = script_record(home), []
    if text and not text.endswith("\n"):
        found.append("a half-made line")
    lines = [line.split(",") for line in text.splitlines()]
    if len({line[0] for line in lines}) != len(lines):
        found.append("a day twice")
    if any(len(v) != 3 or difference([*map(float, v)] * 2, clean.loc[pd.Timestamp(d)]) > tolerance for d, *v in lines):
        found.append("other forecasts")
    return ", ".join(found)


def traditional_case(home: Path, case: Case) -> dict:
    issued = home / "forecasts.csv"
    issued.unlink(missing_ok=True)
    due = CHECKS[case.check]
    has_forecast = True  # the evening before the fault was a normal one
    for today in pd.date_range(case.day, case.last - ONE_DAY):
        tomorrow, why = today + ONE_DAY, ""
        waiting = case.in_file or not has_forecast
        if today > case.day and waiting and due(today) and case.look(today, has_forecast):
            (home / "data.csv").write_bytes(case.file(today - ONE_DAY))
            traditional_night(home, today)  # late: it replaces what was there for today, after the evening it was needed
            case.made_again(today, traditional_forecast(home, today))
        (home / "data.csv").write_bytes(case.file(today))
        if case.fault == OUTAGE and today == case.day:
            before = script_record(home)
            killed(_hold_script, home, tomorrow)
            why = "process killed"
            case.extra = {"store_after_kill": "" if script_record(home) == before else "forecasts.csv has changed"}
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
                case.blocked = shown is None
        elif right and not case.in_file:
            case.same_again = tomorrow  # its only memory is the file, and that is the original again
            break
    if case.fault == OUTAGE:
        late = traditional_forecast(home, case.day + ONE_DAY)
        case.extra |= {"store_after_catching_up": script_differences(home, case.clean, case.s["agreement_tolerance"]),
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
    return "validation: " + ", ".join(failed_checks(error)) if failed_checks(error) else "a row of another month"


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
                return stopped
            except (DataValidationError, ValueError) as error:  # the checks and the loader; what is not about data is raised again below
                if case.in_file and is_the_fault(error, case.fault, case.day):
                    stopped = what_stopped(error)
                    if today == case.day:
                        case.blocked = loop_forecast(config, tomorrow) is None
                    case.work["checks"] += 1  # the person looks because the system stopped
                    case.found(today, stopped)
                    continue
                if str(error) in asked:  # the answer changed nothing
                    raise
                asked.add(str(error))
                case.confirmed |= {*nightly.answer(config, error)} - already  # real data that needs a person

    try:
        for today in pd.date_range(case.day, case.last - ONE_DAY):
            tomorrow = today + ONE_DAY
            if case.check != SYSTEM and case.in_file and today > case.day and CHECKS[case.check](today) and case.look(today, has_forecast=True):
                case.made_again(today, loop_again(config, today, case.file(today - ONE_DAY)))
            if case.fault == OUTAGE and today == case.day:
                (home / "data.csv").write_bytes(case.file(today))
                if today in already:  # the person spoke about this day, as in the clean run, before the night was lost
                    if today in case.feed.rows:
                        entry.confirm(config, today, by=nightly.PERSON)
                    else:
                        entry.save(config, today.date(), unknown=True, by=nightly.PERSON)
                before = store_content(config, same_run=True)
                killed(_hold_loop, config, tomorrow)
                shown = loop_forecast(config, tomorrow)
                case.extra = {"forecast_same_evening": shown is not None, "store_after_kill": store_differences(store_content(config, same_run=True), before)}
                case.issued(tomorrow, shown, "process killed")
                case.next_day = "process killed"
                continue
            if case.fault == OUTAGE and today == case.day + ONE_DAY:  # the scheduled run also makes up the lost night
                evening(today, today)  # the file already holds the number of today
                late = loop_forecast(config, today)
                case.detected_on, case.detected_by = today, "night log: unfinished attempt"
                case.extra["late_forecast_right"] = difference(late, case.clean.loc[today]) <= case.s["agreement_tolerance"]
            stopped = evening(today, tomorrow)
            right = case.issued(tomorrow, loop_forecast(config, tomorrow))
            if case.fault == OUTAGE and today == case.day + ONE_DAY:
                case.extra["store_after_catching_up"] = store_differences(store_content(config, same_run=False), json.loads(caught_up.read_text(encoding="utf-8")))
            if today == case.day:
                case.next_day = f"stopped by {stopped}, then {'right' if right else 'wrong'}" if stopped else "right" if right else "wrong"
            now, then = memory(config), kept[str(tomorrow.date())]
            if not case.in_file and now == then:
                case.same_again = tomorrow
                break
        case.extra["memory_still_different"] = "; ".join(k for k in then if now[k] != then[k]) or None
        alerts = "SELECT date, rule, level FROM alerts WHERE date < '{}'".format(max(d["date"] for d in case.days))  # an alert is about the day before the night
        case.extra["alerts_that_differ"] = len({tuple(r.values()) for r in nightly.query(config, alerts)} ^ {tuple(r.values()) for r in nightly.query(clean_config, alerts)})
        if case.fault == OUTAGE:
            case.extra |= attempts(config)
        return case.result()
    finally:
        shutil.rmtree(home, ignore_errors=True)


# --- the study ------------------------------------------------------------------------------------------------------
def routine_checks(s: dict, check: str) -> int:
    """How often the person goes through the checklist in the whole year, fault or no fault."""
    return 0 if check == SYSTEM else sum(map(CHECKS[check], pd.date_range(s["start"], s["end"])))


def fault_days(s: dict, day_of_month: int) -> list[pd.Timestamp]:
    return [first + pd.Timedelta(days=day_of_month - 1) for first in pd.date_range(s["start"], s["end"], freq="MS")]


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    partial.write_text(text, encoding="utf-8")
    partial.replace(path)


def case_file(out: Path, day: pd.Timestamp, name: str, fault: str) -> Path:
    return out / "cases" / f"{day.date()}-{name}-{fault.replace(' ', '-')}.json"


def cases_of(out: Path, original: str, s: dict, name: str, day: str) -> None:
    """Every fault of one policy on one day. Finished ones are kept."""
    out, original, day, feed = Path(out), Path(original), pd.Timestamp(day), Feed(s)
    clean_config, work = original / "runs" / name / "ops.yaml", out / "work"
    clean = nightly.loop_results(clean_config)[0][nightly.SHOWN]
    for fault in (*FAULTS, OUTAGE):
        path = case_file(out, day, name, fault)
        if path.exists():
            continue
        results = []

        def follow(check: str) -> Case:
            case = Case(s, feed, clean, name, check, fault, day)
            if s["policies"][name] == "once":
                row = traditional_case(work / "script", case)
            else:
                kept = json.loads((work / f"memory-{name}.json").read_text())
                caught_up = work / f"store-{name}-{(day + 2 * ONE_DAY).date()}.json"
                row = loop_case(work / "snapshots" / f"{day.date()}-{name}", work / "cases" / path.stem / check, case, kept, clean_config, caught_up)
            results.append({"row": row, "days": [{**{k: row[k] for k in ("policy", "check", "fault", "fault_day")}, **d} for d in case.days if d["status"] != "right"]})
            return case

        if not feed.can_have(day, fault):
            results.append({"row": {"policy": name, "check": None, "fault": fault, "fault_day": str(day.date()), "not_injected": "the source has no such day, or its number is 0"}, "days": []})
        elif s["policies"][name] == "once":
            for check in CHECKS:
                follow(check)
        else:
            case = follow(SYSTEM)
            monday = next(d for d in pd.date_range(day + ONE_DAY, periods=7) if CHECKS["weekly"](d))
            if fault != OUTAGE and (case.detected_on is None or case.detected_on >= monday):
                follow("weekly")
        write(path, json.dumps(results, default=lambda v: v.item()))
        print(f"{day.date()} {name} {fault}: " + "; ".join(f"{r['row']['check']}: wrong {r['row'].get('wrong_days')}, missing {r['row'].get('missing_days')}" for r in results), flush=True)


def summary(cases: pd.DataFrame, s: dict) -> pd.DataFrame:
    rows = []
    for (policy, check, fault), c in cases[cases["not_injected"].isna()].groupby(["policy", "check", "fault"], sort=False):
        days = c["recovery_days"].dropna()
        rows.append({
            "policy": policy, "check": check, "fault": fault, "injected": len(c), "detected": int(c["detected"].sum()),
            "blocked": None if fault == OUTAGE else int(c["blocked"].sum()), "recovered": len(days),
            "recovery_days_mean": days.mean(), "recovery_days_max": days.max(), "days_to_first_right_mean": c["days_to_first_right"].mean(), "wrong_days": int(c["wrong_days"].sum()), "missing_days": int(c["missing_days"].sum()),
            "largest_error": c["largest_error"].max(), "largest_error_median": c["largest_error_median"].max(),
            **{k: int(c[k].sum()) for k in ("checks", "confirmations", "corrections", "reruns", "manual_actions")},
            "routine_checks_in_the_year": routine_checks(s, check), "reruns_right": int(c["rerun_right"].eq(True).sum()),
            "equal_after_correction": int(c["equal_after_correction"].eq(True).sum()), "wrong_days_after_correction": int(c["wrong_days_after_correction"].fillna(0).sum()),
            NOT_RECOVERED: int(c["outcome"].eq(NOT_RECOVERED).sum()),
        })
    return pd.DataFrame(rows)


def tables(out: Path, s: dict, days: list[pd.Timestamp]) -> pd.DataFrame:
    kept = [r for fault in (*FAULTS, OUTAGE) for name in s["policies"] for day in days for r in json.loads(case_file(out, day, name, fault).read_text())]
    cases = pd.DataFrame([r["row"] for r in kept])
    if "not_injected" not in cases:
        cases["not_injected"] = None
    made = summary(cases, s)
    columns = ["policy", "check", "fault", "fault_day", "date", "status", "error", "error_median", "why"]
    for name, table in (("cases", cases), ("wrong_days", pd.DataFrame([d for r in kept for d in r["days"]], columns=columns)), ("summary", made)):
        write(out / f"{name}.csv", table.to_csv(index=False))
    return made


# --- 3. evidence for the criteria of the protocol -------------------------------------------------------------------
def false_stops(original: Path, s: dict) -> pd.DataFrame:
    """Nights of the run without faults that stopped on real data: a number that is right, or a day the source lacks."""
    rows = []
    for name in s["policies"]:
        for r in nightly.query(original / "runs" / name / "ops.yaml", "SELECT date, details FROM model_events WHERE event = 'value_confirmed' ORDER BY date"):
            d = json.loads(r["details"])
            rows.append({"policy": name, "night": r["date"], **{k: d[k] for k in ("day", "value", "level", "ratio")}, "why": "real gap" if d["value"] is None else "real 0" if d["value"] == 0 else "high demand"})
    return pd.DataFrame(rows, columns=["policy", "night", "day", "value", "level", "ratio", "why"])


def nights_log(original: Path, s: dict) -> pd.DataFrame:
    """What every forecast of the finished run was made from: the last day its model learned from, as the training run
    in MLflow recorded it, and the last day of the data file."""
    parts = []
    for name in s["policies"]:
        config = original / "runs" / name / "ops.yaml"
        with contextlib.closing(sqlite3.connect(f"file:{config.parent / 'mlflow.db'}?mode=ro", uri=True)) as con:
            learned = dict(con.execute("SELECT run_uuid, value FROM params WHERE key = 'train_end'"))
        runs = {version: r["run_id"] for version, r in nightly.store_state(config)["runs"].items()}
        rows = nightly.query(config, "SELECT f.target_date AS date, f.model_version, d.last_data_date AS last_data_day FROM forecasts f LEFT JOIN data_versions d ON d.forecast_date = f.target_date WHERE f.role = 'champion' ORDER BY f.target_date")
        parts.append(pd.DataFrame(rows).assign(policy=name, last_training_day=lambda t: t["model_version"].map(runs).map(learned)))
    t = pd.concat(parts)[["policy", "date", "model_version", "last_training_day", "last_data_day"]]
    return t.assign(past_only=(t["last_training_day"] < t["date"]) & (t["last_data_day"] < t["date"]))  # ISO dates; an unknown one is not past


def restored(work: Path, original: Path, s: dict, name: str, night: pd.Timestamp) -> dict:
    """One night made again as tools/restore_night.py does it: the data file by its DVC hash, the model by its MLflow
    run, the interval offset of the recipe. MLflow and the one version needed are copied, so DIR is only read."""
    import mlflow

    home = original / "runs" / name
    row, = nightly.query(home / "ops.yaml", f"SELECT dvc_md5, recipe, mlflow_run_id FROM data_versions WHERE forecast_date = '{night.date()}'")
    recipe, copy = json.loads(row["recipe"]), work / "restored" / name
    shutil.rmtree(copy, ignore_errors=True)
    kept = received._cached(copy / ".dvc" / "cache", row["dvc_md5"])
    kept.parent.mkdir(parents=True)
    shutil.copyfile(received._cached(received.folder(store_path(home / "ops.yaml")) / ".dvc" / "cache", row["dvc_md5"]), kept)
    shutil.copyfile(home / "mlflow.db", copy / "mlflow.db")
    mlflow.set_tracking_uri(f"sqlite:///{copy / 'mlflow.db'}")
    again = restore_night.forecast_again(recipe, received.restore_version(copy, recipe["data"], copy / "data.csv"))
    pairs = [(value, again[role][k]) for role, issued in recipe["forecasts"].items() for k, value in issued.items() if value is not None]
    shutil.rmtree(copy)
    return {"policy": name, "night": str(night.date()), "data_dvc_md5": row["dvc_md5"], "data_sha256": recipe["data"]["sha256"], "commit": recipe["identity"].get("git_head"),
            "mlflow_night_run": row["mlflow_run_id"], "mlflow_model_run": recipe["models"]["champion"]["run_id"], "numbers_compared": len(pairs), "largest_difference": difference(*zip(*pairs))}


def main_check(s: dict, policy: str) -> str:
    """The weekly check is the main result of A (protocol, section 4). B and C tell the person themselves."""
    return "weekly" if s["policies"][policy] == "once" else SYSTEM


def not_complete(found: pd.DataFrame, wanted: pd.DataFrame) -> str:
    """Is there exactly one row for every key of `wanted`, and none besides? What is wrong, or nothing."""
    keys = list(wanted)
    a, b = (Counter(t[keys].astype(str).itertuples(index=False, name=None)) for t in (found, wanted))
    absent, extra = b - a, a - b
    return "" if not absent and not extra else f"{absent.total()} of {b.total()} missing, {extra.total()} there twice or unexpected, e.g. {next(iter(absent + extra))}"


def expected(**values) -> pd.DataFrame:
    """Every combination of the values, as text."""
    return pd.MultiIndex.from_product([[str(getattr(v, "date", lambda v=v: v)()) for v in vs] for vs in values.values()], names=list(values)).to_frame(index=False)


def criteria(s: dict, days: list[pd.Timestamp], cases: pd.DataFrame, stops: pd.DataFrame, nights: pd.DataFrame, again: pd.DataFrame, original: Path) -> pd.DataFrame:
    """The table of the protocol, row by row and policy by policy, under the names it has there. The evidence is held
    against the calendar first: with a night, a month or an outage missing or there twice, nothing is judged."""
    rows, checked = [], [name for name, kind in s["policies"].items() if kind != "once"]
    metrics, compared, differs = (pd.read_csv(original / f"{n}.csv") for n in ("metrics", "comparisons", "differences"))
    calendar = pd.date_range(s["start"], s["end"])

    def add(goal, policy, hits, of, passed=None, detail="", gap=""):
        result = "incomplete" if gap else "report" if passed is None else "passed" if passed else "failed"
        rows.append({"goal": goal, "policy": policy, "hits": hits, "of": of, "result": result, "detail": f"{gap}; {detail}" if gap else detail})

    def every(goal, policy, hit: pd.Series, detail="", gap=""):
        add(goal, policy, int(hit.sum()), len(hit), bool(hit.all()), detail, gap or ("" if len(hit) else "nothing to judge"))

    def of_policy(name, faults, checks=None):
        """The cases of the policy, and whether there is one for every fault day and kind of check."""
        checks = checks or [main_check(s, name)]
        c = cases[(cases["policy"] == name) & cases["fault"].isin(faults)]
        skipped, c = c[c["not_injected"].notna()], c[c["not_injected"].isna() & c["check"].isin(checks)]
        everywhere = pd.concat([c, *(skipped.assign(check=check) for check in checks)])
        return c, skipped, not_complete(everywhere, expected(fault=faults, fault_day=days, check=checks))

    for name in s["policies"]:
        mine = nights[nights["policy"] == name]
        gap = not_complete(mine, expected(date=calendar))
        every("Hai cách tính cho cùng kết quả", name, ~mine["date"].isin(differs.loc[differs["policy"] == name, "date"]), "", gap)
        every("Không dùng số liệu tương lai", name, mine["past_only"], "", gap)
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
        add("Báo nhầm (B, C)", name, len(mine), len(calendar), None, f"{kinds}; days checked: the newest one of each night, {(calendar[0] - ONE_DAY).date()} to {(calendar[-1] - ONE_DAY).date()}", gap)
    for name, kind in s["policies"].items():
        c, _, gap = of_policy(name, FAULTS, list(CHECKS) if kind == "once" else None)
        c = cases[(cases["policy"] == name) & (cases["fault"] != OUTAGE) & cases["detected"].eq(True)]  # with the additional weekly check
        equal = c["equal_after_correction"].eq(True)
        every("Dự báo đúng trở lại sau khi sửa", name, equal, f"forecasts made again that are right: {int(c['rerun_right'].eq(True).sum())}/{int(c['rerun_right'].notna().sum())}; not equal: "
              + str(c.loc[~equal, ["check", "fault", "fault_day", "wrong_days_after_correction"]].values.tolist()), gap)
    for name in s["policies"]:
        c, _, gap = of_policy(name, (OUTAGE,))
        same = c["store_after_kill"].isna() & c["store_after_catching_up"].isna()  # an empty text is read back as NaN
        every("Chịu được ngắt giữa chừng", name, same, f"forecast of the next day out on the same evening: {int(c['forecast_same_evening'].eq(True).sum())}/{len(c)}; "
              + str(c.loc[~same, ["fault_day", "store_after_kill", "store_after_catching_up"]].values.tolist()), gap)
    for name in s["policies"]:
        mine = again[again["policy"] == name]
        every("Tái lập được", name, mine["largest_difference"] <= s["agreement_tolerance"], "", not_complete(mine, expected(night=[days[0] + ONE_DAY])))
    for name in s["policies"]:
        c, _, gap = of_policy(name, (*FAULTS, OUTAGE))
        m, late = metrics.set_index("policy").loc[name], c["outcome"].eq(NOT_RECOVERED)
        add("Thời gian khôi phục, thao tác thủ công, chi phí", name, int((~late).sum()), len(c), None,
            f"recovered; mean recovery of these {c['recovery_days'].mean():.2f} days; {NOT_RECOVERED}: {int(late.sum())}; actions caused by the faults {int(c['manual_actions'].sum())}; "
            f"routine checks in the year {({check: routine_checks(s, check) for check in CHECKS} if s['policies'][name] == 'once' else 0)}; "
            f"confirmations of real days in the year {int(m['confirmations'])}; fits {int(m['fits'])}, fit seconds {m['fit_seconds']:.1f}", gap)
    for c in compared.itertuples():
        add("Độ chính xác", c.policy, None, None, None, f"against {c.against}: {c.verdict} (gain {c.gain:.4f}, {c.gain_low:.4f} to {c.gain_high:.4f})")
    return pd.DataFrame(rows)


def evidence(out: Path, original: Path, s: dict, days: list[pd.Timestamp]) -> None:
    cases, night = pd.read_csv(out / "cases.csv"), days[0] + ONE_DAY
    main = cases[[not isinstance(c, str) or c == main_check(s, p) for p, c in zip(cases["policy"], cases["check"])]]
    faults = ["policy", "check", "fault", "fault_day", "not_injected", "blocked", "next_day_forecast", "detected_on", "detected_by", "outcome", "correct_again_on", "recovery_days", "manual_actions", "checks", "corrections", "reruns", "confirmations", "rerun_right", "real_demand_of_missed", "equal_after_correction"]
    outages = ["policy", "fault_day", "forecast_same_evening", "store_after_kill", "store_after_catching_up", "unfinished_attempts", "mlflow_left_over", "late_forecast_right", "outcome", "correct_again_on", "wrong_days"]
    again = pd.DataFrame([restored(out / "work", original, s, name, night) for name in s["policies"]])
    made = {"faults": main.loc[main["fault"] != OUTAGE, faults], "outages": main.loc[main["fault"] == OUTAGE, outages],
            "false_stops": false_stops(original, s), "nights": nights_log(original, s), "restored": again}
    made["criteria"] = criteria(s, days, cases, made["false_stops"], made["nights"], again, original)
    for name, table in made.items():
        write(out / f"{name}.csv", table.to_csv(index=False))


def content_hash(folder: Path) -> str:
    total = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        total.update(str(path.relative_to(folder)).encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return total.hexdigest()


def finished_study(folder: Path) -> dict:
    """The settings of the run without faults, if it is finished and its two ways of computing agreed."""
    if not (folder / "study.yaml").is_file() or not (folder / "metrics.csv").is_file() or len(pd.read_csv(folder / "differences.csv")):
        raise SystemExit(f"{folder} is not a finished policy study")
    return read(folder / "study.yaml")


def run_study(out: Path, original: Path, s: dict, day_of_month: int, own_process: bool = True) -> pd.DataFrame:
    """`own_process`: give each policy and day a process of its own, one after another, so that MLflow frees its memory."""
    work, days, feed, before = out / "work", fault_days(s, day_of_month), Feed(s), content_hash(original)

    def open_cases(name, day):
        return any(not case_file(out, day, name, fault).exists() for fault in (*FAULTS, OUTAGE))

    for name, kind in s["policies"].items():
        if not any(open_cases(name, day) for day in days):
            continue
        clean = original / "runs" / name
        if kind == "once":
            traditional_setup(work / "script", s, feed)
            check_script(work / "script", s, feed, nightly.loop_results(clean / "ops.yaml")[0][nightly.SHOWN])
        else:
            extra_pass(work, name, clean, s, feed, {day: open_cases(name, day) for day in days})
            check_pass(work, name, clean, s)
        for day in days:
            if open_cases(name, day):
                if own_process:
                    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
                        pool.submit(cases_of, str(out), str(original), s, name, str(day.date())).result()
                else:
                    cases_of(out, original, s, name, day)
            shutil.rmtree(work / "snapshots" / f"{day.date()}-{name}", ignore_errors=True)
        shutil.rmtree(work / "pass" / name, ignore_errors=True)
    made = tables(out, s, days)
    evidence(out, original, s, days)
    if content_hash(original) != before:
        raise SystemExit(f"{original} changed while the faults were studied: these results are not valid")
    shutil.rmtree(work, ignore_errors=True)
    return made


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    rule = read(BASIS)["checks"]["fault_day_of_month"]
    ap.add_argument("--policy-study", type=Path, required=True, help="finished output of tools/run_policy_study.py")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--day", type=int, choices=rule["options"], default=rule["current"], help="day of the month that gets the fault")
    args = ap.parse_args()
    original, out = args.policy_study.resolve(), args.output.resolve()
    if out.is_relative_to(original) or original.is_relative_to(out):
        raise SystemExit("The output needs a folder of its own, outside the policy study")
    known = finished_study(original)
    s = known["values"]
    commit, version = nightly.check_commit(read(nightly.CONFIG), s["year"]), study.data_version()
    if known["data_dvc_md5"] != version["data_dvc_md5"]:
        raise SystemExit("The policy study used another version of the data")
    nightly.claim(out, yaml.safe_load(yaml.safe_dump({
        "commit": commit, **version, "fault_day_of_month": args.day, "faults": [*FAULTS, OUTAGE], "checks_of_a": list(CHECKS),
        "policy_study": {"folder": str(original), "commit": known["commit"], "content_sha256": content_hash(original)}, "values": s})))
    print(run_study(out, original, s, args.day).to_string(index=False))
    print((out / "criteria.csv").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
