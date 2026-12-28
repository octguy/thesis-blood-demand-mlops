#!/usr/bin/env python3
"""Run policies A, S1, S2, B and C of docs/giao-thuc-2019-v2.md through the real nightly loop, and check them against the replay.

    .venv/bin/python tools/run_policy_study.py --year 2018 --output DIR

1. Each policy runs night by night in its own store, MLflow database and data folder under DIR/runs/. A night sees only
   the days before it. A policy that is finished is not run again, and one that was stopped goes on where it stopped.
   The data has no fault, so an unusual value that stops a night of any policy but A is real: this script plays the person who
   confirms it the same evening. Every confirmation is counted, for A too, whose weekly checklist meets the same days.
   An invalid refit stops the study (protocol, change 40); the real system keeps the model before it.
   A scheduled refit of B and C whose forecasts of the last weeks are too far from those of the copy before it is not used
   (gate G2; protocol, change 60). The loop and the replay each work that out for themselves.
2. The same policies are computed a second time by bloodcast.policy, from forecasts made here by the study's backtest.
3. Model in use, alerts, decisions, confirmations and quantiles must agree on every day. If not: no score is written, the first
   differing day is named and the exit status is 1.
4. Only then are the scores written, next to the average of the last seven days. A, B and C are the result; S1 (A with the data
   check) and S2 (S1 with the interval step) only explain which part makes a difference (protocol, change 56).
5. interval_adjustment.csv explains the difference between A and B: the forecasts of A with the interval step of B, no model
   fitted again (protocol, change 45). It is no policy of the study, so the other tables do not have it. recommendation.csv applies
   the rule of change 46 to comparisons.csv and names the row that applied.
6. Secondary tables (protocol, changes 49 to 51; tools/usage_tables.py): hospital.csv, engineer.csv, against_references.csv
   with ARIMA beside the average, and refits.csv with the old and the new version after each scheduled refit. They are made
   after the nights, from stored forecasts, and change none of the tables above.

The days of the year are in the configuration. The data is held against them before a run, and the results after it.
Public Zenodo data only, from committed code only. 2019 also needs the git tag that locks the protocol, and each of its
starts is written to a ledger outside the output. Another folder for the same year needs --reason (protocol, change 35).

A finished folder is sealed: seal.json has the SHA-256 of every file. Started again, it only shows its results, once every
table is, to the last byte, what the stores and the kept forecasts give when it is made again. For 2019 the
ledger also has every finished night and the hashes of the finished tables, so a folder that lost a part of what was
made is not gone on with as if nothing had happened (protocol, change 42).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import platform
import re
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from importlib.metadata import distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_thesis_study as study  # first: it sets the thread limits and the path to src

import numpy as np
import pandas as pd
import usage_tables as usage
import yaml
from usage_tables import ARIMA, AVERAGE, BETTER, VERDICTS, WORSE

from bloodcast import policy, sources
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.features import build_features
from bloodcast.ops import policies, received
from bloodcast.pipeline import FILL_FROM_DAYS_BEFORE, fill_missing

CONFIG = ROOT / "configs/public/policy_study.yaml"
THRESHOLDS = ROOT / "configs/public/threshold_study.yaml"
REVIEW = ROOT / "configs/public/method_review.yaml"
CODE = ("src", "tools", "configs")  # a file here can change a result although git does not know it
# Any of these can send a run to another store or MLflow, or mark it as development. run_thesis_study.py sets the last one.
OVERRIDES, OURS = ("MLFLOW_", "BLOODCAST_"), {"MLFLOW_DISABLE_AGENT_HINT": "1"}
STORED_DECIMALS = 6  # of 3_cadence_trials.csv, as run_thesis_study.py writes it
NUMBERS_OF = {"champion_pinball": "active_pinball", "challenger_pinball": "candidate_pinball", "distance": "distance"}  # of a decision: loop -> replay
SHOWN = [*policy.RAW, *policy.SERVED]
MISSING, TWICE, NEGATIVE, TEN_TIMES, ZERO = FAULTS = ("missing day", "duplicated day", "negative number", "one zero too many", "zero instead of empty")
# When a person goes through the checklist of policy A (protocol, section 4 and change 4). The weekly check is the main result.
CHECKS = {"daily": lambda day: True, "weekly": lambda day: day.day_name() == "Monday", "monthly": lambda day: day.is_month_start}
MAIN_CHECK = "weekly"
EVENTS = {"comparison": "comparison", "proposal": "proposal", "promote": "switch", "reject": "rejection", "refit_invalid": "invalid refit", "refit_blocked": "blocked refit"}
CALENDAR = ("forecast_days", "missing_dates", "scored_days", "real_rows", "months")  # of a year in policy_study.yaml
COUNTS = {"comparisons": "comparison", "proposals": "proposal", "switches": "switch", "rejections": "rejection", "invalid_refits": "invalid refit", "blocked_refits": "blocked refit"}


# --- what to run ----------------------------------------------------------------------------------------------------
def read(path) -> dict:
    if not Path(path).is_file():
        raise SystemExit(f"{path} is missing: finish the earlier stages first")
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def write(path: Path, text: str) -> None:
    """The whole file or nothing, also when the process is stopped."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    partial.write_text(text, encoding="utf-8")
    partial.replace(path)


def compared_value(place: dict, identity: dict) -> float:
    """What a comparison of docs/giao-thuc-can-cu.md chose. Without its result there is no value, and no study."""
    entry = (read(study.OUT / place["file"]).get("values") or {}).get(place["value"]) or {}
    if entry.get("verdict") == "failed" or not isinstance(entry.get("chosen"), (int, float)):  # a failed check chooses nothing
        raise SystemExit(f"{place['file']} has no result for {place['value']}: finish that comparison first")
    if entry.get("data_dvc_md5") != identity["data_dvc_md5"]:
        raise SystemExit(f"{place['value']} was compared on other data")
    return entry["chosen"]


def chosen_gate(place: dict, identity: dict, cadence: int) -> dict:
    """What the method round chose for scheduled refits: how far two copies may be apart, over how many days."""
    found, base = read(study.OUT / place["file"]), read(study.OUT / place["cadence_file"])
    if found["gate"]["chosen"] != place["gate"]:
        raise SystemExit(f"{place['file']} chose gate {found['gate']['chosen']}, and the loop has {place['gate']} only")
    if any(x["study"]["data_dvc_md5"] != identity["data_dvc_md5"] for x in (found, base)):
        raise SystemExit("The gate was chosen on other data")
    if base["cadence_days"] != cadence:
        raise SystemExit(f"The gate was chosen for refits every {base['cadence_days']} days, not {cadence}")
    if found["study"]["review_settings_sha256"] != study.file_hash(REVIEW):
        raise SystemExit(f"{REVIEW.name} is not the one the gate was chosen with")
    return {"tolerance": found["gate"]["tolerance"][place["gate"]], "window_days": read(REVIEW)["part_II"]["window_days"]}


def plain(settings: dict) -> dict:
    """The settings as study.yaml gives them back, in their order: of two equal models the first one wins (protocol, change 40)."""
    return yaml.safe_load(yaml.safe_dump(settings, sort_keys=False))


def in_order(settings) -> str:
    """Two settings are the same if these are: an equal dict can have its keys in another order."""
    return json.dumps(settings, default=str)


def loop_spec(spec: dict) -> dict:
    """The study's model settings as the operations configuration takes them, before the quantiles are added."""
    if "model" not in spec:
        return {k: v for k, v in spec.items() if k != "quantiles"}
    return {**spec["model"], **({"target_anchor": spec["target_anchor"]} if "target_anchor" in spec else {})}


def resolve(year: int, plan: dict, cfg: dict, rules: dict, identity: dict) -> dict:
    """Every value of the study, read from where it was decided."""
    chosen, cadence, limits = (read(study.OUT / f) for f in ("2_selected_models.yaml", "3_selected_cadence.yaml", "4_selected_thresholds.yaml"))
    study.check_model_stage(chosen, identity, cfg)
    start, n = chosen["starting_model"], study.check_cadence_stage(cadence, identity, cfg, chosen)
    if (cadence["starting_model"], limits["starting_model"], limits["cadence_days"]) != (start, start, n):
        raise SystemExit("The model, cadence and threshold stages do not belong together")
    if (limits["data_dvc_md5"], limits["study_version"], limits["evaluated_on"]) != (identity["data_dvc_md5"], plan["study_version"], [rules["period"]["start"], rules["period"]["end"]]):
        raise SystemExit("The threshold stage used other data, another study version or another period")
    if plan["fill_from_days_before"] != FILL_FROM_DAYS_BEFORE:
        raise SystemExit("The loop fills a missing day from another day than policy_study.yaml says")
    if limits["thresholds"]["gate"]["chosen"] != "better":
        raise SystemExit("The loop knows one condition for a proposal: better than the model in use")
    values = {name: limits["thresholds"][entry]["chosen"] for name, entry in plan["thresholds"].items()}
    if values["calibration_days"] == "none":
        values["calibration_days"] = None
    specs = {m: study.model_spec(m, cfg["models"][m]["base"], v["columns"], cfg["quantiles"], v["params"]) for m, v in chosen["pool"].items()}
    return {
        "year": year, "chosen_on_year": pd.Timestamp(cfg["score"]["start"]).year, **{k: plan["years"][year][k] for k in ("start", "end", "source_rows")},
        "calendar": {k: plan["years"][year][k] for k in CALENDAR},  # only this script knows it: write_config does not pass it on
        "warm_up_days": len(pd.date_range(rules["warm_up"]["start"], rules["warm_up"]["end"])),
        "starting_model": start, "cadence_days": n, **values, "extreme_value_ratio": compared_value(plan["extreme_value_ratio"], identity),
        "refit_gate": chosen_gate(plan["refit_gate"], identity, n),
        **{k: plan[k] for k in ("policies", "comparisons", "calibration_gamma", "agreement_tolerance", "fill_from_days_before", "plain_average_days", "independence", "arima", "refit_comparison_days")},
        "still_better_days": rules["natural_truth_days"], "bootstrap": rules["bootstrap"], "quantiles": cfg["quantiles"],
        "average_lookback_days": cfg["lookback_days"], "features": cfg["features"], "holidays_file": str(study.HOLIDAYS),
        "source": {"name": "zenodo_platelet", "path": str(study.DATA), "start_date": "2016-01-01"}, "target_series": "platelet_total",
        "specs": specs,
    }


