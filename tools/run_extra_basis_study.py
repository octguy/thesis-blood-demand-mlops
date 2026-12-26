#!/usr/bin/env python3
"""Run the comparisons of docs/giao-thuc-can-cu-bo-sung.md, with every trial kept in MLflow.

    .venv/bin/python tools/run_extra_basis_study.py --stage trees --tracking-uri http://127.0.0.1:15001

The options come from configs/public/extra_basis_study.yaml, which is locked. This script only carries them out, with the
trials, comparisons and verdicts of tools/run_basis_study.py.
- One table per stage, reports/thesis_study/basis/extra_<stage>.csv, and one entry per value in extra_verdicts.yaml beside it.
  Every entry says in `if_changed` how much the result moves.
- trees, lag_1, schedule_start, missing_day and alerts fit models; missing_day_settings, weights and edges fit nothing. alerts also needs the
  finished threshold study. edges can run at any time and says what is not there yet, so run it again as the last stage.
- Every stage first checks the results it builds on (check_upstream). When a choice changed, the entries made from the old one
  must be made again.
- Resumable: a finished trial is read back from MLflow, and a stage replaces its own entries only.
- Never reads 2019, and refuses to run from uncommitted code.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import multiprocessing
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_basis_study as basis  # first: it sets the thread limits and the path to src

import joblib
import numpy as np
import pandas as pd
import yaml
from check_decisions import place
from scipy.stats import binom

from bloodcast import policy
from bloodcast.evaluate import contiguous_block_indices, pinball_daily
from bloodcast.features import build_features
from bloodcast.ops import daily, monitor, scoring

study, thresholds, NONE = basis.study, basis.thresholds, basis.NONE
CONFIG = ROOT / "configs/public/extra_basis_study.yaml"
PLAN = ROOT / "configs/public/policy_study.yaml"
OTHER_ALERTS = ROOT / "configs/public/ops_zenodo_prod2019.yaml"  # the other alerts were compared with the levels of the sealed run
PROTOCOL = ROOT / "docs/giao-thuc-can-cu-bo-sung.md"
OUT = basis.OUT
CODE = [*thresholds.POLICY_CODE, Path(basis.__file__).resolve(), Path(monitor.__file__), Path(scoring.__file__), Path(__file__).resolve()]
BORROWED = (daily._rule_thresholds, daily.refresh_incidents, place)  # the only parts of their files that are used here
# What the numbers of an earlier step rest on. Not the scripts that ran it: they also change when a later step is added, and what
# they chose is checked against their stored tables instead.
FORECASTS = [*study.FORECAST_CODE, ROOT / "src/bloodcast/evaluate.py", study.CONFIG, study.HOLIDAYS]
REPLAYS = [*FORECASTS, *(ROOT / "src/bloodcast" / n for n in ("policy.py", "ops/calibration.py", "block_length.py")), thresholds.CONFIG]
BASEL_PROBABILITY = 0.95  # MAR99, page 7: where the warning zone starts
NOT_ENOUGH = "not enough openings"
THRESHOLD_STATISTICS = inspect.getsource(sys.modules[daily.__name__]).split("THRESHOLD_STATS = ")[1].split("\n}\n")[0]  # how "validation_max" is worked out
SCORE_TABLES = [(2, "2_model_trials.csv"), (3, "3_cadence_trials.csv"), (4, "4_alert.csv"), (4, "4_margin.csv")]  # step that makes it, table that is read
CANNOT_TELL, AGAINST_NONE = "cannot tell apart", "winning L2 penalty against none"
PRIMARY = ("trees", "lag 1", "missing day", "alerts")  # the families of comparisons that can change a value


def code_version() -> str:
    return hashlib.sha256("".join([thresholds.policy_version(CODE), *map(inspect.getsource, BORROWED)]).encode()).hexdigest()


class ExtraBook(basis.BasisBook):
    def _common(self):
        return {**super()._common(), "extra_settings.yaml": CONFIG.read_text(encoding="utf-8"), "extra_protocol.md": PROTOCOL.read_text(encoding="utf-8")}


@dataclass
class Context(basis.Context):
    extra: dict = field(default_factory=dict)
    plan: dict = field(default_factory=dict)  # policy_study.yaml
    monitoring: dict = field(default_factory=dict)  # of the operations configuration that the policies take their other alerts from


# --- J: the alert level when the test cannot choose one -------------------------------------------------------------
def basel_level(window: int, share: float, probability: float = BASEL_PROBABILITY) -> int:
    """The smallest k for which at most k misses in `window` independent days has at least this probability, when a day is
    a miss with probability `share`."""
    return int(binom.ppf(probability, window, share))


# --- output ---------------------------------------------------------------------------------------------------------
def moves(score: dict, current, what: str = "Pinball") -> str:
    """How much the result changes across the options, in one sentence."""
    low, high = min(score, key=score.get), max(score, key=score.get)
    if not policy.beyond_rounding(score[high] - score[low], score[high]):
        return f"{what} is the same with every option ({score[current]:.4f})."
    name = lambda o: basis.show(basis.plain(o))  # noqa: E731
    return f"{what} runs from {score[low]:.4f} ({name(low)}) to {score[high]:.4f} ({name(high)}), a range of {100 * (score[high] - score[low]) / score[current]:.2f}% of the {score[current]:.4f} with {name(current)}."


def recorded(ctx: Context) -> dict:
    """The entries made so far, refused if any of them was made from other data."""
    path, data = OUT / "extra_verdicts.yaml", ctx.book.identity["data_dvc_md5"]
    values = yaml.safe_load(path.read_text(encoding="utf-8"))["values"] if path.is_file() else {}
    if other := [n for n, v in values.items() if v["data_dvc_md5"] != data]:
        raise SystemExit(f"{path.name} holds values made from other data than {data}: {', '.join(other)}. Move them away before running")
    return values


def replace_file(path: Path, text: str):
    """Written beside the old file first, so that an interrupted run leaves the old one whole."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_text(text, encoding="utf-8")
    partial.replace(path)


def short_hash(*what) -> str:
    return hashlib.sha256(json.dumps(what, sort_keys=True, default=str).encode()).hexdigest()[:16]


def made_from(ctx: Context, stage: str) -> dict:
    """What the entries of a stage rest on: the code and settings it uses, and the choices and score tables of the earlier
    steps it reads."""
    step, chosen = STEPS_READ[stage], [ctx.chosen["starting_model"], ctx.chosen["pool"]]
    if step >= 3:
        chosen.append(cadence(ctx))
    if step >= 4:
        chosen.append(basis.threshold_choice(ctx, ctx.chosen["starting_model"], cadence(ctx)))
    others = [ctx.monitoring, ctx.plan["calibration_gamma"], THRESHOLD_STATISTICS] if stage == "alerts" else [ctx.extra["missing_day"]] if stage == "missing_day_settings" else []
    if stage == "trees":  # a next value that wins is placed in the list that the basis study made longer
        others = [(v["options"], v["chosen"]) for m in ctx.basis["grid_edges"] if (v := basis.recorded(ctx).get(basis.edge_name(m)))]
    tables = [hashlib.sha256((study.OUT / name).read_bytes()).hexdigest() for at, name in SCORE_TABLES if at <= step]
    return {"code": short_hash(ctx.book.identity["code_sha256"], ctx.book.identity["policy_sha256"]), "choices": short_hash(chosen), "tables": short_hash(tables),
            "settings": short_hash(ctx.cfg, ctx.rules, ctx.basis["choose_on"], ctx.basis["confirm_on"], ctx.extra[stage], others)}


MODEL_STAGES = {"trees": ("trees", "trees, look at 2018", "tree seeds"), "lag_1": ("lag 1", "lag 1, look at 2018")}  # they can change the models; stage -> its comparisons


def planned(ctx: Context) -> dict:
    """Family -> number of comparisons that the settings ask for, whatever was run."""
    tests, extra = {k: len(options) - 1 for k, (_, options) in tree_tests(ctx).items()}, ctx.extra
    seeds = sum(n for (_, p), n in tests.items() if p == "random_state")
    trees = sum(tests.values()) - seeds
    again = extra["missing_day_settings"]
    return {"trees": trees, "lag 1": 1, "missing day": len(extra["missing_day"]["options"]) - 1, "alerts": len(ALERTS) - 1, "trees, look at 2018": trees, "tree seeds": seeds * 2, "lag 1, look at 2018": 1,
            "missing day, other settings": (len(again["median_of"]) + len(again["score_days"]) - 2) * (len(extra["missing_day"]["options"]) - 1),
            "start of the schedule": len(extra["schedule_start"]["offset_days"]) - 1, "quantile weights": len(extra["weights"]["criteria"]) - 1, "alert on the upper bound": 1,
            "weekly win rate": len(ALERTS), "weekly win rate against the upper bound": len(ALERTS) - 1}


def chance(ctx: Context) -> str:
    n = sum(planned(ctx)[f] for f in PRIMARY)
    return f"{n} comparisons can change a value, each at {study.CONFIDENCE_PERCENT}% and without a correction for their number, so a few may win by chance."


