#!/usr/bin/env python3
"""Run the comparisons of docs/giao-thuc-can-cu.md that give every value a basis, with every trial kept in MLflow.

    .venv/bin/python tools/run_basis_study.py --stage foundation --tracking-uri http://127.0.0.1:15001

The values come from configs/public/basis_study.yaml, which is locked. This script only carries them out.
- One table per compared value, reports/thesis_study/basis/<name>.csv, and one entry in verdicts.yaml beside it.
- Stages A to F: foundation, edges, cadence, policy, statistics, checks. Only A, B and one check of F fit models.
- Foundation chooses with rows up to 2017-12-31 only: the file is not read further until every choice is written. The look
  at 2018 is written to basis/look_2018/ and changes nothing.
- Resumable: a finished trial is read back from MLflow, and the same inputs have one trial whatever option they came from.
- Never reads 2019, and refuses to run from uncommitted code.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import multiprocessing
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_threshold_study as thresholds  # first: it sets the thread limits and the path to src

import numpy as np
import pandas as pd
import yaml
from scipy.stats import binom

from bloodcast import policy, sources, validate
from bloodcast.block_length import automatic_block, estimated_block
from bloodcast.features import build_features
from bloodcast.models import make_model

study = thresholds.study
CONFIG = ROOT / "configs/public/basis_study.yaml"
PROTOCOL = ROOT / "docs/giao-thuc-can-cu.md"
OUT = study.OUT / "basis"
EXPERIMENT = "basis"
NONE = "none"
FIRST_ROW = pd.Timestamp("2016-01-01")  # as in load_frame
BASIS_CODE = [*thresholds.POLICY_CODE, ROOT / "src/bloodcast/validate.py", Path(__file__).resolve()]


class BasisBook(thresholds.ThresholdBook):
    stage = EXPERIMENT
    standard_interval = True  # False when the outer quantiles are not 0.1 and 0.9

    def _common(self):
        return {**super()._common(), "basis_settings.yaml": CONFIG.read_text(encoding="utf-8"), "basis_protocol.md": PROTOCOL.read_text(encoding="utf-8")}

    def _artifacts(self, files):
        if not self.standard_interval and "monthly_scores.csv" in files:
            files = {**files, "monthly_scores.csv": files["monthly_scores.csv"].replace("coverage_80", "coverage")}
        super()._artifacts(files)


class NoFits:
    """Stands in for the worker pool where every trial must already be finished."""

    def submit(self, _, job):
        raise SystemExit(f"This stage fits nothing, but MLflow has no finished trial '{job['name']}': run the stage that makes it first")


@dataclass
class Context:
    pool: object
    book: BasisBook
    cfg: dict
    basis: dict
    rules: dict  # threshold_study.yaml
    chosen: dict  # 2_selected_models.yaml
    raw: dict = field(default_factory=dict)

    @property
    def boot(self):
        return self.cfg["bootstrap"]


# --- decision rules -------------------------------------------------------------------------------------------------
def show(value) -> str:
    return json.dumps(value) if isinstance(value, (list, tuple, dict)) else str(value)


def key(value):
    return tuple(value) if isinstance(value, list) else value


def plain(value):
    return list(value) if isinstance(value, tuple) else value


def nearer(reference: pd.Series, candidate: pd.Series, aims: tuple[float, float], boot: dict) -> dict:
    """How much closer the candidate's coverage is to its own aim than the reference's is to its own, from paired blocks of
    days. Both series are daily shares of models whose interval held the demand."""
    if not reference.index.equals(candidate.index):
        raise ValueError("Both options must cover the same days")
    main = automatic_block(reference - candidate) if boot["block_days"] == "automatic" else boot["block_days"]
    out = {"gain": float(abs(reference.mean() - aims[0]) - abs(candidate.mean() - aims[1]))}
    for block in (main, *boot["sensitivity_block_days"]):
        off = [abs(study.resampled_means(s, block, boot["draws"], boot["seed"]) - aim) for s, aim in ((reference, aims[0]), (candidate, aims[1]))]
        low, high = np.quantile(off[0] - off[1], [0.025, 0.975])
        suffix = "" if block == main else f"_block{block}"
        out |= {f"gain_low{suffix}": float(low), f"gain_high{suffix}": float(high)}
    return thresholds.settled(out, 1.0)


def pick(score: dict, against: dict, current, suffix="") -> tuple[object, str]:
    """The keep or change rule. score: lower is better. against: what each other option saves over the current one."""
    better = [o for o, c in against.items() if c[f"gain_low{suffix}"] > 0]
    if better:
        return policy.lowest({o: score[o] for o in better})[0], "changed"
    if NONE in against and current != NONE and not against[NONE][f"gain_high{suffix}"] < 0:
        return current, "practical choice"  # nor is the current value clearly better than doing without
    return current, "kept"


@dataclass
class Comparison:
    """One compared value: a daily series per option, by default the mean of the models."""

    name: str
    current: object
    series: dict  # option -> daily series
    measure: str = "pinball"  # or "coverage"
    aims: dict = field(default_factory=dict)  # coverage only: option -> nominal share
    table: pd.DataFrame = None
    of: str = "the mean of the models"
    note: str = ""

    def score(self) -> dict:
        return {o: float(s.mean()) if self.measure == "pinball" else float(abs(s.mean() - self.aims[o])) for o, s in self.series.items()}

    def against(self, boot) -> dict:
        now, others = self.series[self.current], [o for o in self.series if o != self.current]
        if self.measure == "pinball":
            return {o: thresholds.compare(now, self.series[o], boot) for o in others}
        return {o: nearer(now, self.series[o], (self.aims[self.current], self.aims[o]), boot) for o in others}

    def identical(self) -> bool:
        now = self.series[self.current]
        return all(self.aims.get(o) == self.aims.get(self.current) and not policy.beyond_rounding((s - now).abs().max(), now.abs().max()) for o, s in self.series.items())

    def choose(self, boot) -> tuple[object, str]:
        """The decision alone, for repeating it with other blocks, draws or seeds."""
        return (self.current, "no effect") if self.identical() else pick(self.score(), self.against({**boot, "sensitivity_block_days": []}), self.current)

    def entry(self, boot) -> dict:
        score, against, main = self.score(), self.against(boot), boot["block_days"]
        blocks = {b: "" if b == main else f"_block{b}" for b in sorted({main, *boot["sensitivity_block_days"]})}
        chosen, verdict = self.choose(boot)
        same = {b: verdict == "no effect" or pick(score, against, self.current, s) == (chosen, verdict) for b, s in blocks.items() if b != main}
        return {"current": plain(self.current), "options": [plain(o) for o in self.series], "chosen": plain(chosen), "verdict": verdict,
                "intervals": {show(plain(o)): {"gain": c["gain"], **{f"block_{b}": [c[f"gain_low{s}"], c[f"gain_high{s}"]] for b, s in blocks.items()}} for o, c in against.items()},
                "same_decision_with_blocks": same, "reason": self.reason(chosen, verdict, score, against, same), "comparisons": len(against)}

    def reason(self, chosen, verdict, score, against, same) -> str:
        what = "pinball" if self.measure == "pinball" else "distance between coverage and its nominal level"
        name = lambda o: show(plain(o))  # noqa: E731
        saves = lambda o: f"{against[o]['gain']:+.4f}, 95% CI {against[o]['gain_low']:.4f} to {against[o]['gain_high']:.4f}"  # noqa: E731
        if verdict == "no effect":
            text = f"Every option gives the same daily {'loss' if self.measure == 'pinball' else 'coverage'} for {self.of}, so this comparison cannot tell them apart."
        elif verdict == "changed":
            better = [o for o, c in against.items() if c["gain_low"] > 0]
            text = f"{name(chosen)} has the lowest {what} ({score[chosen]:.4f}) of the options clearly better than {name(self.current)} ({score[self.current]:.4f}) for {self.of}: {', '.join(map(name, better))}. It saves {saves(chosen)}."
        else:
            top = policy.lowest({o: score[o] for o in against})[0]
            text = f"No option is clearly better than {name(self.current)} ({what} {score[self.current]:.4f} for {self.of}). The best of the others is {name(top)} ({score[top]:.4f}, saves {saves(top)}). This does not show that {name(self.current)} is best."
            if NONE in against:
                text += f" {name(self.current)} is {'clearly better' if verdict == 'kept' else 'not clearly better'} than none (none saves {saves(NONE)})."
        other = [str(b) for b, s in same.items() if not s]
        text += f" The decision is different with blocks of {' and '.join(other)} days." if other else f" Blocks of {' and '.join(map(str, same))} days give the same decision." if same else ""
        return f"{text} {self.note}".strip()


# --- output ---------------------------------------------------------------------------------------------------------
def write(ctx: Context, stage: str, name: str, table: pd.DataFrame, entry: dict):
    """The table, the entry in verdicts.yaml and the MLflow decision of one compared value."""
    OUT.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT / f"{name}.csv", index=False, float_format="%.12g")
    path = OUT / "verdicts.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {"values": {}}
    entry = {**entry, "stage": stage, **{k: ctx.book.identity[k] for k in ("commit", "data_dvc_md5")}}
    entry = yaml.safe_load(yaml.safe_dump(json.loads(json.dumps(entry)), sort_keys=False))
    values = {**doc["values"], name: entry}
    order = {n: i for i, n in enumerate(names(ctx.basis))}
    values = dict(sorted(values.items(), key=lambda x: order[x[0]]))
    path.write_text(yaml.safe_dump({"study_version": ctx.cfg["study_version"], "comparisons_made": sum(v["comparisons"] for v in values.values()), "values": values}, sort_keys=False, allow_unicode=True), encoding="utf-8")
    ctx.book.decided(name, {"chosen": show(entry["chosen"]), "verdict": entry["verdict"], "reason": entry["reason"]}, table)
    print(f"{name}: {show(entry['chosen'])} ({entry['verdict']}). {entry['reason']}", flush=True)


def edge_name(model: str) -> str:
    return f"grid_edge_{model}"


def names(basis: dict) -> list[str]:
    return [*basis["foundation"], *map(edge_name, basis["grid_edges"]), "development_refit_days", *basis["policy"], *basis["statistics"], *basis["checks"]]


# --- data and trials ------------------------------------------------------------------------------------------------
def load_raw(cfg: dict, end) -> tuple[pd.Series, pd.DataFrame]:
    """Demand and weather up to `end`. Not one row after it is read from the file."""
    end = pd.Timestamp(end)
    if end > study.LAST_DAY:
        raise ValueError(f"No study value may be chosen from data after {study.LAST_DAY.date()}")
    rows = (end - FIRST_ROW).days + 1
    raw = sources.load({"name": "zenodo_platelet", "path": study.DATA, "start_date": str(FIRST_ROW.date()), "nrows": rows})
    demand = raw.demand.query("series == 'platelet_total'").set_index("date")["y"]
    if len(demand) != rows or demand.index[-1] != end:
        raise ValueError(f"Expected every day from {FIRST_ROW.date()} to {end.date()}")
    return demand, raw.exog


def features(cfg: dict, raw, **changed) -> pd.DataFrame:
    return build_features(*raw, {**cfg["features"], **changed, "holidays": holidays()})


@cache
def holidays() -> list[dict]:
    return yaml.safe_load(study.HOLIDAYS.read_text(encoding="utf-8"))["holidays"]


def swap(columns: list[str], old: list[str], new: list[str]) -> list[str]:
    """`new` in the place of `old`. A model that uses none of the old columns keeps what it has."""
    used = [c for c in columns if c in old]
    if not used:
        return list(columns)
    return list(dict.fromkeys(x for c in columns for x in (new if c == used[0] else [] if c in old else [c])))


def holiday_sides(cfg: dict, frame: pd.DataFrame, days: int) -> pd.DataFrame:
    """The 0/1 columns for the days before and after a holiday. The distances must be counted further than `days`."""
    may = (frame["holiday"] == 0) | cfg["features"]["allow_holiday_window_overlap"]
    return pd.DataFrame({side: (may & frame[distance].between(1, days)).astype(int) for side, distance in (("week_before_holiday", "days_to_holiday"), ("week_after_holiday", "days_after_holiday"))})


def option_inputs(ctx: Context, name: str, option, raw) -> tuple[pd.DataFrame, str | None, object]:
    """Inputs rebuilt for one option, the level that is taken off the demand, and the columns that replace a model's own."""
    cfg, now = ctx.cfg, ctx.basis["foundation"][name]["current"]
    anchor, same = cfg["target_anchor"], list
    if name == "level_window":
        if option == NONE:
            return features(cfg, raw), None, lambda columns: [c.removeprefix("dev_") for c in columns]
        return features(cfg, raw, level_window=option), f"level_{option}", same
    if name == "level_min_periods":
        return features(cfg, raw, level_min_periods=option), anchor, same
    if name == "recent_mean_days":
        windows = cfg["features"]["rolling_windows"] if option == NONE else sorted({*cfg["features"]["rolling_windows"], option})
        return features(cfg, raw, rolling_windows=windows), anchor, lambda columns: swap(columns, [f"dev_roll_mean_{now}"], [] if option == NONE else [f"dev_roll_mean_{option}"])
    if name in ("short_lags", "medium_lags"):
        return features(cfg, raw, lags=sorted({*cfg["features"]["lags"], *option})), anchor, lambda columns: swap(columns, [f"dev_lag_{k}" for k in now], [f"dev_lag_{k}" for k in option])
    if name == "holiday_side_days":
        # features.py writes "this many days or more" as its limit, so the limit must lie beyond the widest option.
        limit = 1 + max(cfg["features"]["holiday_window_days"], *ctx.basis["foundation"][name]["options"])
        frame, locked = features(cfg, raw, holiday_window_days=limit), features(cfg, raw)
        sides = holiday_sides(cfg, frame, now)
        if not sides.equals(locked[list(sides)].astype(int)):
            raise AssertionError(f"Width {now} does not reproduce the holiday columns of features.py")
        if option == now:
            return locked, anchor, same
        made = holiday_sides(cfg, frame, option)
        renamed = {c: f"{option}_days_{'before' if 'before' in c else 'after'}_holiday" for c in made}
        return frame.join(made.rename(columns=renamed)), anchor, lambda columns: [renamed.get(c, c) for c in columns]
    return features(cfg, raw), anchor, same


