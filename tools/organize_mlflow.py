#!/usr/bin/env python3
"""Put order into the engineer's workbench MLflow (mlflow-dev), so that a newcomer knows where to look (docs/mlflow-plan.md, D22).

    .venv/bin/python tools/organize_mlflow.py --tracking-uri URI --mlflow-url PUBLIC_URL                       # only prints the plan
    .venv/bin/python tools/organize_mlflow.py ... --policy-study DIR --fault-study DIR [--fault-study DIR]     # also plans the imports
    .venv/bin/python tools/organize_mlflow.py ... --apply --backup-record FILE                                 # does it
    .venv/bin/python tools/organize_mlflow.py --tracking-uri URI --undo JOURNAL [--only EXPERIMENT] [--apply]  # takes it back

What it does, and nothing else:
0. Names. The experiments of the study tools and the tags of this tool get plain names where they still have the old ones.
1. Pages. The five current experiments get a description and two saved views. New experiments: a start
   page, and one page per year for the results of the policy and fault studies. Names, texts and the list of old experiments
   are in configs/public/mlflow_pages.yaml. Every result in a text is read from the decision runs, held against
   reports/thesis_study/, or read from a study folder. A decision run that is missing, there twice or different stops the tool.
2. Archive. The old experiments of that list get a label and are soft-deleted, which can be undone. An experiment that
   nobody listed is reported and left alone.
3. Imports. A finished study folder becomes one run per policy, one per kind of fault and one with the tables and verdicts.
   MLflow shows the time of the import as the time of the run; tags give the real dates, the commit and the hashes.

4. Questions. Every accepted decision gets its question, answer and topic, and every trial its decision as the parent run
   (tools/mlflow_questions.py). A trial that serves several questions says so instead. Nothing is guessed.
5. Evidence. The compared models of steps 2 and 3 get their error over the year and by group of days, a picture and two
   tables, from the forecasts they keep (tools/mlflow_evidence.py), and a readable name; the old name goes into a tag.
   MLflow cannot take back an added metric or file: --undo lists these and leaves them.

6. Versions of policy C (tools/mlflow_versions.py). Each saved version of an imported policy study becomes a run and a registered
   version with the code to load it. Three runs answer: was each retraining worth it, how did the data change, which nights had
   a problem. The saved versions must give back the stored forecasts exactly, or the tool stops. --without-versions leaves it out.

Existing metrics, parameters, times and files are never changed. They are compared before and after. `gc` is never called.
The store is the workbench (http://127.0.0.1:15001) or, for a trial, sqlite:///FILE; anything else is refused, and Production too.
A study is taken only if its data is the public file and the checks of its own runner accept it. --apply to the workbench waits for
the locked year (a copy in a file does not): it needs the policy study of 2019 from the tag prod2019-protocol-v2. It also needs FILE, the output of
`sha256sum BACKUP.db > FILE`: a backup of the last hour that holds exactly what the store holds. Before its first change it
writes a journal with every old value (FILE + ".undo.json" unless --journal says otherwise).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

os.environ.setdefault("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")  # the plan is the output, not a link per run

import mlflow
import pandas as pd
import yaml
from mlflow.entities import Metric, Param, ViewType

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "src")]

import mlflow_evidence as proof
import mlflow_questions as questions
import mlflow_versions as past
import run_fault_study as faults
import run_policy_study as nightly
import run_thesis_study as study
import track_zenodo

WORKBENCH = "http://127.0.0.1:15001"  # the only server this tool may change; besides it only a database file, for a trial
NEEDED_TABLES = {"alembic_version", "experiments", "experiment_tags", "runs", "tags", "metrics", "latest_metrics", "params", "registered_models", "registered_model_tags", "registered_model_aliases", "model_versions"}
BACKUP_AGE = 3600  # seconds; an older backup may miss what was done since
PAGES = ROOT / "configs/public/mlflow_pages.yaml"
STUDIES = ROOT / "configs/public/policy_study.yaml"
RESULTS = ROOT / "reports/thesis_study"
NOTE, KIND = "mlflow.note.content", "mlflow.experimentKind"
PAGE, BY, KEY = "workbench.page", "workbench.organized_by", "workbench.import_key"
ACCEPTED = "workbench.accepted"  # on the decisions that hold now: finished, not failed, and not made again since
GENERATION, PURPOSE, REPLACED = "workbench.generation", "workbench.purpose", "workbench.replaced_by"
END = "<!-- thesis:organized -->"  # what stands below it in a description was there before this tool
NEW = "0" * 6  # stands for a number that MLflow has still to give; long enough that no text grows past its limit later
NEW_RUN = "0" * 32
LONGEST = {"experiment": 5000, "run": 8000, "model": 5000}  # MLflow refuses longer tags
# What a study may bring into MLflow, by name. Anything else in its folder stays there, sessions.log too: no seal covers it.
POLICY_TABLES = ("differences", "daily_scores", "metrics", "monthly", "events", "comparisons", "recommendation", "interval_adjustment", "replay_events", "after_switches", "hospital", "engineer", "against_references", "refits")
FAULT_TABLES = ("cases", "wrong_days", "summary", "restored", "script_time", "faults", "outages", "false_stops", "nights", "verdicts", "controls", "real_gaps", "criteria")
VERDICTS = (faults.LESS, faults.MORE, faults.SAME, faults.MIXED, faults.NOT_ENOUGH)
SHOWN_SETTINGS = ("start", "end", "starting_model")  # the text settings that become parameters; numbers all do
DECISIONS, TRIALS = "Câu hỏi và trả lời", "Mọi lượt thử, sai số thấp trước"
BY_NAME = "tags.`mlflow.runName`"
OLD_NAME, MARK, ALGORITHM, OVER_TIME = "original_name", "workbench.evidence", "algorithm", "over_time"
OLD_KEYS = {f"thesis.{k.split('.')[1]}": k for k in (PAGE, BY, KEY, MARK, ACCEPTED, GENERATION, PURPOSE, REPLACED)}  # until 27/12/2026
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
def database(uri: str) -> Path | None:
    """The file of an sqlite address."""
    return Path(uri.removeprefix("sqlite:///")).resolve() if uri.startswith("sqlite:///") else None


def check_database(path: Path) -> None:
    """Whether a file is an MLflow database of this version. Reads only: MLflow itself would fill an empty file."""
    from mlflow.store.db.utils import _get_latest_schema_revision

    if not path.is_file():
        stop(f"there is no database {path}")
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
            tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            version = db.execute("SELECT version_num FROM alembic_version").fetchall() if NEEDED_TABLES <= tables else None
    except sqlite3.DatabaseError as error:
        stop(f"{path} is not a sound SQLite database ({error})")
    if version != [(_get_latest_schema_revision(),)]:
        stop(f"{path} is not a database of MLflow {mlflow.__version__}")


def neutral(tags: dict) -> dict:
    """Tags with the keys of today. Those of an older version of this tool are read as if they had been moved already."""
    for old in OLD_KEYS.keys() & tags.keys():
        tags[OLD_KEYS[old]] = tags.pop(old)
    return tags


def check_address(uri: str) -> str:
    """Only the workbench, or a database file. There is no way around this."""
    uri = uri.rstrip("/")
    if uri == WORKBENCH:
        return uri
    if not uri.startswith("sqlite:///") or "?" in uri:
        stop(f"{uri} is neither the workbench ({WORKBENCH}) nor sqlite:///FILE")
    check_database(database(uri))
    return uri


class Store:
    """What the server holds. An experiment or tag that still has its old name is shown under the new one, so that a plan reads
    the same before and after `Plan.rename`, which alone looks at the old names (`old_names`, `old_tags`)."""

    def __init__(self, uri: str):
        self.uri, self.client = uri, mlflow.MlflowClient(tracking_uri=uri, registry_uri=uri)
        self.refresh()

    def refresh(self) -> None:
        self.experiments, self.old_names, self.old_tags, token = {}, {}, [], None
        while True:
            page = self.client.search_experiments(view_type=ViewType.ALL, max_results=1000, page_token=token)
            self.experiments |= {e.name: e for e in page}
            if not (token := page.token):
                break
        for p in read(PAGES)["pages"].values():
            if (old := p.get("old_name")) in self.experiments and self.experiments[old].lifecycle_stage == "active":
                if p["name"] in self.experiments:
                    stop(f"the store has both {old!r} and {p['name']!r}, so it is not known which one to keep")
                e = self.experiments.pop(old)
                self.old_names[e.experiment_id], e._name = old, p["name"]
                self.experiments[e.name] = e
        for e in self.experiments.values():
            self.read_tags("experiment", e.experiment_id, e.tags, e.lifecycle_stage == "active")

    def read_tags(self, what: str, id_: str, tags: dict, active: bool) -> None:
        if active:  # MLflow changes no tag of an archived experiment; there the old key stays, and is read as the new one
            self.old_tags += [{"what": what, "id": id_, "old": k, "new": OLD_KEYS[k], "value": tags[k]} for k in sorted(OLD_KEYS.keys() & tags.keys())]
        neutral(tags)

    def runs(self, ids: list[str], view=ViewType.ALL, where: str = "") -> list:
        found, token = [], None
        while ids:
            page = self.client.search_runs(ids, where, view, 1000, page_token=token)
            for r in page:
                neutral(r.data.tags)
            found += page
            if not (token := page.token):
                break
        return found

    def active(self, name: str):
        e = self.experiments.get(name)
        return e if e and e.lifecycle_stage == "active" else None

    def all_runs(self) -> list:
        return self.runs([e.experiment_id for e in self.experiments.values()])

    def identity(self) -> dict[str, int]:
        """When every experiment was made: two stores share numbers and names, but not these times."""
        return {e.experiment_id: e.creation_time for e in self.experiments.values()}


def evidence(runs: list) -> dict[str, dict]:
    """What must never change, for every run: name, times, status, metrics and parameters."""
    return {r.info.run_id: {"run": (r.info.experiment_id, r.info.start_time, r.info.end_time, r.info.status), "name": r.info.run_name,
                            "metrics": {k: repr(v) for k, v in r.data.metrics.items()}, "params": dict(r.data.params)} for r in runs}


def kept_all(before: dict, run) -> bool:
    """Whether a run still has all it had. Only the numbers of tools/mlflow_evidence.py may be new, and a new name leaves the old one in a tag."""
    now = evidence([run])[run.info.run_id]
    added = now["metrics"].keys() - before["metrics"].keys()
    return now["run"] == before["run"] and now["params"] == before["params"] and before["name"] in (now["name"], run.data.tags.get(OLD_NAME)) and \
        added <= proof.ADDED and {k: v for k, v in now["metrics"].items() if k not in added} == before["metrics"]


def contents(store: Store, runs: list) -> dict[str, dict]:
    """All that this tool reads or changes, by object, in a form that two stores can be compared in."""
    return {
        "experiments": {e.experiment_id: (e.name, e.lifecycle_stage, e.creation_time, e.last_update_time) for e in store.experiments.values()},
        "experiment tags and descriptions": {e.experiment_id: dict(e.tags) for e in store.experiments.values()},
        "states of runs": {r.info.run_id: r.info.lifecycle_stage for r in runs},
        "metrics, parameters, names or times of runs": evidence(runs),
        "run tags and descriptions": {r.info.run_id: dict(r.data.tags) for r in runs},
        "registered models": {m.name: (m.description, dict(m.tags), {k: str(v) for k, v in m.aliases.items()}) for m in every(store.client.search_registered_models) if neutral(m.tags) is not None},
        "model versions": {(v.name, str(v.version)): (v.run_id, v.source, v.description, dict(v.tags)) for v in every(store.client.search_model_versions) if neutral(v.tags) is not None},
    }


def every(search) -> list:
    found, token = [], None
    while True:
        page = search(max_results=1000, page_token=token)
        found += page
        if not (token := page.token):
            return found


def check_backup(record: Path, store: Store, runs: list) -> dict:
    """The backup named in `record` must be whole, new, no part of the live store, and hold what the store holds now."""
    if not record.is_file():
        stop(f"{record} does not exist. Make a backup, then `sha256sum BACKUP.db > {record}`")
    parts = record.read_text(encoding="utf-8").strip().split(maxsplit=1)
    if len(parts) != 2 or not re.fullmatch(r"[0-9a-f]{64}", parts[0]) or "\n" in parts[1]:
        stop(f"{record} is not one line of sha256sum: '<sha256>  <path of the backup>'")
    path = (record.resolve().parent / parts[1].lstrip("*")).resolve()
    if not path.is_file():
        stop(f"the backup {path} does not exist")
    if (live := database(store.uri)) and os.path.samefile(live, path):
        stop("the backup is the store itself")
    if path.stat().st_nlink > 1 or any(path.with_name(path.name + end).exists() for end in ("-wal", "-shm", "-journal")):
        stop(f"the backup {path} has another name (a hard link) or is a database in use. Make a real copy")
    if not -60 <= (age := time.time() - path.stat().st_mtime) <= BACKUP_AGE:
        stop(f"the backup {path} is of {datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec='seconds')}: it must be from the last hour" if age > 0 else f"the backup {path} has a time in the future")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != parts[0]:
            stop(f"the backup {path} does not match its SHA-256 in {record}")
    check_database(path)
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        if (sound := db.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
            stop(f"the backup {path} is not a sound SQLite database ({sound})")
        # The server shows only the last value of a metric, so the history is held against those.
        if db.execute("SELECT COUNT(*) FROM latest_metrics l WHERE NOT EXISTS (SELECT 1 FROM metrics m WHERE m.run_uuid = l.run_uuid AND m.key = l.key AND m.step = l.step AND m.timestamp = l.timestamp)").fetchone()[0]:
            stop(f"the backup {path} lacks values of metrics")
        counts = [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("metrics", "params")]
    if live:
        with closing(sqlite3.connect(f"{live.as_uri()}?mode=ro", uri=True)) as db:
            if counts != [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("metrics", "params")]:
                stop(f"the backup {path} does not hold as many metrics and parameters as the store. Make a new one")
    with tempfile.TemporaryDirectory(prefix="organize-mlflow-") as folder:  # MLflow reads a copy, so the backup stays as it is
        copy = Path(shutil.copyfile(path, Path(folder) / "backup.db"))
        kept = Store(f"sqlite:///{copy}")
        then, now = contents(kept, kept.all_runs()), contents(store, runs)
    for what in now:
        if wrong := [k for k in now[what].keys() | then[what].keys() if now[what].get(k) != then[what].get(k)]:
            stop(f"the backup {path} does not hold the same {what} as the store ({len(wrong)} differ). Make a new one")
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


def final_year(studies: list[Study]) -> str:
    """Why nothing may be applied yet, or nothing: the workbench is put in order after the locked year (docs/mlflow-plan.md, D22)."""
    for year, plan in nightly.read(nightly.CONFIG)["years"].items():
        if (tag := plan["required_tag"]) and not any(s.kind == "policy" and s.year == year for s in studies):  # load_study has seen its tag, its seal and the ledger
            return f"the finished policy study of {year}, made from the commit tagged {tag}, must be given with --policy-study"
    return ""


def said(run, pattern: str) -> tuple[str, ...]:
    """The numbers in the answer of a decision run. An answer that says something else stops the tool."""
    if not (found := re.search(pattern, run.data.tags.get(NOTE, ""))):
        stop(f"the answer of the decision run {run.info.run_name!r} ({run.info.run_id}) is not worded as expected; the texts in {PAGES.name} may no longer be true")
    return found.groups()


def agree(what: str, in_store, in_files) -> str:
    if str(in_store) != str(in_files):
        stop(f"{what} is {in_store} in the decision run and {in_files} in {RESULTS.relative_to(ROOT) if RESULTS.is_relative_to(ROOT) else RESULTS}")
    return str(in_store)


def told(what: str, in_file, in_words: str | None, digits: int = 4) -> str:
    """A number of a result file as text. The decision run must have said the same."""
    number = f"{float(in_file):.{digits}f}"
    if in_words is not None:
        agree(what, in_words, number)
    return vn(number)


def the_row(table: str, **where) -> dict:
    """The only row of a result table with these values."""
    found = [r for r in rows(RESULTS / f"{table}.csv") if all(r[k] == str(v) for k, v in where.items())]
    if len(found) != 1:
        stop(f"{table}.csv has {len(found)} rows for {where}, and there must be one")
    return found[0]


def groups_of(columns: list[str]) -> list[str]:
    """The groups of predictors in these columns, in the order of the first column of each. Every model also has the initial ones."""
    known = read(ROOT / "configs/public/thesis_study.yaml")["predictors"]
    found = [g for g, members in known["candidates"].items() if set(members) <= set(columns)]
    if set(columns) != {*known["initial"], *(c for g in found for c in known["candidates"][g])}:
        stop(f"the predictors of the starting model in {track_zenodo.PRODUCTION_CONFIG.name} are not whole groups of thesis_study.yaml")
    return sorted(found, key=lambda g: columns.index(known["candidates"][g][0]))


def production(words: dict, chosen: dict) -> dict:
    """What Production runs, read from its own configuration, beside what the study chose (`chosen`, answers of `answers`)."""
    ops = read(track_zenodo.PRODUCTION_CONFIG)
    policy, limits, model = ops.get("policy") or {}, ops["monitoring"], ops["model"]
    if policy.get("kind") != "pool":
        stop(f"{track_zenodo.PRODUCTION_CONFIG.name} has another policy than a pool of models, and the texts about Production are written for that one")
    if model["name"] not in words["models"]:
        stop(f"{model['name']} of {track_zenodo.PRODUCTION_CONFIG.name} has no words in {PAGES.name}")
    alert, margin = limits["rules"]["upper_misses"], policy["margin_percent"]
    found = {"columns": ", ".join(words["groups"][g] for g in groups_of(model["columns"])), "model": words["models"][model["name"]],
             "cadence": f"{policy['cadence_days']} ngày một lần" + (f", {', '.join(words['models'][m] for m in tuned)} được tinh chỉnh, các mô hình khác học lại từ đầu" if (tuned := policy.get("finetune")) else ""), "alert": f"{alert} trong {limits['window_days']} ngày vượt cận trên", "shadow": f"{policy['shadow_days']} ngày",
             "margin": f"phải tốt hơn (mức tối thiểu {vn(format(margin, 'g'))}%)", "calibration": f"theo {ops['calibration']['window_days']} ngày", "recheck": f"ít nhất {policy['recheck_days']} ngày"}
    same = (found["columns"], model["name"], *map(str, (policy["cadence_days"], alert, limits["window_days"], policy["shadow_days"], margin, ops["calibration"]["window_days"], policy["recheck_days"])))
    differs = bool(policy.get("finetune")) or same != tuple(str(chosen[k]) for k in ("start_groups", "start_model", "cadence", "alert", "monitor", "shadow", "margin", "calibration", "recheck"))
    return {**{f"production_{k}": v for k, v in found.items()}, "relation": words["production"]["differs" if differs else "same"]}


def answers(d: Decisions, words: dict) -> tuple[dict, dict]:
    """Every value the texts use, and the run that each link opens. Each number comes from reports/thesis_study/ and must be
    the one of the decision run; the tool stops where they differ."""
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
        agree(name, a["start_model"], file["starting_model"])

    values = {**verdicts["values"], **extra["values"]}
    for test, run in basis.items():
        if (known := values.get(test.removeprefix("extra "))) is None:
            stop(f"the decision about {test!r} has no result in {RESULTS.name}/basis")
        agree(f"the verdict about {test}", run.data.tags["verdict"], known["verdict"])
    if len(basis) != len(values):
        stop(f"{d.pages['basis']['name']} has decisions about {len(basis)} values, and {RESULTS.name}/basis about {len(values)}")
    for key, test, value in (("monitor", "monitor_days", limits["monitor_days"]), ("recheck", "recheck_days", limits["recheck_days"]), ("interval", "interval_percent", None), ("extreme", "extreme_value_ratio", None)):
        a[key] = agree(test, chosen(basis[test]), values[test]["chosen"])
        if value is not None:
            agree(test, a[key], value)
    runs["basis"] = basis["extreme_value_ratio"]

    groups = {m: v["added"] for m, v in predictors["models"].items()}
    if json.loads(chosen(runs["predictors"])) != groups:
        stop("the predictors of the decision run are not those of 1_selected_predictors.yaml")
    named = lambda model: ", ".join(words["groups"][g] for g in groups[model])
    a |= {"start_model_name": words["models"][a["start_model"]], "start_groups": named(a["start_model"]), "group_rows": "\n".join(f"| {words['models'][m]} | {named(m)} |" for m in groups)}

    pinball, tied = said(runs["models"], rf"lowest pinball on 2018, {NUMBER}\. Not told apart from it: (.+?)\. Every model stays in the pool")
    close = [r["model"] for r in rows(RESULTS / "2_model_trials.csv") if r["step"] == "score" and "not told apart from the starting" in r["outcome"]]
    agree("the models that are not told apart from the starting model", sorted(tied.split(", ")), sorted(close))
    a |= {"start_pinball": told("the pinball of the starting model", the_row("2_model_trials", step="score", model=a["start_model"])["pinball"], pinball),
          "tied_count": len(close), "tied_names": ", ".join(words["models"][m] for m in models["pool"] if m in close), "pool_count": len(models["pool"])}
    one, words_ = cadence["starting_model_summary"], said(runs["cadence"], rf"\({NUMBER}, (\d+) fits\)\..*It is not told apart from no retraining \({NUMBER}\): pinball lower by {NUMBER} \(.*?95% CI {NUMBER} to {NUMBER}")
    for key, column, text in zip(("cadence_pinball", "cadence_fits", "no_retrain_pinball", "cadence_gain", "cadence_low", "cadence_high"),
                                 ("chosen_pinball", "chosen_fits", "no_retrain_pinball", "vs_no_retrain_gain", "vs_no_retrain_gain_low", "vs_no_retrain_gain_high"), words_):
        a[key] = told(f"{column} of the cadence", one[column], text, 0 if column == "chosen_fits" else 4)
    if cadence["beats_no_retrain"]:
        stop("3_selected_cadence.yaml says that the cadence beats no retraining, and the texts say that they are not told apart")

    def gain(key, run, pattern, row, prefix):
        for part, column, text in zip(("gain", "low", "high"), (prefix, f"{prefix}_low", f"{prefix}_high"), said(run, pattern)):
            a[f"{key}_{part}"] = told(f"the {part} of the {key} decision", row[column], text)
    mean = {"role": "decision"}
    gain("alert", runs["alert"], rf"clearly better than no alert \(saves {NUMBER}, 95% CI {NUMBER} to {NUMBER}\)", the_row("4_alert", option=a["alert"], **mean), "vs_first_gain")
    gain("shadow", runs["shadow"], rf"clearly better than no shadow \(lowers the share by {NUMBER}, 95% CI {NUMBER} to {NUMBER}\)", the_row("4_shadow_defects", shadow_days=a["shadow"], group="all", defect="all"), "vs_none_gain")
    said(runs["margin"], rf"(No margin above {re.escape(a['margin'])}% is clearly better)")
    tolerance, = re.fullmatch(r"within_(\d+)_percent", thresholds["thresholds"]["gate"]["tested"][-1]).groups()
    said(runs["gate"], rf"(The {tolerance}% tolerance is dropped)")
    a["tolerance"] = tolerance
    covered = said(runs["calibration"], rf"brings coverage closer to {a['interval']}%: coverage {NUMBER} with it and {NUMBER} without")
    for key, window, text in zip(("coverage_with", "coverage_without"), (a["calibration"], "none"), covered):
        row = the_row("4_calibration", window_days=window)
        a[key] = told(f"the coverage with the window {window}", row["coverage_80"], text, len(text.partition(".")[2]))
    said(runs["recheck"], r"(The choice of test 1 stands)")
    a["recheck_alert"] = agree("the alert level after the recheck", chosen(runs["recheck"]), a["alert"])

    def trial(name: str, row: dict) -> dict:
        """A row of a result table, if every trial of that name in MLflow has its numbers."""
        found = [r for r in d.alert_trials if r.info.run_name == name]
        if not found or any(not math.isclose(r.data.metrics.get(k, math.nan), float(row[k]), abs_tol=1e-6) for r in found for k in ("pinball", "switches")):
            stop(f"the trials named {name!r} are not there, or have other numbers than the result tables")
        return row
    settings = f"level {a['alert']}, shadow {a['shadow']}, margin {a['margin']}%, recheck {a['recheck']}"
    with_alert = {m: trial(f"{m} · {settings}", the_row("4_margin", option=a["margin"], start=m)) for m in models["pool"]}
    mine, without = with_alert[a["start_model"]], trial(f"{a['start_model']} · no alert", the_row("4_alert", option="none", start=a["start_model"]))
    if float(mine["switches"]) or not math.isclose(float(mine["pinball"]), float(without["pinball"]), abs_tol=1e-8):
        stop("the alert changes the result of the starting model, and the texts say that it does not")
    a |= {"switches": round(sum(float(r["switches"]) for r in with_alert.values())), "starts": len(with_alert), "start_switches": round(float(mine["switches"])),
          "start_with_alert": told("", mine["pinball"], None), "start_without_alert": told("", without["pinball"], None)}

    counts = Counter(v["verdict"] for v in values.values())
    a |= {"basis_total": len(values), "kept_count": counts["kept"], "changed_count": counts["changed"], "chance": re.match(r"(\d+) comparisons", extra["chance"]).group(1),
          "verdict_rows": "\n".join(f"| {capital(words['verdicts'][v])} | {n} |" for v, n in sorted(counts.items(), key=lambda x: -x[1]))}
    return a | production(words, a), runs


# --- the study folders ----------------------------------------------------------------------------------------------
@dataclass
class Study:
    folder: Path
    kind: str  # policy or fault
    known: dict  # study.yaml
    year: int
    content: str  # one hash for every file but the seal and the times of the sessions
    values: dict = field(default_factory=dict)  # those of study.yaml, with the files where they lie now
    tags: dict = field(default_factory=dict)
    past: past.Findings | None = None  # what its versions of C show

    def table(self, name: str) -> list[dict[str, str]]:
        return rows(self.folder / f"{name}.csv")


def public_data() -> dict[str, str]:
    """What the public demand file is, as Git knows it: the data of the committed results, and the DVC pointer."""
    return {"data_dvc_md5": read(RESULTS / "4_selected_thresholds.yaml")["data_dvc_md5"], "data_dvc_folder_md5": read(study.POINTER)["outs"][0]["md5"]}


def tags_of(commit: str) -> list[str]:
    try:
        return study.git("tag", "--points-at", commit).splitlines()
    except subprocess.CalledProcessError:
        return []


def started(folder: Path, kind: str, year: int) -> tuple[list[str], str]:
    """When the study was started, as times and nothing else, and where that is written. No seal covers sessions.log."""
    if nightly.locked(year):
        times = [x["time"] for x in nightly.ledger_lines() if (x["event"], x["study"], x["year"], x["folder"]) == ("start", kind, year, str(folder))]
        if times:
            return times, "the ledger of the studies"
    path = folder / nightly.SESSIONS
    try:
        times = [datetime.fromisoformat(x).astimezone(UTC).isoformat(timespec="seconds") for x in (path.read_text(encoding="utf-8").splitlines() if path.is_file() else [])]
    except ValueError:
        stop(f"{path} holds something else than times")
    return times, f"{nightly.SESSIONS}, which the seal does not cover"


def load_study(folder: Path, kind: str, policies: list[Study]) -> Study:
    """A finished study of the public data, accepted by the checks of the runner that made it: its seal, the ledger of a locked
    year, and every table made again from the evidence and compared to the last byte."""
    folder = folder.resolve()
    no = lambda why: stop(f"{folder} is not a finished {kind} study of the public data: {why}")
    if not (folder / "study.yaml").is_file():
        no("there is no study.yaml")
    known, public = read(folder / "study.yaml"), public_data()
    if not isinstance(known, dict) or not isinstance(known.get("values"), dict) or (kind == "fault") != ("policy_study" in known):
        no("study.yaml is not one of this kind of study")
    values, source = known["values"], known["values"].get("source") or {}
    if any(known.get(k) != v for k, v in public.items()) or source.get("name") != "zenodo_platelet":
        no("its data is not the public file")
    path = next((p for p in (Path(source.get("path", "")), study.DATA) if p.is_file() and study.file_hash(p, "md5") == public["data_dvc_md5"]), None)
    if path is None or study.file_hash(path) != known.get("data_sha256"):
        no("the public file is not at hand, or is not the one it names, so its tables cannot be made again")
    year, plan = values.get("year"), nightly.read(nightly.CONFIG)["years"]
    if year not in plan or not re.fullmatch(r"[0-9a-f]{40}", str(known.get("commit"))):
        no("it names no year of policy_study.yaml, or no commit")
    if (tag := plan[year]["required_tag"]) and tag not in tags_of(known["commit"]):
        no(f"{year} counts only from the commit tagged {tag}")
    holidays = Path(values.get("holidays_file", ""))
    values = {**values, "source": {**source, "path": str(path)}, "holidays_file": str(holidays if holidays.is_file() else study.HOLIDAYS)}
    try:
        nightly.check_seal(folder, year)
        if kind == "policy":
            problem = nightly.incomplete_tables(folder, values)
        else:
            day, original = known["fault_day_of_month"], next((p for p in policies if p.content == known["policy_study"]["content_sha256"]), None)
            if original is None:
                no("the policy study it was made from is not given with --policy-study")
            problem = faults.incomplete_tables(folder, original.folder, values, day, {k: known[k] for k in ("commit", "data_dvc_md5", "data_dvc_folder_md5", "data_sha256")})
        nightly.check_seal(folder, year)
    except (KeyError, TypeError, ValueError, LookupError, OSError, sqlite3.Error, AttributeError) as error:
        no(f"the checks of the runner cannot read it ({type(error).__name__}: {error}); it was made by other code, or is damaged")
    if problem:
        no(problem)

    s = Study(folder, kind, known, year, faults.content_hash(folder), values)
    times, where = started(folder, nightly.KIND if kind == "policy" else faults.kind_of(day), year)
    s.tags = {"imported": "true", "import_note": "copied from a finished study folder; the time of this run is the time of the import", "study_year": str(year), "study_folder": folder.name,
              "study_commit": known["commit"], "study_git_tag": tag or "none; only a locked year needs one", "study_folder_sha256": s.content, "study_seal": f"verified, sha256 {nightly.seal_digest(folder)}",
              "study_started": times[0] if times else "not recorded in the folder", **({"study_sessions": ", ".join(times)} if len(times) > 1 else {}), "study_started_source": where,
              "data_sha256": known["data_sha256"], "data_dvc_md5": known["data_dvc_md5"]}
    if kind == "fault":
        s.tags |= {"fault_day": faults.role_of(day), "policy_study_commit": original.known["commit"], "policy_study_sha256": original.content}
    return s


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
    made: dict[str, bytes] = field(default_factory=dict)  # files that are in no study folder
    parent: str | None = None  # the key of the run above it
    model: Path | None = None  # a saved model, to be registered as `version`
    version: tuple[str, str] | None = None

    def file_names(self) -> list[str]:
        return [*(p.name for p in self.files), *self.made]


def numbers_of(row: dict, skip: set, prefix: str = "") -> dict:
    """The numbers of a table row. Its texts stay in the table: only names and words that this tool knows become tags."""
    found = {}
    for k, v in row.items():
        try:
            if k not in skip and math.isfinite(number := float(v)):
                found[prefix + k] = number
        except (TypeError, ValueError):
            pass
    return found


def settings_of(s: Study) -> dict:
    return {k: str(v) for k, v in s.known["values"].items() if isinstance(v, (int, float)) or k in SHOWN_SETTINGS}


def tables_of(s: Study) -> list[Path]:
    names = [f"{t}.csv" for t in (POLICY_TABLES if s.kind == "policy" else FAULT_TABLES)] + ["study.yaml", nightly.SEAL]
    if lost := [n for n in names if not (s.folder / n).is_file()]:
        stop(f"{s.folder} lacks {', '.join(lost)}")
    return [s.folder / n for n in names]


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
    # The steps between A and B only explain (protocol, change 56), so the answer is about B and C.
    judged = [r for r in compared if kinds[r["against"]] == "once" and kinds[r["policy"]] in ("scheduled", "pool")]
    better, others = [r for r in judged if r["verdict"] == "clearly better"], [r["policy"] for r in judged]
    basis = next(n for n, k in kinds.items() if k == "once")
    answer = (f"{' và '.join(r['policy'] for r in better)} chính xác hơn {basis} rõ ràng" if better else f"chưa thấy {' hoặc '.join(sorted(others))} dự báo chính xác hơn {basis}")
    note = "\n\n".join((
        f"Độ chính xác năm {s.year}: {answer}. Sai số là pinball, thấp hơn là tốt hơn.",
        markdown(["Cách làm", "Sai số", f"Độ phủ (mục tiêu {round(100 * (s.known['values']['quantiles'][-1] - s.known['values']['quantiles'][0]))}%)", "Lần huấn luyện trong năm", "Lần thay mô hình"],
                 [[what[r["policy"]], vn(float(r["pinball"]), 4), f"{vn(100 * float(r['coverage_80']), 1)}%", *(f"{float(r[k]):.0f}" if r[k] else "không có" for k in ("fits_in_the_year", "switches"))] for r in metrics]),
        markdown(["So", "Sai số giảm (âm là tăng)", "Khoảng tin cậy 95%", "Kết luận"],
                 [[f"{r['policy']} với {r['against']}", vn(float(r["gain"]), 4), f"{vn(float(r['gain_low']), 4)} đến {vn(float(r['gain_high']), 4)}", words["comparison_verdicts"][r["verdict"]]] for r in compared])))
    numbers, verdicts = {}, {}
    for r in compared:
        numbers, verdicts = numbers | numbers_of(r, {"policy", "against", "verdict"}, f"{r['policy']} vs {r['against']}/"), verdicts | {f"verdict {r['policy']} vs {r['against']}": r["verdict"]}
    main = Wanted(page, f"policy/{short}/comparison", f"1 · So sánh {', '.join(kinds)} năm {s.year}", note, {**s.tags, **verdicts, "kind": "comparison", "section": f"1 {s.year}", "answer": answer, "summary": note}, settings_of(s), numbers, tables_of(s))
    runs = [main]
    for i, r in enumerate(metrics, 2):
        runs.append(Wanted(page, f"policy/{short}/{r['policy']}", f"{i} · {what[r['policy']]}", f"Sai số {vn(float(r['pinball']), 4)}, độ phủ {vn(100 * float(r['coverage_80']), 1)}%. {what[r['policy']]}. Số liệu chép nguyên từ `metrics.csv`; các bảng nằm ở lượt \"{main.name}\".", {**s.tags, "kind": "policy", "policy": r["policy"]}, settings_of(s), numbers_of(r, {"policy"})))
    return runs


def csv_of(rows) -> bytes:
    return pd.DataFrame(rows).to_csv(index=False).encode()


def version_runs(s: Study, page: str, words: dict, uri: str) -> list[Wanted]:
    """What the versions of C show: three questions, and one run per version with the model itself."""
    if not (f := s.past):
        return []
    text, day, c, key = words["versions"], lambda d: pd.Timestamp(d).strftime("%d/%m/%Y"), f.policy, f"policy/{s.content[:12]}"
    model_of, registered = {v.number: capital(words["models"].get(v.model, v.model)) for v in f.versions}, f"platelet-demand-policy-study-{s.year}"
    verdict = {**words["comparison_verdicts"], past.TOO_SHORT: text["too_short"]}
    ask = lambda name, note, answer, made: Wanted(page, f"{key}/{name}", f"{c} · {text[name]['question']}", note, {**s.tags, "kind": "question", "policy": c, questions.QUESTION: text[name]["question"], questions.ANSWER: answer, questions.TOPIC: text["topic"]}, made=made)

    # was a retraining worth it
    def gain(r, what):
        low = r.get(f"{what}_gain_low")
        return [vn(r[f"{what}_gain"], 3) + (f" ({vn(low, 3)} đến {vn(r[f'{what}_gain_high'], 3)})" if low is not None else ""), verdict[r[f"{what}_verdict"]]]
    table = lambda rows: markdown(["Ngày", "Bản mới, bản cũ", "Số ngày so", "MAE giảm (95%)", "Theo MAE", "Pinball giảm (95%)", "Theo pinball"],
                                  [[day(r["retrained_on"]), f"{r['new_version']}, {r['old_version']}" + ("" if r["what"] == "retraining" else f" ({model_of[r['old_version']]} sang {model_of[r['new_version']]})"), r["days"], *gain(r, "mae"), *gain(r, "pinball")] for r in rows])
    plain, switched = ([r for r in f.retrainings if (r["what"] == "retraining") == same] for same in (True, False))
    count = lambda what: ", ".join(f"{n} lần {verdict[v]}" for v in verdict if (n := sum(r[f"{what}_verdict"] == v for r in plain)))
    answer = f"{len(plain)} lần. Theo MAE: {count('mae')}. Theo pinball: {count('pinball')}" if plain else text["retrainings"]["none"]
    note = "\n\n".join((f"{answer}.", *([table(plain)] if plain else []), *([f"**{text['retrainings']['switch']}**", table(switched)] if switched else []), text["retrainings"]["note"].format(shortest=f.shortest).strip()))
    runs, made = [], {past.RETRAININGS: csv_of(f.retrainings)}
    if f.retrainings:
        with tempfile.TemporaryDirectory(prefix="organize-mlflow-") as folder:
            past.draw(f.retrainings, [f"{day(r['retrained_on'])} · bản {r['new_version']} so với {r['old_version']}" + ("" if r["what"] == "retraining" else "\n(đổi mô hình)") + f"\n{r['days']} ngày" for r in f.retrainings], Path(folder, past.PICTURE))
            made[past.PICTURE] = Path(folder, past.PICTURE).read_bytes()
    runs.append(ask("retrainings", note, answer, made))

    # how did the data change
    level = lambda r, k="": "–" if r.get(f"{k}mean") is None or math.isnan(r[f"{k}mean"]) else f"{vn(r[f'{k}mean'], 1)} ± {vn(r[f'{k}spread'], 1) if not math.isnan(r[f'{k}spread']) else '–'}"
    part = lambda r, k: "–" if r[f"{k}last_day"] is None else f"{r[f'{k}days']} ngày, {level(r, k)}"
    first, last = f.learned[0], f.learned[-1]
    answer = f"Dữ liệu để học tăng từ {first['days']} lên {last['days']} ngày; nhu cầu trung bình của cả bản từ {vn(first['mean'], 1)} thành {vn(last['mean'], 1)} túi"
    note = "\n\n".join((f"{answer}.", markdown(["Học ngày", "Bản mô hình", "Dữ liệu từ, đến", "Cả bản", "Bản trước", "Ngày thiếu", "Phần mới thêm", "Phần thêm lần trước"],
                        [[day(r["learned_on"]), ", ".join(r["versions"]), f"{day(r['first_day'])}, {day(r['last_day'])}", part(r, ""), part(r, "before_"), r["missing_days"], "–" if r is first else f"{r['days_added']} ngày, {level(r, 'added_')}",
                          "–" if r in f.learned[:2] else f"{r['before_days_added']} ngày, {level(r, 'before_added_')}"] for r in f.learned]), text["data"]["note"].format(nights=f.night_count).strip()))
    runs.append(ask("data", note, answer, {past.DATA: f.data.to_csv(index=False).encode(), "data_of_the_versions.csv": csv_of(f.learned)}))

    # nights with a problem
    said = lambda r: "; ".join(text["problems"][p["what"]].format(detail=p["detail"]) for p in r["problems"])
    served = lambda r: text["nights"]["nothing_new"] if r["forecast"] is None else f"{vn(r['forecast'], 1)} túi, khoảng {vn(r['lower'], 1)} đến {vn(r['upper'], 1)}, bản {r['model_version']}"
    answer = text["nights"]["some"].format(n=len(f.nights), nights=f.night_count) if f.nights else text["nights"]["none"].format(nights=f.night_count)
    shown = f.nights[:40]
    note = "\n\n".join((f"{answer}.", *([markdown(["Đêm", "Chuyện gì xảy ra", "Hệ thống đưa ra"], [[day(r["night"]), said(r), served(r)] for r in shown])] if shown else []), *([text["nights"]["more"].format(n=len(f.nights) - len(shown), file=past.NIGHTS)] if len(f.nights) > len(shown) else []), text["nights"]["note"].strip()))
    table = [{**{k: v for k, v in r.items() if k != "problems"}, "what_happened": said(r)} for r in f.nights]
    runs.append(ask("nights", note, answer, {past.NIGHTS: csv_of(table) if table else b"night,model_version,lower,forecast,upper,what_happened\n"}))

    # the versions
    colors = [*proof.COLORS.values()]  # MLflow would draw them by chance, and two may look the same
    judged, data = {r["new_version"]: r for r in f.retrainings}, {n: r for r in f.learned for n in r["versions"]}
    for v in f.versions:
        r, d = judged.get(v.number), data[v.number]
        fit = r["what"] if r else "first model" if v.reason == "initial" else "blocked" if v.blocked else "shadow"
        params, days = {"model": v.model, "version": v.number, "learned_until": str(d["last_day"])}, f.inputs[v.number]
        note = text["version"].format(number=v.number, policy=c, year=s.year, model=model_of[v.number], fit=text["fits"][fit], day=day(v.day), days=d["days"], last=day(d["last_day"]), first_shown=day(days.index[0]) if len(days) else "–", last_shown=day(days.index[-1]) if len(days) else "–",
                                      code=past.load_code(uri, registered, v.number), uri=uri, name=registered, commit=s.known["commit"], data=s.known["data_dvc_md5"]).strip()
        numbers = {f"data_{k}": x for k, x in numbers_of(d, set()).items() if not k.startswith("before_") and (d is not first or "added" not in k)} | ({"compared_days": r["days"], **{k: x for k, x in numbers_of(r, {"days", "new_version", "old_version"}).items()}} if r else {})
        runs.append(Wanted(page, f"{key}/version-{v.number}", f"{c} · bản {v.number} · {v.day:%d/%m/%Y} · " + (f"so {r['days']} ngày" if r else text["short_fits"][fit].format(model=model_of[v.number])), note,
                           {**s.tags, "kind": "version", "policy": c, "mlflow.runColor": colors[(int(v.number) - 1) % len(colors)], "fit": fit, "learned_on": str(v.day.date()), **({"replaces": v.replaced} if v.replaced else {}), **({f"{k}_verdict": r[f"{k}_verdict"] for k in ("mae", "pinball")} if r else {})},
                           params, numbers, made={past.DAYS: days.to_csv().encode(), past.FORECASTS: f.pairs[v.number].to_csv().encode()}, parent=f"{key}/retrainings" if r else f"{key}/{c}", model=v.folder, version=(registered, v.number)))
    return runs


def fault_runs(s: Study, page: str, words: dict) -> list[Wanted]:
    summary, criteria, verdicts = s.table("summary"), s.table("criteria"), [r for r in s.table("verdicts") if r["verdict"]]
    policies, kinds, short = s.known["values"]["policies"], [*nightly.FAULTS, faults.OUTAGE], s.content[:12]
    day, first = s.known["fault_day_of_month"], s.known["fault_day_of_month"] == faults.main_day()
    order, extra = (3, "") if first else (4, f", ngày {day}")
    main = {(r["policy"], r["fault"]): r for r in summary if r["check"] == faults.main_check(s.known["values"], r["policy"])}
    base = next(p for p, k in policies.items() if k == "once")
    judging = list(dict.fromkeys(r["policy"] for r in verdicts))
    if unknown := {r["verdict"] for r in verdicts} - {*VERDICTS}:
        stop(f"{s.folder}: unknown verdicts {sorted(unknown)}")

    def bad(p, f):
        return int(float(main[p, f]["wrong_days"])) + int(float(main[p, f]["missing_days"]))

    def cell(p, f):
        return f"{bad(p, f)} ngày; {int(float(main[p, f]['recovered']))}/{int(float(main[p, f]['injected']))}" if (p, f) in main else "không đưa lỗi vào được"

    # Short, for the description of the page: all days of the month must fit into it.
    parts = []
    for p in judging:
        found = {v: [words["faults"][r["fault"]] for r in verdicts if (r["policy"], r["verdict"]) == (p, v)] for v in VERDICTS}
        parts.append(f"{p}: " + ", ".join(f"{v} ở {len(f)}" + (f" ({', '.join(f)})" if v == faults.MORE else "") for v, f in found.items() if f))
    brief = f"**Khi dữ liệu có lỗi, ngày {day} mỗi tháng{'' if first else ' (kết quả phụ)'}.** Trên {len(kinds)} loại lỗi, so với {base}: {'; '.join(parts)}."

    judged = Counter(r["result"] for r in criteria if r["policy"] != "all" and r["result"] != "report")  # "all" is the row about the whole table
    failed = sorted({f"{r['goal']} ({r['policy']})" for r in criteria if r["policy"] != "all" and r["result"] == "failed"})
    note = "\n\n".join((
        f"Khi đưa lỗi vào ngày {day} mỗi tháng năm {s.year}{'' if first else ' (kết quả phụ, để xem ngày đưa lỗi có quan trọng không)'}. Mỗi ô: số ngày dự báo sai hoặc thiếu trong cả năm; số lần khôi phục trên số lần đưa lỗi. {base} được người kiểm tra mỗi tuần, các chính sách khác tự báo.",
        markdown(["Lỗi", *policies], [[capital(words["faults"][f]), *(cell(p, f) for p in policies)] for f in kinds]),
        markdown([f"Kết luận so với {base}", *judging], [[capital(words["faults"][f]), *(next((r["verdict"] for r in verdicts if (r["policy"], r["fault"]) == (p, f)), "") for p in judging)] for f in kinds]),
        f"Tiêu chí có mức đạt: {judged['passed']} dòng đạt, {judged['failed']} không đạt, {judged['incomplete']} chưa đủ bằng chứng." + (f" **Không đạt:** {'; '.join(failed)}." if failed else "")))
    comparison = f"{'6' if first else '8'} · Kết luận phần lỗi năm {s.year}{extra}"
    clean = lambda text: re.sub(r"[^\w./: -]", "", text)  # MLflow allows only some signs in the name of a metric
    numbers = {clean(f"{r['policy']}/{r['goal']}/{k}"): float(r[k]) for r in criteria for k in ("hits", "of") if r[k]}
    results = {clean(f"{r['goal']}/{r['policy']}"): r["result"] for r in criteria if r["result"] != "report"}
    runs = [Wanted(page, f"fault/{short}/comparison", comparison, note, {**s.tags, "kind": "comparison", "section": f"{order} {day:02d}", "summary": brief}, settings_of(s) | {"fault_day_of_month": str(day)} | results, numbers, tables_of(s))]
    for f in kinds:
        numbers = {}
        for r in summary:
            if r["fault"] == f:
                numbers |= numbers_of(r, {"policy", "check", "scenario", "fault", "day_of_the_month"}, f"{r['policy']} {clean(r['check'])}/")
        said_ = {f"verdict {r['policy']} vs {base}": r["verdict"] for r in verdicts if r["fault"] == f}
        first_line = "Số ngày sai hoặc thiếu: " + ", ".join(f"{p} {bad(p, f)}" if (p, f) in main else f"{p} không thử được" for p in policies)
        table = markdown(["Chính sách", "Kết quả"], [[p, cell(p, f)] for p in policies])
        runs.append(Wanted(page, f"fault/{short}/{f}", f"{'7' if first else '9'} · Lỗi {words['faults'][f]}{extra}", f"{first_line}.\n\n{table}\n\nMỗi ô: số ngày sai hoặc thiếu; số lần khôi phục trên số lần đưa lỗi. Số liệu chép nguyên từ `summary.csv`; các bảng nằm ở lượt \"{comparison}\".", {**s.tags, **said_, "kind": "fault", "fault": f}, settings_of(s), numbers))
    return runs


# --- the plan -------------------------------------------------------------------------------------------------------
def questions_of(config: dict) -> list[str]:
    """The pages with decisions, in their order."""
    return [p for p in config["pages"] if p in config["questions"]]


@dataclass
class Step:
    text: str
    entry: dict  # for the journal: what is changed, with its old value
    do: Callable[["Plan"], None]


class Plan:
    """Compares the store with what is wanted. Every phase reads the store again, so that a second run finds nothing to do."""

    def __init__(self, store: Store, url: str, studies: list[Study], artifacts: Path | None = None):
        self.files, self.found = proof.Files(store.client, store.uri, artifacts), {}
        self.store, self.url, self.config = store, url.rstrip("/"), read(PAGES)
        self.pages, self.journal = self.config["pages"], None
        decisions = Decisions(store, self.pages)
        self.answers, self.chosen = answers(decisions, self.config)
        self.marks = {}  # what this session has marked as accepted
        # A basis comparison that was made again has several decisions, and only the newest holds.
        self.accepted = {k: list(decisions.basis().values()) if k == "basis" else [r for r in found if r.data.tags.get("verdict") != "failed"] for k, found in decisions.found.items()}
        self.accepted["basis"] += [r for r in decisions.found["basis"] if r.data.tags.get("round") == "final"]
        self.tuned = self.settings_tried()
        self.archive = {n: (g, purpose) for g, names in self.config["archive"].items() for n, purpose in names.items()}
        self.imports = [w for s in studies for w in (policy_runs if s.kind == "policy" else fault_runs)(s, f"results_{s.year}", self.config)]
        address = store.uri if store.uri.startswith("http") else self.url  # for code that is run beside the server
        self.imports += [w for s in studies for w in version_runs(s, f"results_{s.year}", self.config, address)]
        known = {p["name"] for p in self.pages.values()} | set(self.archive)
        self.unknown = [e.name for e in store.experiments.values() if e.lifecycle_stage == "active" and e.name not in known]
        for p in self.pages.values():
            if "old_name" in p:  # made by a study tool
                continue
            if (e := store.experiments.get(p["name"])) and PAGE not in e.tags:
                stop(f"an experiment named {p['name']!r} exists and was not made by this tool")

    # links
    def id_of(self, page: str) -> str:
        e = self.store.active(self.pages[page]["name"])
        return e.experiment_id if e else NEW

    def view(self, page: str, key: str) -> str:
        return f"{self.url}/#/experiments/{self.id_of(page)}/runs?viewStateShareKey={key}&workflowType=machine_learning"

    def run_link(self, experiment: str, run: str) -> str:
        return f"{self.url}/#/experiments/{experiment}/runs/{run}?workflowType=machine_learning"

    # phase 0
    def rename(self) -> list[Step]:
        """The old names of the experiments and of the tags of this tool become those of today."""
        steps, client, store = [], self.store.client, self.store
        for i, old in store.old_names.items():
            new = next(e.name for e in store.experiments.values() if e.experiment_id == i)
            steps.append(Step(f"rename the experiment {old!r} to {new!r}", {"kind": "rename experiment", "id": i, "name": new, "old": old, "new": new}, lambda plan, i=i, new=new: client.rename_experiment(i, new)))
        changes = [*store.old_tags]
        ids = [e.experiment_id for e in store.experiments.values() if e.lifecycle_stage == "active"]
        for what, found in (("run", raw_runs(client, ids)), ("model", every(client.search_registered_models)), ("version", every(client.search_model_versions))):
            for x in found:
                i, tags = (x.info.run_id, x.data.tags) if what == "run" else (x.name if what == "model" else [x.name, str(x.version)], x.tags)
                changes += [{"what": what, "id": i, "old": k, "new": OLD_KEYS[k], "value": tags[k]} for k in sorted(OLD_KEYS.keys() & tags.keys())]
        if changes:
            def move(plan):
                for c in changes:
                    move_tag(client, c, c["old"], c["new"])
            steps.append(Step(f"give {len(changes)} tags of this tool their plain keys (thesis.* becomes workbench.*)", {"kind": "tag keys", "name": "tags", "changes": changes}, move))
        return steps

    # phase 1
    def make_pages(self) -> list[Step]:
        steps = []
        for page, p in self.pages.items():
            e = self.store.experiments.get(p["name"])
            if (e and e.lifecycle_stage == "active") or "old_name" in p or (page.startswith("results_") and not any(w.page == page for w in self.imports) and e is None):
                continue
            if e:  # taken back by an earlier undo
                if page.startswith("results_") and not any(w.page == page for w in self.imports):
                    continue
                steps.append(Step(f"open the page {p['name']!r} again", {"kind": "reopen", "id": e.experiment_id, "name": p["name"], "tags": dict(e.tags), "runs": {r.info.run_id: {"wrote": look_of(r), "note": r.data.tags.get(NOTE)} for r in self.store.runs([e.experiment_id])}}, lambda plan, i=e.experiment_id: plan.store.client.restore_experiment(i)))
            else:
                entry = {"kind": "create", "name": p["name"], "tags": {PAGE: page, KIND: "custom_model_development"}}
                steps.append(Step(f"create the page {p['name']!r}", entry, lambda plan, entry=entry: plan.create(entry)))
        return steps

    def create(self, entry: dict) -> None:
        entry["tags"][BY] = self.journal.id
        self.journal.save()
        # A server knows where its files belong. For a database file they go beside it, and not into the current folder.
        place = {"artifact_location": (path.parent / f"{path.stem}-artifacts" / entry["tags"][PAGE]).as_uri()} if (path := database(self.store.uri)) else {}
        entry["id"] = self.store.client.create_experiment(entry["name"], tags=entry["tags"], **place)
        self.journal.save()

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
            if too_long := [k for k, v in {**w.tags, NOTE: airy(w.note)}.items() if len(v) > LONGEST["run"]]:
                stop(f"{', '.join(too_long)} of the run {w.name!r} is too long for MLflow, which keeps {LONGEST['run']} signs")
            for r in mine:
                if r not in whole[:1] and r.info.lifecycle_stage == "active":  # an import that was stopped halfway
                    steps.append(Step(f"put aside the unfinished run {r.info.run_name!r}", {"kind": "drop run", "id": r.info.run_id, "name": r.info.run_name}, lambda plan, i=r.info.run_id: plan.store.client.delete_run(i)))
            if w.page.startswith("results_"):
                family, content, _ = w.key.split("/", 2)
                other = [k for k, found in kept[w.page].items() if k.startswith(f"{family}/") and k.split("/")[1] != content and any(r.info.status == "FINISHED" and r.data.tags.get("fault_day") == w.tags.get("fault_day") for r in found)]
                if other:
                    stop(f"{self.pages[w.page]['name']!r} already holds another {family} study ({other[0]}). Undo that import first")
            if not whole:
                entry = {"kind": "run", "key": w.key, "page": self.pages[w.page]["name"], "name": w.name, "note": airy(w.note), "files": w.file_names(), "folders": ["model"] if w.model else []}
                steps.append(Step(f"{'write' if w.page == 'start' else 'import'} the run {w.name!r} into {self.pages[w.page]['name']!r} ({len(w.metrics)} numbers, {len(w.file_names())} files{', a saved model' if w.model else ''})", entry, lambda plan, w=w, entry=entry: plan.write_run(w, entry)))
            elif whole[0].info.lifecycle_stage == "deleted":
                steps.append(Step(f"open the run {w.name!r} again", {"kind": "reopen run", "id": whole[0].info.run_id, "name": w.name, "wrote": look_of(whole[0]), "note": whole[0].data.tags.get(NOTE)}, lambda plan, i=whole[0].info.run_id: plan.store.client.restore_run(i)))
        return steps

    def write_run(self, w: Wanted, entry: dict) -> None:
        client, experiment = self.store.client, self.id_of(w.page)
        tags = {**w.tags, KEY: w.key, BY: self.journal.id, NOTE: airy(w.note), "import_date": datetime.now(UTC).isoformat(timespec="seconds")}
        if w.parent:
            tags[questions.PARENT] = next(r for r in self.kept(w.page)[w.parent] if r.info.status == "FINISHED").info.run_id
        entry["wrote"] = {"name": w.name, "tags": {k: v for k, v in tags.items() if k not in (NOTE, "import_date")}, "params": w.params, "metrics": {k: repr(float(v)) for k, v in w.metrics.items()}}
        self.journal.save()
        run = client.create_run(experiment, tags=tags, run_name=w.name).info.run_id
        now = int(time.time() * 1000)
        metrics, params = [Metric(k, v, now, 0) for k, v in w.metrics.items()], [Param(k, v) for k, v in w.params.items()]
        for i in range(0, len(metrics), 500):
            client.log_batch(run, metrics=metrics[i:i + 500])
        for i in range(0, len(params), 100):
            client.log_batch(run, params=params[i:i + 100])
        for path in w.files:
            client.log_artifact(run, str(path), "study")
        with tempfile.TemporaryDirectory(prefix="organize-mlflow-") as folder:
            for name, content in w.made.items():
                (path := Path(folder, name)).write_bytes(content)
                client.log_artifact(run, str(path), "study")
        if w.model:
            client.log_artifacts(run, str(w.model), "model")
        client.set_terminated(run, "FINISHED")

    # phase 3
    def register(self) -> list[Step]:
        """The saved models of the imported versions, under the numbers they had in the study."""
        steps, client = [], self.store.client
        there = {m.name: m for m in client.search_registered_models(max_results=1000)}
        for name in dict.fromkeys(w.version[0] for w in self.imports if w.version):
            mine = [w for w in self.imports if w.version and w.version[0] == name]
            policy = mine[0].tags["policy"]
            if name not in there:
                note = self.config["versions"]["registered"].format(policy=policy, year=mine[0].tags["study_year"], count=len(mine)).strip()
                steps.append(Step(f"register the model {name!r}", {"kind": "register", "name": name, "note": note}, lambda plan, n=name, note=note: plan.store.client.create_registered_model(n, tags={BY: plan.journal.id}, description=note)))
            elif BY not in neutral(there[name].tags):
                stop(f"a registered model named {name!r} exists and was not made by this tool")
            known = {str(v.version) for v in client.search_model_versions(f"name = '{name}'")} if name in there else set()
            for w in mine:
                if w.version[1] not in known:
                    steps.append(Step(f"register version {w.version[1]} of {name!r}", {"kind": "version", "name": name, "version": w.version[1], "note": w.note}, lambda plan, w=w: plan.add_version(w)))
        return steps

    def add_version(self, w: Wanted) -> None:
        run = next(r for r in self.kept(w.page)[w.key] if r.info.status == "FINISHED")
        made = self.store.client.create_model_version(w.version[0], f"{run.info.artifact_uri}/model", run.info.run_id, tags={BY: self.journal.id}, description=w.note)
        if str(made.version) != w.version[1]:
            stop(f"MLflow gave the number {made.version} to version {w.version[1]} of {w.version[0]!r}")

    # phase 4
    def start_note(self) -> str:
        table = []
        for page, p in self.pages.items():
            if page == "start":
                continue
            if page.startswith("results_"):
                sections = self.sections(page)
                link = f"[{p['title']}]({self.view(page, 'results')})" if sections else p["title"]
                table.append(f"| {link} | {p['question']} | {capital(self.short(sections)) if sections else p['pending'].format(report=self.config['report'])} |")
            else:
                table.append(f"| [{p['title']}]({self.view(page, 'decisions')}) | {p['question']} | {capital(p['answer'].format_map(self.answers))} |")
        guide = self.kept("start").get("guide/archive", [])
        link = self.run_link(self.id_of("start"), guide[0].info.run_id if guide else NEW_RUN)
        return self.pages["start"]["note"].format_map({**self.answers, "rows": "\n".join(table), "decisions": DECISIONS, "trials": TRIALS, "archived_count": sum(n in self.store.experiments for n in self.archive), "archive_link": link, "report": self.config["report"]}).strip()

    def sections(self, page: str) -> list[tuple[str, str, str | None]]:
        """(order, short text with a link to its tables, short answer) of every comparison run that the page has or will get."""
        there = {k: found[0] for k, found in self.kept(page).items() if found[0].data.tags.get("kind") == "comparison"}
        found = [(r.data.tags, r.info.run_id) for r in there.values()] + [(w.tags, NEW_RUN) for w in self.imports if w.page == page and w.tags["kind"] == "comparison" and w.key not in there]
        return sorted(((t["section"], f"{t['summary']}\n\n[Bảng đầy đủ và các tệp CSV]({self.run_link(self.id_of(page), run)})", t.get("answer")) for t, run in found), key=lambda x: x[0])

    @staticmethod
    def short(sections) -> str:
        return next((a for _, _, a in sections if a), "chỉ có phần lỗi, chưa có phần so chính sách")

    def note_of(self, page: str) -> str:
        if page == "start":
            return self.start_note()
        p = self.pages[page]
        links = {"decisions": DECISIONS, "trials": TRIALS, "decision_link": self.view(page, "decisions"), "trial_link": self.view(page, "trials"), "question": p["question"],
                 "views": " · ".join(f"[{label}]({self.view(page, key)}&compareRunsMode=CHART)" for key, label, *_ in ([] if page.startswith("results_") else self.chart_views(page)))}
        if page.startswith("results_"):
            sections = self.sections(page)
            return p["note"].format_map({"answer": self.short(sections), "sections": "\n\n".join(text for _, text, _ in sections),
                                            "inside": self.config["versions"]["page"].format(policy="C", views=" · ".join(f"[{label}]({self.view(page, key)}&compareRunsMode=CHART)" for key, label, *_ in views)) if (views := self.chart_views(page)) else ""}).strip()
        opened = {f"{k}_link": self.run_link(r.info.experiment_id, r.info.run_id) for k, r in self.chosen.items()}
        return p["note"].format_map({**self.answers, **opened, **links, "run_link": opened.get(f"{page}_link")}).strip()

    def settings_tried(self) -> dict[str, list[str]]:
        """The parameters that were varied, of every model that was tuned over more than one setting."""
        tried = {}
        for r in self.trials("models"):
            if r.data.tags.get("step") == "tuning on 2017":
                tried.setdefault(r.data.params["model"], []).append({k: v for k, v in r.data.params.items() if k.startswith("hp_")})
        found = {}
        for model, settings in tried.items():
            columns = {k: tuple(s.get(k) for s in settings) for k in settings[0]}
            varied = {v: k for k, v in reversed(columns.items()) if len(set(v)) > 1}  # of two that always agree, the first
            if varied:
                found[model] = [k for k in columns if k in varied.values()]
        return found

    def views_of(self, page: str) -> dict:
        view = questions.saved_view
        if page == "start":
            return view("results", "Đọc từ đây", "attributes.Description", "", BY_NAME, True)
        if page.startswith("results_"):
            found = view("results", "Kết luận trước, chi tiết sau", "attributes.Description tags.study_started tags.study_commit", "tags.kind != 'version'", BY_NAME, True)
            for key, label, *rest in self.chart_views(page):
                found |= view(key, label, *rest)
            return found
        more = {"predictors": "params.model tags.round tags.candidate tags.outcome", "models": "params.model tags.step tags.settings tags.outcome", "cadence": "params.model params.cadence_days tags.role tags.outcome",
                "thresholds": "tags.test params.starting_model metrics.switches", "basis": "tags.test tags.period params.model"}[page]
        first = "tags.topic tags.question tags.answer params.candidates" if page == "basis" else "tags.question tags.answer params.candidates"
        found = view("decisions", DECISIONS, first, f"tags.kind = 'decision' and tags.`{ACCEPTED}` = 'yes' and attributes.status = 'FINISHED'", "tags.`topic`" if page == "basis" else "tags.`question`", True) | \
            view("trials", TRIALS, f"{more} metrics.pinball metrics.mae metrics.coverage_80 metrics.mean_width", "tags.kind = 'trial'", "metrics.`pinball`", True)
        for key, label, *rest in self.chart_views(page):
            found |= view(key, label, *rest)
        return found

    def chart_views(self, page: str) -> list[tuple]:
        """The arguments of `saved_view` for every view of a page that opens with charts."""
        bar, line, scatter, by = questions.bar, questions.line, questions.scatter, "metrics.`pinball`"
        over_time = ("Sai số và độ phủ của 28 ngày gần nhất, theo ngày", [line(proof.ERROR_28), line(proof.COVERAGE_28)])
        if page == "cadence":
            mine = f"tags.kind = 'trial' and params.model = '{self.answers['start_model']}'"
            return [("compare", "So sánh lịch huấn luyện", "metrics.vs_no_retrain_gain_pct metrics.vs_no_retrain_gain metrics.vs_no_retrain_gain_low metrics.vs_no_retrain_gain_high metrics.pinball metrics.fits", mine, "metrics.`vs_no_retrain_gain`", False,
                     [("Giảm bao nhiêu % sai số nhờ huấn luyện lại? (dưới 0: kém hơn)", [bar("vs_no_retrain_gain_pct"), scatter("fits", "vs_no_retrain_gain_pct")])]),
                    ("time", "Theo thời gian", "metrics.mae metrics.coverage_80", f"{mine} and tags.{OVER_TIME} = 'yes'", by, True, [over_time])]
        if page.startswith("results_"):
            if not any(w.page == page and w.version for w in self.imports) and not any(found[0].data.tags.get("kind") == "version" for found in self.kept(page).values()):
                return []
            return [("retrainings", "Từng lần huấn luyện lại", "tags.replaces metrics.compared_days metrics.mae_gain metrics.mae_gain_low metrics.mae_gain_high tags.mae_verdict metrics.pinball_gain metrics.pinball_gain_low metrics.pinball_gain_high tags.pinball_verdict", "tags.kind = 'version' and tags.fit = 'retraining'", BY_NAME, True,
                     [("Bản mới giảm bao nhiêu sai số? (dưới 0: kém hơn)", [bar("mae_gain"), bar("pinball_gain")])]),
                    ("versions", "Các bản mô hình và dữ liệu", "params.model tags.fit metrics.data_days metrics.data_mean metrics.data_spread metrics.data_days_added metrics.data_added_mean metrics.data_added_spread metrics.data_missing_days", "tags.kind = 'version'", BY_NAME, True,
                     [("Phần dữ liệu mới thêm khác trước thế nào?", [bar("data_added_mean"), bar("data_added_spread")])])]
        if page != "models":
            return []
        scored, holidays = "tags.step = 'score on 2018' and tags.kind = 'trial'", sum(d.year == 2018 for d in proof.holidays_of(study.HOLIDAYS))
        return [("compare", "So sánh", "metrics.pinball metrics.vs_ma7_gain metrics.mae metrics.coverage_80 metrics.mean_width", scored, by, True,
                 [("Giảm bao nhiêu sai số so với mốc so?", [bar("vs_ma7_gain"), bar("mae")]), ("Khoảng dự báo có chứa đủ 80% số ngày không?", [bar("coverage_80"), scatter("mean_width", "coverage_80")])]),
                ("time", "Theo thời gian", "metrics.mae metrics.coverage_80", f"{scored} and tags.{OVER_TIME} = 'yes'", by, True, [over_time]),
                ("where", "Sai ở đâu", " ".join(f"metrics.{what}_{g}" for g in proof.GROUPS for what in ("mae", "days")), scored, by, True,
                 [("Sai số trung bình theo nhóm ngày (MAE, túi)", [bar(f"mae_{g}") for g in proof.GROUPS if g != "holiday"]),
                  (f"Ngày lễ: chỉ {holidays} ngày, quá ít để xếp hạng mô hình", [bar("mae_holiday"), bar("coverage_holiday")]), ("Ba mức dự báo có đúng tỷ lệ không? (đúng: 0,1 và 0,9)", [bar("below_q10"), bar("below_q90")])]),
                *((f"tuning_{m}", f"Tinh chỉnh {capital(self.config['models'][m])}", " ".join(f"params.{p}" for p in varied) + " metrics.pinball metrics.mae metrics.fit_seconds", f"tags.step = 'tuning on 2017' and params.model = '{m}' and tags.kind = 'trial'", by, True,
                   [("Thiết lập nào cho sai số thấp nhất năm 2017?", [questions.parallel(varied, ["pinball"]), scatter("fit_seconds", "pinball")])]) for m, varied in sorted(self.tuned.items()))]

    def tag_step(self, target: str, id_: str, name: str, key: str, old: str | None, new: str) -> list[Step]:
        if old == new:
            return []
        if len(new) > LONGEST[target]:
            stop(f"{key} of {name!r} has {len(new)} signs, and MLflow keeps {LONGEST[target]}")
        what = {NOTE: "the description", KIND: "the kind (model training)"}.get(key, f"the saved view {key.rsplit('.', 1)[1]!r}" if "sharedViewState" in key else f"the tag {key}")
        setter = {"experiment": "set_experiment_tag", "run": "set_tag"}[target]
        return [Step(f"{'set' if old is None else 'change'} {what} of {name!r}", {"kind": f"{target} tag", "id": id_, "name": name, "key": key, "old": old, "new": new}, lambda plan: plan.set_tag(setter, id_, key, new))]

    def set_tag(self, setter: str, id_: str, key: str, new: str) -> None:
        getattr(self.store.client, setter)(id_, key, new)
        if key == ACCEPTED:
            self.marks[id_] = new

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
                steps += self.tag_step("experiment", e.experiment_id if e else NEW, p["name"], key, tags.get(key), new)
        for page, runs in self.accepted.items():
            for run in runs:
                now = self.marks.get(run.info.run_id, run.data.tags.get(ACCEPTED))
                steps += self.tag_step("run", run.info.run_id, run.info.run_name, ACCEPTED, now, "yes")
        kept = self.kept("start")
        for w in self.guides():
            for r in kept.get(w.key, [])[:1]:
                steps += self.tag_step("run", r.info.run_id, w.name, NOTE, r.data.tags.get(NOTE), airy(w.note))
        return steps

    # phase 5
    def trials(self, page: str) -> list:
        e = self.store.active(self.pages[page]["name"])
        return self.store.runs([e.experiment_id], ViewType.ACTIVE_ONLY, "tags.kind = 'trial' and attributes.status = 'FINISHED'")

    def label(self, text: str, name: str, wanted: list[tuple]) -> list[Step]:
        """One step for many labels of runs. `wanted`: (run, key, value). Nothing if all are there."""
        changes = [{"id": r.info.run_id, "key": k, "old": r.data.tags.get(k), "new": v} for r, k, v in wanted if r.data.tags.get(k) != v]
        if long := [c["key"] for c in changes if len(c["new"]) > LONGEST["run"]]:
            stop(f"{long[0]} of {name!r} is too long for MLflow, which keeps {LONGEST['run']} signs")

        def do(plan):
            for c in changes:
                plan.store.client.set_tag(c["id"], c["key"], c["new"])
        return [Step(text.format(n=len({c["id"] for c in changes})), {"kind": "run tags", "name": name, "changes": changes}, do)] if changes else []

    def ask(self) -> list[Step]:
        """The question, answer and topic of every accepted decision, and the decision of every trial."""
        steps, words = [], self.config
        chosen = {k: json.loads(r.data.params["chosen"]) for k in ("predictors", "basis") for r in self.accepted[k] if r.data.tags.get("round") == "final"}
        repeated = f"{sum(set(v) != set(chosen['predictors'].get(m, ())) for m, v in chosen['basis'].items())} trong {len(chosen['basis'])} mô hình có bộ biến khác" if len(chosen) == 2 else ""
        for page in questions_of(words):
            name = self.pages[page]["name"]
            fresh = {r.info.run_id: r for r in self.store.runs([self.id_of(page)], ViewType.ACTIVE_ONLY, "attributes.status = 'FINISHED'")}
            accepted = [fresh[r.info.run_id] for r in self.accepted[page]]
            known = questions.decisions_by_key(page, accepted)
            said = {r.info.run_id: questions.asked(page, r, words, self.pages[page]["answer"].format_map(self.answers), repeated) for r in accepted}
            steps += self.label(f"write question, answer and topic on {{n}} decisions of {name!r}", name, [(r, k, v) for r in accepted for k, v in said[r.info.run_id].items()])
            below, alone = {}, {}
            for r in fresh.values():
                if r.data.tags.get("kind") == "trial":
                    parent, reason = questions.parent_of(page, r, known, words["not_linked"])
                    (below.setdefault(parent.info.run_id, []) if parent else alone.setdefault(reason, [])).append(r)
                elif page == "basis" and r.data.tags.get("round") not in (None, "final") and ("final", "") in known:
                    below.setdefault(known["final", ""].info.run_id, []).append(r)
            for parent, runs in below.items():
                steps += self.label(f"put {{n}} runs under {said[parent][questions.QUESTION]!r}", said[parent][questions.QUESTION], [(r, questions.PARENT, parent) for r in runs])
            for reason, runs in alone.items():
                steps += self.label(f"say of {{n}} trials of {name!r} why they belong to no single question: {reason}", reason, [(r, questions.UNLINKED, reason) for r in runs])
        return steps

    def rename_trials(self) -> list[Step]:
        """`in use` in the name of a trial meant the model that this trial took as given, not the one of Production."""
        steps = []
        for r in self.trials("basis"):
            if found := re.fullmatch(r"alerts · (\w+) in use · (\d{4})", r.info.run_name):
                i, old, new = r.info.run_id, r.info.run_name, f"alerts · with {found[1]} · {found[2]}"
                steps += self.label(f"keep the old name of {old!r} in a tag", new, [(r, OLD_NAME, old)])
                steps.append(Step(f"rename {old!r} to {new!r}", {"kind": "rename", "id": i, "name": new, "old": old, "new": new}, lambda plan, i=i, new=new: plan.store.client.update_run(i, name=new)))
        return steps

    # phase 6
    def prove(self) -> list[Step]:
        """The evidence of every compared model of steps 2 and 3, and its readable name."""
        scored = [r for r in self.trials("models") if r.data.tags.get("step") == "score on 2018"]
        steps, compared = [], [("models", r) for r in scored] + [("cadence", r) for r in self.trials("cadence")]
        if not compared:
            return []
        if len(yardstick := [r for r in scored if r.data.params.get("model") == proof.YARDSTICK]) != 1:
            stop(f"{self.pages['models']['name']} has {len(yardstick)} finished runs of the yardstick, and there must be one")
        for page, r in compared:
            model, i = r.data.params["model"], r.info.run_id
            shown = capital(self.config["models"][model])
            if page == "cadence":
                days = r.data.tags["cadence_days"]
                often = {"0": "không huấn luyện lại", "1": "mỗi ngày"}.get(days, f"{days} ngày một lần")
                name, title = f"{capital(often)} · {shown}", f"{shown}, {often if days == '0' else f'huấn luyện lại {often}'}"
            else:
                name, title = shown, shown if model == proof.YARDSTICK else f"{shown}, huấn luyện lại {r.data.params['refit_days']} ngày một lần"
            if i not in self.found:
                self.found[i] = proof.evidence_of(self.files, r, yardstick[0], model, title, study.HOLIDAYS)
            e, tags = self.found[i], r.data.tags
            if tags.get(MARK) not in (None, e.mark):
                stop(f"the evidence of {name!r} was made from other files or by another version, and MLflow cannot take metrics back")
            wrong = [k for k, v in e.last().items() if k in r.data.metrics and not math.isclose(r.data.metrics[k], v, rel_tol=1e-9, abs_tol=1e-12)]
            if wrong:
                stop(f"{wrong[0]} of the run {name!r} exists with another value")
            before = tags.get(NOTE)
            note = airy(e.note())
            wanted = {OLD_NAME: tags.get(OLD_NAME, r.info.run_name), ALGORITHM: model, NOTE: before if before and before.startswith(note) else f"{note}\n\n{before}" if before else note}
            if page == "models":
                wanted["mlflow.runColor"] = e.color
            if (page == "models" and model in (self.answers["start_model"], proof.YARDSTICK)) or (page == "cadence" and model == self.answers["start_model"] and tags["cadence_days"] in ("0", self.answers["cadence"])):
                wanted[OVER_TIME] = "yes"
            steps += self.label(f"describe {name!r} and keep its old name in a tag", name, [(r, k, v) for k, v in wanted.items()])
            if r.info.run_name != name:
                steps.append(Step(f"rename {r.info.run_name!r} to {name!r}", {"kind": "rename", "id": i, "name": name, "old": r.info.run_name, "new": name}, lambda plan, i=i, name=name: plan.store.client.update_run(i, name=name)))
            if tags.get(MARK) is None:
                entry = {"kind": "evidence", "id": i, "name": name, "mark": e.mark, "metrics": sorted(e.last()), "files": e.files()}
                steps.append(Step(f"add {len(e.last())} metrics and {len(e.files())} files to {name!r} (these stay after an undo)", entry, lambda plan, r=r, e=e: plan.write_evidence(r, e)))
        return steps

    def write_evidence(self, run, e: proof.Evidence) -> None:
        metrics = e.metrics()
        for i in range(0, len(metrics), 1000):  # a metric that is there already with the same day and value is not written twice
            self.store.client.log_batch(run.info.run_id, metrics=metrics[i:i + 1000])
        with tempfile.TemporaryDirectory(prefix="organize-mlflow-") as folder:
            for path in e.write(Path(folder)):
                self.files.write(run, path)
        self.store.client.set_tag(run.info.run_id, MARK, e.mark)  # last, so that a half-written run is written again

    # phase 7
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

    # phase 8
    def mark_models(self) -> list[Step]:
        steps, label = [], "Lịch sử: mô hình của lần chạy lại năm 2018 với thiết kế cũ. Không dùng cho hệ thống hiện tại."
        for m in self.store.client.search_registered_models(max_results=1000):
            if m.name not in self.config["archived_models"]:
                continue
            if (old := neutral(m.tags).get(GENERATION)) != (new := self.config["generations"]["first"]["label"]):
                steps.append(Step(f"tag the registered model {m.name!r} as historical", {"kind": "model tag", "name": m.name, "key": GENERATION, "old": old, "new": new}, lambda plan, n=m.name, v=new: plan.store.client.set_registered_model_tag(n, GENERATION, v)))
            if not (m.description or "").startswith(label):
                new = f"{label}\n\n{m.description or ''}".strip()
                steps.append(Step(f"add a line to the description of the registered model {m.name!r}", {"kind": "model description", "name": m.name, "old": m.description, "new": new}, lambda plan, n=m.name, v=new: plan.store.client.update_registered_model(n, v)))
        return steps

    # phase 9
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

    PHASES = (("Names", rename), ("Pages", make_pages), ("Runs", make_runs), ("Saved models", register), ("Descriptions and views", describe), ("Questions", ask), ("Trial names", rename_trials), ("Evidence", prove), ("Archive", put_away), ("Registered models", mark_models), ("Order", sort_pages))

    def steps(self) -> list[tuple[str, list[Step]]]:
        found = [(title, phase(self)) for title, phase in self.PHASES]
        if any(s for _, s in found[:-1]) and not found[-1][1] and any(s.entry["kind"] in ("create", "reopen") for s in found[1][1]):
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
        j = cls(path, {"id": uuid.uuid4().hex, "tag_keys": "workbench", "store": store.uri, "experiments_made_at": store.identity(), "begun": datetime.now(UTC).isoformat(timespec="seconds"), "finished": None, "backup": backup,
                       "tool_commit": study.git("rev-parse", "HEAD"), "planned": [s.text for s in steps], "done": []})
        j.save()
        return j

    @classmethod
    def load(cls, path: Path, store: Store) -> Journal:
        """Only for the store it was written for: numbers and names of experiments are the same in many stores."""
        if not path.is_file():
            stop(f"there is no journal {path}")
        j = cls(path, json.loads(path.read_text(encoding="utf-8")))
        if j.content.get("tag_keys") != "workbench":
            stop(f"the journal {path} was written by an older version of this tool, with other names of tags. Undo it with that version (commit {j.content.get('tool_commit')}), after the newer journals are undone")
        made, now = j.content.get("experiments_made_at"), store.identity()
        if not made or j.content["store"] != store.uri or any(now.get(i) != t for i, t in made.items()):
            stop(f"the journal {path} belongs to another store ({j.content['store']})")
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
    now = {r.info.run_id: r for r in plan.store.all_runs()}
    if changed := [r for r, was in before.items() if r not in now or not kept_all(was, now[r])]:
        raise SystemExit(f"{len(changed)} runs do not have the metrics, parameters, name or times they had, e.g. {changed[0]}. Look at them before anything else; the backup is {journal.content['backup']['file']}")
    if left:
        raise SystemExit(f"{len(left)} changes are still open, e.g.: {left[0]}")
    journal.end()
    print(f"\nDone. All {len(before)} earlier runs still have the metrics, parameters and times they had, and their names or, where renamed, the old name in the tag {OLD_NAME}.\nTo undo: --undo {journal.path}")


# --- undo -----------------------------------------------------------------------------------------------------------
def look_of(run) -> dict:
    """What a person can change of a run, but its description, which is looked at on its own."""
    return {"name": run.info.run_name, "tags": {k: v for k, v in run.data.tags.items() if not k.startswith("mlflow.") and k != "import_date"},
            "params": dict(run.data.params), "metrics": {k: repr(v) for k, v in run.data.metrics.items()}}


def changed_run(client, run, entry: dict | None, entries: list[dict]) -> bool:
    """Whether a person changed a run that the tool wrote or opened again. A run that was cut off holds a part of it."""
    if entry is None:
        return True
    wrote, now = entry["wrote"], look_of(run)
    notes = {entry["note"], *(v for x in entries if x["kind"] == "run tag" and x["id"] == run.info.run_id and x["key"] == NOTE for v in (x["old"], x["new"]))}
    if now["name"] != wrote["name"] or run.data.tags.get(NOTE) not in notes or any(k not in wrote[part] or wrote[part][k] != v for part in ("tags", "params", "metrics") for k, v in now[part].items()):
        return True
    if "files" not in entry:
        return False
    folders = {a.path for a in client.list_artifacts(run.info.run_id)}
    return bool(folders - {"study", *entry.get("folders", [])} or {Path(a.path).name for a in client.list_artifacts(run.info.run_id, "study")} - set(entry["files"]))


def touched(store: Store, e, entry: dict, journal: dict) -> str:
    """What was done to a page since the tool made it or opened it again, or nothing."""
    entries, allowed = journal["done"], {k: {v} for k, v in entry["tags"].items()}
    for x in entries:
        if x["kind"] == "experiment tag" and x["id"] == e.experiment_id:
            allowed.setdefault(x["key"], set()).update((x["old"], x["new"]))
    found = [f"{k} was changed" for k, v in e.tags.items() if v not in allowed.get(k, ())]
    if e.name != entry["name"]:
        found.append(f"it is now named {e.name!r}")
    mine = {(x["key"], journal["id"]): x for x in entries if x["kind"] == "run" and x["page"] == entry["name"]}
    for run in store.runs([e.experiment_id], ViewType.ACTIVE_ONLY):
        known = entry.get("runs", {}).get(run.info.run_id) or mine.get((run.data.tags.get(KEY), run.data.tags.get(BY)))
        if known is None:
            found.append(f"the run {run.info.run_name!r} was added")
        elif changed_run(store.client, run, known, entries):
            found.append(f"the run {run.info.run_name!r} was changed")
    return "; ".join(found)


def raw_runs(client, ids: list[str]) -> list:
    """The active runs with the tags as they are in the store."""
    found, token = [], None
    while ids:
        page = client.search_runs(ids, "", ViewType.ACTIVE_ONLY, 1000, page_token=token)
        found += page
        if not (token := page.token):
            break
    return found


def move_tag(client, c: dict, old: str, new: str) -> None:
    """The new key first: a tool that is cut off leaves both, and the next run finishes it."""
    i = [c["id"]] if isinstance(c["id"], str) else c["id"]
    put, away = {"experiment": (client.set_experiment_tag, client.delete_experiment_tag), "run": (client.set_tag, client.delete_tag),
                 "model": (client.set_registered_model_tag, client.delete_registered_model_tag), "version": (client.set_model_version_tag, client.delete_model_version_tag)}[c["what"]]
    put(*i, new, c["value"])
    away(*i, old)


def undo(store: Store, book: Journal, only: str | None, do: bool) -> int:
    """Take back what the journal holds, the last change first. A value that somebody changed since is reported and kept."""
    client, journal, done, kept, stay = store.client, book.content, 0, [], []
    runs_now = {r.info.run_id: r for r in store.all_runs()} if not only and any(x["kind"] in ("run tags", "rename", "evidence") for x in journal["done"]) else {}
    by_id = {e.experiment_id: e for e in store.experiments.values()}
    if only and only not in {x["name"] for x in journal["done"] if x["kind"] == "archive"}:
        stop(f"the journal did not archive an experiment named {only!r}")

    def act(text, *calls):
        nonlocal done
        done += 1
        print(f"  - {text}")
        if do:
            for call in calls:
                call()

    def page_of(x):
        """A page is found by its number, or by the mark of this journal if the tool was cut off before it noted the number."""
        return by_id.get(x.get("id")) or next((e for e in by_id.values() if x["kind"] == "create" and e.tags.get(BY) == journal["id"]), None)

    pages = {e.experiment_id: x for x in journal["done"] if x["kind"] in ("create", "reopen") and (e := page_of(x))}
    page_names = {x["name"] for x in pages.values()}
    conflicts = {i for i, x in pages.items() if not only and by_id[i].lifecycle_stage == "active" and (why := touched(store, by_id[i], x, journal)) and (kept.append(f"the page {x['name']!r} ({why})") or True)}
    written = {(x["key"], journal["id"]): x for x in journal["done"] if x["kind"] == "run"}

    def of_a_page(run) -> bool:
        return run.info.experiment_id in pages

    entries = [x for x in reversed(journal["done"]) if not only or (x["name"] == only and x["kind"] in ("archive", "experiment tag"))]
    for x in entries:
        kind, name = x["kind"], x["name"]
        if kind == "archive":
            e, before = by_id.get(x["id"]), x["runs_deleted_before"]

            def restore(x=x):
                x["restoring"] = True  # MLflow brings back every run, also those that were deleted before
                x.pop("restored", None)
                book.save()
                client.restore_experiment(x["id"])

            def delete_again(x=x):
                for i in x["runs_deleted_before"]:
                    if client.get_run(i).info.lifecycle_stage == "active":
                        client.delete_run(i)
                x["restored"] = True
                book.save()

            if e and e.lifecycle_stage == "deleted":
                act(f"restore {name!r}" + (f" and keep its {len(before)} runs deleted that were deleted before" if before else ""), restore, delete_again)
            elif e and x.get("restoring") and not x.get("restored"):
                act(f"finish the restoring of {name!r}: delete again its {len(before)} runs that were deleted before", delete_again)
        elif kind in ("experiment tag", "run tag"):
            if kind == "experiment tag":
                if x["id"] in pages:
                    continue  # it goes with its page
                e = by_id.get(x["id"])
                now = e.tags.get(x["key"]) if e else None
                back, away = client.set_experiment_tag, client.delete_experiment_tag
            else:
                run = client.get_run(x["id"])
                if of_a_page(run):
                    continue
                now, back, away = run.data.tags.get(x["key"]), client.set_tag, client.delete_tag
            if now == x["old"]:
                continue
            if now != x["new"]:
                kept.append(f"{x['key']} of {name!r}")
            elif x["old"] is None:
                act(f"remove {x['key']} of {name!r}", lambda: away(x["id"], x["key"]))
            else:
                act(f"put back {x['key']} of {name!r}", lambda: back(x["id"], x["key"], x["old"]))
        elif kind == "run tags":
            back = []
            for c in reversed(x["changes"]):
                now = runs_now[c["id"]].data.tags.get(c["key"])
                if now == c["old"]:
                    continue
                if now != c["new"]:
                    kept.append(f"{c['key']} of the run {runs_now[c['id']].info.run_name!r}")
                else:
                    back.append(c)
            if back:
                act(f"take back {len(back)} labels: {name!r}", *(lambda c=c: client.delete_tag(c["id"], c["key"]) if c["old"] is None else client.set_tag(c["id"], c["key"], c["old"]) for c in back))
        elif kind == "rename":
            if (now := runs_now[x["id"]].info.run_name) == x["old"]:
                continue
            if now != x["new"]:
                kept.append(f"the name of the run {now!r}")
            else:
                act(f"give {name!r} its old name {x['old']!r}", lambda: client.update_run(x["id"], name=x["old"]))
        elif kind == "rename experiment":
            if (now := client.get_experiment(x["id"]).name) == x["old"]:
                continue
            if now != x["new"]:
                kept.append(f"the name of the experiment {now!r}")
            else:
                act(f"give the experiment {name!r} its old name {x['old']!r}", lambda: client.rename_experiment(x["id"], x["old"]))
        elif kind == "tag keys":
            def tags_of(c):
                i = c["id"]
                return {"experiment": lambda: client.get_experiment(i).tags, "run": lambda: client.get_run(i).data.tags,
                        "model": lambda: client.get_registered_model(i).tags, "version": lambda: client.get_model_version(*i).tags}[c["what"]]()
            back = []
            for c in x["changes"]:
                now = tags_of(c).get(c["new"])
                if now is not None and now != c["value"]:
                    kept.append(f"{c['new']} of {c['what']} {c['id']}")
                elif now is not None:
                    back.append(c)
            if back:
                act(f"give {len(back)} tags their old keys", *(lambda c=c: move_tag(client, c, c["new"], c["old"]) for c in back))
        elif kind == "evidence":
            r = runs_now[x["id"]]
            if r.data.tags.get(MARK) == x["mark"]:
                act(f"remove the mark of the evidence of {name!r}", lambda: client.delete_tag(x["id"], MARK))
            if x["metrics"][0] in r.data.metrics:
                stay.append(x)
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
        elif kind == "register":
            m = next(iter(client.search_registered_models(f"name = '{name}'")), None)
            if m is None or m.tags.get(BY) != journal["id"]:
                continue
            made = {x["version"]: x["note"] for x in journal["done"] if x["kind"] == "version" and x["name"] == name}
            if m.description != x["note"] or set(m.tags) != {BY} or m.aliases or any(made.get(str(v.version)) != v.description or set(v.tags) != {BY} for v in client.search_model_versions(f"name = '{name}'")):
                kept.append(f"the registered model {name!r}")
            else:
                act(f"remove the registered model {name!r}, which this tool made; its files stay in their runs", lambda: client.delete_registered_model(name))
        elif kind == "version":
            if any(y["kind"] == "register" and y["name"] == name for y in journal["done"]):
                continue  # it goes with its model
            for v in client.search_model_versions(f"name = '{name}'"):
                if str(v.version) == x["version"] and v.tags.get(BY) == journal["id"]:
                    act(f"remove version {x['version']} of the registered model {name!r}", lambda: client.delete_model_version(name, x["version"]))
        elif kind in ("run", "reopen run"):
            if kind == "run":
                e = store.active(x["page"])
                if x["page"] in page_names or not e:
                    continue  # it goes with its page
                found = [r for r in store.runs([e.experiment_id], ViewType.ACTIVE_ONLY) if r.data.tags.get(KEY) == x["key"] and r.data.tags.get(BY) == journal["id"]]
            else:
                found = [r for r in [client.get_run(x["id"])] if r.info.lifecycle_stage == "active" and not of_a_page(r)]
            for r in found:
                if changed_run(client, r, written.get((x.get("key"), journal["id"])) if kind == "run" else x, journal["done"]):
                    kept.append(f"the run {name!r}")
                else:
                    act(f"archive the run {name!r}", lambda i=r.info.run_id: client.delete_run(i))
        elif kind == "drop run":
            r = client.get_run(x["id"])
            if r.info.lifecycle_stage == "deleted" and r.info.experiment_id not in conflicts and by_id[r.info.experiment_id].lifecycle_stage == "active":
                act(f"bring back the unfinished run {name!r}", lambda i=x["id"]: client.restore_run(i))
        elif kind in ("create", "reopen"):
            e = page_of(x)
            if e and e.lifecycle_stage == "active" and e.experiment_id not in conflicts:
                act(f"archive the page {name!r}, which this tool {'made' if kind == 'create' else 'opened again'}", lambda: client.delete_experiment(e.experiment_id))
    if stay:
        print(f"\nThese stay, because MLflow cannot take them back. They change nothing that was there before:\n  metrics {', '.join(stay[0]['metrics'])}\n  files {', '.join(sorted({f for x in stay for f in x['files']}))}\n  in {len(stay)} runs: {', '.join(x['id'] for x in stay)}")
    for text in kept:
        print(f"  ! CONFLICT: somebody changed {text} since; it is left as it is")
    print(f"{done} changes {'taken back' if do else 'to take back. Add --apply to do it'}." if done else "Nothing to take back.")
    return len(kept)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tracking-uri", required=True)
    ap.add_argument("--mlflow-url", help="address of MLflow in the browser, for the links; the tracking URI if that is an http address")
    ap.add_argument("--policy-study", type=Path, action="append", default=[], help="finished folder of tools/run_policy_study.py; again for another year")
    ap.add_argument("--fault-study", type=Path, action="append", default=[], help="finished folder of tools/run_fault_study.py; again for another day or year")
    ap.add_argument("--without-versions", action="store_true", help="leave out the versions of policy C: their retrainings, data, nights and saved models")
    ap.add_argument("--artifacts", type=Path, help="with sqlite:///FILE: the copy of the artifact folder, where the files of the runs lie")
    ap.add_argument("--apply", action="store_true", help="make the changes; without it they are only printed")
    ap.add_argument("--backup-record", type=Path, help="output of `sha256sum BACKUP.db`")
    ap.add_argument("--journal", type=Path, help="where the old values are written")
    ap.add_argument("--undo", type=Path, metavar="JOURNAL")
    ap.add_argument("--only", metavar="EXPERIMENT", help="with --undo: bring back only this archived experiment")
    args = ap.parse_args(argv)
    if not track_zenodo.PRODUCTION_CONFIG.is_file():
        stop(f"{track_zenodo.PRODUCTION_CONFIG} is missing, so Production cannot be told from the workbench")
    uri = check_address(args.tracking_uri)
    track_zenodo.refuse_production(uri)
    store = Store(uri)
    if args.undo:
        if undo(store, Journal.load(args.undo, store), args.only, args.apply):
            raise SystemExit(1)
        return
    if args.only:
        stop("--only belongs to --undo")
    url = args.mlflow_url or (uri if uri == WORKBENCH else None)
    if not url:
        stop("give --mlflow-url, the address for the links")
    studies = []
    for kind, folders in (("policy", args.policy_study), ("fault", args.fault_study)):
        for folder in folders:
            studies.append(load_study(folder, kind, [s for s in studies if s.kind == "policy"]))
    for s in studies:
        if s.kind == "policy" and not args.without_versions:
            s.past = past.find(s.folder, s.values, nightly, nightly.usage)
    if len({(s.kind, s.year, s.known.get("fault_day_of_month")) for s in studies}) != len(studies):
        stop("two folders are the same kind of study of the same year")
    if args.artifacts and not (database(uri) and args.artifacts.is_dir()):
        stop("--artifacts is an existing folder, and only for sqlite:///FILE")
    plan = Plan(store, url, studies, args.artifacts)
    phases = plan.steps()
    total = show(phases, plan)
    waiting = final_year(studies) if uri == WORKBENCH else ""  # a copy in a file is for trying, at any time
    if not args.apply:
        if total and waiting:
            print(f"--apply would be refused: {waiting}.")
        print("Nothing was changed. Add --apply and --backup-record to do it." if total else "")
        return
    if not total:
        return
    if waiting:
        stop(waiting)
    if not args.backup_record:
        stop("--apply needs --backup-record")
    runs = store.all_runs()
    backup = check_backup(args.backup_record, store, runs)
    path = args.journal or args.backup_record.with_name(f"{args.backup_record.name}.undo.json")
    apply(plan, runs, Journal.begin(path, store, backup, [s for _, steps in phases for s in steps]))


if __name__ == "__main__":
    main()