def write(ctx: Context, stage: str, made: list[tuple[str, pd.DataFrame, dict]]):
    """Everything one stage found, in the place of what an earlier run of the same stage wrote. contrasts: family ->
    [computed, not computable]."""
    order, made_by = list(STAGES), {**{k: ctx.book.identity[k] for k in ("commit", "data_dvc_md5")}, "made_from": made_from(ctx, stage)}
    values = {n: v for n, v in recorded(ctx).items() if v["stage"] != stage}
    for name, table, entry in made:
        entry = {k: v for k, v in entry.items() if k != "comparisons"}
        wins = entry["verdict"] == "kept" if stage == "alerts" else entry["chosen"] != entry["current"]
        if wins and set(entry["contrasts"]) & {*PRIMARY}:
            entry["reason"] += f" {chance(ctx)}"
        values[name] = json.loads(json.dumps({**entry, "stage": stage, **made_by}))
        ctx.book.decided(f"extra {name}", {"chosen": basis.show(entry["chosen"]), "verdict": entry["verdict"], "reason": f"{entry['reason']} {entry['if_changed']}"}, table)
        print(f"{name}: {basis.show(entry['chosen'])} ({entry['verdict']}). {entry['reason']} {entry['if_changed']}", flush=True)
    values, count = dict(sorted(values.items(), key=lambda x: order.index(x[1]["stage"]))), {}
    for family, numbers in ((f, n) for v in values.values() for f, n in v["contrasts"].items()):
        count[family] = [a + b for a, b in zip(count.get(family, [0, 0]), numbers)]
    plan = planned(ctx) | {f: sum(n) for f, n in count.items() if f == AGAINST_NONE}  # made only when a penalty wins
    families = {f: dict(zip(("planned", "computed", "not_computable"), (n, *count.get(f, [0, 0])))) for f, n in plan.items()}
    table = pd.concat([t.assign(value=n)[["value", *t.columns]] for n, t, _ in made], ignore_index=True)
    replace_file(OUT / f"extra_{stage}.csv", table.to_csv(index=False, float_format="%.12g"))
    replace_file(OUT / "extra_verdicts.yaml", yaml.safe_dump({"study_version": ctx.cfg["study_version"], "chance": chance(ctx), "comparisons": families, "values": values}, sort_keys=False, allow_unicode=True))


# --- the results that a stage builds on -----------------------------------------------------------------------------
def refuse(name: str, wrong: list[str]):
    if wrong:
        raise SystemExit(f"{name} cannot be used: {'; '.join(wrong)}. Run the step that makes it again")


def changed_since(commit: str, files: list[Path]) -> list[str]:
    """What is wrong with a result made at `commit`: the files behind its numbers that have changed since."""
    try:
        changed = study.git("diff", "--name-only", commit, "HEAD", "--", *map(str, files)).split()
    except subprocess.CalledProcessError:
        return [f"its commit {commit} is not in this repository"]
    return [f"changed since {commit[:7]}: {', '.join(changed)}"] if changed else []


def scores_of_step_2(ctx: Context) -> pd.DataFrame:
    """2_model_trials.csv, refused unless it is complete and gives the selection that is in use."""
    t, days, wrong = pd.read_csv(study.OUT / "2_model_trials.csv"), {k: len(pd.date_range(*dates)) for k, dates in (("tuning", ctx.chosen["tuned_on"]), ("score", ctx.chosen["scored_on"]))}, []
    for m, info in ctx.chosen["pool"].items():
        grid = ctx.cfg["models"][m]["grid"]
        label = lambda p, grid=grid: ", ".join(f"{k}={p[k]}" for k in grid)  # noqa: E731
        tuning, score = (t[(t["model"] == m) & (t["step"] == step)] for step in days)
        if sorted(tuning["settings"]) != sorted(map(label, study.settings_grid(grid))) or list(score["settings"]) != [label(info["params"])]:
            wrong.append(f"the rows of {m} are not those of its grid and its chosen settings")
        elif label(info["params"]) not in set(tuning.loc[tuning["pinball"] == tuning["pinball"].min(), "settings"]):
            wrong.append(f"{label(info['params'])} of {m} does not have the lowest pinball")
    if sorted(t.loc[t["step"] == "score", "model"]) != sorted([*ctx.chosen["pool"], "ma7"]) or not {*t["model"]} <= {*ctx.chosen["pool"], "ma7"} or not {*t["step"]} <= {*days}:
        wrong.append("its models are not those that step 2 chose from")
    score = t[(t["step"] == "score") & t["model"].isin(ctx.chosen["pool"])]
    if ctx.chosen["starting_model"] not in set(score.loc[score["pinball"] == score["pinball"].min(), "model"]):
        wrong.append(f"{ctx.chosen['starting_model']} does not have the lowest pinball on 2018")
    if (t["days"] != t["step"].map(days)).any() or not np.isfinite(t["pinball"]).all() or not np.isfinite(score[ctx.extra["weights"]["criteria"]]).all(axis=None):
        wrong.append("a row has no score or does not cover its whole year")
    refuse("2_model_trials.csv", wrong)
    return t


def check_table(ctx: Context, file: str, model: str, option: str, wanted: list, more: list[str]):
    """The table of a later step must have one row for every model (and `more`) with every option its settings ask for."""
    t, days = pd.read_csv(study.OUT / file, dtype={option: str}), len(pd.date_range(*ctx.chosen["scored_on"]))
    wrong = [] if sorted(zip(t[model], t[option])) == sorted((m, str(o)) for m in [*ctx.chosen["pool"], *more] for o in wanted) else [f"it does not have one row for every model with each of the options {wanted}"]
    if not np.isfinite(t["pinball"]).all() or (t.loc[~t[model].isin(more), "days"] != days).any():
        wrong.append("a row has no pinball or does not cover its whole year")
    refuse(file, wrong)


def check_verdicts(ctx: Context, found: dict):
    """The entries of the basis study: made with these options, these settings and the present choice of step 2."""
    rules, wrong = basis_rules(ctx), []
    for m in ctx.basis["grid_edges"]:
        if (v := found.get(basis.edge_name(m))) and not settings_of(v["current"]).items() <= ctx.chosen["pool"][m]["params"].items():
            wrong.append(f"{basis.edge_name(m)} starts from {v['current']}, which step 2 no longer chooses")
    wrong += [f"{n} has other options than its settings" for n, r in rules.items() if n in found and (found[n]["options"], found[n]["current"]) != (r["options"], r["current"])]
    for commit in dict.fromkeys(v["commit"] for v in found.values()):
        wrong += changed_since(commit, [*REPLAYS, basis.CONFIG])
    refuse("verdicts.yaml", wrong)


def check_models(ctx: Context, stage: str, mine: dict):
    """The tree settings and lag 1 are the first things this study can change, and every later stage uses the models made with
    them."""
    again = "Record the change in thesis_study.yaml and do steps 1 to 4 again before any later stage"
    earlier = [s for s in MODEL_STAGES if list(STAGES).index(s) < list(STAGES).index(stage)]
    trees = {n: v for n, v in mine.items() if v["stage"] == "trees" and "trees" in earlier}
    for m, p in tree_tests(ctx) if trees else ():
        if (v := trees.get(f"{m}_{p}")) and p != "random_state" and v["chosen"] != v["current"]:
            used = {k: named(x, k) for k, x in {**ctx.cfg["models"][m]["base"]["params"], **ctx.chosen["pool"][m]["params"]}.items()}
            wanted = settings_of(v["chosen"]) if "=" in str(v["chosen"]) else {p: v["chosen"]}
            if not wanted.items() <= used.items():
                raise SystemExit(f"The trees stage chose {basis.show(v['chosen'])} for {m}.{p}, but the models in use have {', '.join(f'{k}={used[k]}' for k in wanted)}. {again}")
    if "lag_1" in earlier and "lag_1" in mine and mine["lag_1"]["chosen"] != lag_1_in_use(ctx):
        raise SystemExit(f"The lag_1 stage chose {mine['lag_1']['chosen']} for {ctx.extra['lag_1']['without']}, but the models in use have {lag_1_in_use(ctx)}. {again}")
    for s in earlier:
        if parts := [v["contrasts"] for v in mine.values() if v["stage"] == s]:
            count = {f: sum(sum(c.get(f, [0])) for c in parts) for f in MODEL_STAGES[s]}
            refuse("extra_verdicts.yaml", [f"the {s} stage was stopped: {n} of {planned(ctx)[f]} comparisons of the family '{f}' are there" for f, n in count.items() if n != planned(ctx)[f]])


def check_upstream(ctx: Context, stage: str):
    """Refuse a stage whose inputs are stale or incomplete. Data, study version, dates and the value itself are checked by the
    functions of the study that read each selection."""
    step, later = STEPS_READ[stage], stage == "edges"
    refuse("2_selected_models.yaml", changed_since(ctx.chosen["commit"], FORECASTS))
    scores_of_step_2(ctx)
    path = study.OUT / "3_selected_cadence.yaml"
    if step >= 3 or later and path.is_file():
        cadence(ctx)
        refuse(path.name, changed_since(yaml.safe_load(path.read_text(encoding="utf-8"))["commit"], FORECASTS))
        check_table(ctx, "3_cadence_trials.csv", "model", "window", ctx.cfg["windows"], [])
    path = study.OUT / "4_selected_thresholds.yaml"
    if step >= 4 or later and path.is_file():
        basis.threshold_choice(ctx, ctx.chosen["starting_model"], cadence(ctx))
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        refuse(path.name, changed_since(doc["commit"], REPLAYS))
        offered = {"calibration_window_days": [NONE, ctx.rules["calibration"]["window_days"]], "monitor_days": [ctx.rules["monitor_days"]]}  # the two that only this study reads
        refuse(path.name, [f"{k} is {doc['thresholds'][k]['chosen']}, expected one of {v}" for k, v in offered.items() if doc["thresholds"][k]["chosen"] not in v])
        for file, options in (("4_alert.csv", [NONE, *ctx.rules["alert"]["levels"]]), ("4_margin.csv", ctx.rules["margin"]["percent"])):
            check_table(ctx, file, "start", "option", options, ["mean of all starting models"])
    if stage in ("trees", "edges"):
        check_verdicts(ctx, basis.recorded(ctx))
    mine = recorded(ctx)
    check_models(ctx, stage, mine)
    if later:
        now = {s: made_from(ctx, s) for s in dict.fromkeys(v["stage"] for v in mine.values()) if s != stage}
        refuse("extra_verdicts.yaml", [f"{s} was made from other code, settings, choices or scores" for s in now if any(v["made_from"] != now[s] for v in mine.values() if v["stage"] == s)])


