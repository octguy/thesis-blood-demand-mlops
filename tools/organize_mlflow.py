#!/usr/bin/env python3
"""Put order into the engineer's workbench MLflow (mlflow-dev), so that a newcomer knows where to look (docs/mlflow-plan.md, D22).

    .venv/bin/python tools/organize_mlflow.py --tracking-uri URI --mlflow-url PUBLIC_URL                       # only prints the plan
    .venv/bin/python tools/organize_mlflow.py ... --policy-study DIR --fault-study DIR [--fault-study DIR]     # also plans the imports
    .venv/bin/python tools/organize_mlflow.py ... --apply --backup-record FILE                                 # does it
    .venv/bin/python tools/organize_mlflow.py --tracking-uri URI --undo JOURNAL [--only EXPERIMENT] [--apply]  # takes it back

What it does, and nothing else:
1. Pages. The five current experiments keep their names and get a description and two saved views. New experiments: a start
   page, and one page per year for the results of the policy and fault studies. Names, texts and the list of old experiments
   are in configs/public/mlflow_pages.yaml. Every result in a text is read from the decision runs, held against
   reports/thesis_study/, or read from a study folder. A decision run that is missing, there twice or different stops the tool.
2. Archive. The old experiments of that list get a label and are soft-deleted, which can be undone. An experiment that
   nobody listed is reported and left alone.
3. Imports. A finished study folder becomes one run per policy, one per kind of fault and one with the tables and verdicts.
   MLflow shows the time of the import as the time of the run; tags give the real dates, the commit and the hashes.

Existing metrics, parameters, run names and times are never written. They are compared before and after. `gc` is never called.
It refuses the Production store. With --apply it needs FILE, the output of `sha256sum BACKUP.db > FILE`, and the backup must be
sound and hold exactly the experiments and runs of the store. Before its first change it writes a journal with every old
value (FILE + ".undo.json" unless --journal says otherwise).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Callable

os.environ.setdefault("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")  # the plan is the output, not a link per run

import mlflow
import yaml
from mlflow.entities import Metric, Param, ViewType

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "src")]

import track_zenodo
from bloodcast.tracking import _view_tags

PAGES = ROOT / "configs/public/mlflow_pages.yaml"
STUDIES = ROOT / "configs/public/policy_study.yaml"
RESULTS = ROOT / "reports/thesis_study"
NOTE, KIND = "mlflow.note.content", "mlflow.experimentKind"
PAGE, BY, KEY = "thesis.page", "thesis.organized_by", "thesis.import_key"
GENERATION, PURPOSE, REPLACED = "thesis.generation", "thesis.purpose", "thesis.replaced_by"
END = "<!-- thesis:organized -->"  # what stands below it in a description was there before this tool
LONGEST = {"experiment": 5000, "run": 8000, "model": 5000}  # MLflow refuses longer tags
SEAL, SESSIONS = "seal.json", "sessions.log"
UNFINISHED = {"incomplete", "chưa đủ"}
POLICY_TABLES = ("metrics", "comparisons", "monthly", "daily_scores", "events", "after_switches", "differences", "replay_events")
FAULT_TABLES = ("summary", "criteria", "cases", "faults", "outages", "nights", "restored", "false_stops", "wrong_days")
NEW_FAULT_TABLES = ("verdicts", "script_time")  # studies that were made before the seal do not have them
DECISIONS, TRIALS = "Chỉ quyết định", "Mọi lượt thử, sai số thấp trước"
BY_NAME, BY_TIME = "tags.`mlflow.runName`", "attributes.`start_time`"
NUMBER = r"(-?\d+(?:\.\d+)?)"


def read(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def stop(why: str):
    raise SystemExit(f"Refused: {why}")


def vn(number, digits: int | None = None) -> str:
    """A number as Vietnamese text. Text is kept as it is written in the source; a float is rounded."""
    text = number if isinstance(number, str) else str(number) if digits is None else f"{number:.{digits}f}"
    return text.replace(".", ",").replace("-", "−")


def capital(text: str) -> str:
    """Only the first letter: str.capitalize would make 'B' and 'C' small."""
    return text[:1].upper() + text[1:]


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# --- the store ------------------------------------------------------------------------------------------------------
class Store:
    def __init__(self, uri: str):
        self.uri, self.client = uri, mlflow.MlflowClient(tracking_uri=uri, registry_uri=uri)
        self.refresh()

    def refresh(self) -> None:
        self.experiments, token = {}, None
        while True:
            page = self.client.search_experiments(view_type=ViewType.ALL, max_results=1000, page_token=token)
            self.experiments |= {e.name: e for e in page}
            if not (token := page.token):
                break

    def runs(self, ids: list[str], view=ViewType.ALL, where: str = "") -> list:
        found, token = [], None
        while ids:
            page = self.client.search_runs(ids, where, view, 1000, page_token=token)
            found += page
            if not (token := page.token):
                break
        return found

    def active(self, name: str):
        e = self.experiments.get(name)
        return e if e and e.lifecycle_stage == "active" else None

    def all_runs(self) -> list:
        return self.runs([e.experiment_id for e in self.experiments.values()])


def evidence(runs: list) -> dict[str, str]:
    """What must never change, for every run: name, times, status, metrics and parameters."""
    return {r.info.run_id: hashlib.sha256(json.dumps([
        r.info.experiment_id, r.info.run_name, r.info.start_time, r.info.end_time, r.info.status,
        sorted((k, repr(v)) for k, v in r.data.metrics.items()), sorted(r.data.params.items()),
    ]).encode()).hexdigest() for r in runs}


def check_backup(record: Path, store: Store, runs: list) -> dict:
    """The backup named in `record` must be whole and hold what the store holds now."""
    if not record.is_file():
        stop(f"{record} does not exist. Make a backup, then `sha256sum BACKUP.db > {record}`")
    parts = record.read_text(encoding="utf-8").strip().split(maxsplit=1)
    if len(parts) != 2 or not re.fullmatch(r"[0-9a-f]{64}", parts[0]) or "\n" in parts[1]:
        stop(f"{record} is not one line of sha256sum: '<sha256>  <path of the backup>'")
    path = (record.resolve().parent / parts[1].lstrip("*")).resolve()
    if not path.is_file():
        stop(f"the backup {path} does not exist")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != parts[0]:
            stop(f"the backup {path} does not match its SHA-256 in {record}")
    if store.uri.startswith("sqlite:///") and path == Path(store.uri.removeprefix("sqlite:///")).resolve():
        stop("the backup is the store itself")
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            sound = db.execute("PRAGMA integrity_check").fetchone()[0]
            kept = {(str(i), name, stage) for i, name, stage in db.execute("SELECT experiment_id, name, lifecycle_stage FROM experiments")}
            kept_runs = set(db.execute("SELECT run_uuid, lifecycle_stage FROM runs"))
    except sqlite3.DatabaseError as error:
        stop(f"the backup {path} is not a sound SQLite database ({error})")
    if sound != "ok":
        stop(f"the backup {path} is not a sound SQLite database ({sound})")
    if kept != {(e.experiment_id, e.name, e.lifecycle_stage) for e in store.experiments.values()}:
        stop(f"the backup {path} does not hold the same experiments as the store. Make a new one")
    if kept_runs != {(r.info.run_id, r.info.lifecycle_stage) for r in runs}:
        stop(f"the backup {path} does not hold the same runs as the store. Make a new one")
    return {"file": str(path), "sha256": parts[0]}


# --- the answers, from the decision runs ----------------------------------------------------------------------------
class Decisions:
    def __init__(self, store: Store, pages: dict):
        self.pages, self.found = pages, {}
        for key in ("predictors", "models", "cadence", "thresholds", "basis"):
            name = pages[key]["name"]
            if not (e := store.active(name)):
                stop(f"the current experiment {name} is not in the store, or not active")
            self.found[key] = store.runs([e.experiment_id], ViewType.ACTIVE_ONLY, "tags.kind = 'decision' and attributes.status = 'FINISHED'")
        self.alert_trials = store.runs([store.active(pages["thresholds"]["name"]).experiment_id], ViewType.ACTIVE_ONLY, "tags.kind = 'trial' and attributes.status = 'FINISHED'")

    def one(self, page: str, name: str):
        """The only decision run of that name."""
        found = [r for r in self.found[page] if r.info.run_name == name]
        if len(found) != 1:
            stop(f"{self.pages[page]['name']} has {len(found)} finished decision runs named {name!r}, and there must be one")
        return found[0]

    def basis(self) -> dict:
        """Of every comparison its newest decision: a comparison that was made again replaces the older one."""
        newest = {}
        for r in sorted((r for r in self.found["basis"] if "verdict" in r.data.tags), key=lambda r: r.info.start_time):
            test = r.data.tags["test"]
            if test in newest and newest[test].info.start_time == r.info.start_time:
                stop(f"two decisions about {test!r} have the same time")
            newest[test] = r
        return newest


def said(run, pattern: str) -> tuple[str, ...]:
    """The numbers in the answer of a decision run. An answer that says something else stops the tool."""
    if not (found := re.search(pattern, run.data.tags.get(NOTE, ""))):
        stop(f"the answer of the decision run {run.info.run_name!r} ({run.info.run_id}) is not worded as expected; the texts in {PAGES.name} may no longer be true")
    return found.groups()


def agree(what: str, in_store, in_files) -> str:
    if str(in_store) != str(in_files):
        stop(f"{what} is {in_store} in the decision run and {in_files} in {RESULTS.relative_to(ROOT) if RESULTS.is_relative_to(ROOT) else RESULTS}")
    return str(in_store)


def answers(d: Decisions, words: dict) -> tuple[dict, dict]:
    """Every value the texts use, and the run that each link opens."""
    predictors, models, cadence, thresholds = (read(RESULTS / f"{i}_selected_{n}.yaml") for i, n in enumerate(("predictors", "models", "cadence", "thresholds"), 1))
    verdicts, extra = (read(RESULTS / "basis" / n) for n in ("verdicts.yaml", "extra_verdicts.yaml"))
    chosen, basis = (lambda run: run.data.params.get("chosen")), d.basis()
    runs = {"predictors": d.one("predictors", "selected predictors, all models"), "models": d.one("models", "starting model and pool"), "cadence": d.one("cadence", "cadence decision"),
            **{n.split("-")[1]: d.one("thresholds", f"{n} decision") for n in ("1-alert", "2-shadow", "3-margin", "4-gate", "5-calibration", "6-recheck")}}
    limits = {k: v["chosen"] if isinstance(v, dict) else v for k, v in thresholds["thresholds"].items()}
    a = {"start_model": agree("the starting model", chosen(runs["models"]), models["starting_model"]),
         "cadence": agree("the cadence", chosen(runs["cadence"]), cadence["chosen_cadence_days"]),
         "alert": agree("the alert level", chosen(runs["alert"]), limits["alert_level"]),
         "shadow": agree("the shadow length", chosen(runs["shadow"]), limits["shadow_days"]),
         "margin": agree("the margin", chosen(runs["margin"]), limits["minimum_margin_percent"]),
         "calibration": agree("the calibration window", chosen(runs["calibration"]), limits["calibration_window_days"])}
    agree("the gate", chosen(runs["gate"]), limits["gate"])
    for name, file in (("the starting model of the cadence", cadence), ("the starting model of the thresholds", thresholds)):
        if "starting_model" in file:
            agree(name, a["start_model"], file["starting_model"])
    for key, test, value in (("monitor", "monitor_days", limits["monitor_days"]), ("recheck", "recheck_days", limits["recheck_days"]), ("interval", "interval_percent", None), ("extreme", "extreme_value_ratio", None)):
        if test not in basis:
            stop(f"{d.pages['basis']['name']} has no decision about {test}")
        known = verdicts["values"][test]
        agree(f"the verdict about {test}", basis[test].data.tags["verdict"], known["verdict"])
        a[key] = agree(test, chosen(basis[test]), known["chosen"])
        if value is not None:
            agree(test, a[key], value)
    runs["basis"] = basis["extreme_value_ratio"]

    groups = json.loads(chosen(runs["predictors"]))
    if {m: v["added"] for m, v in predictors["models"].items()} != groups:
        stop("the predictors of the decision run are not those of 1_selected_predictors.yaml")
    named = lambda model: ", ".join(words["groups"][g] for g in groups[model])
    a |= {"start_model_name": words["models"][a["start_model"]], "start_groups": named(a["start_model"]), "group_rows": "\n".join(f"| {words['models'][m]} | {named(m)} |" for m in groups)}

    pinball, tied = said(runs["models"], rf"lowest pinball on 2018, {NUMBER}\. Not told apart from it: (.+?)\. Every model stays in the pool")
    tied = tied.split(", ")
    a |= {"start_pinball": vn(pinball), "tied_count": len(tied), "tied_names": ", ".join(words["models"][m] for m in tied), "pool_count": len(models["pool"])}
    values = said(runs["cadence"], rf"\({NUMBER}, (\d+) fits\)\..*It is not told apart from no retraining \({NUMBER}\): pinball lower by {NUMBER} \(.*?95% CI {NUMBER} to {NUMBER}")
    a |= dict(zip(("cadence_pinball", "cadence_fits", "no_retrain_pinball", "cadence_gain", "cadence_low", "cadence_high"), map(vn, values)))
    a |= dict(zip(("alert_gain", "alert_low", "alert_high"), map(vn, said(runs["alert"], rf"clearly better than no alert \(saves {NUMBER}, 95% CI {NUMBER} to {NUMBER}\)"))))
    a |= dict(zip(("shadow_gain", "shadow_low", "shadow_high"), map(vn, said(runs["shadow"], rf"clearly better than no shadow \(lowers the share by {NUMBER}, 95% CI {NUMBER} to {NUMBER}\)"))))
    said(runs["margin"], rf"(No margin above {re.escape(a['margin'])}% is clearly better)")
    said(runs["gate"], r"(The 5% tolerance is dropped)")
    a |= dict(zip(("coverage_with", "coverage_without"), map(vn, said(runs["calibration"], rf"brings coverage closer to {a['interval']}%: coverage {NUMBER} with it and {NUMBER} without"))))
    said(runs["recheck"], r"(The choice of test 1 stands)")
    a["recheck_alert"] = agree("the alert level after the recheck", chosen(runs["recheck"]), a["alert"])

    settings = {"alert_level": a["alert"], "shadow_days": a["shadow"], "margin_percent": a["margin"], "recheck_days": a["recheck"], "monitor_days": a["monitor"], "calibration_days": a["calibration"]}
    with_alert = {r.data.params["starting_model"]: r for r in d.alert_trials if "starting_model" in r.data.params and re.search(rf"level {a['alert']}, shadow {a['shadow']}, margin {a['margin']}%, recheck {a['recheck']}$", r.info.run_name)
                  and all(r.data.params.get(k, v) == v for k, v in settings.items())}
    without = [r for r in d.alert_trials if r.info.run_name == f"{a['start_model']} · no alert"]
    if set(with_alert) != set(models["pool"]) or len(without) != 1:
        stop("the trials of the chosen thresholds are not there for every starting model")
    mine = with_alert[a["start_model"]].data.metrics
    if mine["switches"] or not math.isclose(mine["pinball"], without[0].data.metrics["pinball"], abs_tol=1e-8):
        stop("the alert changes the result of the starting model, and the texts say that it does not")
    a |= {"switches": round(sum(r.data.metrics["switches"] for r in with_alert.values())), "starts": len(with_alert), "start_switches": round(mine["switches"]),
          "start_with_alert": vn(mine["pinball"], 4), "start_without_alert": vn(without[0].data.metrics["pinball"], 4)}

    counts = {}
    for r in basis.values():
        counts[r.data.tags["verdict"]] = counts.get(r.data.tags["verdict"], 0) + 1
    a |= {"basis_total": len(basis), "kept_count": counts.get("kept", 0), "changed_count": counts.get("changed", 0), "chance": re.match(r"(\d+) comparisons", extra["chance"]).group(1),
          "verdict_rows": "\n".join(f"| {capital(words['verdicts'][v])} | {n} |" for v, n in sorted(counts.items(), key=lambda x: -x[1]))}
    return a, runs


# --- the study folders ----------------------------------------------------------------------------------------------
@dataclass
class Study:
    folder: Path
    kind: str  # policy or fault
    known: dict
    year: int
    content: str  # one hash for every file but the seal and the times of the sessions
    seal: str | None
    tags: dict = field(default_factory=dict)

    def table(self, name: str) -> list[dict[str, str]]:
        return rows(self.folder / f"{name}.csv")


def digests(folder: Path) -> dict[str, str]:
    """As in tools/run_policy_study.py: the seal does not cover itself and the times of the sessions."""
    return {name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file() and (name := p.relative_to(folder).as_posix()) not in (SEAL, SESSIONS)}


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout.strip()


def tags_of(commit: str) -> list[str]:
    try:
        return git("tag", "--points-at", commit).splitlines()
    except subprocess.CalledProcessError:
        return []


def in_ledger(seal: str) -> bool:
    """Whether the ledger of the locked year knows this seal (tools/run_policy_study.py writes it when a study finishes)."""
    book = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "bloodcast-study-starts.jsonl"
    lines = book.read_bytes().split(b"\n")[:-1] if book.is_file() else []
    return any(r.get("event") == "finished" and r.get("seal_sha256") == seal for r in map(json.loads, lines))


def load_study(folder: Path, kind: str, unsealed: bool) -> Study:
    """A finished folder, as it was when it finished. Anything else is refused."""
    folder = folder.resolve()
    no = lambda why: stop(f"{folder} is not a finished {kind} study, or was changed: {why}")
    needed = [f"{t}.csv" for t in (POLICY_TABLES if kind == "policy" else FAULT_TABLES)] + ["study.yaml"]
    if missing := [n for n in needed if not (folder / n).is_file()]:
        no(f"{', '.join(missing)} missing")
    if (folder / "work").exists():
        no("work/ is still there")
    known, now, seal = read(folder / "study.yaml"), digests(folder), None
    values = known["values"]
    year = int(values.get("year") or str(values["start"])[:4])
    if (kind == "fault") != ("policy_study" in known):
        no(f"study.yaml is not one of a {kind} study")
    if (folder / SEAL).is_file():
        then = json.loads((folder / SEAL).read_text(encoding="utf-8"))
        if wrong := sorted({*then.items()} ^ {*now.items()}):
            no(f"{len({n for n, _ in wrong})} files differ from {SEAL}, e.g. {wrong[0][0]}")
        seal = hashlib.sha256((folder / SEAL).read_bytes()).hexdigest()
    plan = read(STUDIES)["years"].get(year)
    if plan is None:
        no(f"{year} is not a year of {STUDIES.name}")
    tag = plan["required_tag"]
    if seal is None and (tag or not unsealed):
        no(f"there is no {SEAL}" + ("" if tag else " (a study from before the seal needs --allow-unsealed)"))
    if tag and (tag not in tags_of(known["commit"]) or not in_ledger(seal)):
        no(f"{year} counts only from the commit tagged {tag} and with its seal in the ledger of the studies")
    if seal and kind == "fault" and (missing := [n for n in NEW_FAULT_TABLES if f"{n}.csv" not in now]):
        no(f"{', '.join(missing)} missing")

    s = Study(folder, kind, known, year, hashlib.sha256(json.dumps(now).encode()).hexdigest(), seal)
    policies = list(values["policies"])
    months = (int(str(values["end"])[:4]) - int(str(values["start"])[:4])) * 12 + int(str(values["end"])[5:7]) - int(str(values["start"])[5:7]) + 1
    if kind == "policy":
        metrics, daily = s.table("metrics"), s.table("daily_scores")
        names = [r["policy"] for r in metrics]
        days = (date.fromisoformat(str(values["end"])) - date.fromisoformat(str(values["start"]))).days + 1
        if s.table("differences"):
            no("its two ways of computing do not agree (differences.csv)")
        if len(set(names)) != len(names) or set(policies) - set(names) or len(names) != len(policies) + 1:
            no("metrics.csv does not have one row for every policy and one for the average")
        if any(int(float(r["days"])) != values["calendar"]["scored_days"] for r in metrics) or any(sum(r["policy"] == n for r in daily) != days for n in names):
            no("days are missing")
        if any(sum(r["policy"] == n for r in s.table("monthly")) != months for n in names) or [[r["policy"], r["against"]] for r in s.table("comparisons")] != [list(c) for c in values["comparisons"]]:
            no("a table lacks rows")
    else:
        cases, criteria = s.table("cases"), s.table("criteria")
        if any(r["result"] in UNFINISHED for r in criteria) or any(r["verdict"] in UNFINISHED for r in (s.table("verdicts") if "verdicts.csv" in now else [])):
            no("its own table says that evidence is missing")
        for policy in policies:
            for fault in known["faults"]:
                if sum((r["policy"], r["fault"]) == (policy, fault) and (r["check"] == main_check(s, policy) or bool(r.get("not_injected"))) for r in cases) != months:  # a fault that the day cannot have is a row too
                    no(f"policy {policy} does not have {months} cases of {fault!r}")
    sessions = [str(x) for x in known.get("sessions") or ((folder / SESSIONS).read_text().split() if (folder / SESSIONS).is_file() else [])]
    s.tags = {"imported": "true", "import_note": "copied from a finished study folder; the time of this run is the time of the import", "study_year": str(year), "study_folder": str(folder),
              "study_commit": known["commit"], "study_git_tag": tag or "none; only a locked year needs one", "study_folder_sha256": s.content, "study_seal": f"verified, sha256 {seal}" if seal else "none; the study was made before folders were sealed",
              "study_started": sessions[0] if sessions else "not recorded in the folder", **({"study_sessions": ", ".join(sessions)} if len(sessions) > 1 else {}),
              "data_sha256": known["data_sha256"], "data_dvc_md5": known["data_dvc_md5"]}
    if kind == "fault":
        s.tags |= {"fault_day": known["day_of_the_month"], "policy_study_commit": known["policy_study"]["commit"], "policy_study_sha256": known["policy_study"]["content_sha256"]}
    return s


def main_check(s: Study, policy: str) -> str:
    """A is looked at once a week, B and C tell the person themselves (docs/giao-thuc-2019-v2.md, section 4)."""
    return "weekly" if s.known["values"]["policies"][policy] == "once" else "system"


def made_from(s: Study, policy: Study) -> bool:
    """Whether the fault study was made from this policy study. Before the seal, the hash was computed in another way."""
    if s.known["policy_study"]["content_sha256"] == policy.content:
        return True
    old = hashlib.sha256()
    for p in sorted(p for p in policy.folder.rglob("*") if p.is_file()):
        old.update(str(p.relative_to(policy.folder)).encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return s.known["policy_study"]["content_sha256"] == old.hexdigest()


# --- the runs this tool makes ---------------------------------------------------------------------------------------
@dataclass
class Wanted:
    page: str
    key: str
    name: str
    note: str
    tags: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)
    files: list = field(default_factory=list)


def split_row(row: dict, skip: set, prefix: str = "") -> tuple[dict, dict]:
    """The numbers of a table row as metrics, everything else that is not empty as parameters."""
    metrics, params = {}, {}
    for k, v in row.items():
        if k in skip or v in ("", None):
            continue
        try:
            number = float(v)
        except ValueError:
            number = math.nan
        if math.isfinite(number):
            metrics[prefix + k] = number
        else:
            params[prefix + k] = v
    return metrics, params


def settings_of(s: Study) -> dict:
    return {k: str(v) for k, v in s.known["values"].items() if isinstance(v, (int, float, str)) and k != "holidays_file"}


def tables_of(s: Study) -> list[Path]:
    return [*sorted(s.folder.glob("*.csv")), *(p for n in ("study.yaml", SEAL, SESSIONS) if (p := s.folder / n).is_file())]


def markdown(head: list[str], body: list[list]) -> str:
    return "\n".join("| " + " | ".join(map(str, r)) + " |" for r in (head, ["---"] * len(head), *body))


def airy(text: str) -> str:
    """MLflow draws tables without any space between the columns, so every cell gets two hard spaces."""
    line = lambda row: re.sub(r"(?<![\u00a0|]) \|", "\u00a0\u00a0 |", row) if row.startswith("| ") and not set(row) <= set("|- ") else row
    return "\n".join(map(line, text.split("\n")))


def policy_runs(s: Study, page: str, words: dict) -> list[Wanted]:
    metrics, compared = s.table("metrics"), s.table("comparisons")
    kinds, short = s.known["values"]["policies"], s.content[:12]
    what = {n: f"Chính sách {n}: {words['policies'][k]}" for n, k in kinds.items()}
    average = next(r["policy"] for r in metrics if r["policy"] not in kinds)
    what[average] = "Mốc so: trung bình 7 ngày"
    better = [r for r in compared if kinds[r["against"]] == "once" and r["verdict"] == "clearly better"]
    others = [r["policy"] for r in compared if kinds[r["against"]] == "once"]
    basis = next(n for n, k in kinds.items() if k == "once")
    answer = (f"{' và '.join(r['policy'] for r in better)} chính xác hơn {basis} rõ ràng" if better else f"chưa thấy {' hoặc '.join(sorted(others))} dự báo chính xác hơn {basis}")
    note = "\n\n".join((
        f"Độ chính xác năm {s.year}: **{answer}**. Sai số là pinball, thấp hơn là tốt hơn.",
        markdown(["Cách làm", "Sai số", f"Độ phủ (mục tiêu {round(100 * (s.known['values']['quantiles'][-1] - s.known['values']['quantiles'][0]))}%)", "Lần huấn luyện trong năm", "Lần thay mô hình"],
                 [[what[r["policy"]], vn(float(r["pinball"]), 4), f"{vn(100 * float(r['coverage_80']), 1)}%", *(f"{float(r[k]):.0f}" if r[k] else "không có" for k in ("fits_in_the_year", "switches"))] for r in metrics]),
        markdown(["So", "Sai số giảm (âm là tăng)", "Khoảng tin cậy 95%", "Kết luận"],
                 [[f"{r['policy']} với {r['against']}", vn(float(r["gain"]), 4), f"{vn(float(r['gain_low']), 4)} đến {vn(float(r['gain_high']), 4)}", words["comparison_verdicts"][r["verdict"]]] for r in compared])))
    numbers, verdicts = {}, {}
    for r in compared:
        got = split_row(r, {"policy", "against", "verdict"}, f"{r['policy']} vs {r['against']}/")[0]
        numbers, verdicts = numbers | got, verdicts | {f"verdict {r['policy']} vs {r['against']}": r["verdict"]}
    main = Wanted(page, f"policy/{short}/comparison", f"1 · So sánh {', '.join(kinds)} năm {s.year}", note, {**s.tags, **verdicts, "kind": "comparison", "section": f"1 {s.year}", "answer": answer}, settings_of(s), numbers, tables_of(s))
    runs = [main]
    for i, r in enumerate(metrics, 2):
        numbers, texts = split_row(r, {"policy"})
        runs.append(Wanted(page, f"policy/{short}/{r['policy']}", f"{i} · {what[r['policy']]}", f"Sai số {vn(float(r['pinball']), 4)}, độ phủ {vn(100 * float(r['coverage_80']), 1)}%. {what[r['policy']]}. Số liệu chép nguyên từ `metrics.csv`; các bảng nằm ở lượt \"{main.name}\".", {**s.tags, "kind": "policy", "policy": r["policy"]}, settings_of(s) | texts, numbers))
    return runs


def fault_runs(s: Study, page: str, words: dict, policy: Study | None) -> list[Wanted]:
    summary, criteria = s.table("summary"), s.table("criteria")
    policies, short = list(s.known["values"]["policies"]), s.content[:12]
    day, first = s.known["fault_day_of_month"], str(s.known["day_of_the_month"]).startswith("main")
    order, extra = (3, "") if first else (4, f", ngày {day}")
    verdicts = s.table("verdicts") if (s.folder / "verdicts.csv").is_file() else []
    main = {(r["policy"], r["fault"]): r for r in summary if r["check"] == main_check(s, r["policy"])}

    def cell(policy_, fault):
        if not (r := main.get((policy_, fault))):
            return "không đưa lỗi vào được"
        bad = int(float(r["wrong_days"])) + int(float(r["missing_days"]))
        return f"{bad} ngày; {int(float(r['recovered']))}/{int(float(r['injected']))}"

    judged = [r for r in criteria if r["result"] in ("passed", "failed") and r["policy"] != "all"]  # "all" is the row about the whole table
    failed = [r for r in judged if r["result"] == "failed"]
    parts = [f"Khi đưa lỗi vào **ngày {day}** mỗi tháng năm {s.year}{'' if first else ' (kết quả phụ, để xem ngày đưa lỗi có quan trọng không)'}. Mỗi ô: số ngày dự báo sai hoặc thiếu trong cả năm; số lần khôi phục trên số lần đưa lỗi. A được người kiểm tra mỗi tuần, B và C tự báo.",
             markdown(["Lỗi", *policies], [[capital(words["faults"][f]), *(cell(p, f) for p in policies)] for f in s.known["faults"]])]
    bad_days = lambda p, f: sum(int(float(main[p, f][k])) for k in ("wrong_days", "missing_days")) if (p, f) in main else 0
    base = next(p for p in policies if main_check(s, p) == "weekly")
    if worse := [f"{p} ở lỗi {words['faults'][f]}" for f in s.known["faults"] for p in policies if (base, f) in main and bad_days(p, f) > bad_days(base, f)]:
        parts.append(f"**Có nhiều ngày sai hơn {base}:** {'; '.join(worse)}.")
    if verdicts:
        mine = [r for r in verdicts if r["verdict"]]
        names = list(dict.fromkeys(r["policy"] for r in mine))
        parts.append(markdown(["Kết luận so với A", *names], [[capital(words["faults"][f]), *(next((r["verdict"] for r in mine if (r["policy"], r["fault"]) == (p, f)), "") for p in names)] for f in s.known["faults"]]))
    else:
        parts.append("Thư mục này thuộc định dạng cũ, chưa có bảng kết luận theo từng loại lỗi (`verdicts.csv`).")
    parts.append(f"Tiêu chí có mức đạt: {len(judged) - len(failed)}/{len(judged)} dòng đạt" + (f"; **không đạt:** {'; '.join(sorted({r['goal'] + ' (' + r['policy'] + ')' for r in failed}))}." if failed else "."))
    if policy and not made_from(s, policy):
        parts.append(f"**Chú ý:** phần lỗi được làm từ một lần chạy chính sách khác (commit `{s.known['policy_study']['commit'][:7]}`), không phải lần ở mục trên (commit `{policy.known['commit'][:7]}`).")
    comparison = f"{'6' if first else '8'} · Kết luận phần lỗi năm {s.year}{extra}"
    tags = {**s.tags, "matches_policy_study": "not checked" if policy is None else "yes" if made_from(s, policy) else "no"}
    numbers = {f"{r['policy']}/{r['goal']}/{k}": float(r[k]) for r in criteria for k in ("hits", "of") if r[k]}
    results = {f"{r['goal']}/{r['policy']}": r["result"] for r in criteria}
    # MLflow allows only some signs in the name of a metric
    clean = lambda d: {re.sub(r"[^\w./: -]", "", k): v for k, v in d.items()}
    runs = [Wanted(page, f"fault/{short}/comparison", comparison, "\n\n".join(parts), {**tags, "kind": "comparison", "section": f"{order} {day:02d}"}, settings_of(s) | {"fault_day_of_month": str(day)} | clean({k: v for k, v in results.items() if v != "report"}), clean(numbers), tables_of(s))]
    for fault in s.known["faults"]:
        numbers, texts = {}, {}
        for r in summary:
            if r["fault"] == fault:
                got = split_row(r, {"policy", "check", "fault", "day_of_the_month"}, f"{r['policy']} {r['check']}/")
                numbers, texts = numbers | got[0], texts | got[1]
        judged_ = {f"verdict {r['policy']} vs A": r["verdict"] for r in verdicts if r["fault"] == fault and r["verdict"]}
        first_line = "Số ngày sai hoặc thiếu: " + ", ".join(f"{p} {bad_days(p, fault)}" if (p, fault) in main else f"{p} không thử được" for p in policies)
        table = markdown(["Chính sách", "Kết quả"], [[p, cell(p, fault)] for p in policies])
        runs.append(Wanted(page, f"fault/{short}/{fault}", f"{'7' if first else '9'} · Lỗi {words['faults'][fault]}{extra}", f"{first_line}.\n\n{table}\n\nMỗi ô: số ngày sai hoặc thiếu; số lần khôi phục trên số lần đưa lỗi. Số liệu chép nguyên từ `summary.csv`; các bảng nằm ở lượt \"{comparison}\".", {**tags, **judged_, "kind": "fault", "fault": fault}, settings_of(s) | texts, numbers))
    return runs


# --- the plan -------------------------------------------------------------------------------------------------------
@dataclass
class Step:
    text: str
    entry: dict  # for the journal: what is changed, with its old value
    do: Callable[["Plan"], None]


class Plan:
    """Compares the store with what is wanted. Every phase reads the store again, so that a second run finds nothing to do."""

    def __init__(self, store: Store, url: str, policy: list[Study], faults: list[Study]):
        self.store, self.url, self.config = store, url.rstrip("/"), read(PAGES)
        self.pages, self.journal = self.config["pages"], None
        self.answers, self.chosen = answers(Decisions(store, self.pages), self.config)
        self.archive = {n: (g, purpose) for g, names in self.config["archive"].items() for n, purpose in names.items()}
        self.imports, self.warnings = [], []
        for s in policy:
            self.imports += policy_runs(s, self.page_of(s), self.config)
        for s in faults:
            same = next((p for p in policy if p.year == s.year), None)
            self.imports += fault_runs(s, self.page_of(s), self.config, same)
            if same and not made_from(s, same):
                self.warnings.append(f"{s.folder} was made from another policy study than {same.folder}. The page and a tag will say so")
        known = {p["name"] for p in self.pages.values()} | set(self.archive)
        self.unknown = [e.name for e in store.experiments.values() if e.lifecycle_stage == "active" and e.name not in known]
        for p in self.pages.values():
            if p["name"].startswith("thesis-"):
                continue
            if (e := store.experiments.get(p["name"])) and PAGE not in e.tags:
                stop(f"an experiment named {p['name']!r} exists and was not made by this tool")

    def page_of(self, s: Study) -> str:
        return f"results_{s.year}"

    # links
    def id_of(self, page: str) -> str:
        e = self.store.active(self.pages[page]["name"])
        return e.experiment_id if e else "NEW"

    def view(self, page: str, key: str) -> str:
        return f"{self.url}/#/experiments/{self.id_of(page)}/runs?viewStateShareKey={key}&workflowType=machine_learning"

    def run_link(self, experiment: str, run: str) -> str:
        return f"{self.url}/#/experiments/{experiment}/runs/{run}?workflowType=machine_learning"

    # phase 1
    def make_pages(self) -> list[Step]:
        steps = []
        for page, p in self.pages.items():
            e = self.store.experiments.get(p["name"])
            if (e and e.lifecycle_stage == "active") or p["name"].startswith("thesis-") or (page.startswith("results_") and not any(w.page == page for w in self.imports) and e is None):
                continue
            if e:  # taken back by an earlier undo
                if page.startswith("results_") and not any(w.page == page for w in self.imports):
                    continue
                steps.append(Step(f"open the page {p['name']!r} again", {"kind": "reopen", "id": e.experiment_id, "name": p["name"]}, lambda plan, i=e.experiment_id: plan.store.client.restore_experiment(i)))
            else:
                steps.append(Step(f"create the page {p['name']!r}", {"kind": "create", "name": p["name"]},
                                  lambda plan, n=p["name"], k=page: plan.store.client.create_experiment(n, tags={PAGE: k, BY: plan.journal.id, KIND: "custom_model_development"})))
        return steps

    # phase 2
    def guides(self) -> list[Wanted]:
        lines = []
        for g, names in self.config["archive"].items():
            info = self.config["generations"][g]
            body = [f"- [{n}]({self.url}/#/experiments/{e.experiment_id}/runs?workflowType=machine_learning&lifecycleFilter=Deleted): {why}" for n, why in names.items() if (e := self.store.experiments.get(n))]
            lines += [f"**{info['label']}.** Thay bằng: {info['replaced_by']}.", "\n".join(body)]
        archive = "\n\n".join(("Các thí nghiệm này đã được cất, không bị xóa. Đường dẫn mở thẳng từng thí nghiệm; các lượt chạy hiện ra khi State là Deleted. Không dùng số của chúng cho thiết kế hiện tại. Cách khôi phục: `docs/mlflow-huong-dan.md`.", *lines))
        return [Wanted("start", "guide/start", "1 · Đọc trang này", self.start_note(), {"kind": "guide"}), Wanted("start", "guide/archive", "2 · Kho lưu trữ: các thí nghiệm cũ", archive, {"kind": "guide"})]

    def kept(self, page: str) -> dict:
        """The runs of a page that this tool made, by their key."""
        e = self.store.experiments.get(self.pages[page]["name"])
        found = {}
        for r in self.store.runs([e.experiment_id] if e else []):
            if k := r.data.tags.get(KEY):
                found.setdefault(k, []).append(r)
        return found

    def make_runs(self) -> list[Step]:
        steps, kept = [], {p: self.kept(p) for p in ("start", *{w.page for w in self.imports})}
        for w in [*self.guides(), *self.imports]:
            mine = kept[w.page].get(w.key, [])
            whole = [r for r in mine if r.info.status == "FINISHED"]
            for r in mine:
                if r not in whole[:1] and r.info.lifecycle_stage == "active":  # an import that was stopped halfway
                    steps.append(Step(f"put aside the unfinished run {r.info.run_name!r}", {"kind": "drop run", "id": r.info.run_id, "name": r.info.run_name}, lambda plan, i=r.info.run_id: plan.store.client.delete_run(i)))
            if w.page.startswith("results_"):
                family, content, _ = w.key.split("/", 2)
                other = [k for k, found in kept[w.page].items() if k.startswith(f"{family}/") and k.split("/")[1] != content and any(r.info.status == "FINISHED" and r.data.tags.get("fault_day") == w.tags.get("fault_day") for r in found)]
                if other:
                    stop(f"{self.pages[w.page]['name']!r} already holds another {family} study ({other[0]}). Undo that import first")
            if not whole:
                steps.append(Step(f"{'write' if w.page == 'start' else 'import'} the run {w.name!r} into {self.pages[w.page]['name']!r} ({len(w.metrics)} numbers, {len(w.files)} files)", {"kind": "run", "key": w.key, "page": self.pages[w.page]["name"], "name": w.name}, lambda plan, w=w: plan.write_run(w)))
            elif whole[0].info.lifecycle_stage == "deleted":
                steps.append(Step(f"open the run {w.name!r} again", {"kind": "reopen run", "id": whole[0].info.run_id, "name": w.name}, lambda plan, i=whole[0].info.run_id: plan.store.client.restore_run(i)))
        return steps

    def write_run(self, w: Wanted) -> None:
        client, experiment = self.store.client, self.id_of(w.page)
        tags = {**w.tags, KEY: w.key, BY: self.journal.id, NOTE: airy(w.note), "import_date": datetime.now(UTC).isoformat(timespec="seconds")}
        if too_long := [k for k, v in tags.items() if len(v) > LONGEST["run"]]:
            stop(f"{', '.join(too_long)} of the run {w.name!r} is too long for MLflow")
        run = client.create_run(experiment, tags=tags, run_name=w.name).info.run_id
        now = int(time.time() * 1000)
        metrics, params = [Metric(k, v, now, 0) for k, v in w.metrics.items()], [Param(k, v) for k, v in w.params.items()]
        for i in range(0, len(metrics), 500):
            client.log_batch(run, metrics=metrics[i:i + 500])
        for i in range(0, len(params), 100):
            client.log_batch(run, params=params[i:i + 100])
        for path in w.files:
            client.log_artifact(run, str(path), "study")
        client.set_terminated(run, "FINISHED")

    # phase 3
    def start_note(self) -> str:
        table = []
        for page, p in self.pages.items():
            if page == "start":
                continue
            if page.startswith("results_"):
                sections = self.sections(page)
                link = f"[{p['title']}]({self.view(page, 'results')})" if sections else p["title"]
                table.append(f"| {link} | {p['question']} | {capital(self.short(sections)) if sections else 'Chưa có kết quả'} |")
            else:
                table.append(f"| [{p['title']}]({self.view(page, 'decisions')}) | {p['question']} | {capital(p['answer'].format_map(self.answers))} |")
        guide = self.kept("start").get("guide/archive", [])
        link = self.run_link(self.id_of("start"), guide[0].info.run_id if guide else "NEW")
        return self.pages["start"]["note"].format_map({**self.answers, "rows": "\n".join(table), "decisions": DECISIONS, "trials": TRIALS, "archived_count": sum(n in self.store.experiments for n in self.archive), "archive_link": link}).strip()

    def sections(self, page: str) -> list[tuple[str, str, str | None]]:
        """(order, text, short answer) of every comparison run that the page has or will get."""
        there = {r[0].info.run_id: (r[0].data.tags["section"], r[0].data.tags[NOTE], r[0].data.tags.get("answer"), k) for k, r in self.kept(page).items() if r[0].data.tags.get("kind") == "comparison"}
        keys = {x[3] for x in there.values()}
        return sorted([x[:3] for x in there.values()] + [(w.tags["section"], w.note, w.tags.get("answer")) for w in self.imports if w.page == page and w.tags["kind"] == "comparison" and w.key not in keys], key=lambda x: x[0])

    @staticmethod
    def short(sections) -> str:
        return next((a for _, _, a in sections if a), "chỉ có phần lỗi, chưa có phần so chính sách")

    def note_of(self, page: str) -> str:
        if page == "start":
            return self.start_note()
        p = self.pages[page]
        links = {"decisions": DECISIONS, "trials": TRIALS, "decision_link": self.view(page, "decisions"), "trial_link": self.view(page, "trials"), "question": p["question"]}
        if page.startswith("results_"):
            sections = self.sections(page)
            return p["note"].format_map({"answer": self.short(sections), "sections": "\n\n".join(text for _, text, _ in sections)}).strip()
        opened = {f"{k}_link": self.run_link(r.info.experiment_id, r.info.run_id) for k, r in self.chosen.items()}
        return p["note"].format_map({**self.answers, **opened, **links, "run_link": opened.get(f"{page}_link")}).strip()

    def views_of(self, page: str) -> dict:
        def saved(key, label, columns, where, by, ascending):
            tag = f"mlflow.sharedViewState.{key}"
            view = json.loads(_view_tags(label, columns, "", key=key, search_filter=where)[tag])
            state = json.loads(view["state"]) | {"orderByKey": by, "orderByAsc": ascending}
            state["columnWidths"]["attributes.`Description`"] = 420
            return {tag: json.dumps(view | {"state": json.dumps(state)})}

        if page == "start":
            return saved("results", "Đọc từ đây", "attributes.Description", "", BY_NAME, True)
        if page.startswith("results_"):
            return saved("results", "Kết luận trước, chi tiết sau", "attributes.Description tags.study_started tags.study_commit", "", BY_NAME, True)
        first = {"thresholds": "params.chosen tags.verdict", "basis": "params.chosen tags.verdict"}.get(page, "params.chosen")
        more = {"predictors": "params.model tags.round tags.candidate tags.outcome", "models": "params.model tags.step tags.settings tags.outcome", "cadence": "params.model params.cadence_days tags.role tags.outcome",
                "thresholds": "tags.test params.starting_model metrics.switches", "basis": "tags.test tags.period params.model"}[page]
        newest = self.pages[page]["decision_order"] == "newest"
        return saved("decisions", DECISIONS, f"{first} attributes.Description", "tags.kind = 'decision'", BY_TIME if newest else BY_NAME, not newest) | \
            saved("trials", TRIALS, f"{more} metrics.pinball metrics.mae metrics.coverage_80 metrics.mean_width", "tags.kind = 'trial'", "metrics.`pinball`", True)

    def tag_step(self, target: str, id_: str, name: str, key: str, old: str | None, new: str) -> list[Step]:
        if old == new:
            return []
        if len(new) > LONGEST[target]:
            stop(f"{key} of {name!r} has {len(new)} signs, and MLflow keeps {LONGEST[target]}")
        what = {NOTE: "the description", KIND: "the kind (model training)"}.get(key, f"the saved view {key.rsplit('.', 1)[1]!r}" if "sharedViewState" in key else f"the tag {key}")
        setter = {"experiment": "set_experiment_tag", "run": "set_tag"}[target]
        return [Step(f"{'set' if old is None else 'change'} {what} of {name!r}", {"kind": f"{target} tag", "id": id_, "name": name, "key": key, "old": old, "new": new}, lambda plan: getattr(plan.store.client, setter)(id_, key, new))]

    @staticmethod
    def keep(text: str, old: str | None) -> str:
        """The new description, with what other people wrote below it."""
        before = (old or "").split(END, 1)[-1].strip()
        return f"{airy(text)}\n\n{END}" + (f"\n\nGhi chú cũ:\n\n{before.removeprefix('Ghi chú cũ:').strip()}" if before else "")

    def describe(self) -> list[Step]:
        steps = []
        for page, p in self.pages.items():
            e = self.store.active(p["name"])
            if not e and not any(s.entry["name"] == p["name"] for s in self.make_pages()):
                continue
            tags = e.tags if e else {}
            wanted = {KIND: "custom_model_development", PAGE: page, NOTE: self.keep(self.note_of(page), tags.get(NOTE)), **self.views_of(page)}
            for key, new in wanted.items():
                steps += self.tag_step("experiment", e.experiment_id if e else "NEW", p["name"], key, tags.get(key), new)
        kept = self.kept("start")
        for w in self.guides():
            for r in kept.get(w.key, [])[:1]:
                steps += self.tag_step("run", r.info.run_id, w.name, NOTE, r.data.tags.get(NOTE), airy(w.note))
        return steps

    # phase 4
    def put_away(self) -> list[Step]:
        steps = []
        for name, (generation, purpose) in self.archive.items():
            if not (e := self.store.active(name)):
                continue
            info = self.config["generations"][generation]
            label = f"Lưu trữ · {info['label']}. {purpose}. Thay bằng: {info['replaced_by']}."
            for key, new in {GENERATION: info["label"], PURPOSE: purpose, REPLACED: info["replaced_by"], NOTE: self.keep(label, e.tags.get(NOTE))}.items():
                steps += self.tag_step("experiment", e.experiment_id, name, key, e.tags.get(key), new)
            gone = [r.info.run_id for r in self.store.runs([e.experiment_id], ViewType.DELETED_ONLY)]
            count = len(self.store.runs([e.experiment_id], ViewType.ACTIVE_ONLY))
            steps.append(Step(f"archive {name!r} ({count} runs" + (f", and {len(gone)} that were deleted before" if gone else "") + ")", {"kind": "archive", "id": e.experiment_id, "name": name, "runs_deleted_before": gone},
                              lambda plan, i=e.experiment_id: plan.store.client.delete_experiment(i)))
        return steps

    # phase 5
    def mark_models(self) -> list[Step]:
        steps, label = [], "Lịch sử: mô hình của lần chạy lại năm 2018 với thiết kế cũ. Không dùng cho hệ thống hiện tại."
        for m in self.store.client.search_registered_models(max_results=1000):
            if m.name not in self.config["archived_models"]:
                continue
            if (old := m.tags.get(GENERATION)) != (new := self.config["generations"]["first"]["label"]):
                steps.append(Step(f"tag the registered model {m.name!r} as historical", {"kind": "model tag", "name": m.name, "key": GENERATION, "old": old, "new": new}, lambda plan, n=m.name, v=new: plan.store.client.set_registered_model_tag(n, GENERATION, v)))
            if not (m.description or "").startswith(label):
                new = f"{label}\n\n{m.description or ''}".strip()
                steps.append(Step(f"add a line to the description of the registered model {m.name!r}", {"kind": "model description", "name": m.name, "old": m.description, "new": new}, lambda plan, n=m.name, v=new: plan.store.client.update_registered_model(n, v)))
        return steps

    # phase 6
    def sort_pages(self) -> list[Step]:
        """The list of experiments shows the last modified first, and nothing else can be saved. Renaming an experiment to the
        name it has counts as a change, so the pages are touched from the last to the first."""
        order = sorted((e for e in self.store.experiments.values() if e.lifecycle_stage == "active"), key=lambda e: -e.last_update_time)
        wanted = [p["name"] for p in self.pages.values() if self.store.active(p["name"])]
        times = [e.last_update_time for e in order[:len(wanted)]]
        if [e.name for e in order[:len(wanted)]] == wanted and len(set(times)) == len(times):
            return []

        def touch(plan):
            for name in reversed(wanted):
                time.sleep(0.01)
                plan.store.client.rename_experiment(plan.store.active(name).experiment_id, name)
        return [Step("put the pages 0 to 7 on top of the list of experiments, in this order (only 'last modified' changes)", {"kind": "order", "name": "pages"}, touch)]

    PHASES = (("Pages", make_pages), ("Runs", make_runs), ("Descriptions and views", describe), ("Archive", put_away), ("Registered models", mark_models), ("Order", sort_pages))

    def steps(self) -> list[tuple[str, list[Step]]]:
        found = [(title, phase(self)) for title, phase in self.PHASES]
        if any(s for _, s in found[:-1]) and not found[-1][1] and any(s.entry["kind"] in ("create", "reopen") for s in found[0][1]):
            found[-1] = (found[-1][0], [Step("put the pages 0 to 7 on top of the list of experiments, in this order (only 'last modified' changes)", {"kind": "order", "name": "pages"}, lambda plan: None)])
        return found


class Journal:
    """Every old value, on the disk before the change is made."""

    def __init__(self, path: Path, content: dict):
        self.path, self.content, self.id = path, content, content["id"]

    @classmethod
    def begin(cls, path: Path, store: Store, backup: dict, steps: list[Step]) -> Journal:
        if path.exists():
            stop(f"the journal {path} exists. Give another place with --journal; an old journal is needed to undo what it holds")
        j = cls(path, {"id": uuid.uuid4().hex, "store": store.uri, "begun": datetime.now(UTC).isoformat(timespec="seconds"), "finished": None, "backup": backup,
                       "tool_commit": git("rev-parse", "HEAD"), "planned": [s.entry for s in steps], "done": []})
        j.save()
        return j

    def save(self) -> None:
        part = self.path.with_name(f"{self.path.name}.part")
        with part.open("w", encoding="utf-8") as f:
            json.dump(self.content, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, self.path)

    def before(self, step: Step) -> None:
        self.content["done"].append(step.entry)
        self.save()

    def end(self) -> None:
        self.content["finished"] = datetime.now(UTC).isoformat(timespec="seconds")
        self.save()


def show(phases: list[tuple[str, list[Step]]], plan: Plan) -> int:
    for title, steps in phases:
        if steps:
            print(f"\n{title}: {len(steps)}")
            for s in steps:
                print(f"  - {s.text}")
    if plan.unknown:
        print(f"\nNot in {PAGES.name}, so left alone: {', '.join(map(repr, plan.unknown))}")
    for w in plan.warnings:
        print(f"\nWARNING: {w}")
    counts = {title: len(steps) for title, steps in phases if steps}
    total = sum(counts.values())
    print(f"\nTotal: {total} changes" + (f" ({', '.join(f'{k.lower()} {v}' for k, v in counts.items())})" if total else ". The store is already in order"))
    return total


def apply(plan: Plan, runs: list, journal: Journal) -> None:
    plan.journal, before = journal, evidence(runs)
    for _, phase in Plan.PHASES:
        for step in phase(plan):
            journal.before(step)
            step.do(plan)
        plan.store.refresh()
    left = [s.text for _, steps in plan.steps() for s in steps]
    now = evidence(plan.store.all_runs())
    if changed := [r for r, digest in before.items() if now.get(r) != digest]:
        raise SystemExit(f"{len(changed)} runs do not have the metrics, parameters, name or times they had, e.g. {changed[0]}. Look at them before anything else; the backup is {journal.content['backup']['file']}")
    if left:
        raise SystemExit(f"{len(left)} changes are still open, e.g.: {left[0]}")
    journal.end()
    print(f"\nDone. All {len(before)} earlier runs still have the same metrics, parameters, names and times.\nTo undo: --undo {journal.path}")


# --- undo -----------------------------------------------------------------------------------------------------------
def undo(store: Store, journal: dict, only: str | None, do: bool) -> int:
    """Take back what the journal holds, the last change first. A value that somebody changed since is reported and kept."""
    client, done, kept = store.client, 0, []
    by_id = {e.experiment_id: e for e in store.experiments.values()}
    made = {x["name"] for x in journal["done"] if x["kind"] in ("create", "reopen")}
    if only and only not in {x["name"] for x in journal["done"] if x["kind"] == "archive"}:
        stop(f"the journal did not archive an experiment named {only!r}")

    def act(text, *calls):
        nonlocal done
        done += 1
        print(f"  - {text}")
        if do:
            for call in calls:
                call()

    entries = [x for x in reversed(journal["done"]) if not only or (x["name"] == only and x["kind"] in ("archive", "experiment tag"))]
    for x in entries:
        kind, name = x["kind"], x["name"]
        if kind == "archive":
            e = by_id.get(x["id"])
            if e and e.lifecycle_stage == "deleted":
                before = x["runs_deleted_before"]
                act(f"restore {name!r}" + (f" and keep its {len(before)} runs deleted that were deleted before" if before else ""), lambda: client.restore_experiment(x["id"]), *(lambda i=i: client.delete_run(i) for i in before))
        elif kind in ("experiment tag", "run tag") and name not in made:
            if kind == "experiment tag":
                e = by_id.get(x["id"])
                now = e.tags.get(x["key"]) if e else None
                back, away = client.set_experiment_tag, client.delete_experiment_tag
            else:
                if any(y["kind"] == "run" and y["name"] == name for y in journal["done"]):
                    continue
                now, back, away = client.get_run(x["id"]).data.tags.get(x["key"]), client.set_tag, client.delete_tag
            if now == x["old"]:
                continue
            if now != x["new"]:
                kept.append(f"{x['key']} of {name!r}")
            elif x["old"] is None:
                act(f"remove {x['key']} of {name!r}", lambda: away(x["id"], x["key"]))
            else:
                act(f"put back {x['key']} of {name!r}", lambda: back(x["id"], x["key"], x["old"]))
        elif kind in ("model tag", "model description"):
            m = client.get_registered_model(name)
            now = m.tags.get(x["key"]) if kind == "model tag" else m.description
            if now == x["old"]:
                continue
            if now != x["new"]:
                kept.append(f"{kind} of {name!r}")
            elif kind == "model description":
                act(f"put back the description of the registered model {name!r}", lambda: client.update_registered_model(name, x["old"]))
            elif x["old"] is None:
                act(f"remove {x['key']} of the registered model {name!r}", lambda: client.delete_registered_model_tag(name, x["key"]))
            else:
                act(f"put back {x['key']} of the registered model {name!r}", lambda: client.set_registered_model_tag(name, x["key"], x["old"]))
        elif kind in ("run", "reopen run"):
            e = store.active(x["page"]) if kind == "run" else None
            if (kind == "run" and x["page"] in made) or (kind == "run" and not e):
                continue  # it goes with its page
            found = [r.info.run_id for r in store.runs([e.experiment_id], ViewType.ACTIVE_ONLY) if r.data.tags.get(KEY) == x["key"] and r.data.tags.get(BY) == journal["id"]] if e else [x["id"]]
            for i in found:
                if client.get_run(i).info.lifecycle_stage == "active":
                    act(f"archive the run {name!r}", lambda i=i: client.delete_run(i))
        elif kind in ("create", "reopen"):
            e = store.active(name)
            if e and (kind == "reopen" or e.tags.get(BY) == journal["id"]):
                act(f"archive the page {name!r}, which this tool made", lambda: client.delete_experiment(e.experiment_id))
    for text in kept:
        print(f"  ! somebody changed {text} since; it is left as it is")
    print(f"{done} changes {'taken back' if do else 'to take back. Add --apply to do it'}." if done else "Nothing to take back.")
    return len(kept)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tracking-uri", required=True)
    ap.add_argument("--mlflow-url", help="address of MLflow in the browser, for the links; the tracking URI if that is an http address")
    ap.add_argument("--policy-study", type=Path, action="append", default=[], help="finished folder of tools/run_policy_study.py; again for another year")
    ap.add_argument("--fault-study", type=Path, action="append", default=[], help="finished folder of tools/run_fault_study.py; again for another day or year")
    ap.add_argument("--allow-unsealed", action="store_true", help="also import a study from before folders were sealed; never for a locked year")
    ap.add_argument("--apply", action="store_true", help="make the changes; without it they are only printed")
    ap.add_argument("--backup-record", type=Path, help="output of `sha256sum BACKUP.db`")
    ap.add_argument("--journal", type=Path, help="where the old values are written")
    ap.add_argument("--undo", type=Path, metavar="JOURNAL")
    ap.add_argument("--only", metavar="EXPERIMENT", help="with --undo: bring back only this archived experiment")
    args = ap.parse_args(argv)
    if not track_zenodo.PRODUCTION_CONFIG.is_file():
        stop(f"{track_zenodo.PRODUCTION_CONFIG} is missing, so Production cannot be told from the workbench")
    if args.tracking_uri.startswith("sqlite:///") and not Path(args.tracking_uri.removeprefix("sqlite:///")).is_file():
        stop("there is no such database")
    track_zenodo.refuse_production(args.tracking_uri)
    store = Store(args.tracking_uri)
    if args.undo:
        journal = json.loads(args.undo.read_text(encoding="utf-8"))
        if journal["store"].rstrip("/") != args.tracking_uri.rstrip("/"):
            print(f"Note: the journal was written for {journal['store']}")
        if any(x["kind"] == "archive" and (e := store.experiments.get(x["name"])) is not None and e.experiment_id != x["id"] for x in journal["done"]):
            stop("this journal belongs to another store")
        if undo(store, journal, args.only, args.apply):
            raise SystemExit(1)
        return
    if args.only:
        stop("--only belongs to --undo")
    url = args.mlflow_url or (args.tracking_uri if args.tracking_uri.startswith("http") else None)
    if not url:
        stop("give --mlflow-url, the address for the links")
    studies = [[load_study(p, kind, args.allow_unsealed) for p in folders] for kind, folders in (("policy", args.policy_study), ("fault", args.fault_study))]
    for group in studies:
        if len({(s.year, s.known.get("fault_day_of_month")) for s in group}) != len(group):
            stop("two folders are the same kind of study of the same year")
    plan = Plan(store, url, *studies)
    phases = plan.steps()
    total = show(phases, plan)
    if not args.apply:
        print("Nothing was changed. Add --apply and --backup-record to do it." if total else "")
        return
    if not total:
        return
    if not args.backup_record:
        stop("--apply needs --backup-record")
    runs = store.all_runs()
    backup = check_backup(args.backup_record, store, runs)
    path = args.journal or args.backup_record.with_name(f"{args.backup_record.name}.undo.json")
    apply(plan, runs, Journal.begin(path, store, backup, [s for _, steps in phases for s in steps]))


if __name__ == "__main__":
    main()