def warm_up_start(s: dict) -> pd.Timestamp:
    return pd.Timestamp(s["start"]) - pd.Timedelta(days=s["warm_up_days"])


def expected_days(s: dict) -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    """Days that must have a forecast and those of them that must be scored, by the calendar of the configuration."""
    days = pd.date_range(s["start"], s["end"])
    return days, days.difference(pd.DatetimeIndex(s["calendar"]["missing_dates"]))


def refuse_other_days(what: str, s: dict, **found) -> None:
    """Stop unless what was found is what the calendar says (protocol, change 36)."""
    if wrong := {k: v for k, v in found.items() if v != s["calendar"][k]}:
        raise SystemExit(f"{what} not of the calendar of {s['year']} in policy_study.yaml: " + "; ".join(f"{k} {v}, expected {s['calendar'][k]}" for k, v in wrong.items()))


def check_source(s: dict) -> None:
    """Before anything runs: the days of the file against the calendar that was written down before."""
    rows = received.merged({**s["source"], "nrows": s["source_rows"]}, {})[1]
    every, days = pd.date_range(s["source"]["start_date"], s["end"]), pd.date_range(s["start"], s["end"])
    refuse_other_days("The data is", s, real_rows=len(rows), missing_dates=[str(d.date()) for d in every if d not in rows], forecast_days=len(days),
                      scored_days=sum(d in rows for d in days), months=len(days.to_period("M").unique()))


def check_scores(s: dict, name: str, y_true: pd.Series) -> None:
    """The forecasts of one policy, by day with the demand each was scored with, against the same calendar."""
    days, scored = expected_days(s)
    refuse_other_days(f"The results of {name} are", s, forecast_days=len(y_true), scored_days=int(y_true.notna().sum()))
    if not y_true.index.equals(days) or not y_true.index[y_true.notna()].equals(scored):
        raise SystemExit(f"The results of {name} have a day twice, lack one, or score another day than the calendar says")


def write_config(home: Path, name: str, s: dict) -> Path:
    """The run's own configuration, with every number its policy uses."""
    kind = s["policies"][name]
    pool = {m: loop_spec(spec) for m, spec in s["specs"].items()}
    numbers = {**{k: s[k] for k in ("cadence_days", "extreme_value_ratio", "comparison_days", "recheck_days", "shadow_days", "margin_percent")}, "models": pool}
    adjusted = kind not in policies.RAW and s["calibration_days"] is not None
    ops = {
        "pipeline_config": str(home / "pipeline.yaml"), "daily_feed": True, "source_nrows": s["source_rows"], "target_series": s["target_series"],
        "quantiles": s["quantiles"], "model": pool[s["starting_model"]],
        "policy": {"kind": kind, **{k: v for k, v in numbers.items() if k in policies.NUMBERS[kind]}, **({"refit_gate": s["refit_gate"]} if s.get("refit_gate") and kind not in policies.FIXED else {})},
        "calibration": {"window_days": s["calibration_days"], "gamma": s["calibration_gamma"]} if adjusted else None,
        # The warm-up. Policy A has no calendar, so one fit measures the reference level of its alerts.
        "initial_validation": {"start": str(warm_up_start(s).date()), "end": str((pd.Timestamp(s["start"]) - pd.Timedelta(days=1)).date()),
                               "refit_every_days": s["warm_up_days"] if kind in policies.FIXED else s["cadence_days"]},
        "simulation": {"start": s["start"], "end": s["end"]},
        "monitoring": {"window_days": s["miss_window_days"], "rules": {policies.ALERT: s["alert_level"]} if kind == "pool" else {}},
        "experiment": f"policy-{name}", "registered_model": f"policy-{name}", "store_dir": str(home), "store_name": name,
        "mlflow_tracking_uri": f"sqlite:///{home / 'mlflow.db'}",
    }
    # The nights read a file of their own, which holds what had arrived by that evening (`evening`).
    pipeline = {"source": {**s["source"], "path": str(home / "data.csv")}, "features": {**s["features"], "holidays_file": s["holidays_file"]}}
    home.mkdir(parents=True, exist_ok=True)
    for file, content in (("pipeline.yaml", pipeline), ("ops.yaml", ops)):
        write(home / file, yaml.safe_dump(content, sort_keys=False, allow_unicode=True))
    return home / "ops.yaml"


# --- 1. the nightly loop --------------------------------------------------------------------------------------------
INTERVAL_OF = "with the interval step of"
PERSON = "policy-study"  # the name under which this script confirms
EVENINGS = "evenings.csv"  # one line per attempt of a night: day, whether it finished, seconds (empty: the time was lost)


def evening(home: Path, s: dict, day: pd.Timestamp) -> None:
    """The data file as it stood on the evening before `day`."""
    (home / "data.csv").write_bytes(received.file_until({**s["source"], "nrows": s["source_rows"]}, {}, day))


def one_night(config: Path, day: pd.Timestamp, arrived: pd.Timestamp | None = None) -> None:
    """The night that forecasts `day`, run on the evening before it, or later when it makes up for a lost one: `arrived`
    is the newest day that can be in the file by then. As in flows.nightly_flow, the process holds the store meanwhile
    and first settles the nights before it that died."""
    from bloodcast import flows
    from bloodcast.ops.store import close_stale_attempts

    ctx, store = None, config.parent / f"{read(config)['store_name']}.db"
    with received.owned(store) as mine:
        if not mine:
            raise RuntimeError(f"Another process runs nights on {store}")
        close_stale_attempts(store)
        received.give_up(store)
        try:
            ctx = flows._load.fn(str(config), before=day, arrived=day - pd.Timedelta(days=1) if arrived is None else arrived)
            ctx.study_protocol = True  # S1/S2/B/C and the fault study use the original zero/high check
            flows.night.fn(ctx, str(day.date()))
            refuse_invalid_refit(config)
        except BaseException:  # also when the file could not be read: the night has to read again
            received.give_up(store)
            raise
        finally:
            if ctx:
                ctx.store.close()


def refuse_invalid_refit(config: Path) -> None:
    """The real system keeps the model before it and goes on. The replay has no such rule, so a study ends here."""
    for r in query(config, "SELECT date, event, details FROM model_events ORDER BY rowid"):
        d = json.loads(r["details"])
        if r["event"] == "refit_invalid" or d.get("invalid_fits"):
            raise SystemExit(f"Policy {read(config)['store_name']}, {r['date']}: a refit ({r['event']}, {d['model']}) gives no valid forecast. The replay does not imitate that, "
                             f"so the study stops here and this is its result (protocol, change 40). It is recorded in {config.parent}")


def answer(config: Path, stop: Exception) -> list[pd.Timestamp]:
    """What the person says when the night asked about data that is real: the value is right, or the day has no number.
    Returns the days they spoke about, each one manual action. Any other stop is not theirs to answer."""
    from bloodcast.ops import entry

    if isinstance(stop, policies.UnusualValue):
        entry.confirm(config, stop.day, by=PERSON)
        return [stop.day]
    if isinstance(stop, policies.UnknownDays):
        for day in stop.days:
            entry.save(config, day.date(), unknown=True, by=PERSON)
        return stop.days
    raise stop


def confirmed_night(config: Path, day: pd.Timestamp) -> None:
    """One evening with a person at hand, who answers every question of the night and runs it again. Every attempt is
    timed as a whole, from receiving the data to its end or its stop."""
    asked = set()
    while True:
        began, finished = time.perf_counter(), 0
        try:
            one_night(config, day)
            finished = 1
            return
        except (policies.UnusualValue, policies.UnknownDays) as stop:
            if str(stop) in asked:  # the answer changed nothing
                raise
            asked.add(str(stop))
            answer(config, stop)
        finally:
            with open(config.parent / EVENINGS, "a", encoding="utf-8") as log:
                log.write(f"{day.date()},{finished},{time.perf_counter() - began!r}\n")


def evenings(config: Path) -> list[list[str]]:
    """Every whole line of the log."""
    log = config.parent / EVENINGS
    return [line.split(",") for line in log.read_text(encoding="utf-8").split("\n")[:-1]] if log.exists() else []