def trial_job(ctx, model, frame, columns, params, period, label, anchor, quantiles=None, refit_days=None) -> dict:
    base, quantiles = {**ctx.cfg["models"][model]["base"], "target_anchor": anchor}, quantiles or ctx.cfg["quantiles"]
    return {"name": f"{model} · {label}", "model": model, "columns": columns, "spec": study.model_spec(model, base, columns, quantiles, params), "quantiles": quantiles,
            "frame": frame.loc[: period["end"]], "start": period["start"], "end": period["end"], "refit_days": refit_days or ctx.cfg["development_refit_days"], "anchor": anchor}


def inputs_version(job: dict) -> str:
    """Hash of every number that the trial can learn from or predict with, so that equal inputs are one trial."""
    used = job["frame"][list(dict.fromkeys(["y", *([job["anchor"]] if job["anchor"] else []), *job["columns"]]))].astype(float)
    return hashlib.sha256("".join([*used.columns, str(used.index[0]), str(used.index[-1])]).encode() + used.to_numpy().tobytes()).hexdigest()


def run_trials(ctx: Context, jobs: list[dict], tags: dict) -> list[dict]:
    """Forecasts and run of every job, fitting only what MLflow lacks and storing each trial as soon as it is done."""
    views, done, waiting = {}, {}, {}
    for j in jobs:
        view = copy.copy(ctx.book)
        view.frame, view.cfg, view.standard_interval = j["frame"], {**ctx.cfg, "quantiles": j["quantiles"]}, j["quantiles"] == ctx.cfg["quantiles"]
        view.identity = {**ctx.book.identity, "features": {"inputs_sha256": inputs_version(j)}}
        j["key"] = study.trial_key(j, view.identity)
        views.setdefault(j["key"], (j, view))
    for k, (j, view) in views.items():
        found = view.find(k)
        if found:
            done[k] = {"forecasts": found["forecasts"], "run_id": found["run_id"]}
        else:
            waiting[ctx.pool.submit(study.fit_trial, j)] = k
    for future in as_completed(list(waiting)):
        k = waiting.pop(future)
        (j, view), result = views[k], future.result()
        run_id = view.trial(j, result, scores(result["forecasts"], j["quantiles"], view.standard_interval), None, {"stage": EXPERIMENT, "trained_from": str(j["frame"].index[0].date()), "inputs_sha256": view.identity["features"]["inputs_sha256"], **tags})
        done[k] = {"forecasts": result["forecasts"], "run_id": run_id}
    return [done[j["key"]] for j in jobs]