def raw_until(ctx: Context, end: str) -> tuple:
    if end not in ctx.raw:
        ctx.raw[end] = basis.load_raw(ctx.cfg, end)  # refuses any day after 2018
    return ctx.raw[end]


def judged(c: basis.Comparison, boot: dict, family: str) -> dict:
    """The entry of a value that the keep or change rule decides."""
    return {**c.entry(boot), "if_changed": moves(c.score(), c.current), "contrasts": {family: [len(c.series) - 1, 0]}}


def looked_at(c: basis.Comparison, boot: dict, family: str) -> dict:
    """The entry of a value that nothing is chosen for: does the result depend on it?"""
    against, main = c.against(boot), boot["block_days"]
    clear = lambda s: [o for o, x in against.items() if basis.clearly(x, s)]  # noqa: E731
    moved, name = clear(""), lambda o: basis.show(basis.plain(o))
    if c.identical():
        verdict, text = "no effect", f"Every option gives the same daily loss for {c.of}."
    elif moved:
        verdict, text = "practical choice", f"The result depends on this value: {', '.join(f'{name(o)} saves {thresholds.interval(against[o])}' for o in moved)} against {name(c.current)}."
    else:
        verdict, text = CANNOT_TELL, f"No option is clearly better or worse than {name(c.current)} for {c.of}, which does not show that they are equal."
    entry = c.entry(boot)
    return {**entry, "chosen": basis.plain(c.current), "verdict": verdict, "if_changed": moves(c.score(), c.current), "contrasts": {family: [len(against), 0]},
            "same_decision_with_blocks": {b: bool(clear(f"_block{b}")) == bool(moved) for b in entry["same_decision_with_blocks"] if b != main}, "reason": f"{text} Nothing is chosen from it. {c.note}".strip()}


def against_none(c: basis.Comparison, entry: dict, boot: dict) -> dict:
    """A penalty that wins must also be clearly better than no penalty, or it is a practical choice."""
    if entry["chosen"] in (entry["current"], NONE) or NONE not in c.series:
        return entry
    x = thresholds.compare(c.series[NONE], c.series[entry["chosen"]], boot)
    better = basis.clearly(x) > 0
    same = {b: s and (basis.clearly(x, f"_block{b}") > 0) == better for b, s in entry["same_decision_with_blocks"].items()}
    return {**entry, "same_decision_with_blocks": same, "verdict": entry["verdict"] if better else "practical choice", "contrasts": {**entry["contrasts"], AGAINST_NONE: [1, 0]}, "intervals": {**entry["intervals"], f"{entry['chosen']} against none": {"gain": x["gain"], **{f"block_{b}": [x[f"gain_low{e}"], x[f"gain_high{e}"]] for b, e in [(boot["block_days"], ""), *((b, f"_block{b}") for b in boot["sensitivity_block_days"])]}}},
            "reason": f"{entry['reason']} It is {'' if better else 'not '}clearly better than none (saves {thresholds.interval(x)})."}


# --- G.1 and K: the settings of the tree models that step 2 did not tune, and the next value beyond its lists --------------------------------------------------
def tree_values(ctx: Context) -> dict:
    """(model, parameter) -> options, the one in use exactly as the study writes it, so that it is the same trial."""
    rule, out = ctx.extra["trees"], {}
    for s in rule["settings"].values():
        for model, parameter in s["parameter"].items():
            out[model, parameter] = s["options"]
    out |= {(m, "random_state"): rule["seeds"] for m in dict.fromkeys(m for m, _ in out)}
    made = {}
    for (m, p), options in out.items():
        now = ctx.cfg["models"][m]["base"]["params"][p]
        if now not in options or p in ctx.cfg["models"][m]["grid"]:
            raise SystemExit(f"{p} of {m} must be a setting that step 2 did not tune, with {now} among its options")
        made[m, p] = [now if o == now else o for o in options]
    return made


def next_values(ctx: Context) -> dict:
    """(model, parameter) -> label -> the settings that change: the one in use first, then the next value beyond the end of
    the list it was chosen at. A slower learning rate is tried with every number of trees that the rule asks for."""
    rule, out = ctx.extra["trees"], {}
    trees = rule["trees_with_a_slower_learning_rate"]
    for m, values in rule["next_values"].items():
        now, grid = ctx.chosen["pool"][m]["params"], ctx.cfg["models"][m]["grid"]
        for p, value in values.items():
            if not (now[p] == min(grid[p]) > value or now[p] == max(grid[p]) < value):
                raise SystemExit(f"{value} is not beyond the end of {grid[p]} at which step 2 chose {p} = {now[p]} of {m}")
            count = trees["parameter"][m]
            tried = [{p: now[p], count: now[count]}, *({p: value, count: k * now[count]} for k in trees["times"])] if p == "learning_rate" else [{p: now[p]}, {p: value}]
            out[m, p] = {", ".join(f"{k}={v}" for k, v in t.items()): t for t in tried}
    return out


def named(option, parameter: str):
    """No L2 penalty is "doing without". The key NONE makes the usual rule treat it so."""
    return NONE if option == 0 and parameter != "random_state" else option


def tree_tests(ctx: Context) -> dict:
    """(model, parameter) -> (current option, option -> the settings that change)."""
    tests = {(m, p): (named(ctx.cfg["models"][m]["base"]["params"][p], p), {named(o, p): {p: o} for o in options}) for (m, p), options in tree_values(ctx).items()}
    return tests | {k: (next(iter(options)), options) for k, options in next_values(ctx).items()}


def tree_trials(ctx: Context, period: dict) -> list[dict]:
    """One row per option with its daily loss and scores."""
    frame, year, jobs = basis.features(ctx.cfg, raw_until(ctx, period["end"])), period["start"][:4], []
    for (m, p), (_, options) in tree_tests(ctx).items():
        info = ctx.chosen["pool"][m]
        jobs += [basis.trial_job(ctx, m, frame, info["columns"], {**info["params"], **changes}, period, f"{', '.join(f'{k}={v}' for k, v in changes.items())} · {year}", ctx.cfg["target_anchor"]) | {"parameter": p, "option": o} for o, changes in options.items()]
    results = basis.run_trials(ctx, jobs, {"test": "extra trees", "period": year})
    return [{"model": j["model"], "parameter": j["parameter"], "option": j["option"], "year": int(year), "loss": study.daily_loss(r["forecasts"], ctx.cfg["quantiles"]), "run_id": r["run_id"],
             **study.score(r["forecasts"], ctx.cfg["quantiles"])} for j, r in zip(jobs, results)]


def tree_comparison(ctx: Context, model: str, parameter: str, trials: list[dict]) -> basis.Comparison:
    mine = [t for t in trials if (t["model"], t["parameter"]) == (model, parameter)]
    series = {o: pd.concat([t["loss"] for t in mine if t["option"] == o]) for o in dict.fromkeys(t["option"] for t in mine)}
    rows = [{**{k: v for k, v in t.items() if k not in ("loss", "option", "parameter")}, "option": basis.show(t["option"])} for t in mine]
    return basis.finish(basis.Comparison(f"{model}_{parameter}", tree_tests(ctx)[model, parameter][0], series, of=model), rows, ctx.boot)


def new_end(ctx: Context, model: str, verdict: dict) -> str:
    """Said of a next value that won: is it the end of its list again? No further value is added."""
    stands = {p: list_place(ctx, f"{model}.{p}", chosen, options) for p, (options, chosen) in grid_lists(ctx, model, [basis.recorded(ctx).get(basis.edge_name(model)), verdict]).items() if chosen != ctx.chosen["pool"][model]["params"][p]}
    ends, lowest = ([p for p, x in stands.items() if x == kind] for kind in ("end", "cannot go further"))
    return (f" The new {' and '.join(ends)} is again the end of what was tried: it is not known whether a value further on is better, and no more are tried." if ends else "") + (f" The new {' and '.join(lowest)} is the smallest possible." if lowest else "")


def stage_trees(ctx: Context):
    names, made = list(tree_tests(ctx)), []
    first = tree_trials(ctx, ctx.basis["choose_on"])
    for m, p in names:
        if p != "random_state":
            c = tree_comparison(ctx, m, p, first)
            entry = against_none(c, judged(c, ctx.boot, "trees"), ctx.boot)
            if (m, p) in next_values(ctx):
                entry["reason"] += new_end(ctx, m, entry)
            made.append((c.name, c.table, entry))
    write(ctx, "trees", made)  # before a row of 2018 is read
    second = tree_trials(ctx, ctx.basis["confirm_on"])
    look = [tree_comparison(ctx, m, p, second) for m, p in names if p != "random_state"]
    table = pd.concat([c.table.assign(value=c.name, role="look at 2018, decides nothing") for c in look], ignore_index=True)
    replace_file(OUT / "look_2018/extra_trees.csv", table.to_csv(index=False, float_format="%.12g"))
    for (_, _, entry), c in zip(made, look):
        entry["contrasts"]["trees, look at 2018"] = [len(c.series) - 1, 0]
    for year, trials in ((2017, first), (2018, second)):
        for m, p in names:
            if p == "random_state":
                c = tree_comparison(ctx, m, p, trials)
                c.name, c.note = f"{c.name}_{year}", f"Judged on {year} alone."
                made.append((c.name, c.table, looked_at(c, ctx.boot, "tree seeds")))
    write(ctx, "trees", made)