def note_lost_time(config: Path) -> None:
    """Before a session goes on. The one before it may have been stopped after a night was in the store and before its time
    was in the log, or in the middle of that line. That time cannot be known any more, and the log says so."""
    log, done, lines = config.parent / EVENINGS, store_state(config).get("last_run_day"), evenings(config)
    whole = "".join(",".join(line) + "\n" for line in lines)
    torn = log.exists() and log.read_text(encoding="utf-8") != whole
    if done and not any(day == done and finished == "1" for day, finished, _ in lines):
        write(log, whole + f"{done},1,\n")
    elif torn:  # of an attempt that stopped
        write(log, whole + f"{pd.Timestamp(done or read(config)['simulation']['start']).date() + pd.Timedelta(days=1 if done else 0)},0,\n")


def begin(config: Path) -> dict:
    """Prepare the policy for its first night, unless that was done. Returns the state of its store."""
    import mlflow

    from bloodcast import flows
    from bloodcast.ops import daily, received

    ops = read(config)
    mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
    if mlflow.get_experiment_by_name(ops["experiment"]) is None:
        mlflow.create_experiment(ops["experiment"], artifact_location=(config.parent / "artifacts").as_uri())
    begins, state = pd.Timestamp(ops["simulation"]["start"]), store_state(config)
    if not state:
        ctx = flows._load.fn(str(config), reset=True, before=begins)
        try:
            ctx.data_version = received.add_version(received.folder(ctx.store.path), ctx.pcfg["source"]["path"], ctx.identity["data_sha256"])
            daily.bootstrap(ctx, begins)
        finally:
            ctx.store.close()
        state = store_state(config)
    return state


def run_policy(config: Path, s: dict) -> None:
    """Every night that is still missing."""
    from bloodcast.ops import daily, received

    ops = read(config)
    if not store_state(config):
        evening(config.parent, s, pd.Timestamp(ops["simulation"]["start"]))
    done = begin(config)["last_run_day"]
    note_lost_time(config)
    refuse_invalid_refit(config)  # one that ended an earlier session: no further night may follow it
    if done:  # an earlier session may have stopped between its last night and the ledger
        note_once(config.parents[2], KIND, s["year"], part=ops["store_name"], last_night=done)
    begins, ends = (pd.Timestamp(ops["simulation"][k]) for k in ("start", "end"))
    for day in pd.date_range(begins if done is None else pd.Timestamp(done) + pd.Timedelta(days=1), ends):
        evening(config.parent, s, day)
        confirmed_night(config, day)
        note(config.parents[2], KIND, s["year"], "progress", part=ops["store_name"], last_night=str(day.date()))
        if day.is_month_end:
            print(f"{ops['store_name']}: {day.date()}", flush=True)
    ctx = daily.load_context(str(config), source_path=received.folder(config.parent / f"{ops['store_name']}.db") / "received.csv")
    daily.flush_run_outcomes(ctx, strict=True)
    ctx.store.close()


def query(config: Path, sql: str) -> list[dict]:
    from bloodcast.ops.store import Store

    path = config.parent / f"{read(config)['store_name']}.db"
    if not path.exists():
        return []
    if path.with_name(f"{path.name}-journal").exists():  # stopped inside a transaction: only a connection that may write can undo it
        with contextlib.closing(sqlite3.connect(path)) as con:
            con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
    store = Store(path, readonly=True)
    try:
        return store.query(sql)
    finally:
        store.conn.close()


def store_state(config: Path) -> dict:
    return {r["key"]: json.loads(r["value"]) for r in query(config, "SELECT key, value FROM state")}