def scores(f: pd.DataFrame, quantiles: list, standard: bool) -> dict:
    made = study.score(f, quantiles)
    return made if standard else {"coverage" if k == "coverage_80" else k: v for k, v in made.items()}


def held(f: pd.DataFrame, low, high) -> pd.Series:
    return ((f["y_true"] >= f[low]) & (f["y_true"] <= f[high])).astype(float)


def mean_of(series: list[pd.Series]) -> pd.Series:
    return pd.concat(series, axis=1).mean(axis=1)


def finish(comparison: Comparison, rows: list[dict], boot: dict) -> Comparison:
    """Adds the row of the mean of the models for every option, with its comparison to the current one."""
    score, against = comparison.score(), comparison.against(boot)
    label = "pinball" if comparison.measure == "pinball" else "distance_from_nominal"
    mean = [{"option": show(plain(o)), "model": comparison.of, "role": "decision", label: score[o], **{f"vs_current_{k}": v for k, v in against.get(o, {}).items()}} for o in comparison.series]
    comparison.table = pd.DataFrame([*mean, *({**r, "role": "reference"} for r in rows)])
    return comparison


# --- A: foundation --------------------------------------------------------------------------------------------------
def interval_quantiles(percent) -> list[float]:
    return [(100 - percent) / 200, 0.5, (100 + percent) / 200]


def redo_stage_1(ctx: Context, frame: pd.DataFrame) -> dict[str, list[str]]:
    """Step 1 of the study once more, starting from the tuned settings instead of the moderate ones."""
    models = {m: {**v, "base": {**v["base"], "params": {**v["base"]["params"], **ctx.chosen["pool"][m]["params"]}}} for m, v in ctx.cfg["models"].items()}
    book, before = copy.copy(ctx.book), study.OUT
    book.frame, book.cfg = frame, {**ctx.cfg, "models": models}
    study.OUT = OUT / "stage_1_tuned"
    try:
        made = study.stage_predictors(ctx.pool, book, book.cfg, frame)
    finally:
        study.OUT = before
    return {m: v["columns"] for m, v in made.items()}


def foundation_comparison(ctx: Context, name: str, period: dict, tuned_columns: dict | None = None) -> Comparison:
    """All options of one value over one period: trained from the same first day, scored on the same days. Only the least
    number of days for a level differs: the day training can start is all it decides, so each option keeps its own."""
    rule, pool = ctx.basis["foundation"][name], ctx.chosen["pool"]
    if period["end"] not in ctx.raw:
        ctx.raw[period["end"]] = load_raw(ctx.cfg, period["end"])
    options, inputs = [key(o) for o in rule["options"]], {}
    for o in options:
        inputs[o] = option_inputs(ctx, name, plain(o), ctx.raw[period["end"]])
    first = {o: f.index[0] if name == "level_min_periods" else max(x.index[0] for x, _, _ in inputs.values()) for o, (f, _, _) in inputs.items()}
    jobs, quantiles = [], {o: interval_quantiles(o) if name == "interval_percent" else ctx.cfg["quantiles"] for o in options}
    for o, (frame, anchor, columns) in inputs.items():
        for m, info in pool.items():
            own = tuned_columns[m] if name == "stage_1_settings" and o == "tuned" else info["columns"]
            jobs.append(trial_job(ctx, m, frame.loc[first[o]:], columns(own), info["params"], period, f"{name} {show(plain(o))} · {period['start'][:4]}", anchor, quantiles[o]) | {"option": o})
    results = run_trials(ctx, jobs, {"test": name, "period": period["start"][:4]})
    coverage, series, rows, columns = name == "interval_percent", {}, [], {}
    for o in options:
        mine = [(j, r) for j, r in zip(jobs, results) if j["option"] == o]
        low, _, high = quantiles[o]
        series[o] = mean_of([held(r["forecasts"], low, high) if coverage else study.daily_loss(r["forecasts"], quantiles[o]) for _, r in mine])
        for j, r in mine:
            columns[o, j["model"]] = j["columns"]
            rows.append({"option": show(plain(o)), "model": j["model"], "trained_from": str(first[o].date()), "columns": " ".join(j["columns"]), **scores(r["forecasts"], quantiles[o], False), "run_id": r["run_id"]})
    note = {
        "level_window": "Predictors and settings were chosen with the 90-day level, which favours the current value.",
        "interval_percent": "Pinball cannot be compared between interval widths. Which width the hospital needs must still be asked.",
        "level_min_periods": f"The value only decides the first day of training: {', '.join(f'{o} days: {d.date()}' for o, d in first.items())}.",
    }.get(name, "")
    if name in ("short_lags", "medium_lags", "recent_mean_days", "holiday_side_days", "stage_1_settings"):
        now = key(rule["current"])
        moved = [m for m in pool if any(columns[o, m] != columns[now, m] for o in options)]
        note = f"The options change the predictors of {len(moved)} of {len(pool)} models" + (f": {', '.join(moved)}." if moved else ", because no model uses this group. It says nothing about models that would.")
    comparison = Comparison(name, key(rule["current"]), series, "coverage" if coverage else "pinball", {o: o / 100 for o in options} if coverage else {}, note=note)
    return finish(comparison, rows, ctx.boot)