# --- change 20: lag 1 -----------------------------------------------------------------------------------------------
def lag_1_in_use(ctx: Context):
    return 1 if any(ctx.extra["lag_1"]["without"] in info["columns"] for info in ctx.chosen["pool"].values()) else NONE


def lag_1_comparison(ctx: Context, period: dict) -> basis.Comparison:
    """Every model with and without the demand of the day before. The models in use are one of the two."""
    now, year, out, jobs = lag_1_in_use(ctx), period["start"][:4], ctx.extra["lag_1"]["without"], []
    frame = basis.features(ctx.cfg, raw_until(ctx, period["end"]), lags=sorted({1, *ctx.cfg["features"]["lags"]}))
    for o in (1, NONE):
        for m, info in ctx.chosen["pool"].items():
            columns = info["columns"] if o == now else [*info["columns"], out] if o == 1 else [c for c in info["columns"] if c != out]
            jobs.append(basis.trial_job(ctx, m, frame, columns, info["params"], period, f"{'with' if o == 1 else 'without'} lag 1 · {year}", ctx.cfg["target_anchor"]) | {"option": o})
    results = basis.run_trials(ctx, jobs, {"test": "extra lag_1", "period": year})
    q, options = ctx.cfg["quantiles"], [j["option"] for j in jobs]
    series = {o: basis.mean_of([study.daily_loss(r["forecasts"], q) for x, r in zip(options, results) if x == o]) for o in dict.fromkeys(options)}
    rows = [{"option": j["option"], "model": j["model"], **study.score(r["forecasts"], q), "run_id": r["run_id"]} for j, r in zip(jobs, results)]
    return basis.finish(basis.Comparison("lag_1", now, series, note="The other predictors and settings of each model stay as they were chosen with it."), rows, ctx.boot)


def stage_lag_1(ctx: Context):
    c = lag_1_comparison(ctx, ctx.basis["choose_on"])
    entry = judged(c, ctx.boot, "lag 1")
    write(ctx, "lag_1", [(c.name, c.table, entry)])  # before a row of 2018 is read
    look = lag_1_comparison(ctx, ctx.basis["confirm_on"])
    replace_file(OUT / "look_2018/extra_lag_1.csv", look.table.assign(value=c.name, role=lambda t: t["role"].replace("decision", "look at 2018, decides nothing")).to_csv(index=False, float_format="%.12g"))
    entry["contrasts"]["lag 1, look at 2018"] = [1, 0]
    write(ctx, "lag_1", [(c.name, c.table, entry)])


# --- G.2: the weights of the three quantiles ------------------------------------------------------------------------
def leaders(trials: pd.DataFrame, criteria: list[str], starting: str) -> tuple[pd.DataFrame, dict]:
    """Would another model be the starting model if one quantile, or the absolute error, decided alone?"""
    values = trials.set_index("model")[criteria]
    lead = {c: policy.lowest(values[c].to_dict()) for c in criteria}
    if starting not in lead["pinball"]:
        raise SystemExit(f"{starting} is the starting model, but {' and '.join(lead['pinball'])} has the lowest pinball in 2_model_trials.csv")
    behind = {c: 100 * (values.at[starting, c] / values[c].min() - 1) for c in criteria}
    table = pd.DataFrame([{"option": c, "model": m, "score": values.at[m, c], "leads": m in lead[c], "behind_the_lowest_percent": 100 * (values.at[m, c] / values[c].min() - 1)} for c in criteria for m in values.index])
    moved = [c for c in criteria if starting not in lead[c]]
    text = f"{starting} also leads by {', '.join(c for c in criteria if c != 'pinball')}." if not moved else "Another model leads by " + "; ".join(f"{c}: {' and '.join(lead[c])}" for c in moved) + f". {starting} leads by {', '.join(c for c in criteria if c not in moved)}."
    worst = max(criteria, key=behind.get)
    changed = "The starting model stays the same, whichever of them decides." if not moved else f"The starting model would change; by {worst}, where it is furthest behind, {starting} is {behind[worst]:.2f}% above the lowest."
    return table, {"current": "equal weights", "options": criteria, "chosen": "equal weights", "verdict": "practical choice" if moved else "no effect", "intervals": {},
                   "reason": f"{text} Read from the 2018 scores of step 2, without intervals, because nothing was fitted again. The median's pinball is half the absolute error, so these two always agree.", "if_changed": changed, "contrasts": {"quantile weights": [len(criteria) - 1, 0]}}


def stage_weights(ctx: Context):
    trials = scores_of_step_2(ctx)
    trials = trials[(trials["step"] == "score") & (trials["model"] != "ma7")]
    write(ctx, "weights", [("quantile_weights", *leaders(trials, ctx.extra["weights"]["criteria"], ctx.chosen["starting_model"]))])


# --- G.3: the day from which the cadence is counted -----------------------------------------------------------------
def cadence(ctx: Context) -> int:
    path = study.OUT / "3_selected_cadence.yaml"
    if not path.is_file():
        raise SystemExit(f"{path.name} is missing: run the cadence stage first")
    return study.check_cadence_stage(yaml.safe_load(path.read_text(encoding="utf-8")), ctx.book.identity, ctx.cfg, ctx.chosen)


def calendar_trials(ctx: Context, offsets: list[int], tags: dict) -> dict:
    """(offset, model) -> trial. The refit days lie `offset` days later than those of the study. The model that serves
    1 January is then the one of the last refit day before it, so the forecasts start on that day."""
    n, period = cadence(ctx), ctx.basis["confirm_on"]
    if any(not 0 <= o < n for o in offsets):
        raise SystemExit(f"An offset must be shorter than the cadence of {n} days: {offsets}")
    frame, jobs = basis.features(ctx.cfg, raw_until(ctx, period["end"])), []
    for o in offsets:
        begins = pd.Timestamp(period["start"]) + pd.Timedelta(days=o - n if o else 0)
        for m, info in ctx.chosen["pool"].items():
            jobs.append(basis.trial_job(ctx, m, frame, info["columns"], info["params"], {"start": str(begins.date()), "end": period["end"]}, f"calendar {o} days later · 2018", ctx.cfg["target_anchor"], refit_days=n) | {"offset": o})
    return {(j["offset"], j["model"]): r for j, r in zip(jobs, basis.run_trials(ctx, jobs, {**tags, "period": "2018"}))}


def stage_schedule_start(ctx: Context):
    offsets, q, start = ctx.extra["schedule_start"]["offset_days"], ctx.cfg["quantiles"], ctx.basis["confirm_on"]["start"]
    trials = {k: (r["forecasts"].loc[start:], r["run_id"]) for k, r in calendar_trials(ctx, offsets, {"test": "extra schedule_start"}).items()}
    series = {o: basis.mean_of([study.daily_loss(f, q) for (k, _), (f, _) in trials.items() if k == o]) for o in offsets}
    rows = [{"option": o, "model": m, **study.score(f, q), "run_id": run} for (o, m), (f, run) in trials.items()]
    c = basis.finish(basis.Comparison("schedule_start", 0, series, note=f"Refit days every {cadence(ctx)} days, scored on 2018 only."), rows, ctx.boot)
    write(ctx, "schedule_start", [(c.name, c.table, looked_at(c, ctx.boot, "start of the schedule"))])


# --- H: a day without a number --------------------------------------------------------------------------------------
def fill(demand: pd.Series, day: pd.Timestamp, way, median_of: int) -> float:
    """The number put in the place of `day`, from days before it only. `way`: how many days back, or the median."""
    before = demand.loc[: day - pd.Timedelta(days=1)]
    if isinstance(way, int):
        return float(before.loc[day - pd.Timedelta(days=way)])
    return float(before.loc[[day - pd.Timedelta(days=7 * k) for k in range(1, median_of + 1)]].median())


def stored_models(book, run_id: str) -> list[tuple[pd.Timestamp, object]]:
    """(fitted on, model) of every refit of a finished trial."""
    with tempfile.TemporaryDirectory() as tmp:
        models, refits = (book.client.download_artifacts(run_id, name, tmp) for name in ("fitted_models.joblib", "refits.csv"))
        return list(zip(pd.to_datetime(pd.read_csv(refits)["fitted_on"]), joblib.load(models)))


def later_losses(ctx: Context, raw: tuple, models: dict, days: pd.DatetimeIndex) -> dict:
    """Option -> table (missing day, model) of the mean loss over the days after it. Option None has the true number.

    One day at a time is taken away. The model is the one in use on that day, so it never learned from it, and it stays for
    all the days scored. Only numbers up to the last day scored are handed over to the features."""
    rule, q, demand = ctx.extra["missing_day"], ctx.cfg["quantiles"], raw[0].astype(float)
    ahead, rows, true = rule["score_days"], {o: [] for o in (None, *rule["options"])}, basis.features(ctx.cfg, raw)
    for day in days:
        after = pd.date_range(day + pd.Timedelta(days=1), periods=ahead)
        rows[None].append(true.loc[after])
        for o in rule["options"]:
            seen = demand.loc[: after[-1]].copy()
            seen[day] = fill(demand, day, o, rule["median_of"])
            made = build_features(seen, raw[1].loc[: after[-1]], {**ctx.cfg["features"], "holidays": []}).loc[after]
            rows[o].append(made.join(true.loc[after, true.columns.difference(made.columns)]))  # the holidays do not depend on demand, and take most of the time
    out = {}
    for o, parts in rows.items():
        table = pd.DataFrame(index=days, columns=list(models), dtype=float)
        for m, fits in models.items():
            began = pd.DatetimeIndex([d for d, _ in fits])
            in_use = began.searchsorted(days, side="right") - 1
            if in_use.min() < 0:
                raise ValueError("Every missing day needs a model fitted before it")
            for k in np.unique(in_use):
                mine = np.flatnonzero(in_use == k)
                block = pd.concat([parts[i] for i in mine])
                loss = pinball_daily(block["y"], np.asarray(fits[k][1].predict(block), dtype=float), q)
                table.iloc[mine, table.columns.get_loc(m)] = loss.reshape(len(mine), ahead).mean(axis=1)
        out[o] = table
    return out