def loop_results(config: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """What the loop issued and decided: one row per night, and its model events."""
    refuse_invalid_refit(config)  # also when the last night had it and no night followed
    rows = pd.DataFrame(query(config, "SELECT * FROM model_events ORDER BY rowid"))
    details = [json.loads(d) for d in rows["details"]]
    events = pd.DataFrame({"date": pd.to_datetime(rows["date"]), "event": rows["event"], "model_version": rows["model_version"],
                           "model": [d.get("model") for d in details], "decision": [d.get("decision") for d in details], "details": rows["details"]})
    f = pd.DataFrame(query(config, "SELECT * FROM forecasts WHERE role = 'champion' ORDER BY target_date"))
    incidents = {r["forecast_date"]: json.loads(r["incidents"]) for r in query(config, "SELECT forecast_date, incidents FROM incident_history")}
    actual = {r["date"]: r["actual"] for r in query(config, "SELECT date, actual FROM monitoring")}
    # The last day is scored by the night after it, which is outside the year.
    actual |= {r["date"]: r["y"] for r in query(config, "SELECT date, y FROM actuals")}
    models = events[events["event"] == "train"].set_index("model_version")["model"]
    table = pd.DataFrame({
        "model": f["model_version"].map(models), "model_version": f["model_version"],
        "raw_lower": f["lower"], "raw_median": f["forecast"], "raw_upper": f["upper"],
        "served_lower": f["served_lower"].fillna(f["lower"]), "served_median": f["forecast"], "served_upper": f["served_upper"].fillna(f["upper"]),
        "alert_open": [any(a["rule"] == policies.ALERT for a in incidents[d]) for d in f["target_date"]], "y_true": f["target_date"].map(actual).astype(float),
    })
    events.attrs["night_seconds"] = [r["seconds"] for r in query(config, "SELECT seconds FROM night_runs WHERE status = 'ok'")]
    events.attrs["evenings"] = evenings(config)
    # A process that was killed could not write its line there, only its start in the store (or see `note_lost_time`).
    events.attrs["attempts_without_a_time"] = query(config, "SELECT COUNT(*) AS n FROM night_runs WHERE status IN ('started', 'interrupted')")[0]["n"]
    # Versions of a night that was stopped and run again: their fits are in no event, but they were paid for.
    events.attrs["abandoned_versions"] = len(store_state(config).get("abandoned_versions", []))
    return table.set_index(pd.DatetimeIndex(f["target_date"], name="date")), events


# --- 2. the same policies, computed another way ---------------------------------------------------------------------
def make_frame(s: dict) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    """Features of every day, and the days the source does not have."""
    raw = sources.load({**s["source"], "nrows": s["source_rows"]})
    y = raw.demand[raw.demand["series"] == s["target_series"]].set_index("date")["y"].asfreq("D")
    if y.index[-1] != pd.Timestamp(s["end"]):
        raise SystemExit(f"The source ends on {y.index[-1].date()}, expected {s['end']}")
    missing = y.index[y.isna()]
    holidays, weather = read(s["holidays_file"])["holidays"], raw.exog.reindex(y.index)
    for name in s["features"]["exogenous"]:  # a day without weather has that of the last day before it that has it
        last = np.maximum.accumulate(np.where(weather[name].notna(), np.arange(len(weather)), -1))
        if last[0] < 0:
            raise SystemExit(f"The source begins without {name}")
        weather[name] = weather[name].to_numpy()[last]
    return build_features(y.fillna(y.shift(s["fill_from_days_before"])).ffill(), weather, {**s["features"], "holidays": holidays}), missing


def forecast(out: Path, name: str, spec: dict, periods: list, frame: pd.DataFrame, missing, make=rolling_origin_quantiles) -> pd.DataFrame:
    """Walk forward over the periods (first fit, last day, days between fits), each with its own refit calendar. Kept on disk,
    to the last digit, with its digest. A kept file is used again only as it was written, for these days, quantiles and
    demand (protocol, change 42)."""
    path = out / "forecasts" / f"{name}.csv"
    mark = path.with_suffix(".sha256")
    if not path.exists():
        if (out / SEAL).exists():
            raise SystemExit(f"{path} is gone from a finished study: nothing was computed again")
        parts = [make(frame, spec, str(pd.Timestamp(a).date()), n, str(pd.Timestamp(b).date()), exclude_train=missing) for a, b, n in periods]
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        pd.concat(parts).astype(float).to_csv(partial, index_label="date")
        write(mark, hashlib.sha256(partial.read_bytes()).hexdigest())
        partial.replace(path)
        print(f"independent forecasts of {name}", flush=True)
    made, days = study.read_forecasts(path), pd.DatetimeIndex(np.concatenate([pd.date_range(a, b) for a, b, _ in periods]))
    if not mark.exists() or mark.read_text(encoding="utf-8") != hashlib.sha256(path.read_bytes()).hexdigest():
        raise SystemExit(f"{path} is not the file that was written: delete it, so that its forecasts are made again")
    if list(made.columns) != [*spec["quantiles"], "y_true"] or not made.index.equals(days) or not made["y_true"].equals(frame.loc[days, "y"].astype(float)):
        raise SystemExit(f"{path} has other days, quantiles or demand than this study: delete it, so that its forecasts are made again")
    if invalid := [d.date() for d, row in made.drop(columns="y_true").iterrows() if not policies.valid(row)]:
        raise SystemExit(f"{name}: no valid forecast for {invalid[0]} and {len(invalid) - 1} other days. The replay has no rule for that")
    return made


def gated(s: dict, tolerance: float, window_days: int, decided: Path):
    """The backtest of a year whose scheduled refits have to pass the gate, computed apart from the loop: a copy that is too
    far from the last accepted one never serves. What was decided at each refit is written to `decided`. The warm-up has no gate."""
    def make(frame, spec, first, step, last, exclude_train):
        copies = {}
        out = rolling_origin_quantiles(frame, spec, first, step, last, exclude_train, capture=lambda model, fold, origin, *_: copies.update({origin: model}))
        if pd.Timestamp(first) != pd.Timestamp(s["start"]):
            return out
        (_, active), *refits = copies.items()
        rows = []
        for day, new in refits:
            days = frame[(frame.index < day) & (frame.index >= day - pd.Timedelta(days=window_days))]
            distance = float(np.mean([np.abs(a - b) for a, b in zip(new.predict(days), active.predict(days))]))
            blocked = policy.beyond_rounding(distance - tolerance, distance, tolerance)
            if blocked:
                served = out.index[(out.index >= day) & (out.index < day + pd.Timedelta(days=step))]
                if not policies.valid(out.loc[day, spec["quantiles"]]):  # `forecast` refuses it as soon as it stands in the year
                    raise SystemExit(f"The refit of {day.date()} gives no valid forecast. The replay has no rule for that")
                out.loc[served, spec["quantiles"]] = active.predict(frame.loc[served])
            else:
                active = new
            rows.append({"date": day.date(), "distance": distance, "blocked": blocked})
        decided.parent.mkdir(parents=True, exist_ok=True)
        text = pd.DataFrame(rows, columns=["date", "distance", "blocked"]).to_csv(index=False)
        write(decided, text)
        write(decided.with_suffix(".sha256"), hashlib.sha256(text.encode()).hexdigest())
        return out
    return make


def calendar_of(out: Path, s: dict, frame: pd.DataFrame, missing) -> tuple[dict, dict]:
    """Every model on the shared refit calendar, warm-up included, and with a gate what was decided at each refit of the year."""
    begins, n, gate, forecasts, refits = warm_up_start(s), s["cadence_days"], s.get("refit_gate"), {}, {}
    for m, spec in s["specs"].items():
        decided = out / "forecasts" / f"{m}-refits.csv"
        make = gated(s, **gate, decided=decided) if gate else rolling_origin_quantiles
        forecasts[m] = forecast(out, m, spec, [(begins, pd.Timestamp(s["start"]) - pd.Timedelta(days=1), n), (s["start"], s["end"], n)], frame, missing, make)
        if gate:
            mark = decided.with_suffix(".sha256")
            if not decided.exists() or not mark.exists() or mark.read_text(encoding="utf-8") != hashlib.sha256(decided.read_bytes()).hexdigest():
                raise SystemExit(f"{decided} is not the file that was written: delete {m}.csv too, so that both are made again")
            refits[m] = pd.read_csv(decided, parse_dates=["date"], float_precision="round_trip").set_index("date")
            if not refits[m].index.equals(pd.date_range(s["start"], s["end"], freq=pd.Timedelta(days=n))[1:]):
                raise SystemExit(f"{decided} has other refits than the calendar")
    return forecasts, refits


def with_refits(table: pd.DataFrame, events: list[dict], refits: dict) -> tuple[list[dict], list[tuple]]:
    """The events of a replay with the blocked refits of the model in use and of the one in shadow, each at the end of its
    day, and every measure the loop must have found for them: (day, model, distance, blocked). A comparison also has the
    blocked refits of every model up to the last day it looks at."""
    if not refits:
        return events, []
    made, held, waiting, shadow = [], [], list(events), None
    scored = table.index[table["y_true"].notna()]
    for day in table.index:
        started = None  # the model that came into shadow, or into use, on this very day
        while waiting and waiting[0]["date"] == day:
            e = waiting.pop(0)
            if e["event"] == "comparison":
                last = scored[scored < day][-1]
                e = {**e, "blocked": {f"{m} {d.date()}": x for m, r in refits.items() for d, x in r.loc[r["blocked"], "distance"].items() if d <= last}}
            if e["event"] == "proposal":
                started = e["candidate"]
            shadow = {"shadow start": e.get("candidate"), "switch": None, "rejection": None}.get(e["event"], shadow)
            made.append(e)
        for m in filter(None, (table.at[day, "model"], shadow)):
            if day not in refits[m].index:
                continue
            distance, blocked = refits[m].loc[day, ["distance", "blocked"]]
            if m == started and not blocked:  # it was fitted on this day already, for the proposal
                continue
            held.append((day, m, float(distance), bool(blocked)))
            if blocked:
                made.append({"date": day, "event": "blocked refit", "active": table.at[day, "model"], "candidate": m, "distance": float(distance)})
    return made, held


def unusual_nights(s: dict, frame: pd.DataFrame, missing) -> dict[pd.Timestamp, list[tuple]]:
    """Night -> what a person has to answer in it, as (day, number): the newest day is a real 0 or above the ratio times
    the usual level, or it has no number (None). The first night also asks about every earlier day without one."""
    start, end = pd.Timestamp(s["start"]), pd.Timestamp(s["end"])
    asked = {}
    for d in (d for d in missing if d < end):
        asked.setdefault(max(d + pd.Timedelta(days=1), start), []).append((d, None))
    newest = frame.loc[start - pd.Timedelta(days=1) : end - pd.Timedelta(days=1)]
    newest = newest[~newest.index.isin(missing)]
    high = newest["y"] > s["extreme_value_ratio"] * newest[f"level_{s['features']['level_window']}"]
    for d, value in newest.loc[high | newest["y"].eq(0), "y"].items():
        asked.setdefault(d + pd.Timedelta(days=1), []).append((d, float(value)))
    return asked


def settings(s: dict, kind: str) -> policy.Settings:
    """The numbers of one kind of policy, as the replay takes them."""
    return policy.Settings(
        alert_level=s["alert_level"] if kind == "pool" else None, shadow_days=s["shadow_days"], margin_percent=s["margin_percent"], gate="better",
        recheck_days=s["recheck_days"], monitor_days=s["miss_window_days"], compare_days=s["comparison_days"],
        calibration_days=None if kind in policies.RAW else s["calibration_days"], calibration_gamma=s["calibration_gamma"])


def independent(out: Path, s: dict) -> tuple[dict, pd.DataFrame, pd.DatetimeIndex, dict, dict, dict]:
    """Policy -> its replay (daily table, events, what each refit measured), the seven-day average, the days without real
    demand, the nights that need a confirmation, and every model's forecasts and refits on the shared refit calendar."""
    frame, missing = make_frame(s)
    begins, ends, q, n = warm_up_start(s), pd.Timestamp(s["end"]), s["quantiles"], s["cadence_days"]
    before, year = (begins, pd.Timestamp(s["start"]) - pd.Timedelta(days=1)), (s["start"], ends)
    calendar, refits = calendar_of(out, s, frame, missing)
    start = s["starting_model"]
    never = study.effective_refit_days(0, s["start"], s["end"])
    fixed = forecast(out, f"{start}-once", s["specs"][start], [(*before, never), (*year, never)], frame, missing)
    average = forecast(out, "ma7", study.average_spec(q, s["average_lookback_days"]), [(*year, n)], frame, missing)
    demand, gaps = frame["y"].loc[begins:ends], missing[missing >= begins]
    if s["year"] == s["chosen_on_year"]:
        reconcile({m: f for m, f in calendar.items() if m not in refits or not refits[m]["blocked"].any()}, fixed, s)  # step 3 had no gate
    made = {name: policy.replay({m: f[q] for m, f in ({start: fixed} if kind in policies.FIXED else calendar).items()}, demand, start, settings(s, kind), s["start"], unscored=gaps)
            for name, kind in s["policies"].items()}
    made = {name: (table, *with_refits(table, events, {} if s["policies"][name] in policies.FIXED else refits)) for name, (table, events) in made.items()}
    return made, average.assign(y_true=frame["y"].reindex(average.index)), gaps, unusual_nights(s, frame, missing), calendar, refits


def reconcile(calendar: dict, fixed: pd.DataFrame, s: dict) -> None:
    """On the year the cadence was chosen, step 3 already scored these models: another score means another model or input,
    which the loop and the replay could share without noticing."""
    trials = pd.read_csv(study.OUT / "3_cadence_trials.csv").set_index(["model", "window"])["pinball"]
    allowed = 10.0**-STORED_DECIMALS / 2 + s["agreement_tolerance"]
    for (m, window), f in [*(((m, s["cadence_days"]), f) for m, f in calendar.items()), ((s["starting_model"], 0), fixed)]:
        made, stored = study.daily_loss(f.loc[s["start"] : s["end"]], s["quantiles"]).mean(), trials[m, window]
        if not abs(made - stored) <= allowed:
            raise SystemExit(f"{m} at cadence {window} scores {made} here and {stored} in step 3")


# --- the person of policy A ------------------------------------------------------------------------------------------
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
            found |= {(MISSING, day + n * pd.Timedelta(days=1)) for n in range(1, step)}
            day += step * pd.Timedelta(days=1)
        before, days[day] = now, sum(float(cells[i]) for i in demand)
    found |= {(MISSING, d) for d in pd.date_range(day + pd.Timedelta(days=1), evening)}
    y = pd.Series(days).asfreq("D")
    y = fill_missing(y)
    level = y.rolling(s["features"]["level_window"], min_periods=s["features"]["level_min_periods"]).mean().shift(1)
    for kind, hit in ((NEGATIVE, y < 0), (ZERO, y == 0), (TEN_TIMES, y > s["extreme_value_ratio"] * level)):
        found |= {(kind, d) for d in y.index[hit] if d in days}
    return found


def confirmations_of_a(s: dict) -> int:
    """Right numbers of the year, and days without one, that the person of A meets on their own list and has to hold
    against the source. The last check of the year sees every day that the earlier ones saw."""
    start = pd.Timestamp(s["start"])
    if not (mornings := [d for d in pd.date_range(start, s["end"]) if CHECKS[MAIN_CHECK](d)]):
        return 0
    yesterday = mornings[-1] - pd.Timedelta(days=1)
    listed = checklist(received.file_until({**s["source"], "nrows": s["source_rows"]}, {}, mornings[-1]), yesterday, s)
    return len({d for _, d in listed if d >= start - pd.Timedelta(days=1)})


# --- 3. agreement ---------------------------------------------------------------------------------------------------
def differences(loop: pd.DataFrame, events: pd.DataFrame, table: pd.DataFrame, expected: list[dict], tolerance: float, unusual: dict | None = None, held: list[tuple] = ()) -> pd.DataFrame:
    """Days on which the loop and the replay differ, with what differs. `unusual`: night -> the (day, number)
    pairs that a person must have confirmed in it, each once. `held`: what each scheduled refit measured, accepted ones too."""
    index, found = loop.index.union(table.index), []
    a, b = loop.reindex(index), table.reindex(index)
    decided = [(d, EVENTS[e], m, json.loads(x)) for d, e, m, x, why in zip(*(events[c] for c in ("date", "event", "model", "details", "decision"))) if pd.notna(why)]
    # A comparison names no candidate, only every model's score and blocked refits; an end of a shadow has the losses of both.
    mine = [(d, e, None if e == "comparison" else m, {**x["scores"], **x.get("blocked", {})} if e == "comparison" else {k: x[k] for k in NUMBERS_OF if k in x}) for d, e, m, x in decided]
    theirs = [(e["date"], e["event"], e.get("candidate"), {**e["scores"], **e.get("blocked", {})} if e["event"] == "comparison" else {k: e[v] for k, v in NUMBERS_OF.items() if v in e})
              for e in expected if e["event"] != "shadow start"]  # part of the proposal in the loop
    trained, stopped = events[events["event"] == "train"], {*events.loc[events["event"] == "refit_blocked", "model_version"]}
    measured = [(d, m, json.loads(x)["distance"], v in stopped) for d, m, v, x in zip(*(trained[c] for c in ("date", "model", "model_version", "details"))) if "distance" in json.loads(x)]
    said = lambda found: ", ".join(e if m is None else f"{e} {m}" for _, e, m, _ in found)  # noqa: E731
    close = lambda x, y: x.keys() == y.keys() and all(abs(x[k] - y[k]) <= tolerance for k in x)  # noqa: E731
    confirmed, asked = {}, lambda pairs: ", ".join(sorted(f"{pd.Timestamp(d).date()}: {'unknown' if v is None else f'{v:.12g}'}" for d, v in pairs))
    for night, details in events.loc[events["event"] == "value_confirmed", ["date", "details"]].itertuples(index=False):
        confirmed.setdefault(night, []).append((json.loads(details)["day"], json.loads(details)["value"]))

    for day in index:
        def differs(what, loop_value, replay_value):
            found.append({"date": day, "what": what, "loop": loop_value, "replay": replay_value})

        if day in table.index and day in loop.index and not (a.at[day, "y_true"] == b.at[day, "y_true"] or pd.isna(a.at[day, "y_true"]) and pd.isna(b.at[day, "y_true"])):
            differs("y_true", a.at[day, "y_true"], b.at[day, "y_true"])
        for column in ("model", "alert_open"):
            if a.at[day, column] != b.at[day, column]:
                differs(column, a.at[day, column], b.at[day, column])
        for column in SHOWN:
            if not abs(a.at[day, column] - b.at[day, column]) <= tolerance:  # NaN differs too
                differs(column, a.at[day, column], b.at[day, column])
        x, y = ([e for e in found_ if e[0] == day] for found_ in (mine, theirs))
        if said(x) != said(y):
            differs("decisions", said(x), said(y))
        elif not all(close(a_[3], b_[3]) for a_, b_ in zip(x, y)):
            differs("numbers of a decision", str([e[3] for e in x]), str([e[3] for e in y]))
        x, y = ([e[1:] for e in found_ if e[0] == day] for found_ in (measured, held))
        if [(m, b_) for m, _, b_ in x] != [(m, b_) for m, _, b_ in y] or not all(abs(a_[1] - b_[1]) <= tolerance for a_, b_ in zip(x, y)):
            differs("refits", str(x), str(y))
        if (said_ := asked(confirmed.get(day, []))) != (needed := asked((unusual or {}).get(day, []))):
            differs("confirmation", said_, needed)
    return pd.DataFrame(found, columns=["date", "what", "loop", "replay"])


# --- 4. scores ------------------------------------------------------------------------------------------------------
def views(table: pd.DataFrame, q: list) -> dict[str, pd.DataFrame]:
    """The shown and the raw quantiles of the scored days, in the form the study scores."""
    scored = table[table["y_true"].notna()]
    return {name: scored[[*columns, "y_true"]].set_axis([*q, "y_true"], axis=1) for name, columns in (("served", policy.SERVED), ("raw", policy.RAW))}


def cost(events: pd.DataFrame) -> dict:
    """The costs of the run without faults (protocol, changes 27 and 38), of the machine only: training in the year, the
    fit of the first model, the extra fits of the warm-up (forecasts included), and the evenings from receiving the data
    to the end, stopped attempts and reruns included. Evenings and nights include their training: never add them up."""
    details, total = [json.loads(d) for d in events["details"]], lambda rows, k: sum(d.get(k, 0) for d in rows)
    first, year = ([d for d in details if (d.get("reason") == "initial") == so] for so in (True, False))
    timed = [x for x in events.attrs["night_seconds"] if x is not None]
    known = [(day, done, float(x)) for day, done, x in events.attrs["evenings"] if x]
    return {"fits_in_the_year": total(year, "fits"), "fit_seconds_in_the_year": total(year, "fit_seconds"),
            "gate_fits": total(year, "gate_fits"), "gate_fit_seconds": total(year, "gate_fit_seconds"),
            "first_fits": total(first, "fits"), "first_fit_seconds": total(first, "fit_seconds"),
            "warm_up_fits": total(details, "warm_up_fits"), "warm_up_seconds": total(details, "warm_up_seconds"),
            "evening_seconds": sum(x for *_, x in known), "evenings_timed": len({d for d, done, _ in known if done == "1"}),
            "attempts_timed": len(known), "attempts_without_a_time": events.attrs["attempts_without_a_time"] + len(events.attrs["evenings"]) - len(known),
            "night_seconds": sum(timed), "nights_timed": len(timed)}


def after_switches(events: list[dict], s: dict, calendar: dict, gaps) -> pd.DataFrame:
    """Is each new model still better than the one it replaced over the days after the switch? By the interval the user
    would see, with the raw one beside it. Both models go on with the shared refit calendar and with the errors of their
    own forecasts, also when the policy changes its model again (protocol, change 34)."""
    rows, q, n = [], s["quantiles"], s["still_better_days"]
    for e in (e for e in events if e["event"] == "switch"):
        loss = {}
        for role, model in (("new", e["candidate"]), ("old", e["active"])):
            f = calendar[model]
            y = f["y_true"].where(~f.index.isin(gaps))
            for view, shown in (("", policy.served_quantiles(f[q], y, s["calibration_days"], s["calibration_gamma"])), ("raw_", f[q])):
                scored = shown.assign(y_true=y)[(f.index >= e["date"]) & y.notna()].iloc[:n]
                loss[view + role] = study.daily_loss(scored, q).mean()
        row = {"date": e["date"].date(), "old_model": e["active"], "new_model": e["candidate"], "days": len(scored), "full_period": len(scored) == n}
        for view in ("", "raw_"):
            row |= {f"{view}old_pinball": loss[view + "old"], f"{view}new_pinball": loss[view + "new"],
                    f"{view}still_better": policies.lower(loss[view + "new"], loss[view + "old"]) if row["full_period"] else None}
        rows.append(row)
    return pd.DataFrame(rows, columns=["date", "old_model", "new_model", "days", "full_period", *(f"{view}{c}" for view in ("", "raw_") for c in ("old_pinball", "new_pinball", "still_better"))])


def policies_of(s: dict) -> tuple[str, str, str]:
    """The names of A, B and C."""
    return tuple(next(name for name, kind in s["policies"].items() if kind == wanted) for wanted in ("once", "scheduled", "pool"))


def comparison(served: dict[str, pd.DataFrame], name: str, reference: str, s: dict) -> dict:
    """`served`: the served quantiles of the scored days. Positive: `name` has the lower pinball."""
    q, mine, theirs = s["quantiles"], served[name], served[reference]
    return {"policy": name, "against": reference, "block_days": s["bootstrap"]["block_days"], **usage.told(study.daily_loss(theirs, q), study.daily_loss(mine, q), s["bootstrap"], usage.same_forecast(theirs[q], mine[q]))}


def interval_adjustment(out: Path, s: dict, loops: dict, served: dict, gaps) -> pd.DataFrame:
    """Protocol, change 45: the stored forecasts of A with the interval step of B, as `policy.replay` makes it from the
    warm-up on. The same path must first give the interval that B served from the forecasts of the model B uses."""
    (a, b, _), q, start = policies_of(s), s["quantiles"], s["starting_model"]

    def adjusted(name: str) -> pd.DataFrame:
        f = study.read_forecasts(out / "forecasts" / f"{name}.csv")
        return policy.replay({start: f[q]}, f["y_true"], start, settings(s, "scheduled"), s["start"], unscored=gaps)[0]

    issued = loops[b][0]
    apart = (adjusted(start)[policy.SERVED] - issued[policy.SERVED]).abs().max(axis=None, skipna=False)
    if not apart <= s["agreement_tolerance"]:
        raise SystemExit(f"The interval step does not give the interval that policy {b} served (largest difference {apart}), so it says nothing about {a}")
    name, table = f"{a}, {INTERVAL_OF} {b}", adjusted(f"{start}-once").assign(y_true=loops[a][0]["y_true"])
    shown = views(table, q)["served"]
    return pd.DataFrame([{**comparison({**served, name: shown}, name, reference, s), **study.score(shown, q), f"check_on_{b}": apart} for reference in (a, b)])


def recommendation(compared: pd.DataFrame, s: dict) -> pd.DataFrame:
    """Protocol, change 46: the first of its four rows that is true, in its words. About the forecasts only; what the fault
    study says about operations is in controls.csv there."""
    said, (a, b, c) = compared.set_index(["policy", "against"])["verdict"], policies_of(s)
    if unknown := set(said) - {*VERDICTS}:
        raise ValueError(f"Not a verdict: {unknown}")
    better = {pair: said[pair] == BETTER for pair in ((c, a), (c, b), (b, a))}
    rows = ((f"{c} tốt hơn {a}, và {c} tốt hơn {b}", better[c, a] and better[c, b], c),
            (f"{b} tốt hơn {a}", better[b, a], f"{b}, vì phần thêm của {c} chưa cho thấy giá trị"),
            (f"{c} tốt hơn {a}", better[c, a], f"{c} tốt hơn {a} nhưng chưa rõ nhờ phần nào; không khuyên riêng {b} hay {c}, cần thêm dữ liệu"),
            ("Còn lại", True, f"Giữ dự báo của {a}. Không có lý do về độ chính xác để dùng {b} hay {c}"))
    n, (condition, _, advice) = next((n, row) for n, row in enumerate(rows, 1) if row[1])
    worse = "; ".join(f"{name} kém hơn {a}" for name in (b, c) if said[name, a] == WORSE)
    return pd.DataFrame([{"row": n, "condition": condition, "recommendation": advice, f"worse_than_{a}": worse or "không",
                          **{f"{name}_against_{reference}": said[name, reference] for name, reference in ((c, a), (b, a), (c, b))}}])


def scheduled_refits(events: pd.DataFrame) -> list[tuple]:
    """The refits of the model in use that the calendar asked for, not the first fit and not the model of a shadow."""
    trained = events[events["event"] == "train"]
    return [(day, d["model"]) for day, d in zip(trained["date"], map(json.loads, trained["details"])) if d["reason"] == "calendar" and d["role"] == "champion"]


def both_copies(out: Path, s: dict, spans: dict, calendar: dict, refits: dict, frame: pd.DataFrame, missing) -> tuple[dict, dict]:
    """Model -> forecasts of the copy of each refit, and of the last accepted copy before it, which was not fitted again. If the
    refit was blocked, the second is what served."""
    new, old, n = {}, {}, s["cadence_days"]
    for m in dict.fromkeys(m for parts in spans.values() for *_, m in parts):
        new[m], parts = calendar[m].copy(), []
        stopped = set(refits[m].index[refits[m]["blocked"]]) if refits else set()
        for day, until in sorted({(day, until) for found in spans.values() for day, until, model in found if model == m}):
            if day in stopped:
                own = forecast(out, f"{m}-blocked-{day.date()}", s["specs"][m], [(day, until, 2 * n)], frame, missing)
                new[m].loc[own.index, s["quantiles"]] = own[s["quantiles"]]
                parts.append(calendar[m].loc[day:until])
                continue
            fitted = day - pd.Timedelta(days=n)
            while fitted in stopped:
                fitted -= pd.Timedelta(days=n)
            parts.append(forecast(out, f"{m}-before-{day.date()}", s["specs"][m], [(fitted, until, 2 * n + (day - fitted).days)], frame, missing).loc[day:])
        old[m] = pd.concat(parts)
    return new, old


def secondary(out: Path, s: dict, loops: dict, average: pd.DataFrame, gaps, calendar: dict, refits: dict) -> dict[str, pd.DataFrame]:
    """The tables of protocol changes 49 to 51, from the finished loops and forecasts made here outside of them."""
    (frame, missing), q, n = make_frame(s), s["quantiles"], s["cadence_days"]
    shown = {name: views(table, q) for name, (table, _) in loops.items()}
    scored = lambda f: f[~f.index.isin(gaps)]  # noqa: E731
    arima = forecast(out, "arima", usage.arima_spec(s), [(s["start"], s["end"], n)], frame, missing, usage.arima_quantiles)
    spans = {name: usage.refit_spans(scheduled_refits(events), s["end"]) for name, (_, events) in loops.items()}
    compared = usage.old_and_new(spans, *both_copies(out, s, spans, calendar, refits, frame, missing), s, gaps)
    if refits:  # which of the two copies served on these days
        compared.insert(4, "in_use", ["old" if refits[m].at[pd.Timestamp(d), "blocked"] else "new" for d, m in zip(compared["refit_on"], compared["model"])])
    return {"hospital": usage.hospital({name: v["served"] for name, v in shown.items()}, usage.plain_average(frame["y"], s["plain_average_days"]), scored(average), s),
            "engineer": usage.engineer(shown, s), "against_references": usage.against_references(shown, {ARIMA: scored(arima), AVERAGE: scored(average)}, s),
            "refits": compared}


def tables_of(out: Path, s: dict, loops: dict, replays: dict, average: pd.DataFrame, gaps, calendar: dict, refits: dict) -> dict:
    q, daily, metrics, monthly, served, logs = s["quantiles"], [], [], [], {}, []
    shown = average[q].set_axis(policy.RAW, axis=1).join(average[q].set_axis(policy.SERVED, axis=1))
    tables = {name: table for name, (table, _) in loops.items()}
    tables[AVERAGE] = shown.assign(model="ma7", model_version="", alert_open=False, y_true=average["y_true"].where(~average.index.isin(gaps)))
    for name, table in tables.items():
        view = views(table, q)
        served[name] = view["served"]
        raw = study.score(view["raw"], q)
        row = {"policy": name, **study.score(view["served"], q), "raw_pinball": raw["pinball"], "raw_coverage_80": raw["coverage_80"]}
        if name in loops:
            events = loops[name][1]
            logs.append(events.assign(policy=name))
            count = events.loc[events["decision"].notna(), "event"].map(EVENTS).value_counts()
            opened = table["alert_open"].astype(bool)
            # Manual work: every policy but A asks about these days, one by one, and the night runs again once; the person of A meets
            # them on their own list, and no night of A stopped. Two numbers, not added up (protocol, change 39).
            asked, once = events.loc[events["event"] == "value_confirmed", "date"], s["policies"][name] == "once"
            row |= {"confirmations": confirmations_of_a(s) if once else len(asked), "reruns_of_real_days": 0 if once else asked.nunique()}
            row |= {"alerts": int((opened & ~opened.shift(fill_value=False)).sum()), "alert_days": int(opened.sum()), **{column: int(count.get(e, 0)) for column, e in COUNTS.items()}, **cost(events), "abandoned_versions": events.attrs["abandoned_versions"]}
        metrics.append(row)
        daily.append(table.assign(policy=name, pinball=study.daily_loss(view["served"], q), raw_pinball=study.daily_loss(view["raw"], q), error=table["served_median"] - table["y_true"],
                                  covered=table["y_true"].between(table["served_lower"], table["served_upper"]).where(table["y_true"].notna()),
                                  above=(table["y_true"] > table["served_upper"]).where(table["y_true"].notna())))
        monthly += [{"policy": name, "month": str(m), **study.score(part, q)} for m, part in view["served"].groupby(view["served"].index.to_period("M"))]
    compared = pd.DataFrame([comparison(served, name, reference, s) for name, reference in s["comparisons"]])
    results = {"daily_scores": pd.concat(daily).reset_index().set_index("policy").reset_index(), "metrics": pd.DataFrame(metrics), "monthly": pd.DataFrame(monthly),
               "events": pd.concat(logs), "comparisons": compared, "recommendation": recommendation(compared, s),
               "interval_adjustment": interval_adjustment(out, s, loops, served, gaps),
               # What the replay decided, for the fault study to hold the stores against (`nights_log` there).
               "replay_events": pd.DataFrame([{"policy": name, "date": e["date"].date(), "event": e["event"], "candidate": e.get("candidate")} for name, (_, events, _) in replays.items() for e in events],
                                             columns=["policy", "date", "event", "candidate"]),
               "after_switches": pd.concat([after_switches(events, s, calendar, gaps).assign(policy=name) for name, (_, events, _) in replays.items()]),
               **secondary(out, s, loops, average, gaps, calendar, refits)}
    return results


def not_complete(found: pd.DataFrame, wanted: pd.DataFrame) -> str:
    """Is there exactly one row for every key of `wanted`, and none besides? What is wrong, or nothing."""
    keys = list(wanted)
    a, b = (Counter(t.reindex(columns=keys).astype(str).itertuples(index=False, name=None)) for t in (found, wanted))
    absent, extra = b - a, a - b
    return "" if not absent and not extra else f"{absent.total()} of {b.total()} missing, {extra.total()} there twice or unexpected, e.g. {next(iter(absent + extra))}"


def expected(**values) -> pd.DataFrame:
    """Every combination of the values, as text."""
    return pd.MultiIndex.from_product([[str(getattr(v, "date", lambda v=v: v)()) for v in vs] for vs in values.values()], names=list(values)).to_frame(index=False)


def unlike(out: Path, made: dict[str, str]) -> str:
    """Which tables on the disk are not, to the last byte, the text that was made from the evidence, or nothing. So no row,
    column, key or value can be lost, repeated or changed, whatever the table."""
    problems = []
    for name, text in made.items():
        path, wanted = out / f"{name}.csv", text.encode()
        if not path.is_file():
            problems.append(f"{path.name} is not there")
        elif (found := path.read_bytes()) != wanted:
            a, b = found.splitlines(True), wanted.splitlines(True)
            line = next((i for i, (x, y) in enumerate(zip(a, b), 1) if x != y), min(len(a), len(b)) + 1)
            problems.append(f"{path.name}: line {line} is not what the evidence gives ({len(a)} lines, expected {len(b)})")
    return "; ".join(problems)


def derived(out: Path, s: dict) -> dict[str, pd.DataFrame]:
    """Every table, from what the nights left (stores, logs) and the kept forecasts; writes no table. If the loop and the
    replay differ, only the table that says so."""
    loops = {name: loop_results(out / "runs" / name / "ops.yaml") for name in s["policies"]}
    replays, average, gaps, unusual, calendar, refits = independent(out, s)
    last = pd.Timestamp(s["end"])  # no night follows it, so its demand is read from the source
    for name, (table, _) in loops.items():
        if last not in gaps:
            table.loc[last, "y_true"] = average.at[last, "y_true"]
        check_scores(s, f"policy {name}", table["y_true"])
    check_scores(s, AVERAGE, average["y_true"].where(~average.index.isin(gaps)))
    found = pd.concat([differences(*loops[name], table, events, s["agreement_tolerance"], None if s["policies"][name] == "once" else unusual, held).assign(policy=name)
                       for name, (table, events, held) in replays.items()])
    return {"differences": found, **({} if len(found) else tables_of(out, s, loops, replays, average, gaps, calendar, refits))}


def as_text(tables: dict[str, pd.DataFrame]) -> dict[str, str]:
    return {name: table.to_csv(index=False) for name, table in tables.items()}


def incomplete_tables(out: Path, s: dict) -> str:
    """What is wrong with the tables of a sealed study, or nothing: they are all made again from its evidence and compared."""
    try:
        made = derived(out, s)
    except SystemExit as problem:  # the evidence itself is not whole
        return str(problem)
    return unlike(out, as_text(made)) or ("differences.csv: the loop and the replay differ" if len(made["differences"]) else "")


def run_study(out: Path, s: dict) -> dict:
    check_source(s)
    configs = {name: write_config(out / "runs" / name, name, s) for name in s["policies"]}
    for config in configs.values():
        run_policy(config, s)
    results = derived(out, s)
    texts, found = as_text(results), results["differences"]
    for name, text in texts.items():
        write(out / f"{name}.csv", text)
    if len(found):
        first = found.sort_values("date", kind="stable").iloc[0]
        raise SystemExit(f"The loop and the replay differ on {found['date'].nunique()} days. First: policy {first['policy']}, {first['date'].date()}, "
                         f"{first['what']}: loop {first['loop']}, replay {first['replay']}. No score was written; see {out / 'differences.csv'}")
    print(f"The loop and the replay agree on all {len(expected_days(s)[0])} days of {len(s['policies'])} policies", flush=True)
    refuse_incomplete(out, unlike(out, texts))
    finish(out, KIND, s["year"])
    return results


# --- refusals -------------------------------------------------------------------------------------------------------
def check_commit(plan: dict, year: int) -> str:
    if found := sorted(k for k, v in os.environ.items() if k.startswith(OVERRIDES) and OURS.get(k) != v):  # an empty one counts too: it would move the store
        raise SystemExit(f"Unset {', '.join(found)}: every policy has its own store and MLflow here")
    if dirty := "\n".join(filter(None, (study.git("status", "--porcelain", "--untracked-files=no"), study.git("ls-files", "--others", "--exclude-standard", "--", *CODE)))):
        raise SystemExit(f"Commit these before running, so every result names the code that made it:\n{dirty}")
    tag = plan["years"][year]["required_tag"]
    if tag and tag not in study.git("tag", "--points-at", "HEAD").splitlines():
        raise SystemExit(f"{year} may only run from the commit tagged {tag}")
    return study.git("rev-parse", "HEAD")


def claim(out: Path, what: dict) -> None:
    """One folder holds one study. A later session must come from the same commit, data and values."""
    path = out / "study.yaml"
    if not path.exists() and out.is_dir() and any(p.name not in ("study.yaml.part", LIBRARIES, f"{LIBRARIES}.part") for p in out.iterdir()):
        raise SystemExit(f"{out} is not empty and does not say which study made its content: use a new folder")
    if not path.exists():
        write(out / LIBRARIES, json.dumps(installed(), indent=1))
        write(path, yaml.safe_dump(what, sort_keys=False, allow_unicode=True))
    same_study(out, what)
    refuse_other_libraries(out)
    kept = json.loads((out / LIBRARIES).read_text(encoding="utf-8"))
    if (here := machine()) not in machines(kept):  # `machine` stays the first one
        write(out / LIBRARIES, json.dumps({**kept, "machines": [*machines(kept), here]}, indent=1))
    with open(out / SESSIONS, "a", encoding="utf-8") as log:  # not in study.yaml, which other studies have hashed
        log.write(datetime.now(UTC).isoformat(timespec="seconds") + "\n")


def same_study(out: Path, what: dict) -> None:
    if in_order(read(out / "study.yaml")) != in_order(what):
        raise SystemExit(f"{out} holds a study of another commit, data version or setting: use a new folder")


def machine() -> dict:
    """What the seconds depend on, and nothing that names the computer or its user."""
    try:
        said = subprocess.run(["lscpu"], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout
    except OSError:  # not on every system
        said = ""
    model = next((v.strip() for k, _, v in (line.partition(":") for line in said.splitlines()) if k.strip() == "Model name"), None)
    return {"cpu": model or platform.processor() or "unknown", "cores": os.cpu_count(), "architecture": platform.machine()}


def machines(kept: dict) -> list[dict]:
    """Every machine that a study ran on, from its libraries.json. A study that never moved has only `machine`."""
    return kept.get("machines") or [m for m in [kept.get("machine")] if m]


def packages() -> dict[str, str]:
    """Name as pip compares it -> version, or every version if there are several, whatever the order they are found in. What an
    interrupted installation left without a name cannot be imported and is left out."""
    found = {}
    for d in distributions():
        if d.metadata and (name := d.metadata["Name"]):
            found.setdefault(re.sub(r"[-_.]+", "-", name).lower(), set()).add(str(d.version))
    return {name: ", ".join(sorted(found[name])) for name in sorted(found)}


def installed() -> dict:
    """The versions of Python and of every library that is installed here, and the machine. Another machine is no reason to
    refuse (`refuse_other_libraries`); tools/engineer_table.py says so beside the seconds."""
    return {"machine": machine(), "python": platform.python_version(), "packages": packages()}


def refuse_other_libraries(out: Path) -> None:
    """The last digits of a table can depend on them, so another version would look like a changed table."""
    if not (out / LIBRARIES).is_file():
        raise SystemExit(f"{out} does not say with which library versions it was started, so it cannot be checked or gone on with")
    then, now = ({"python": v["python"], **v["packages"]} for v in (json.loads((out / LIBRARIES).read_text(encoding="utf-8")), installed()))
    if other := [f"{k} {then.get(k, 'not there')} then, {now.get(k, 'not there')} now" for k in sorted(then.keys() | now.keys()) if then.get(k) != now.get(k)]:
        raise SystemExit(f"{out} is used with other library versions than it was started with ({'; '.join(other)}): install those and start again. This says nothing about its results")


# --- what is finished -----------------------------------------------------------------------------------------------
KIND, SEAL, SESSIONS, LIBRARIES = "policy study", "seal.json", "sessions.log", "libraries.json"


def digests(folder: Path) -> dict[str, str]:
    """The SHA-256 of every file of a study, except the seal itself and the times of its sessions."""
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(folder.rglob("*"))
            if path.is_file() and (name := path.relative_to(folder).as_posix()) not in (SEAL, f"{SEAL}.part", SESSIONS)}


def seal_digest(folder: Path) -> str:
    return hashlib.sha256((folder / SEAL).read_bytes()).hexdigest()


def finished_line(out: Path) -> dict:
    """What the ledger keeps of a finished study. `policy_study`: of a fault study, the content it was made from."""
    sealed = json.loads((out / SEAL).read_text(encoding="utf-8"))
    return {"seal_sha256": seal_digest(out), "tables": {k: v for k, v in sealed.items() if "/" not in k and k.endswith(".csv")},
            "policy_study": read(out / "study.yaml").get("policy_study", {}).get("content_sha256")}


def refuse_incomplete(out: Path, problem: str) -> None:
    if problem:
        raise SystemExit(f"{out} is not a finished study: its tables are not complete ({problem})")


def finish(out: Path, kind: str, year: int) -> None:
    seal = json.dumps(digests(out), indent=1)
    if not locked(year):
        return write(out / SEAL, seal)
    with the_ledger() as (lines, add):
        if any(r["event"] == "finished" for r in since_begun(lines, out, kind, year)):
            raise SystemExit(f"The {kind} of {year} in {out} was finished before, and that is what counts: put its seal back. Nothing was sealed")
        write(out / SEAL, seal)
        add(event="finished", study=kind, year=year, folder=str(out), **finished_line(out))


def broken_seal(folder: Path) -> str:
    """What is no longer as it was when the study was finished."""
    if not (folder / SEAL).is_file():
        return f"there is no {SEAL}"
    then, now = json.loads((folder / SEAL).read_text(encoding="utf-8")), digests(folder)
    found = {"gone": then.keys() - now.keys(), "new": now.keys() - then.keys(), "changed": {k for k in then.keys() & now.keys() if then[k] != now[k]}}
    return "; ".join(f"{how}: {len(names)} files, e.g. {min(names)}" for how, names in found.items() if names)


def check_seal(folder: Path, year: int) -> None:
    """For whoever reads the tables of a finished study."""
    if problem := broken_seal(folder):
        raise SystemExit(f"{folder} is not a finished study, or not as it was when it finished ({problem})")
    if locked(year) and seal_digest(folder) not in {r["seal_sha256"] for r in ledger_lines() if r["event"] == "finished"}:
        raise SystemExit(f"{folder} is sealed, but the ledger does not know it: start that study again in its folder, which only records it")


def locked(year: int) -> bool:
    return bool(read(CONFIG)["years"][year]["required_tag"])


def ledger() -> Path:
    """Where the starts of a locked year are written: one file for every worktree, and outside every output folder."""
    return Path(study.git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "bloodcast-study-starts.jsonl"


def ledger_lines() -> list[dict]:
    """Every whole line. The last one is not whole when the machine stopped while it was written."""
    return [json.loads(line) for line in ledger().read_bytes().split(b"\n")[:-1]] if ledger().exists() else []


@contextlib.contextmanager
def the_ledger():
    """Its lines, and a function that adds one. Nobody else writes meanwhile."""
    with open(ledger(), "ab") as book:
        fcntl.flock(book, fcntl.LOCK_EX)
        book.truncate(ledger().read_bytes().rfind(b"\n") + 1)  # the start of a line that was never finished
        yield ledger_lines(), lambda **line: book.write(json.dumps({"time": datetime.now(UTC).isoformat(timespec="seconds"), **line}, ensure_ascii=False).encode() + b"\n")
        book.flush()
        os.fsync(book.fileno())


def note(out: Path, kind: str, year: int, event: str, **more) -> None:
    """For a year with a tag: what is finished by now. `part` is a policy with its last night, or a file with its hash."""
    if locked(year):
        with the_ledger() as (_, add):
            add(event=event, study=kind, year=year, folder=str(out), **more)


@contextlib.contextmanager
def held(out: Path):
    """The folder of a study belongs to one session from its start to its end. The lock is on the folder itself, so it leaves
    no file, and the system takes it back from a process that dies."""
    new = not out.exists()
    out.mkdir(parents=True, exist_ok=True)
    folder = os.open(out, os.O_RDONLY)
    try:
        try:
            fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"Another session works in {out}: wait until it has stopped. Nothing was run") from None
        yield
    finally:
        if new and not any(out.iterdir()):  # refused
            out.rmdir()
        os.close(folder)


def since_begun(lines: list[dict], out: Path, kind: str, year: int) -> list[dict]:
    """The lines about this folder from its last beginning on."""
    mine = [r for r in lines if (r["study"], r["year"], r["folder"]) == (kind, year, str(out))]
    begun = max((i for i, r in enumerate(mine) if r["event"] == "start" and not r["going_on"]), default=None)
    return [] if begun is None else mine[begun:]


def note_once(out: Path, kind: str, year: int, **what) -> None:
    """Progress that an earlier session made and had no time to note."""
    if locked(year) and not any(r["folder"] == str(out) and what.items() <= r.items() for r in ledger_lines()):
        note(out, kind, year, "progress", **what)


def lost_parts(out: Path, lines: list[dict]) -> str:
    """What the ledger says was finished in this folder since it was begun, and is not there any more or is older."""
    parts, found = {r["part"]: r for r in lines if r["event"] == "progress"}, []
    if any(r["event"] == "finished" for r in lines):
        found.append("the study was finished here, and its seal is gone")
    for part, r in parts.items():
        if "sha256" in r:
            path = out / part
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != r["sha256"]:
                found.append(f"{part} is gone or was changed")
            continue
        home = out / "runs" / part
        if gone := [name for name in ("ops.yaml", f"{part}.db", "mlflow.db", EVENINGS) if not (home / name).is_file()]:
            found.append(f"policy {part} was finished up to {r['last_night']}, and {', '.join(gone)} is gone")
        elif (last := store_state(home / "ops.yaml").get("last_run_day") or "") < r["last_night"]:
            found.append(f"policy {part} was finished up to {r['last_night']}, and its store ends on {last or 'no night'}")
    return "; ".join(found)


def start(out: Path, what: dict, kind: str, year: int, plan: dict, reason: str | None, incomplete=lambda: "") -> bool:
    """Claim the folder. True if its study is finished: then nothing is left to run, and nothing was written here. For a
    year with a tag, every start is added to the ledger, and a second folder for the same study needs a reason (protocol,
    changes 35 and 42). Going on in a folder of the ledger does not, if all that was finished in it is still there.
    `incomplete`: says what the tables of a sealed study lack, which a seal alone does not."""
    if (sealed := (out / SEAL).exists()):
        same_study(out, what)
        if problem := broken_seal(out):
            raise SystemExit(f"{out} is not as it was when its study finished ({problem}): put it back as it was. Nothing was run")
        refuse_other_libraries(out)
        refuse_incomplete(out, incomplete())
    if not plan["years"][year]["required_tag"]:
        return sealed or claim(out, what) or False
    with the_ledger() as (lines, add):
        mine = [r for r in lines if (r["study"], r["year"]) == (kind, year)]
        before = [r["folder"] for r in mine if r["event"] == "start"]
        here = since_begun(lines, out, kind, year)
        if sealed:
            if not any(r.get("seal_sha256") == seal_digest(out) for r in mine):
                if not here:
                    raise SystemExit(f"{out} is finished, but the ledger has no start of it: it was not made as a study of {year}")
                if any(r["event"] == "finished" for r in here):
                    raise SystemExit(f"{out} was finished before with another seal: put it back as it was. Nothing was registered")
                if problem := lost_parts(out, here):
                    raise SystemExit(f"{out} is sealed, but not with all that was made in it ({problem}): put that back. Nothing was registered")
                add(event="finished", study=kind, year=year, folder=str(out), **finished_line(out))  # stopped between the seal and this line
            return True
        going_on = bool(here) and (out / "study.yaml").exists()
        if going_on and (problem := lost_parts(out, here)):
            raise SystemExit(f"{out} lost a part of what was made in it ({problem}). Put that back and go on, or start in a new folder with --reason (protocol, changes 35 and 42)")
        if before and not going_on and not (reason or "").strip():
            raise SystemExit(f"The {kind} of {year} was started in {before[-1]}. Go on there. Another start needs --reason, and only for code that does not do "
                             f"what the protocol says or a machine that failed (protocol, change 35); the old results are kept")
        claim(out, what)
        add(event="start", study=kind, year=year, folder=str(out), going_on=going_on, reason=reason, **{k: v for k, v in what.items() if k == "commit" or k.startswith("data_")},
            **installed())
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    plan = read(CONFIG)
    ap.add_argument("--year", type=int, choices=list(plan["years"]), required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--reason", help="why a year with a tag is started again in another folder")
    args = ap.parse_args()
    commit, cfg, rules, out = check_commit(plan, args.year), read(study.CONFIG), read(THRESHOLDS), args.output.resolve()
    identity = {"commit": commit, **study.data_version()}
    s = resolve(args.year, plan, cfg, rules, identity)
    with held(out):
        if start(out, plain({**identity, "values": s}), KIND, args.year, plan, args.reason, lambda: incomplete_tables(out, s)):
            print(f"The {KIND} in {out} is finished. Nothing was run. Its results:")
        else:
            run_study(out, s)
    for name in ("comparisons", "recommendation"):
        print(pd.read_csv(out / f"{name}.csv").to_string(index=False))


if __name__ == "__main__":
    main()