def foundation(ctx: Context, period: dict) -> list[Comparison]:
    made = []
    for name in ctx.basis["foundation"]:
        tuned = None
        if name == "stage_1_settings":
            choose_on = ctx.basis["choose_on"]
            if choose_on["end"] not in ctx.raw:
                ctx.raw[choose_on["end"]] = load_raw(ctx.cfg, choose_on["end"])
            tuned = redo_stage_1(ctx, features(ctx.cfg, ctx.raw[choose_on["end"]]))  # also for 2018: predictors come from 2017
        made.append(foundation_comparison(ctx, name, period, tuned))
    return made


def stage_foundation(ctx: Context):
    if ctx.basis["choose_on"] != {k: ctx.cfg["predictors"][k] for k in ("start", "end")}:
        raise SystemExit("choose_on must be the year on which steps 1 and 2 were chosen")
    for c in foundation(ctx, ctx.basis["choose_on"]):
        write(ctx, "foundation", c.name, c.table, c.entry(ctx.boot))
    look = OUT / "look_2018"
    look.mkdir(parents=True, exist_ok=True)
    for c in foundation(ctx, ctx.basis["confirm_on"]):
        c.table.assign(role="look at 2018, decides nothing").to_csv(look / f"{c.name}.csv", index=False, float_format="%.12g")
    print(f"The look at 2018 is in {look}. It decides nothing.", flush=True)


# --- B: edges of the grid -------------------------------------------------------------------------------------------
def edges(ctx: Context) -> list[Comparison]:
    made, period = [], ctx.basis["choose_on"]
    if period["end"] not in ctx.raw:
        ctx.raw[period["end"]] = load_raw(ctx.cfg, period["end"])
    frame = features(ctx.cfg, ctx.raw[period["end"]])
    at_edge = {m: set(study.at_edge(v["params"], ctx.cfg["models"][m]["grid"])) for m, v in ctx.chosen["pool"].items()}
    at_edge, listed = {m: v for m, v in at_edge.items() if v}, {m: set(v) for m, v in ctx.basis["grid_edges"].items()}
    if at_edge != listed:
        raise SystemExit(f"Step 2 chose the end of the range for {at_edge}, but basis_study.yaml extends {listed}")
    for m, wider in ctx.basis["grid_edges"].items():
        info = ctx.chosen["pool"][m]
        label = lambda p: ", ".join(f"{k}={p[k]}" for k in wider)  # noqa: E731
        tried = [{**info["params"], **p} for p in study.settings_grid({k: [info["params"][k], *v] for k, v in wider.items()})]  # the chosen setting is the first
        jobs = [trial_job(ctx, m, frame, info["columns"], p, period, f"edge {label(p)}", ctx.cfg["target_anchor"]) for p in tried]
        results = run_trials(ctx, jobs, {"test": edge_name(m), "period": period["start"][:4]})
        losses = {label(p): study.daily_loss(r["forecasts"], ctx.cfg["quantiles"]) for p, r in zip(tried, results)}
        ends = {k: (min if v[0] < info["params"][k] else max)([*v]) for k, v in wider.items()}
        best = tried[int(np.argmin([x.mean() for x in losses.values()]))]
        still = [k for k in wider if best[k] == ends[k]]
        note = f"The lowest pinball of all is {label(best)}" + (f", again at the end of what was tried for {', '.join(still)}." if still else ", inside the range tried.")
        rows = [{"option": label(p), "model": m, **study.score(r["forecasts"], ctx.cfg["quantiles"]), "run_id": r["run_id"]} for p, r in zip(tried, results)]
        made.append(finish(Comparison(edge_name(m), label(tried[0]), losses, of=m, note=note), rows, ctx.boot))
    return made


def stage_edges(ctx: Context):
    for c in edges(ctx):
        write(ctx, "edges", c.name, c.table, c.entry(ctx.boot))


# --- C: the cadence of steps 1 and 2 --------------------------------------------------------------------------------
def cadence_losses(ctx: Context, windows: list[int]) -> dict:
    """(model, cadence) -> (daily loss, run) of the finished cadence trials."""
    cfg, wanted = ctx.cfg, [(m, w) for m in ctx.cfg["models"] for w in windows]
    frame = study.load_frame(cfg)
    found = thresholds.stored(ctx.book, study.experiment_name(cfg, "cadence"), [thresholds.pool_job(cfg, ctx.chosen, frame, m, cfg["score"], w, "2018") for m, w in wanted])
    return {k: (study.daily_loss(f["forecasts"], cfg["quantiles"]), f["run_id"]) for k, f in zip(wanted, found)}


def leader_by_cadence(losses: dict, windows: list[int], current: int, boot: dict) -> tuple[pd.DataFrame, dict]:
    """Does the model with the lowest pinball change with the cadence? losses: (model, cadence) -> daily loss."""
    models = list(dict.fromkeys(m for m, _ in losses))
    first = {w: policy.lowest({m: losses[m, w].mean() for m in models})[0] for w in windows}
    now, rows, intervals = first[current], [], {}
    for w in windows:
        if first[w] != now:
            c = thresholds.compare(losses[now, w], losses[first[w], w], boot)
            intervals[str(w)] = {"gain": c["gain"], **{f"block_{b}": [c[f"gain_low{s}"], c[f"gain_high{s}"]] for b, s in ((boot["block_days"], ""), *((b, f"_block{b}") for b in boot["sensitivity_block_days"]))}}
        for m in models:
            rows.append({"cadence_days": w, "model": m, "pinball": losses[m, w].mean(), "leads": m == first[w], **({f"vs_{current}_day_leader_{k}": v for k, v in c.items()} if m == first[w] != now else {})})
    moved = [w for w in windows if first[w] != now]
    if not moved:
        verdict, text = "no effect", f"{now} has the lowest pinball on 2018 at every cadence tried ({', '.join(map(str, windows))} days), so the starting model does not depend on this value."
    else:
        verdict = "practical choice"
        parts = [f"{first[w]} at {w} days (lower than {now} by {intervals[str(w)]['gain']:.4f}, {'clearly' if intervals[str(w)]['block_' + str(boot['block_days'])][0] > 0 else 'not clearly'})" for w in moved]
        text = f"The starting model depends on this value. At {current} days {now} has the lowest pinball on 2018; it is {'; '.join(parts)}."
    entry = {"current": current, "options": windows, "chosen": current, "verdict": verdict, "intervals": intervals, "reason": f"{text} Read from step 3; the protocol sets no rule that would change the cadence of steps 1 and 2.", "comparisons": len(moved)}
    return pd.DataFrame(rows), entry