def check_stored(ctx: Context, raw: tuple, models: dict, trials: dict):
    """The stored models must give the stored forecasts, or something else than the filled day was compared."""
    frame, q = basis.features(ctx.cfg, raw), ctx.cfg["quantiles"]
    for m, fits in models.items():
        kept = trials[0, m]["forecasts"]
        ends = [*(d for d, _ in fits[1:]), kept.index[-1] + pd.Timedelta(days=1)]
        for (began, model), end in zip(fits, ends):
            block = frame.loc[began : end - pd.Timedelta(days=1)]
            gap = np.abs(np.asarray(model.predict(block), dtype=float) - kept.loc[block.index, q].to_numpy()).max()
            if not gap <= policy.ROUNDING * max(1.0, kept[q].abs().max(axis=None)):
                raise SystemExit(f"The stored {m} of {began.date()} does not give the stored forecasts: off by {gap}")


def models_of_2018(ctx: Context) -> tuple[tuple, dict]:
    """The numbers and the stored models that the missing days are tried on."""
    period = ctx.basis["confirm_on"]
    if ctx.extra["missing_day"]["current"] != ctx.plan["fill_from_days_before"]:
        raise SystemExit("The current way must be the one of policy_study.yaml")
    trials = calendar_trials(ctx, [0], {"test": "extra missing_day"})
    ctx.book.sources = {m: r["run_id"] for (_, m), r in trials.items()}
    raw, models = raw_until(ctx, period["end"]), {m: stored_models(ctx.book, r["run_id"]) for (_, m), r in trials.items()}
    check_stored(ctx, raw, models, trials)
    return raw, models


def fill_comparison(ctx: Context, raw: tuple, models: dict) -> tuple[basis.Comparison, dict, int]:
    """The ways to fill a missing day, what each costs against the true number, and the number of missing days."""
    rule, period = ctx.extra["missing_day"], ctx.basis["confirm_on"]
    now, ahead = rule["current"], rule["score_days"]
    days = pd.date_range(period["start"], pd.Timestamp(period["end"]) - pd.Timedelta(days=ahead))  # the last days have no full period after them
    losses, rows = later_losses(ctx, raw, models, days), []
    true = losses.pop(None)
    for o, table in losses.items():
        extra = table - true
        run_id = ctx.book.replayed(f"missing day filled with {o}", "extra missing_day", {"fill": o, "median_of": rule["median_of"], "score_days": ahead, "first_missing_day": days[0].date(), "last_missing_day": days[-1].date()}, {"pinball_after": table.mean(axis=None), "extra_pinball": extra.mean(axis=None)},
                                   {"after_each_missing_day.csv": table.join(extra.add_suffix(" extra")).to_csv(index_label="missing_day")})
        rows += [{"option": o, "model": m, "pinball": table[m].mean(), "extra_against_the_true_number": extra[m].mean(), "worst_missing_day": extra[m].max(), "run_id": run_id} for m in table]
    series = {o: t.mean(axis=1) for o, t in losses.items()}
    cost = {o: float((s - true.mean(axis=1)).mean()) for o, s in series.items()}
    note = f"Pinball of the {ahead} days after a missing day, for {len(days)} missing days; with the true number it is {true.mean(axis=None):.4f}. Neighbouring missing days share most of the days scored, so blocks of 28 days count as well."
    c = basis.finish(basis.Comparison("missing_day_fill", now, series, note=note), rows, ctx.boot)
    c.table["extra_against_the_true_number"] = c.table["extra_against_the_true_number"].fillna(c.table["option"].map({basis.show(o): v for o, v in cost.items()}))
    return c, cost, len(days)


def stage_missing_day(ctx: Context):
    c, cost, _ = fill_comparison(ctx, *models_of_2018(ctx))
    entry = judged(c, ctx.boot, "missing day")
    entry["if_changed"] += f" A filled day costs {', '.join(f'{thresholds.shown(v)} ({o})' for o, v in cost.items())} pinball a day against the true number."
    write(ctx, "missing_day", [(c.name, c.table, entry)])


def stage_missing_day_settings(ctx: Context):
    """Change 21: is the same way chosen when the median takes other days, or when other days are scored?"""
    rule, inputs, made, done = ctx.extra["missing_day"], models_of_2018(ctx), [], {}
    for name, options in ctx.extra["missing_day_settings"].items():
        current, rows = rule[name], []
        for o in [current, *(x for x in options if x != current)]:
            tried = {**rule, name: o}
            if (key := (tried["median_of"], tried["score_days"])) not in done:  # the present settings are in both lists
                c, _, days = fill_comparison(replace(ctx, extra={**ctx.extra, "missing_day": tried}), *inputs)
                done[key] = c.entry(ctx.boot), days
            e, days = done[key]
            block = f"block_{ctx.boot['block_days']}"
            rows.append({"option": o, "role": "decision" if o == current else "look", "missing_days": days, "chosen": basis.show(e["chosen"]), "verdict": e["verdict"], "same_with_other_blocks": all(e["same_decision_with_blocks"].values()),
                         **{f"{way}: {k}": v for way, x in e["intervals"].items() for k, v in (("gain", x["gain"]), ("gain_low", x[block][0]), ("gain_high", x[block][1]))}})
        table = pd.DataFrame(rows)
        table["same_conclusion"] = table["chosen"] == table["chosen"].iloc[0]  # the present setting comes first
        moved = [f"{r.option} ({r.chosen})" for r in table[~table["same_conclusion"]].itertuples()]
        others = table[table["option"] != current]
        text = f"With {', '.join(map(str, others['option']))} in the place of {current} " + (f"the choice changes with {', '.join(moved)}." if moved else f"{table['chosen'].iloc[0]} is chosen again.")
        gains = table[[x for x in table if x.endswith(": gain")]]
        made.append((f"missing_day_{name}", table, {"current": current, "options": options, "chosen": current, "verdict": "practical choice" if moved else "no effect", "intervals": {}, "reason": f"{text} Nothing is chosen from it.",
                     "if_changed": f"Another way of filling saves between {gains.min(axis=None):.4f} and {gains.max(axis=None):.4f} pinball a day against {rule['current']}, over all these settings.", "contrasts": {"missing day, other settings": [len(others) * (len(rule["options"]) - 1), 0]}}))
    write(ctx, "missing_day_settings", made)


# --- I: the alerts --------------------------------------------------------------------------------------------------
# One alert at a time: the other limits of monitor.evaluate_rules are out of reach. The worst level of the reference period
# takes the place of the plain limit, because the rules only read the critical one beside it.
ALERTS = {"upper_misses": "upper_misses", "lower_misses": "lower_misses", "score_ratio_warning": "score_ratio_warning", "score_ratio_critical": "score_ratio_warning",
          "coverage_drop": "coverage_drop", "coverage_drop_critical": "coverage_drop", "psi_warning": "psi_warning", "psi_critical": "psi_critical"}
OUT_OF_REACH = dict.fromkeys(ALERTS.values(), float("inf"))
REFERENCE = "upper_misses"  # the one that opens a comparison: the threshold study decides on it