def stage_cadence(ctx: Context):
    rule = ctx.basis["development_refit_days"]
    found = cadence_losses(ctx, rule["options"])
    table, entry = leader_by_cadence({k: v[0] for k, v in found.items()}, rule["options"], rule["current"], ctx.boot)
    table["run_id"] = [found[r.model, r.cadence_days][1] for r in table.itertuples()]
    write(ctx, "cadence", "development_refit_days", table, entry)


# --- D: policy C ----------------------------------------------------------------------------------------------------
def false_alarms(level: int, window: int, share: float) -> float:
    """Times a day that an alert opens when every day misses independently with probability `share`: the window held one
    miss too few, the new day is a miss and the day that leaves it was not."""
    return float(share * (1 - share) * binom.pmf(level - 1, window - 1, share))


def matching_level(level: int, window: int, other: int, share: float) -> int:
    """The level for the other window whose false alarm rate is nearest. Only levels above the expected number of misses
    count: below it an alert is open on most days and seldom *opens*, so its rate is low for the opposite reason."""
    aim = false_alarms(level, window, share)
    usable = [k for k in range(1, other + 1) if k > other * share]
    return min(usable, key=lambda k: abs(false_alarms(k, other, share) - aim))


def threshold_choice(ctx: Context, starting: str, cadence: int) -> dict:
    path = study.OUT / "4_selected_thresholds.yaml"
    if not path.is_file():
        raise SystemExit(f"{path.name} is missing: run tools/run_threshold_study.py first")
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    expected = {"study_version": ctx.cfg["study_version"], "data_dvc_md5": ctx.book.identity["data_dvc_md5"], "evaluated_on": [ctx.cfg["score"]["start"], ctx.cfg["score"]["end"]], "starting_model": starting, "cadence_days": cadence}
    wrong = [f"{k}: {doc.get(k)!r}, expected {v!r}" for k, v in expected.items() if doc.get(k) != v]
    if wrong:
        raise SystemExit(f"{path.name} does not belong to this study: " + "; ".join(wrong))
    return {k: v["chosen"] for k, v in doc["thresholds"].items()}


def replay_inputs(ctx: Context) -> tuple[dict, str, dict]:
    """Stored forecasts of every model, the starting model and the thresholds chosen on them."""
    forecasts, starting, cadence = thresholds.load_forecasts(None, ctx.book, ctx.cfg, ctx.rules, study.load_frame(ctx.cfg))
    return forecasts, starting, {**threshold_choice(ctx, starting, cadence), "cadence_days": cadence}


def policy_comparisons(ctx: Context, forecasts: dict, starting: str, chosen: dict) -> list[Comparison]:
    rule, q, period, made = ctx.basis["policy"], ctx.cfg["quantiles"], ctx.rules["period"], []
    now, target = {k: v["current"] for k, v in rule.items()}, q[-1] - q[0]
    for name in ("calibration_days", "calibration_gamma"):
        series, rows = {}, []
        for o in rule[name]["options"]:
            setting = {**now, name: o}
            days = {}
            for m, f in forecasts.items():
                served = policy.served_quantiles(f[q], f["y_true"], None if setting["calibration_days"] == NONE else setting["calibration_days"], setting["calibration_gamma"]).assign(y_true=f["y_true"]).loc[period["start"] :]
                days[m], metrics = held(served, q[0], q[-1]), study.score(served, q)
                run_id = ctx.book.replayed(f"{m} · {name} {o}", name, {"model": m, **{k: setting[k] for k in ("calibration_days", "calibration_gamma")}}, metrics, {"daily.csv": served.to_csv(index_label="date")})
                rows.append({"option": show(o), "model": m, **metrics, "run_id": run_id})
            series[o] = mean_of(list(days.values()))
        comparison = Comparison(name, now[name], series, "coverage", {o: target for o in series}, note="Coverage of each model's own served interval over 2018, whichever model policy C would have used.")
        made.append(finish(comparison, rows, ctx.boot))

    share, replays = 1 - q[-1], thresholds.Replays(ctx.book, forecasts, starting, ctx.rules, q)
    for name in ("monitor_days", "compare_days", "recheck_days"):
        settings = {}
        for o in rule[name]["options"]:
            s = {**now, name: o}
            settings[o] = policy.Settings(alert_level=matching_level(chosen["alert_level"], now["monitor_days"], s["monitor_days"], share), shadow_days=chosen["shadow_days"], margin_percent=chosen["minimum_margin_percent"], gate=chosen["gate"],
                                          recheck_days=s["recheck_days"], monitor_days=s["monitor_days"], compare_days=s["compare_days"], calibration_days=None if s["calibration_days"] == NONE else s["calibration_days"], calibration_gamma=s["calibration_gamma"])
        table, losses, _ = replays.options(name, settings, ctx.boot)
        about = pd.DataFrame([{"option": o, "alert_level": s.alert_level, "false_alarms_a_year_in_theory": 365 * false_alarms(s.alert_level, s.monitor_days, share),
                               "first_possible_comparison_day": max(s.monitor_days, s.compare_days) + 1, "decision_days_without_full_window": max(0, s.compare_days - s.monitor_days), "days_scored": len(losses[o])} for o, s in settings.items()])
        table = table.loc[:, [c for c in table if not c.startswith("vs_first_")]].merge(about, on="option", validate="many_to_one")
        note = f"Alert level per option: {', '.join(f'{o}: {s.alert_level}' for o, s in settings.items())}." if name == "monitor_days" else ""
        if name == "compare_days":
            note = "Days on which the alert could be open but no comparison was possible, because the window was not yet full: " + ", ".join(f"{r.option}: {r.decision_days_without_full_window}" for r in about.itertuples()) + ". The warm-up is not used to fill it, and every option is scored on the whole year."
        opened = table[table["role"] == "decision"].set_index("option")["comparisons"]
        note = f"{note} Model comparisons opened over all starting models: {', '.join(f'{o}: {int(n)}' for o, n in opened.items())}." + ("" if opened.any() else " No option was ever put to use, so this says nothing about any of them.")
        comparison = Comparison(name, now[name], losses, of="the mean of all starting models", note=note.strip())
        against = [{"option": o, "role": "decision", **{f"vs_current_{k}": v for k, v in c.items()}} for o, c in comparison.against(ctx.boot).items()]
        comparison.table = table.merge(pd.DataFrame(against), on=["option", "role"], how="left", validate="many_to_one")
        made.append(comparison)
    return made


def stage_policy(ctx: Context):
    for c in policy_comparisons(ctx, *replay_inputs(ctx)):
        write(ctx, "policy", c.name, c.table, c.entry(ctx.boot))


# --- E: do the decisions depend on how the statistics are done? -----------------------------------------------------
@dataclass
class Decision:
    """A finished decision that can be taken again. differences: the daily series whose intervals decide it."""

    name: str
    take: object  # bootstrap settings -> (chosen, verdict)
    differences: dict
    by_origin: bool = False  # resampled by weekly origins, not by days


def all_decisions(ctx: Context) -> tuple[list[Decision], dict]:
    """Every decision that an interval decides. Steps 1 and 2 took the lowest pinball, so no interval decided them."""
    fits = copy.copy(ctx)
    fits.pool = NoFits()
    forecasts, starting, chosen = replay_inputs(ctx)
    settings, rules, out = thresholds.policy.Settings, ctx.rules, []
    for c in [*foundation(fits, ctx.basis["choose_on"]), *edges(fits), *policy_comparisons(ctx, forecasts, starting, chosen)]:
        out.append(Decision(c.name, c.choose, {show(plain(o)): c.series[c.current] - s for o, s in c.series.items() if o != c.current}))

    windows = [w for w in ctx.cfg["windows"] if w > 0]
    own = {w: loss for (m, w), (loss, _) in cadence_losses(ctx, windows).items() if m == starting}
    best = min(own, key=lambda w: (own[w].mean(), -w))

    def cadence(boot):
        return study.choose_cadence([{"window": w, "pinball": s.mean(), **({} if w == best else {"best_gain_low": thresholds.compare(s, own[best], boot)["gain_low"]})} for w, s in own.items()])[1]["window"], ""

    out.append(Decision("cadence_days", cadence, {str(w): s - own[best] for w, s in own.items() if w != best}))
    replays = thresholds.Replays(ctx.book, forecasts, starting, rules, ctx.cfg["quantiles"])
    fixed = {"gate": "better", "monitor_days": rules["monitor_days"], "calibration_days": rules["calibration"]["window_days"], "recheck_days": rules["recheck_days"]}
    levels = {k: settings(alert_level=k, shadow_days=rules["alert"]["start_from"], margin_percent=0, **fixed) for k in (None, *rules["alert"]["levels"])}
    _, losses, runs = replays.options("1-alert", levels, ctx.boot)
    opened = {k: runs[k][starting]["comparisons"] for k in levels if k is not None}
    out.append(Decision("alert_level", lambda boot: outcome(thresholds.choose_alert(losses, opened, boot)), {str(k): losses[None] - s for k, s in losses.items() if k is not None}))
    margins = {m: settings(alert_level=chosen["alert_level"], shadow_days=chosen["shadow_days"], margin_percent=m, **fixed) for m in rules["margin"]["percent"]}
    _, by_margin, runs = replays.options("3-margin", margins, ctx.boot)
    ended = sum(r["switches"] + r["rejections"] for r in runs[0].values()) if chosen["shadow_days"] else 0
    out.append(Decision("minimum_margin_percent", lambda boot: outcome(thresholds.choose_margin(by_margin, ended, boot)), {str(m): by_margin[0] - s for m, s in by_margin.items() if m}))
    level = study.load_frame(ctx.cfg)[ctx.cfg["target_anchor"]]
    trials = shadow_trials(ctx, forecasts, level, rules)
    rates = {d: thresholds.origin_rate(t) for d, t in trials.items()}
    out.append(Decision("shadow_days", shadow_decision(trials, rules), {str(d): rates[0] - r for d, r in rates.items() if d}, by_origin=True))
    again = {d.name: d.take({**ctx.boot, "sensitivity_block_days": []})[0] for d in out if d.name in ("cadence_days", "alert_level", "minimum_margin_percent", "shadow_days")}
    if any(again[k] != chosen[k] for k in again):
        raise SystemExit(f"Taken again with the study's own settings, the stored decisions are not the same: {again}")
    return out, {"forecasts": forecasts, "level": level, "trials": trials}


def outcome(result: dict) -> tuple:
    return result["chosen"], result["verdict"]


def shadow_trials(ctx, forecasts, level, rules) -> dict:
    return {d: thresholds.defect_trials(forecasts, level, rules, ctx.cfg["quantiles"], d, 0, "better", live_passes=True) for d in rules["shadow"]["days"]}


def shadow_decision(trials: dict, rules: dict):
    rates = {d: thresholds.origin_rate(t) for d, t in trials.items()}
    return lambda boot: outcome(thresholds.choose_shadow(rates, boot, "automatic" if boot["block_days"] == "automatic" else rules["origins"]["block"]))


def repeat(decisions: list[Decision], settings: list[dict], boot: dict) -> pd.DataFrame:
    """Every decision under every bootstrap setting, beside the decision under the study's own."""
    rows, plain_boot = [], {**boot, "sensitivity_block_days": []}
    for d in decisions:
        usual = d.take(plain_boot)
        for s in settings:
            made = d.take({**plain_boot, **s})
            rows.append({"decision": d.name, **s, "chosen": show(plain(made[0])), "verdict": made[1], "usual_chosen": show(plain(usual[0])), "usual_verdict": usual[1], "changed": made != usual})
    return pd.DataFrame(rows)


def sensitivity_entry(current, options: list, table: pd.DataFrame, words: str) -> dict:
    """No option of a statistical setting is better, so the only question is which decisions turn on it."""
    turned = table[table["changed"]]
    changed = [f"{name} ({', '.join(dict.fromkeys(show(x) for x in part['option']))})" for name, part in turned.groupby("decision", sort=False)]
    count = table["decision"].nunique()
    text = f"None of the {count} decisions changes with {words}." if not changed else f"{len(changed)} of {count} decisions change with {words} and are close to the threshold: {'; '.join(changed)}."
    return {"current": current, "options": options, "chosen": current, "verdict": "practical choice" if changed else "no effect", "intervals": {}, "close_to_the_threshold": sorted(turned["decision"].unique()), "reason": text, "comparisons": len(table[table["option"] != current])}


def natural_choice(rates: dict[int, float]) -> int:
    """The shadow length with the most correct decisions on the natural candidate, the shortest if some tie."""
    return min(policy.lowest({d: -r for d, r in rates.items()}))