def open_alerts(f: pd.DataFrame, served: pd.DataFrame, demand: pd.Series, start, refit_days: int, monitoring: dict) -> pd.DataFrame:
    """Which alerts are open for each day from `start` on, for one model that stays in use. As ops/daily.py: the days before
    `start` give the reference, day T is judged with the numbers up to T-1, and nothing is judged before the window is full."""
    q, start, w = [c for c in f if c != "y_true"], pd.Timestamp(start), monitoring["window_days"]
    before, year = f.loc[: start - pd.Timedelta(days=1)], f.loc[start:]
    scorer = scoring.QuantileScore(demand, q)
    reference = {"reference_score": scorer.period(before[q]), "reference_coverage": float(basis.held(before, q[0], q[-1]).mean())}
    limits = {**monitoring["rules"], **daily._rule_thresholds(SimpleNamespace(ops={"monitoring": monitoring}, scorer=scorer), before[q], before["y_true"].to_numpy(dtype=float), *reference.values())}
    loss, inside, y, shown = study.daily_loss(year, q).to_numpy(), basis.held(year, q[0], q[-1]).to_numpy(), year["y_true"].to_numpy(), served.loc[start:, q].to_numpy()
    above, below = y > shown[:, -1], y < shown[:, 0]
    incidents, rows = {a: [] for a in ALERTS}, {}
    for t in range(w, len(year)):
        window, day, yesterday, checked = slice(t - w, t), year.index[t], year.index[t - 1], {"error_too_high", "coverage_too_low", "upper_misses", "lower_misses"}
        stats = {"rolling_score": loss[window].mean(), "rolling_coverage": inside[window].mean(), "upper_misses": int(above[window].sum()), "lower_misses": int(below[window].sum())}
        if t % monitoring["psi_every_days"] == 0:
            trained_until = start + pd.Timedelta(days=(t - 1) // refit_days * refit_days)  # yesterday's model: the refit of today comes after the alerts
            stats["psi_demand"] = monitor.psi(demand.loc[: trained_until - pd.Timedelta(days=1)].iloc[-monitoring["psi_reference_days"] :], demand.loc[:yesterday].iloc[-monitoring["psi_window_days"] :], monitoring["psi_bins"])
            checked.add("demand_drift")
        for a, limit in ALERTS.items():
            fired = monitor.evaluate_rules(yesterday.date(), stats, {**OUT_OF_REACH, limit: limits[a], **reference})
            incidents[a] = daily.refresh_incidents(incidents[a], fired, checked, yesterday.date())
        rows[day] = {a: bool(incidents[a]) for a in ALERTS}
    return pd.DataFrame.from_dict(rows, orient="index")


def after(loss: pd.Series, days: int) -> pd.Series:
    """Mean loss of each day and the days after it, `days` in all. Empty where they reach past the end."""
    return loss[::-1].rolling(days).mean()[::-1]


def tidy(flags: pd.DataFrame, value: pd.Series, alert: str, **about) -> pd.DataFrame:
    """One row per day judged: is the alert open, did it open here, and the value to compare."""
    is_open = flags[alert]
    return pd.DataFrame({"day": flags.index, **about, "open": is_open.to_numpy(), "began": (is_open & ~is_open.shift(1, fill_value=False)).to_numpy(), "value": value.reindex(flags.index).to_numpy(dtype=float)})


def per_cell(t: pd.DataFrame, exposed: str) -> pd.DataFrame:
    """One row per day judged and columns (figure, year, model): what `effect` needs. exposed: the column that says which days
    are measured, "began" or "open". Days that belong to neither group stay as rows, because blocks are runs of days."""
    known, value = t["value"].notna(), t["value"].fillna(0)
    hit, free = known & t[exposed], known & ~t["open"]
    x = pd.DataFrame({"hit": hit, "hit_value": hit * value, "free": free, "free_value": free * value}).astype(float)
    return x.join(t[["day", "year", "model"]]).pivot_table(index="day", columns=["year", "model"], values=list(x), aggfunc="sum", fill_value=0.0)


def effect(x: pd.DataFrame, weights: np.ndarray) -> np.ndarray:
    """How much higher the value is on the measured days than on the days without an alert of the same model and year, as the
    mean over the measured days. One answer per row of weights (how often each day counts), NaN if no measured day can be
    compared."""
    s = {f: weights @ x[f].to_numpy() for f in ("hit", "hit_value", "free", "free_value")}
    usable = s["free"] > 0
    usual = np.divide(s["free_value"], s["free"], out=np.zeros_like(s["free"]), where=usable)
    n, more = (s["hit"] * usable).sum(axis=1), ((s["hit_value"] - s["hit"] * usual) * usable).sum(axis=1)
    return np.divide(more, n, out=np.full(len(n), np.nan), where=n > 0)


def observed(x: pd.DataFrame) -> float:
    return float(effect(x, np.ones((1, len(x))))[0])


def resampled_effect(x: pd.DataFrame, block: int, boot: dict) -> np.ndarray:
    """`effect` on the draws of days that study.resampled_means takes, all models of a day together."""
    rng, n, portion, out = np.random.default_rng(boot["seed"]), len(x), 1000, []
    for done in range(0, boot["draws"], portion):
        picks = contiguous_block_indices(x.index, block, min(portion, boot["draws"] - done), rng)
        out.append(effect(x, np.bincount((picks + n * np.arange(len(picks))[:, None]).ravel(), minlength=n * len(picks)).reshape(len(picks), n).astype(float)))
    return np.concatenate(out)


def interval(gain: float, draws: np.ndarray, size: float, boot: dict) -> dict | None:
    """None when more draws have no answer than the interval leaves out at one end: the end is then not known."""
    ends = study.interval_ends(boot)
    if not np.isfinite(gain) or np.isnan(draws).mean() > ends[0]:
        return None
    low, high = np.nanquantile(draws, ends)
    return thresholds.settled({"gain": gain, "gain_low": float(low), "gain_high": float(high)}, size)


def raised(t: pd.DataFrame, exposed: str, block: int, boot: dict) -> dict | None:
    x = per_cell(t, exposed)
    return interval(observed(x), resampled_effect(x, block, boot), t["value"].abs().max(), boot)


def counts(t: pd.DataFrame, o: pd.DataFrame) -> dict:
    """What happened, in numbers of openings, days and weekly origins, and the pinball after an opening three ways."""
    mean, x = lambda x, kind: x.loc[x["open"] == kind, "value"].mean(), per_cell(t, "began").sum()  # noqa: E731
    hit, free = x["hit"], x["free"]
    after_open, usual = (x[f"{k}_value"].div(n.where(n > 0)) for k, n in (("hit", hit), ("free", free)))
    n = hit[free > 0].sum()
    ratio = lambda a, b: float(a / b) if b else np.nan  # noqa: E731
    return {"openings": int(t["began"].sum()), "opening_dates": t.loc[t["began"], "day"].nunique(), "openings_compared": int(n), "openings_without_a_day_to_compare": int(hit[free == 0].sum()), "openings_too_late_to_score": int((t["began"] & t["value"].isna()).sum()),
            "days_open": int(t["open"].sum()), "days_judged": len(t), "pinball_after_opening": ratio(x["hit_value"][free > 0].sum(), n), "pinball_usual": ratio((usual * hit)[free > 0].sum(), n),
            "difference_equal_weight_per_model_and_year": float((after_open - usual).mean()), "difference_pooled": ratio(x["hit_value"].sum(), hit.sum()) - ratio(x["free_value"].sum(), free.sum()),
            "origins_open": int(o["open"].sum()), "origins_not_open": int((~o["open"]).sum()), "best_wins_open": mean(o, True), "best_wins_not_open": mean(o, False)}


def alert_entry(alert: str, limit, t: pd.DataFrame, o: pd.DataFrame, reference: pd.DataFrame, boot: dict, origin_block: int, ahead: int) -> dict:
    """Keep the alert if the days after it opens are clearly worse, otherwise drop it. t: days, o: weekly origins, reference:
    the origins of the alert on the upper bound."""
    main, protected = boot["block_days"], alert == REFERENCE
    by_block = {b: raised(t, "began", b, boot) for b in sorted({main, *boot["sensitivity_block_days"]})}
    say = lambda c: NOT_ENOUGH if c is None else "kept" if basis.clearly(c) > 0 else "changed"  # noqa: E731
    c, n = by_block[main], counts(t, o)
    verdict = say(c)
    about = f"{n['openings']} openings on {n['opening_dates']} different days over all models in use and both years, {n['days_open']} of {n['days_judged']} days open"
    if c is None:
        text = f"Too few openings to resample ({about}): more draws have no opening that can be compared than the interval leaves out at one end. This says nothing about the alert, and it has not shown the harm that would keep it."
    else:
        text = f"The {ahead} days from an opening on lose {thresholds.interval(c)} more pinball than those from a day without this alert in the same model and year, {'clearly' if verdict == 'kept' else 'not clearly'} more ({about})."
        text += f" Not for the decision: {thresholds.shown(n['difference_equal_weight_per_model_and_year'])} when every model and year counts the same, {thresholds.shown(n['difference_pooled'])} when all are pooled."
        if other := [str(b) for b, x in by_block.items() if say(x) != verdict]:
            text += f" The decision is different with blocks of {' and '.join(other)} days."
    if n["openings_without_a_day_to_compare"]:
        text += f" Left out: {n['openings_without_a_day_to_compare']} openings in a model and year without a single day free of the alert."
    chosen = limit if verdict == "kept" else NONE
    if protected:  # rule I.3
        chosen, verdict = limit, "practical choice" if verdict == "changed" else verdict
        text += " The threshold study decides on this alert, not this rule."
    elif verdict != "kept":
        text += " It is dropped from the configuration."
    # I.4: is this a signal for comparing models? Here every weekly origin with the alert open counts.
    as_days = lambda x: x.assign(day=x["year"].map({y: pd.Timestamp(f"{y}-01-01") for y in x["year"].unique()}) + pd.to_timedelta(x["origin_number"], unit="D"))  # noqa: E731  one step per origin
    mine, there = (per_cell(as_days(x), "open") for x in (o, reference))
    draws = [resampled_effect(x, origin_block, boot) for x in (mine, there)]
    wins, versus = interval(observed(mine), draws[0], 1.0, boot), None
    text += f" The best other model wins the following period at {n['best_wins_open']:.0%} of {n['origins_open']} weekly origins with it open and at {n['best_wins_not_open']:.0%} of {n['origins_not_open']} without" if n["origins_open"] and n["origins_not_open"] else f" It was open at {n['origins_open']} weekly origins and not open at {n['origins_not_open']}, so its use as a signal for a comparison cannot be judged"
    text += f" (difference within the same model and year {thresholds.interval(wins)})." if wins else "." if not n["origins_open"] or not n["origins_not_open"] else " (too few openings for an interval)."
    if not protected:
        versus = interval(observed(mine) - observed(there), draws[0] - draws[1], 1.0, boot)
        if versus and basis.clearly(versus) > 0:
            text += f" As a signal it is clearly better than the alert on the upper bound (by {thresholds.interval(versus)}): a direction to try, policy C does not change."
    text += " 2017 looks back: the models were chosen on it, and the operating values on 2018."
    changed = "Removing it changes no forecast, because only the alert on the upper bound opens a comparison." if not protected else "What another level does to the forecasts is in the threshold study."
    percent = f", {100 * (n['pinball_after_opening'] / n['pinball_usual'] - 1):+.2f}%" if n["pinball_usual"] else ""
    size = f"The {ahead} days from an opening on lose {n['pinball_after_opening']:.4f}, against {n['pinball_usual']:.4f} usual for the same models and years{percent}." if c else f"How much the next {ahead} days differ cannot be said from so few openings."
    count = lambda x: [int(x is not None), int(x is None)]  # noqa: E731
    return {"current": limit, "options": [NONE, limit], "chosen": chosen, "verdict": verdict, **{k: v for k, v in n.items() if isinstance(v, int)},
            "intervals": {"after an opening, against days without an alert": {f"block_{b}": x and [x["gain_low"], x["gain_high"]] for b, x in by_block.items()} | {"gain": c and c["gain"]}, "best model wins, open against not open": wins, "the same, against upper_misses": versus},
            "same_decision_with_blocks": {b: say(x) == say(c) for b, x in by_block.items() if b != main}, "reason": text, "if_changed": f"{changed} {size}",
            "contrasts": {"alert on the upper bound" if protected else "alerts": count(c), "weekly win rate": count(wins)} | ({} if protected else {"weekly win rate against the upper bound": count(versus)})}


def forecasts_of_2017(ctx: Context, refit_days: int, warm_up: dict) -> dict:
    """Warm-up and year of every model, made like those of 2018. The refit calendar starts again on 1 January."""
    year, jobs = ctx.basis["choose_on"], []
    frame = basis.features(ctx.cfg, raw_until(ctx, year["end"]))
    for m, info in ctx.chosen["pool"].items():
        jobs += [basis.trial_job(ctx, m, frame, info["columns"], info["params"], p, f"every {refit_days}d · {label}", ctx.cfg["target_anchor"], refit_days=refit_days) for p, label in ((warm_up, "warm-up 2016"), (year, "2017"))]
    results = basis.run_trials(ctx, jobs, {"test": "extra alerts", "period": "2017"})
    out = {m: pd.concat([r["forecasts"] for j, r in zip(jobs, results) if j["model"] == m]) for m in ctx.chosen["pool"]}
    ctx.book.sources = {**ctx.book.sources, "2017": {m: [r["run_id"] for j, r in zip(jobs, results) if j["model"] == m] for m in out}}
    return out


def year_before(ctx: Context, rules: dict) -> dict:
    """The dates of threshold_study.yaml, moved from 2018 to 2017."""
    back = pd.Timestamp(rules["period"]["start"]) - pd.Timestamp(ctx.basis["choose_on"]["start"])
    move = lambda dates: {k: str((pd.Timestamp(v) - back).date()) if k in ("start", "end") else v for k, v in dates.items()}  # noqa: E731
    return {**rules, **{k: move(rules[k]) for k in ("period", "warm_up", "origins")}}


def alert_rows(ctx: Context, forecasts: dict, rules: dict, monitoring: dict, refit_days: int, calibration_days: int | None) -> dict:
    """Alert -> (days, origins) of one year, each model in turn being the one in use."""
    q, start, ahead, year = ctx.cfg["quantiles"], rules["period"]["start"], ctx.extra["alerts"]["score_days"], int(rules["period"]["start"][:4])
    demand, days, origins = raw_until(ctx, rules["period"]["end"])[0], {a: [] for a in ALERTS}, {a: [] for a in ALERTS}
    natural = thresholds.natural_trials(forecasts, rules, q, 0)
    for m, f in forecasts.items():
        served = policy.served_quantiles(f[q], f["y_true"], calibration_days, ctx.plan["calibration_gamma"])
        flags = open_alerts(f, served, demand, start, refit_days, monitoring)
        loss = study.daily_loss(served.assign(y_true=f["y_true"]).loc[start:], q)
        later, wins = after(loss, ahead), natural[natural["model"] == m].set_index("origin")["better_later"].astype(float)
        for a in ALERTS:
            days[a].append(tidy(flags, later, a, year=year, model=m))
            origins[a].append(tidy(flags.loc[wins.index], wins, a, year=year, model=m, origin_number=range(len(wins))))
        n = {f"{k}_{a}": int(v) for a in ALERTS for k, v in (("openings", days[a][-1]["began"].sum()), ("days_open", flags[a].sum()))}
        ctx.book.replayed(f"alerts · {m} in use · {year}", "extra alerts", {"model": m, "year": year, "refit_days": refit_days, "calibration_days": calibration_days, "calibration_gamma": ctx.plan["calibration_gamma"], "quantiles": q, "score_days": ahead,
                           "monitoring": json.dumps(monitoring), "threshold_statistics": THRESHOLD_STATISTICS, **{f"{k}_{x}": v for k in ("warm_up", "period", "origins") for x, v in rules[k].items()}, "natural_truth_days": rules["natural_truth_days"], "comparison_window_days": rules["monitor_days"]}, n,
                          {"daily.csv": flags.assign(pinball=loss, pinball_after=later).to_csv(index_label="date"), "origins.csv": wins.to_csv()})
    return {a: (pd.concat(days[a], ignore_index=True), pd.concat(origins[a], ignore_index=True)) for a in ALERTS}


def stage_alerts(ctx: Context):
    forecasts, _, chosen = basis.replay_inputs(ctx)  # 2018, from the trials that the threshold study used
    n, adjusted = chosen["cadence_days"], None if chosen["calibration_window_days"] == NONE else chosen["calibration_window_days"]
    monitoring = {**ctx.monitoring, "window_days": chosen["monitor_days"], "rules": {**ctx.monitoring["rules"], REFERENCE: chosen["alert_level"]}}
    earlier = year_before(ctx, ctx.rules)
    years = {2017: (forecasts_of_2017(ctx, n, earlier["warm_up"]), earlier), 2018: (forecasts, ctx.rules)}
    made = [alert_rows(ctx, f, rules, monitoring, n, adjusted) for f, rules in years.values()]
    both, out = {a: tuple(pd.concat([m[a][k] for m in made], ignore_index=True) for k in (0, 1)) for a in ALERTS}, []
    for a, (t, o) in both.items():
        parts = {("both", "all models"): (t, o), **{(y, "all models"): (t[t["year"] == y], o[o["year"] == y]) for y in years},
                 **{(y, m): (t[(t["year"] == y) & (t["model"] == m)], o[(o["year"] == y) & (o["model"] == m)]) for y in years for m in forecasts}}
        table = pd.DataFrame([{"year": y, "model": m, "role": "decision" if y == "both" else "reference", **counts(*p)} for (y, m), p in parts.items()])
        out.append((f"alert_{a}", table, alert_entry(a, monitoring["rules"][a], t, o, both[REFERENCE][1], ctx.boot, ctx.rules["origins"]["block"], ctx.extra["alerts"]["score_days"])))
    write(ctx, "alerts", out)


# --- K: does a chosen value stand at the end of its list? -----------------------------------------------------------
def settings_of(label: str) -> dict:
    return {k: yaml.safe_load(v) for k, v in (part.split("=") for part in label.split(", "))}


def change(scores: dict | None, options: list, chosen) -> float | None:
    """Range of the pinball over the options that are listed, in percent of the chosen one, None if the list is not judged by
    pinball. scores: option as text -> pinball."""
    if scores is None:
        return None
    if missing := [basis.show(o) for o in options if basis.show(o) not in scores]:
        raise SystemExit(f"No score is stored for {', '.join(missing)} of the list {options}: run the stage that compares them again")
    known = [scores[basis.show(o)] for o in options]
    return 100 * (max(known) - min(known)) / scores[basis.show(chosen)]


def by_option(path: Path, keep=lambda t: t["role"] == "decision", option: str = "option") -> dict:
    """Option as text -> pinball. Empty if there is no table yet, None if the table does not judge its options by pinball."""
    if not path.is_file():
        return {}
    t = pd.read_csv(path, dtype={option: str})
    if not {"pinball", "role", option} <= {*t} or t.loc[keep(t), "pinball"].isna().all():
        return None
    t = t[keep(t)].dropna(subset="pinball")
    return dict(zip(t[option], t["pinball"]))


def grid_lists(ctx: Context, model: str, verdicts: list[dict | None]) -> dict:
    """Parameter -> (options, chosen) of the lists of step 2, with what later comparisons tried beyond their ends. A value
    counts as tried when it was the only change, or when it won."""
    params = ctx.chosen["pool"][model]["params"]
    options, chosen = {p: [*grid] for p, grid in ctx.cfg["models"][model]["grid"].items()}, {p: params[p] for p in ctx.cfg["models"][model]["grid"]}
    for v in filter(None, verdicts):
        for label in v["options"]:
            changes = {p: x for p, x in settings_of(label).items() if x != params[p]}
            for p, x in changes.items():
                if x not in options[p] and (len(changes) == 1 or label == v["chosen"]):
                    options[p].append(x)
            if label == v["chosen"]:
                chosen |= changes
    return {p: (options[p], chosen[p]) for p in options}


def grid_scores(params: dict, p: str, scores: dict, winners: list[str]) -> dict:
    """Value of one setting as text -> pinball: the only change, or the change that won together with another one."""
    out = {}
    for label, pinball in scores.items():
        changes = {k: v for k, v in settings_of(label).items() if v != params[k]}
        if not changes or set(changes) == {p} or label in winners and p in changes:
            value = basis.show(changes.get(p, params[p]))
            out[value] = pinball if changes and label in winners or value not in out else out[value]
    return out


def list_place(ctx: Context, name: str, chosen, options: list) -> str:
    rule = ctx.extra["edges"]
    smallest = 1 if name in rule["one_day_is_the_smallest"] else 2 if name in rule["two_leaves_is_the_smallest"] else None
    return place(chosen, options, "last" if name in rule["none_is_the_largest"] else "first", smallest)


def basis_rules(ctx: Context) -> dict:
    """Name -> settings of every compared value of the basis study whose options have an order."""
    skip = {*ctx.extra["edges"]["no_order"]}
    every = {**ctx.basis["foundation"], "development_refit_days": ctx.basis["development_refit_days"], **ctx.basis["policy"], **ctx.basis["statistics"], **ctx.basis["checks"]}
    return {n: r for n, r in every.items() if n not in skip}


def lists(ctx: Context) -> list[dict]:
    """Every list a value is chosen from. chosen is "pending" while the step that chooses is not finished."""
    rows, found, mine, trials = [], basis.recorded(ctx), recorded(ctx), scores_of_step_2(ctx)
    extra = pd.read_csv(OUT / "extra_trees.csv", dtype={"option": str}) if (OUT / "extra_trees.csv").is_file() else pd.DataFrame(columns=["value", "option", "role", "pinball"])
    tried = lambda name: dict(extra.loc[(extra["value"] == name) & (extra["role"] == "decision"), ["option", "pinball"]].to_numpy())  # noqa: E731
    for m, info in ctx.chosen["pool"].items():
        own = [f"{m}_{p}" for p in ctx.extra["trees"]["next_values"].get(m, {}) if f"{m}_{p}" in mine]
        later = {"verdicts.yaml": [v for v in [found.get(basis.edge_name(m))] if v], "extra_verdicts.yaml": [mine[n] for n in own]}
        verdicts = [v for made in later.values() for v in made]
        rows_of_m = trials[(trials["step"] == "tuning") & (trials["model"] == m)]
        scores = dict(zip(rows_of_m["settings"], rows_of_m["pinball"])) | (by_option(OUT / f"{basis.edge_name(m)}.csv") or {}) | {k: v for n in own for k, v in tried(n).items()}
        for p, (options, chosen) in grid_lists(ctx, m, verdicts).items():
            used = [f for f, made in later.items() if any(p in settings_of(v["chosen"]) for v in made)]
            rows.append({"list": f"{m}.{p}", "source": " and ".join(["2_selected_models.yaml", *used]), "options": options, "chosen": chosen, "added_value_won": chosen != info["params"][p],
                         "range_percent": change(grid_scores(info["params"], p, scores, [v["chosen"] for v in verdicts]), options, chosen)})

    def add(name, source, options, chosen, scores):
        rows.append({"list": name, "source": source, "options": options, "chosen": chosen, "added_value_won": False, "range_percent": None if chosen == "pending" else change(scores, options, chosen)})

    path = study.OUT / "3_selected_cadence.yaml"
    add("cadence_days", path.name, ctx.cfg["windows"], cadence(ctx) if path.is_file() else "pending", by_option(study.OUT / "3_cadence_trials.csv", lambda t: t["model"] == ctx.chosen["starting_model"], "window"))
    path = study.OUT / "4_selected_thresholds.yaml"
    done = yaml.safe_load(path.read_text(encoding="utf-8"))["thresholds"] if path.is_file() else {}
    options = {"alert_level": [NONE, *ctx.rules["alert"]["levels"]], "shadow_days": ctx.rules["shadow"]["days"], "minimum_margin_percent": ctx.rules["margin"]["percent"]}
    tables = {"alert_level": "4_alert.csv", "minimum_margin_percent": "4_margin.csv"}  # the shadow is judged by a rate that can be 0
    for name, values in options.items():  # the interval window has its longer list in the basis study
        add(name, path.name, values, done[name]["chosen"] if done else "pending", by_option(study.OUT / tables[name]) if name in tables else None)
    for name, rule in basis_rules(ctx).items():
        v = found.get(name)
        add(name, "verdicts.yaml", rule["options"], v["chosen"] if v and v["verdict"] != "failed" else "pending", by_option(OUT / f"{name}.csv"))
    for (m, p), options in tree_values(ctx).items():
        if p != "random_state":
            v = mine.get(f"{m}_{p}")
            add(f"{m}.{p}", "extra_verdicts.yaml", v["options"] if v else options, v["chosen"] if v else "pending", tried(f"{m}_{p}"))
    return rows


def is_settled(ctx: Context, name: str, chosen, found: dict) -> bool:
    """Is the reason that the protocol gives for not going on (changes 6 and 7) true of the results at hand?"""
    if name == "extreme_value_ratio":
        t = pd.read_csv(OUT / f"{name}.csv", dtype={"option": str}).set_index("option")
        return bool(t.loc[f"{chosen:g}", "false_alarms"] == 0)
    group = {*ctx.cfg["predictors"]["candidates"]["medium_lags"]}
    return name == "medium_lags" and found[name]["verdict"] == "no effect" and not any(group & {*info["columns"]} for info in ctx.chosen["pool"].values())


def standing(ctx: Context, r: dict, found: dict) -> str:
    if r["chosen"] == "pending":
        return "pending"
    stands = list_place(ctx, r["list"], r["chosen"], r["options"])
    if stands != "end":
        return stands
    return "new end" if r["added_value_won"] else "settled" if r["list"] in ctx.extra["edges"]["settled"] and is_settled(ctx, r["list"], r["chosen"], found) else "end"


def stage_edges(ctx: Context):
    rows, found = lists(ctx), basis.recorded(ctx)
    table = pd.DataFrame(rows).assign(place=[standing(ctx, r, found) for r in rows], options=[basis.show(r["options"]) for r in rows], chosen=[basis.show(r["chosen"]) for r in rows])
    at = {p: [f"{r.list} = {r.chosen} of {r.options}" for r in table[table["place"] == p].itertuples()] for p in ("end", "new end", "settled", "next to none", "pending")}
    text = f"{len(at['end'])} of {len(table)} chosen values stand at the end of their list" + (f" and need one more value tried: {'; '.join(at['end'])}." if at["end"] else " without a further value tried.")
    if at["new end"]:
        text += f" The added value won and is an end again, so it is not known whether a value further on is better, and no more are tried: {'; '.join(at['new end'])}."
    if at["settled"]:
        text += " At an end, but settled: " + " ".join(f"{r.list} = {r.chosen}: {ctx.extra['edges']['settled'][r.list]}." for r in table[table["place"] == "settled"].itertuples())
    if at["next to none"]:
        text += f" The only option beyond {'; '.join(at['next to none'])} is doing without, which was compared."
    if at["pending"]:
        text += f" {len(at['pending'])} lists have no choice yet: {', '.join(table.loc[table['place'] == 'pending', 'list'])}."
    known = table.dropna(subset="range_percent")
    widest = known.loc[known["range_percent"].idxmax()] if len(known) else None
    changed = "No table with scores is there yet." if widest is None else f"Among the {len(known)} lists with stored pinball the result changes most over {widest['list']}, by {widest['range_percent']:.2f}% of its value at the chosen option, and by {known['range_percent'].median():.2f}% over the median list."
    verdict = "not finished" if at["pending"] else "practical choice" if at["end"] or at["new end"] else "kept"
    write(ctx, "edges", [("ends_of_lists", table, {"current": None, "options": [], "chosen": None, "verdict": verdict, "intervals": {}, "at_the_end": at["end"], "at_a_new_end": at["new end"], "settled": at["settled"], "reason": text, "if_changed": changed, "contrasts": {}})])


STAGES = {"trees": stage_trees, "lag_1": stage_lag_1, "weights": stage_weights, "schedule_start": stage_schedule_start, "missing_day": stage_missing_day, "missing_day_settings": stage_missing_day_settings, "alerts": stage_alerts, "edges": stage_edges}
STEPS_READ = {"trees": 2, "lag_1": 2, "weights": 2, "schedule_start": 3, "missing_day": 3, "missing_day_settings": 3, "alerts": 4, "edges": 2}  # the last step whose choice each stage needs; edges says what is missing


def run_stage(ctx: Context, name: str):
    check_upstream(ctx, name)  # before fitting, not after
    ctx.book.sources = {}
    STAGES[name](ctx)


def make_context(pool, book: ExtraBook, cfg: dict, basis_rules: dict, rules: dict, extra: dict, plan: dict, monitoring: dict) -> Context:
    made = Context(**vars(basis.make_context(pool, book, cfg, basis_rules, rules)), extra=extra, plan=plan, monitoring=monitoring)
    if late := [p["end"] for p in (basis_rules["choose_on"], basis_rules["confirm_on"]) if pd.Timestamp(p["end"]) > study.LAST_DAY]:
        raise SystemExit(f"No value may be judged on days after {study.LAST_DAY.date()}: {', '.join(late)}")
    book.rules = {**book.rules, "extra": extra}
    return made


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", choices=STAGES, required=True)
    ap.add_argument("--tracking-uri", required=True)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    commit = study.clean_commit()
    for protocol in (PROTOCOL, basis.PROTOCOL, thresholds.PROTOCOL):
        if study.git("status", "--porcelain", "--", str(protocol)):
            raise SystemExit(f"Commit {protocol.name} before running")
    cfg, rules, basis_rules, extra, plan = (yaml.safe_load(p.read_text(encoding="utf-8")) for p in (study.CONFIG, thresholds.CONFIG, basis.CONFIG, CONFIG, PLAN))
    monitoring, holidays = yaml.safe_load(OTHER_ALERTS.read_text(encoding="utf-8"))["monitoring"], study.file_hash(study.HOLIDAYS)
    identity = {"commit": commit, **study.data_version(), "code_sha256": study.code_version(), "settings_sha256": study.file_hash(study.CONFIG), "holidays_sha256": holidays, "features": {**cfg["features"], "holidays": holidays},
                "threshold_settings_sha256": study.file_hash(thresholds.CONFIG), "basis_settings_sha256": study.file_hash(basis.CONFIG), "extra_settings_sha256": study.file_hash(CONFIG), "policy_sha256": code_version()}
    book, began = ExtraBook(args.tracking_uri, study.experiment_name(study.connect(args.tracking_uri), cfg, basis.EXPERIMENT), identity, cfg, None), time.perf_counter()
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        run_stage(make_context(pool, book, cfg, basis_rules, rules, extra, plan, monitoring), args.stage)
    print(f"done in {time.perf_counter() - began:.0f} s")


if __name__ == "__main__":
    main()