def stage_statistics(ctx: Context):
    rule, boot = ctx.basis["statistics"], ctx.boot
    decisions, made = all_decisions(ctx)

    # 1. Block length. The shadow is resampled by origins, so blocks of days do not apply to it; the automatic length does.
    options = rule["block_days"]["options"]
    parts = [repeat([d], [{"block_days": b} for b in options if not d.by_origin or b == "automatic"], boot) for d in decisions]
    table = pd.concat(parts, ignore_index=True).rename(columns={"block_days": "option"})
    lengths = {d.name: ", ".join(f"{o}: {estimated_block(x):.1f}" for o, x in d.differences.items()) for d in decisions}
    table["automatic_lengths"] = table["decision"].map(lengths)
    entry = sensitivity_entry(rule["block_days"]["current"], options, table, f"blocks of {', '.join(map(str, options))} days")
    every = [automatic_block(x) for d in decisions if not d.by_origin for x in d.differences.values()]
    entry["reason"] += f" The automatic length of the {len(every)} daily difference series runs from {min(every)} to {max(every)} days, median {np.median(every):g}. The shadow decision has blocks of origins, so only the automatic length was tried on it."
    write(ctx, "statistics", "block_days", table, entry)

    # 2. Draws and seeds, every pair of them.
    grid = repeat(decisions, [{"draws": n, "seed": s} for n in rule["draws"]["options"] for s in rule["seeds"]], boot)
    entry = sensitivity_entry(rule["draws"]["current"], rule["draws"]["options"], grid.assign(option=grid["draws"]), f"{', '.join(map(str, rule['draws']['options']))} draws and {len(rule['seeds'])} seeds")
    write(ctx, "statistics", "draws", grid, entry)
    seeds = grid[grid["draws"] == rule["draws"]["current"]]
    write(ctx, "statistics", "seeds", seeds, sensitivity_entry(boot["seed"], rule["seeds"], seeds.assign(option=seeds["seed"]), f"{len(rule['seeds'])} seeds at {rule['draws']['current']} draws"))

    # 3. Origins and the days looked ahead. Another spacing keeps the days that a block spans, not its number of origins:
    # neighbouring origins share the same later days, so a shorter block would call them independent.
    usual = shadow_decision(made["trials"], ctx.rules)(boot)
    for name, field_ in (("origin_every_days", "every_days"), ("origin_block", "block")):
        rows = []
        for o in rule[name]["options"]:
            origins = {**ctx.rules["origins"], field_: o}
            if field_ == "every_days":
                origins["block"] = max(1, round(ctx.rules["origins"]["block"] * ctx.rules["origins"]["every_days"] / o))
            rules = {**ctx.rules, "origins": origins}
            trials = made["trials"] if field_ == "block" else shadow_trials(ctx, made["forecasts"], made["level"], rules)
            chosen, verdict = shadow_decision(trials, rules)(boot)
            rows.append({"decision": "shadow_days", "option": o, "origins": len(thresholds.origin_days(rules)), "origins_per_block": origins["block"], "chosen": chosen, "verdict": verdict, "usual_chosen": usual[0], "changed": (chosen, verdict) != usual,
                         **{f"let_through_{d}_days": thresholds.origin_rate(t).mean() for d, t in trials.items()}})
        table = pd.DataFrame(rows)
        write(ctx, "statistics", name, table, sensitivity_entry(rule[name]["current"], rule[name]["options"], table, f"{name} of {', '.join(map(str, rule[name]['options']))}"))
    rows, name = [], "natural_truth_days"
    for o in rule[name]["options"]:
        trials = {d: thresholds.natural_trials(made["forecasts"], {**ctx.rules, name: o}, ctx.cfg["quantiles"], d) for d in ctx.rules["shadow"]["days"]}
        rates = {d: float((t["used"] == t["better_later"]).mean()) for d, t in trials.items()}
        rows.append({"decision": "shadow length with the most correct natural decisions", "option": o, "trials": len(trials[0]), "chosen": natural_choice(rates), **{f"correct_{d}_days": r for d, r in rates.items()}})
    table = pd.DataFrame(rows)
    table["changed"] = table["chosen"] != table.loc[table["option"] == rule[name]["current"], "chosen"].iloc[0]
    entry = sensitivity_entry(rule[name]["current"], rule[name]["options"], table, f"{', '.join(map(str, rule[name]['options']))} days looked ahead")
    write(ctx, "statistics", name, table, {**entry, "reason": entry["reason"] + " This reference chooses nothing in the threshold study."})


# --- F: checks of the data and of the agreement of two runs ---------------------------------------------------------
def extreme_ratios(demand: pd.Series, level: pd.Series, options: list) -> pd.DataFrame:
    """Per ratio: real days above ratio x usual level, and real days that would be above it with one zero too many."""
    days = pd.concat([demand, level], axis=1, keys=["y", "level"]).dropna()
    typed = days[days["y"] > 0]  # one zero more after 0 is still 0
    return pd.DataFrame([{"option": r, "real_days": len(days), "false_alarms": int((days["y"] > r * days["level"]).sum()), "typed_zeros": len(typed), "typed_zeros_caught": int((10 * typed["y"] > r * typed["level"]).sum())} for r in options])


def choose_ratio(table: pd.DataFrame, current) -> dict:
    """The smallest ratio with no false alarm; if all have some, the fewest among those that catch every typed zero."""
    clean, all_caught = table[table["false_alarms"] == 0], table[table["typed_zeros_caught"] == table["typed_zeros"]]
    if len(clean):
        row = clean.loc[clean["option"].idxmin()]
        why = "is the smallest ratio that flags no real day"
    elif len(all_caught):
        row = all_caught.sort_values(["false_alarms", "option"]).iloc[0]
        why = "has the fewest false alarms of the ratios that catch every typed zero; every ratio flags some real day"
    else:
        row = table[table["option"] == current].iloc[0]
        why = "stays because the rule names no other: every ratio flags some real day and none catches every typed zero"
    chosen = row["option"].item() if hasattr(row["option"], "item") else row["option"]
    chosen = int(chosen) if float(chosen).is_integer() else float(chosen)
    verdict = "changed" if chosen != current else "kept" if len(clean) or len(all_caught) else "practical choice"
    return {"current": current, "options": table["option"].tolist(), "chosen": chosen, "verdict": verdict, "intervals": {}, "comparisons": len(table) - 1,
            "reason": f"{chosen} times the usual level {why}: {int(row['false_alarms'])} of {int(row['real_days'])} real days flagged, {int(row['typed_zeros_caught'])} of {int(row['typed_zeros'])} typed zeros caught. Counts, so there is no interval."}


FAULTS = ("missing day", "duplicated day", "negative number", "one zero too many", "zero instead of empty")


def with_fault(demand: pd.Series, fault: str, day: pd.Timestamp) -> pd.DataFrame:
    """What the system would receive on the evening of `day`: everything up to it, with the fault on that day."""
    rows = demand.loc[:day].rename("y").rename_axis("date").reset_index()
    last = rows.index[-1]
    if fault == "missing day":
        rows = rows.drop(last)
    elif fault == "duplicated day":
        rows = pd.concat([rows, rows.loc[[last]]], ignore_index=True)
    else:
        rows.loc[last, "y"] = {"negative number": -rows.loc[last, "y"], "one zero too many": 10 * rows.loc[last, "y"], "zero instead of empty": 0.0}[fault]
    return rows.assign(series="demand")


def caught(rows: pd.DataFrame, day: pd.Timestamp, usual: float, ratio: float) -> tuple[bool, bool]:
    """(the system's checks stop the night, the person's list finds it)."""
    try:
        validate.validate(sources.SourceData(rows), ["demand"], through=day)
        stopped = False
    except validate.DataValidationError:
        stopped = True
    seen, y = rows["date"], rows["y"]
    listed = len(seen) != len(pd.date_range(seen.min(), day)) or seen.duplicated().any() or (y < 0).any() or y.iloc[-1] == 0 or y.iloc[-1] > ratio * usual
    return stopped, bool(listed)


def fault_days(demand: pd.Series, level: pd.Series, period: dict, options: list, ratio: float) -> pd.DataFrame:
    rows = []
    for o in options:
        days = [m + pd.Timedelta(days=o - 1) for m in pd.date_range(period["start"], period["end"], freq="MS")]
        for fault in FAULTS:
            found = [caught(with_fault(demand, fault, d), d, level.loc[d], ratio) for d in days]
            rows.append({"decision": fault, "option": o, "times": len(days), "stopped_by_the_system": sum(a for a, _ in found), "found_by_the_list": sum(b for _, b in found)})
    return pd.DataFrame(rows)


def one_day_at_a_time(cfg: dict, raw, jobs: list[dict]) -> dict[str, pd.DataFrame]:
    """The forecasts of trials over the same days, made the way a nightly loop makes them: before each day the inputs are
    built again from what was known, the models are fitted on them when a refit is due, and one row is forecast."""
    demand, exog = raw
    models, out = {}, {j["model"]: {} for j in jobs}
    for i, day in enumerate(pd.date_range(jobs[0]["start"], jobs[0]["end"])):
        known = demand.loc[:day].copy()
        known.iloc[-1] = np.nan
        frame = features(cfg, (known, exog.loc[: day - pd.Timedelta(days=1)]))
        for j in jobs:
            m = j["model"]
            if i % j["refit_days"] == 0:
                models[m] = make_model(j["spec"]).fit(frame.iloc[:-1])
            out[m][day] = models[m].predict(frame.iloc[[-1]])[0]
    return {j["model"]: pd.DataFrame.from_dict(out[j["model"]], orient="index", columns=j["quantiles"], dtype=float) for j in jobs}


def agreement(first: dict, second: dict, options: list, current: float) -> tuple[pd.DataFrame, dict]:
    """first, second: the same models' forecasts made in two ways. Two runs agree if no forecast of any day is further
    apart than the tolerance, so both the rounding and the distance between two models are the largest over all days."""
    rounding = {m: float((first[m] - second[m]).abs().max(axis=None)) for m in first}
    models = list(first)
    pairs = {f"{a} / {b}": float((first[a] - first[b]).abs().max(axis=None)) for i, a in enumerate(models) for b in models[i + 1 :]}
    error, gap = max(rounding.values()), min(pairs.values())
    usable = [t for t in options if error < t < gap]
    rows = [*({"option": t, "above_rounding": t > error, "below_smallest_model_difference": t < gap} for t in options),
            *({"model": m, "two_ways_differ_by": v} for m, v in rounding.items()), *({"models": p, "models_differ_by": v} for p, v in pairs.items())]
    chosen = current if current in usable or not usable else min(usable)
    verdict = "practical choice" if not usable else "kept" if chosen == current else "changed"
    facts = f"The two ways of computing differ by at most {error:.3g}; the two most alike models differ by {gap:.3g} on their most different day."
    why = f"{chosen:g} lies between the two." if usable else "No option lies between the two, so none is supported."
    return pd.DataFrame(rows), {"current": current, "options": options, "chosen": chosen, "verdict": verdict, "intervals": {}, "comparisons": len(options) - 1, "reason": f"{facts} {why} Measured on the forecasts of 2018, retrained as in steps 1 and 2, not on the nightly loop itself."}


def stage_checks(ctx: Context):
    rule, period = ctx.basis["checks"], ctx.basis["confirm_on"]
    raw = load_raw(ctx.cfg, period["end"])
    frame = features(ctx.cfg, raw)
    level = frame[ctx.cfg["target_anchor"]]
    table = extreme_ratios(raw[0], level, rule["extreme_value_ratio"]["options"])
    entry = choose_ratio(table, rule["extreme_value_ratio"]["current"])
    entry["reason"] += f" The usual level is {ctx.cfg['target_anchor']}; the {len(raw[0]) - len(level)} first days have none."
    write(ctx, "checks", "extreme_value_ratio", table, entry)

    name = "fault_day_of_month"
    table = fault_days(raw[0], level, period, rule[name]["options"], entry["chosen"])
    usual = table[table["option"] == rule[name]["current"]].set_index("decision")
    table["changed"] = [(r.stopped_by_the_system, r.found_by_the_list) != tuple(usual.loc[r.decision, ["stopped_by_the_system", "found_by_the_list"]]) for r in table.itertuples()]
    result = sensitivity_entry(rule[name]["current"], rule[name]["options"], table, f"faults on day {', '.join(map(str, rule[name]['options']))} of the month")
    result["reason"] = result["reason"].replace("decisions", "fault counts") + " Measured on 2018 data and on detection the same evening only; recovery and the interrupted night need the nightly loop."
    write(ctx, "checks", name, table, result)

    jobs = [trial_job(ctx, m, frame, v["columns"], v["params"], period, "agreement · 2018", ctx.cfg["target_anchor"]) for m, v in ctx.chosen["pool"].items()]
    first = {j["model"]: r["forecasts"][j["quantiles"]] for j, r in zip(jobs, run_trials(ctx, jobs, {"test": "agreement_tolerance", "period": "2018"}))}
    second = ctx.pool.submit(one_day_at_a_time, ctx.cfg, raw, [{k: v for k, v in j.items() if k != "frame"} for j in jobs]).result()
    write(ctx, "checks", "agreement_tolerance", *agreement(first, second, rule["agreement_tolerance"]["options"], rule["agreement_tolerance"]["current"]))


STAGES = {"foundation": stage_foundation, "edges": stage_edges, "cadence": stage_cadence, "policy": stage_policy, "statistics": stage_statistics, "checks": stage_checks}


def run_stage(ctx: Context, name: str):
    ctx.book.sources = {}  # what an earlier stage read is not a source of this one, and sources are part of every key
    STAGES[name](ctx)


def make_context(pool, book: BasisBook, cfg: dict, basis: dict, rules: dict) -> Context:
    path = study.OUT / "2_selected_models.yaml"
    if not path.is_file():
        raise SystemExit(f"{path.name} is missing: run the models stage first")
    chosen = yaml.safe_load(path.read_text(encoding="utf-8"))
    study.check_model_stage(chosen, book.identity, cfg)
    if basis["confirm_on"] != cfg["score"] or rules["bootstrap"] != cfg["bootstrap"]:
        raise SystemExit("The basis, threshold and study settings must share the year 2018 and the bootstrap")
    book.rules = {"basis": basis, "bootstrap": cfg["bootstrap"], "thresholds": rules}  # all of them from the start, so that keys do not depend on the stage
    return Context(pool, book, cfg, basis, rules, chosen)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", choices=STAGES, required=True)
    ap.add_argument("--tracking-uri", required=True)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    commit = study.clean_commit()
    for protocol in (PROTOCOL, thresholds.PROTOCOL):
        if study.git("status", "--porcelain", "--", str(protocol)):
            raise SystemExit(f"Commit {protocol.name} before running")
    cfg, rules, basis = (yaml.safe_load(p.read_text(encoding="utf-8")) for p in (study.CONFIG, thresholds.CONFIG, CONFIG))
    holidays = study.file_hash(study.HOLIDAYS)
    identity = {"commit": commit, **study.data_version(), "code_sha256": study.code_version(), "settings_sha256": study.file_hash(study.CONFIG), "holidays_sha256": holidays, "features": {**cfg["features"], "holidays": holidays},
                "threshold_settings_sha256": study.file_hash(thresholds.CONFIG), "basis_settings_sha256": study.file_hash(CONFIG), "policy_sha256": thresholds.policy_version(BASIS_CODE)}
    book, began = BasisBook(args.tracking_uri, f"{cfg['experiment_prefix']}-{EXPERIMENT}", identity, cfg, None), time.perf_counter()
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        run_stage(make_context(pool, book, cfg, basis, rules), args.stage)
    print(f"done in {time.perf_counter() - began:.0f} s")


if __name__ == "__main__":
    main()
