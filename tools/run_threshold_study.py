#!/usr/bin/env python3
"""Run tests 1 to 6 of docs/giao-thuc-nguong.md, with every trial kept in MLflow.

    .venv/bin/python tools/run_threshold_study.py --tracking-uri http://127.0.0.1:15001

The rules come from configs/public/threshold_study.yaml, which is locked. This script only carries them out.
- The 2018 forecasts are those of the finished cadence trials. They are read from MLflow and never fitted again; only the
  2017 warm-up is fitted here. bloodcast.policy then replays policy C on them.
- One MLflow run per trial and one per decision, each naming the runs its forecasts came from.
- Resumable: replays are cheap and are computed again, but a trial or decision that MLflow holds is not written twice.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import inspect
import json
import multiprocessing
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_thesis_study as study  # first: it sets the thread limits and the path to src

import numpy as np
import pandas as pd
import yaml

from bloodcast import policy
from bloodcast.block_length import automatic_block

CONFIG = ROOT / "configs/public/threshold_study.yaml"
PROTOCOL = ROOT / "docs/giao-thuc-nguong.md"
OUT = study.OUT
EXPERIMENT = "4-thresholds"
OLD_LEVEL = 6  # the protocol keeps it when no level could be tested
TARGET_COVERAGE = 0.8
POLICY_CODE = [ROOT / "src/bloodcast/policy.py", ROOT / "src/bloodcast/ops/calibration.py", ROOT / "src/bloodcast/evaluate.py", ROOT / "src/bloodcast/block_length.py", Path(__file__).resolve()]
SHARED = (study.daily_loss, study.score, study.resampled_means, study.interval_ends, study.compare)  # scoring and comparison code that lives with the study
LATE_DAYS = 1  # the late input is one day late (protocol, change 12), so its first forecast inside the year is on day 2
MISSING_LEVEL = ("live", "missing level")


def policy_version(files=POLICY_CODE) -> str:
    """Changes when code that can change a replay, a score or a comparison changes."""
    return hashlib.sha256("".join([*map(study.file_hash, files), *map(inspect.getsource, SHARED), repr(study.CONFIDENCE_PERCENT)]).encode()).hexdigest()


class ThresholdBook(study.Book):
    """The study's MLflow book, with the threshold rules beside the study settings and a trial that fits nothing."""

    sources: dict = {}  # run ids of the forecasts that every replay uses
    rules: dict = {}  # the settings in use; any change makes new trials and decisions
    stage = EXPERIMENT

    def _key(self, *what) -> str:
        return hashlib.sha256(json.dumps([*what, self.rules, self.sources, self.identity["policy_sha256"]], sort_keys=True, default=str).encode()).hexdigest()

    def _common(self):
        return {**super()._common(), "threshold_settings.yaml": CONFIG.read_text(encoding="utf-8"),
                "threshold_protocol.md": PROTOCOL.read_text(encoding="utf-8"), "source_runs.json": json.dumps(self.sources, indent=1)}

    def replayed(self, name: str, test: str, settings: dict, metrics: dict, files: dict) -> str:
        """Log one trial made from stored forecasts. The same settings on the same forecasts have one run."""
        key = self._key(settings)
        runs = self.client.search_runs([self.experiment_id], f"tags.trial_key = '{key}' and attributes.status = 'FINISHED'", max_results=1)
        if runs:
            return runs[0].info.run_id
        tags = {**self.marks, "stage": self.stage, "test": test, "trial_key": key, "kind": "trial"}
        with self.mlflow.start_run(run_name=name, tags=tags) as run:
            self.mlflow.log_params({**{k: v for k, v in self.identity.items() if k != "features"}, **settings, "runtime": self.runtime})
            self.mlflow.log_metrics({k: float(v) for k, v in metrics.items()})
            self._artifacts({**self._common(), **files})
            return run.info.run_id

    def decided(self, test: str, result: dict, table: pd.DataFrame):
        key = self._key(test, result, table.to_csv(index=False))
        self.decision(f"{test} decision", key, str(result["chosen"]), result["reason"], table, {"stage": self.stage, "test": test, "verdict": result["verdict"]})


# --- forecasts ------------------------------------------------------------------------------------------------------
def upstream(book: study.Book, cfg: dict) -> tuple[dict, int]:
    """The model and cadence choices, refused when another study, other data or other days made them."""
    for name in ("2_selected_models.yaml", "3_selected_cadence.yaml"):
        if not (OUT / name).is_file():
            raise SystemExit(f"{name} is missing: run the {'cadence' if name[0] == '3' else 'models'} stage first")
    chosen, cadence = (yaml.safe_load((OUT / name).read_text(encoding="utf-8")) for name in ("2_selected_models.yaml", "3_selected_cadence.yaml"))
    study.check_model_stage(chosen, book.identity, cfg)
    return chosen, study.check_cadence_stage(cadence, book.identity, cfg, chosen)


def pool_job(cfg: dict, chosen: dict, frame: pd.DataFrame, model: str, period: dict, cadence: int, label: str) -> dict:
    """One model of the pool over a period, exactly as the cadence stage fits it."""
    info = chosen["pool"][model]
    return {"name": f"{model} · {label}", "model": model, "columns": info["columns"], "spec": study.model_spec(model, cfg["models"][model]["base"], info["columns"], cfg["quantiles"], info["params"]),
            "frame": frame.loc[: period["end"]], "start": period["start"], "end": period["end"], "cadence_days": cadence,
            "refit_days": study.effective_refit_days(cadence, period["start"], period["end"])}


def stored(book: study.Book, name: str, jobs: list[dict]) -> list[dict]:
    """Finished trials of another experiment. Nothing is fitted: a missing one stops the run."""
    source, experiment = copy.copy(book), book.client.get_experiment_by_name(name)
    if experiment is None:
        raise SystemExit(f"MLflow has no experiment {name}: run its stage first")
    source.experiment_id = experiment.experiment_id
    found = [source.find(study.trial_key(j, book.identity)) for j in jobs]
    missing = [f"{j['model']} ({j['cadence_days']}-day)" for j, f in zip(jobs, found) if f is None]
    if missing:
        raise SystemExit(f"{name} has no finished trial with this data, code and settings for: {', '.join(missing)}")
    return found


def load_forecasts(pool, book: ThresholdBook, cfg: dict, rules: dict, frame: pd.DataFrame) -> tuple[dict, str, int]:
    """Warm-up and 2018 forecasts of every model at the chosen cadence. Only the warm-up may be fitted here, and without a
    pool not even that: it is then read from the threshold experiment."""
    if rules["study_version"] != cfg["study_version"] or rules["period"] != cfg["score"]:
        raise SystemExit("The threshold settings are for another study version or another year than the study settings")
    chosen, cadence = upstream(book, cfg)
    book.rules = {**book.rules, "thresholds": rules}
    year = dict(zip(cfg["models"], stored(book, study.experiment_name(book.client, cfg, "cadence"), [pool_job(cfg, chosen, frame, m, rules["period"], cadence, "2018") for m in cfg["models"]])))
    jobs = [pool_job(cfg, chosen, frame, m, rules["warm_up"], cadence, "warm-up") for m in cfg["models"]]
    if pool is None:
        warm = dict(zip(cfg["models"], stored(book, study.experiment_name(book.client, cfg, "thresholds"), jobs)))
    else:
        for j, r in zip(jobs, study.run_jobs(pool, book, jobs)):
            book.trial(j, r, study.score(r["forecasts"], cfg["quantiles"]), None, {"stage": EXPERIMENT, "test": "warm-up"})
        warm = {j["model"]: book.find(j["key"]) for j in jobs}  # as stored, so that a resumed run sees the same digits
    days = pd.date_range(rules["warm_up"]["start"], rules["period"]["end"])
    forecasts = {m: pd.concat([warm[m]["forecasts"], year[m]["forecasts"]]) for m in cfg["models"]}
    if any(not f.index.equals(days) for f in forecasts.values()):
        raise SystemExit("The warm-up and the cadence trials must cover every day once")
    book.sources = {m: {"warm_up": warm[m]["run_id"], "cadence_trial": year[m]["run_id"]} for m in cfg["models"]}
    return forecasts, chosen["starting_model"], cadence


# --- decision rules -------------------------------------------------------------------------------------------------
def settled(numbers: dict, *sizes: float) -> dict:
    """The same numbers with those that are only rounding set to 0, so that "above 0" cannot turn on the last digit."""
    return {k: v if not np.isfinite(v) or policy.beyond_rounding(abs(v), *sizes) else 0.0 for k, v in numbers.items()}


def compare(reference: pd.Series, candidate: pd.Series, boot: dict) -> dict:
    """The study's comparison without rounding, and with a block length taken from the data when it is "automatic"."""
    if boot["block_days"] == "automatic":
        boot = {**boot, "block_days": automatic_block(reference - candidate)}
    made = study.compare(reference, candidate, boot)
    out = settled({k: v for k, v in made.items() if k != "gain_pct"}, reference.mean(), candidate.mean())
    return {k: out[k] if k in out else made[k] if out["gain"] else 0.0 for k in made}  # the columns in the study's order


def shown(value: float) -> str:
    """Four decimals, or two digits where four decimals would hide them: only a true zero is printed as 0."""
    return "0" if value == 0 else f"{value:.4f}" if abs(value) >= 0.001 else f"{value:.2g}"


def interval(c: dict) -> str:
    return f"{shown(c['gain'])}, 95% CI {shown(c['gain_low'])} to {shown(c['gain_high'])}"


def choose_alert(losses: dict, opened: dict[int, int], boot: dict) -> dict:
    """losses: daily loss per level, None = no alert. opened: comparisons each level opened from the starting model."""
    levels = sorted(opened)
    tested, silent = [k for k in levels if opened[k]], [k for k in levels if not opened[k]]
    note = f" Not tested, because no comparison opened from the starting model: {', '.join(map(str, silent))}." if silent else ""
    if not tested:
        return {"chosen": OLD_LEVEL, "verdict": "not tested", "reason": f"No level opened a comparison from the starting model, so the old level {OLD_LEVEL} is kept untested."}
    best = max(policy.lowest({k: losses[k].mean() for k in tested}))
    behind = {k: compare(losses[k], losses[best], boot) for k in tested if k != best}
    chosen = max(k for k in tested if k == best or behind[k]["gain_low"] <= 0)
    if chosen == best:
        why = f"Level {best} has the lowest pinball of the tested levels ({losses[best].mean():.4f})" + (", and every higher tested level is clearly worse." if best < max(tested) else " and is the highest of them.")
    else:
        why = f"Level {chosen} is the highest tested level not clearly worse than level {best}, which has the lowest pinball (behind by {interval(behind[chosen])})."
    gain = compare(losses[None], losses[chosen], boot)
    if gain["gain_low"] > 0:
        verdict, against = "keep", "It is clearly better than no alert"
    else:
        verdict = "practical choice"
        against = "It is clearly worse than no alert" if gain["gain_high"] < 0 else "It is not clearly better than no alert"
    use = "" if verdict == "keep" else " It is still used in policy C, which needs a level."
    return {"chosen": chosen, "verdict": verdict, "reason": f"{why} {against} (saves {interval(gain)}).{use}{note}"}


def compare_origins(reference: pd.Series, candidate: pd.Series, boot: dict, block: int) -> dict:
    """How much the candidate lowers a rate, resampling blocks of consecutive origins instead of days."""
    if not reference.index.equals(candidate.index):
        raise ValueError("Both rates must cover the same origins")
    saved = (reference - candidate).set_axis(pd.date_range(reference.index[0], periods=len(reference)))  # one step per origin, so a block is a run of origins
    block = automatic_block(saved) if block == "automatic" else block
    low, high = np.quantile(study.resampled_means(saved, block, boot["draws"], boot["seed"]), study.interval_ends(boot))
    return settled({"gain": float(saved.mean()), "gain_low": float(low), "gain_high": float(high)}, reference.mean(), candidate.mean())


def choose_shadow(rates: dict[int, pd.Series], boot: dict, block: int) -> dict:
    """rates: per origin, the share of bad candidates let through. 0 days = no shadow."""
    lengths = sorted(d for d in rates if d)
    saved = {d: compare_origins(rates[0], rates[d], boot, block) for d in lengths}
    if all(c["gain_low"] <= 0 for c in saved.values()):
        return {"chosen": 0, "verdict": "dropped", "reason": f"No shadow length clearly lowers the share of bad models let through ({rates[0].mean():.4f} without a shadow)."}
    best = min(policy.lowest({d: rates[d].mean() for d in lengths}))  # equal counts on other origins are still a tie
    behind = {d: compare_origins(rates[d], rates[best], boot, block) for d in lengths if d != best}
    chosen = min(d for d in lengths if d == best or behind[d]["gain_low"] <= 0)
    if chosen == best:
        why = f"{best} days lets the smallest share of bad models through ({rates[best].mean():.4f})" + (", and every shorter length is clearly worse." if best > lengths[0] else " and is the shortest length.")
    else:
        why = f"{chosen} days is the shortest length not clearly worse than {best} days, which lets the smallest share of bad models through (behind by {interval(behind[chosen])})."
    clear = saved[chosen]["gain_low"] > 0
    return {"chosen": chosen, "verdict": "keep" if clear else "practical choice",
            "reason": f"{why} It is {'' if clear else 'not '}clearly better than no shadow (lowers the share by {interval(saved[chosen])})."}


def choose_margin(losses: dict, decided: int, boot: dict) -> dict:
    """losses: daily loss per margin. decided: how many shadows ended, that is how often a margin was applied at 0%."""
    if not decided:
        return {"chosen": 0, "verdict": "not tested", "reason": "No shadow ended in any replay, so no margin was ever applied. The default 0% stays."}
    gains = {m: compare(losses[0], losses[m], boot) for m in losses if m}
    helpful = [m for m in gains if gains[m]["gain_low"] > 0]
    if not helpful:
        return {"chosen": 0, "verdict": "dropped", "reason": f"No margin above 0% is clearly better than 0% (pinball {losses[0].mean():.4f}), so none is added."}
    chosen = min(policy.lowest({m: losses[m].mean() for m in helpful}))
    return {"chosen": chosen, "verdict": "keep", "reason": f"{chosen}% has the lowest pinball of the margins clearly better than 0% (saves {interval(gains[chosen])})."}


def choose_calibration(inside: dict, days: int, window: int) -> dict:
    """inside: days within the served interval, per window, None = no adjustment."""
    off = {w: abs(inside[w] - TARGET_COVERAGE * days) for w in (None, window)}
    helps = policy.beyond_rounding(off[None] - off[window], days)
    shares = f"coverage {inside[window] / days:.4f} with it and {inside[None] / days:.4f} without"
    if helps:
        return {"chosen": window, "verdict": "keep", "reason": f"The {window}-day adjustment brings coverage closer to {TARGET_COVERAGE:.0%}: {shares}."}
    return {"chosen": "none", "verdict": "dropped", "reason": f"The {window}-day adjustment does not bring coverage closer to {TARGET_COVERAGE:.0%}: {shares}. Tests 1, 3 and 6 were replayed with it, as the protocol sets."}


# --- tests 1, 3 and 6: policy C over the year ------------------------------------------------------------------------
class Replays:
    """Replays from every starting model, logged once per setting."""

    def __init__(self, book: ThresholdBook, forecasts: dict, starting: str, rules: dict, quantiles: list):
        self.book, self.starting, self.start, self.q = book, starting, rules["period"]["start"], quantiles
        self.demand = forecasts[starting]["y_true"]
        self.raw = {m: f[quantiles] for m, f in forecasts.items()}
        self.done = {}

    def one(self, test: str, model: str, s: policy.Settings) -> dict:
        if s.alert_level is None:  # policy B never compares, so the other settings do not matter
            s = replace(s, shadow_days=0, margin_percent=0, gate="better", recheck_days=0, compare_days=None)
        if (model, s) in self.done:
            return self.done[model, s]
        table, events = policy.replay(self.raw, self.demand, model, s, self.start)
        view = {name: table[[*columns, "y_true"]].set_axis([*self.q, "y_true"], axis=1) for name, columns in (("served", policy.SERVED), ("raw", policy.RAW))}
        count = pd.Series([e["event"] for e in events], dtype=object).value_counts()
        metrics = {**study.score(view["served"], self.q), **{f"raw_{k}": v for k, v in study.score(view["raw"], self.q).items() if k in ("pinball", "coverage_80")},
                   "alert_days": int(table["alert_open"].sum()), **{name: int(count.get(event, 0)) for name, event in (("comparisons", "comparison"), ("proposals", "proposal"), ("switches", "switch"), ("rejections", "rejection"))}}
        label = "no alert" if s.alert_level is None else f"level {s.alert_level}, shadow {s.shadow_days}, margin {s.margin_percent}%, recheck {s.recheck_days}"
        run_id = self.book.replayed(f"{model} · {label}", test, {"starting_model": model, **asdict(s), "model_order": list(self.raw)}, metrics,  # the order breaks ties
                                    {"daily.csv": table.to_csv(), "events.json": json.dumps(events, indent=1, default=lambda d: str(d.date()))})
        self.done[model, s] = {**metrics, "run_id": run_id, "loss": study.daily_loss(view["served"], self.q), "raw_loss": study.daily_loss(view["raw"], self.q)}
        return self.done[model, s]

    def options(self, test: str, settings: dict, boot: dict) -> tuple[pd.DataFrame, dict, dict]:
        """Every option from every starting model. The first option is the reference. Returns the table, the mean daily
        loss per option (the decision series) and the single replays."""
        rows, losses, singles, first = [], {}, {}, {}
        for option, s in settings.items():
            runs = {m: self.one(test, m, s) for m in self.raw}
            mean = {k: pd.concat([r[k] for r in runs.values()], axis=1).mean(axis=1) for k in ("loss", "raw_loss")}
            losses[option], singles[option] = mean["loss"], runs
            series = {"mean of all starting models": (mean, {})} | {m: (r, r) for m, r in runs.items()}
            for start, (loss, known) in series.items():
                row = {"option": "none" if option is None else option, "start": start, "role": "decision" if not known else "starting model" if start == self.starting else "reference",
                       "pinball": loss["loss"].mean(), "raw_pinball": loss["raw_loss"].mean(), **{k: v for k, v in known.items() if k not in ("loss", "raw_loss")}}
                if not known:
                    row |= {k: sum(r[k] for r in runs.values()) for k in ("comparisons", "proposals", "switches", "rejections")}
                if row["role"] != "reference":
                    base = first.setdefault(start, loss)
                    if loss is not base:
                        row |= {f"vs_first_{k}": v for k, v in compare(base["loss"], loss["loss"], boot).items()}
                        row |= {f"vs_first_raw_{k}": v for k, v in compare(base["raw_loss"], loss["raw_loss"], boot).items()}
                rows.append(row)
        return pd.DataFrame(rows), losses, singles


def alert_test(replays: Replays, test: str, rules: dict, boot: dict, **settings) -> tuple[pd.DataFrame, dict]:
    levels = [None, *rules["alert"]["levels"]]
    table, losses, runs = replays.options(test, {k: policy.Settings(alert_level=k, **settings) for k in levels}, boot)
    return table, choose_alert(losses, {k: runs[k][replays.starting]["comparisons"] for k in levels if k is not None}, boot)


# --- tests 2 and 4: candidates broken on purpose ----------------------------------------------------------------------
def broken(raw: pd.DataFrame, level: pd.Series, injected: dict) -> dict[tuple[str, str], pd.DataFrame]:
    """(group, defect) -> the forecasts that the broken copy would serve. raw starts before the first day scored."""
    low, mid, high = raw.columns
    half = pd.DataFrame({low: raw[mid] - (raw[mid] - raw[low]) / 2, mid: raw[mid], high: raw[mid] + (raw[high] - raw[mid]) / 2})
    out = {("always", f"shift {p:+g}%"): raw * (1 + p / 100) for p in injected["always_shift_percent"]}
    if injected["always_half_interval"]:
        out["always", "half interval"] = half
    out |= {("live", f"shift {p:+g}%"): raw * (1 + p / 100) for p in injected["live_shift_percent"]}
    if injected["live_one_day_late"]:
        out["live", "one day late"] = raw.shift(LATE_DAYS)
    if injected["live_missing_level"]:
        out[MISSING_LEVEL] = raw.sub(level, axis=0).clip(lower=0)
    return out


def try_candidate(active: np.ndarray, compared: np.ndarray | None, served: np.ndarray, t: int, days: int, margin: float, gate: str, monitor: int) -> tuple[bool, bool]:
    """(proposed, put into use) for one candidate at one origin, given daily losses. `compared` is what the candidate loses
    while it is compared and `served` what it loses from then on. None = it is taken to have passed the comparison."""
    window, shadow = slice(t - monitor, t), slice(t, t + days)
    proposed = compared is None or policy.passes_gate(compared[window].mean(), active[window].mean(), gate)
    return proposed, proposed and (not days or policy.wins_shadow(served[shadow].mean(), active[shadow].mean(), margin))


def origin_days(rules: dict) -> pd.DatetimeIndex:
    o = rules["origins"]
    return pd.date_range(o["start"], o["end"], freq=pd.Timedelta(days=o["every_days"]))


def defect_trials(forecasts: dict, level: pd.Series, rules: dict, quantiles: list, days: int, margin: float, gate: str, live_passes: bool) -> pd.DataFrame:
    """One row per model in use, defect and origin. A copy is bad if it loses more over the year, good if it loses less, and
    neither if it loses the same. The year is judged from the first day that the late input can serve from inside it.
    A defect that only breaks in service looks like the original while compared. With `live_passes` it is taken to have
    passed the comparison, which leaves only the shadow to stop it (test 2); otherwise the gate judges that tie (test 4)."""
    rows, period = [], slice(rules["period"]["start"], rules["period"]["end"])
    judged = pd.Timestamp(rules["period"]["start"]) + pd.Timedelta(days=LATE_DAYS)
    for model, f in forecasts.items():
        original = study.daily_loss(f.loc[period], quantiles)
        for (group, defect), q in broken(f[quantiles], level.loc[f.index], rules["injected"]).items():
            loss = study.daily_loss(q.assign(y_true=f["y_true"]).loc[period], quantiles)
            year, before = loss.loc[judged:].mean(), original.loc[judged:].mean()
            bad, good = policy.beyond_rounding(year - before, year, before), policy.beyond_rounding(before - year, year, before)
            compared = loss.to_numpy() if group == "always" else None if live_passes else original.to_numpy()
            for origin in origin_days(rules):
                proposed, used = try_candidate(original.to_numpy(), compared, loss.to_numpy(), original.index.get_loc(origin), days, margin, gate, rules["monitor_days"])
                rows.append({"model": model, "group": group, "defect": defect, "origin": origin, "bad": bad, "good": good, "proposed": proposed, "used": used})
    return pd.DataFrame(rows)


def without_missing_level(trials: pd.DataFrame) -> pd.DataFrame:
    return trials[(trials["group"] != MISSING_LEVEL[0]) | (trials["defect"] != MISSING_LEVEL[1])]


def defect_parts(trials: pd.DataFrame) -> list[tuple[str, str, pd.Index]]:
    """Rows of each defect, of each group, of all but the missing level, and of all trials pooled (last)."""
    parts = [(g, d, t.index) for (g, d), t in trials.groupby(["group", "defect"], sort=False)]
    return parts + [(g, "all", t.index) for g, t in trials.groupby("group", sort=False)] + [("all but missing level", "all", without_missing_level(trials).index), ("all", "all", trials.index)]


def defect_summary(trials: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for group, defect, part in defect_parts(trials):
        t = trials.loc[part]
        bad, good = t[t["bad"]], t[t["good"]]
        rows.append({"group": group, "defect": defect, "bad": len(bad), "bad_proposed": int(bad["proposed"].sum()), "bad_let_through": int(bad["used"].sum()),
                     "let_through_rate": bad["used"].mean() if len(bad) else np.nan, "good": len(good), "good_rejected": int((~good["used"].astype(bool)).sum()), "same": len(t) - len(bad) - len(good)})
    return pd.DataFrame(rows)


def origin_rate(trials: pd.DataFrame) -> pd.Series:
    """Share of the bad candidates let through at each origin. Every origin has the same bad candidates."""
    return trials[trials["bad"]].groupby("origin")["used"].mean()


def natural_trials(forecasts: dict, rules: dict, quantiles: list, days: int) -> pd.DataFrame:
    """The best of the other models as the candidate, judged by the 90 days from the origin on."""
    period, ahead, monitor = slice(rules["period"]["start"], rules["period"]["end"]), rules["natural_truth_days"], rules["monitor_days"]
    loss = pd.DataFrame({m: study.daily_loss(f.loc[period], quantiles) for m, f in forecasts.items()})
    rows = []
    for origin in origin_days(rules):
        t = loss.index.get_loc(origin)
        if t + ahead > len(loss):
            continue
        recent, future = loss.iloc[t - monitor : t].mean(), loss.iloc[t : t + ahead].mean()
        for model in loss:
            candidate = policy.lowest(recent.drop(model).to_dict())[0]
            _, used = try_candidate(loss[model].to_numpy(), loss[candidate].to_numpy(), loss[candidate].to_numpy(), t, days, 0, "better", monitor)
            rows.append({"origin": origin, "model": model, "candidate": candidate, "used": used, "better_later": policy.beyond_rounding(future[model] - future[candidate], future[model], future[candidate])})
    return pd.DataFrame(rows)


def shadow_choice(trials: dict[int, pd.DataFrame], boot: dict, block: int) -> dict:
    """The choice from all defects, which counts, and the same choice without the missing level (protocol, change 13)."""
    result = choose_shadow({d: origin_rate(t) for d, t in trials.items()}, boot, block)
    rest = {d: without_missing_level(t) for d, t in trials.items()}
    if not rest[0]["bad"].any():
        return {**result, "reason": f"{result['reason']} Without the missing-level defect no copy is bad, so the choice cannot be repeated."}
    again = choose_shadow({d: origin_rate(t) for d, t in rest.items()}, boot, block)
    same = (again["chosen"], again["verdict"]) == (result["chosen"], result["verdict"])
    return {**result, "without_missing_level": {**again, "choice_changed": again["chosen"] != result["chosen"]},
            "reason": f"{result['reason']} Without the missing-level defect the choice is {'the same' if same else str(again['chosen']) + ' days (' + again['verdict'] + '), which differs'}."}


def shadow_test(book, forecasts, level, rules, quantiles, boot) -> tuple[dict[str, pd.DataFrame], dict]:
    tables, natural, trials = [], [], {}
    for days in rules["shadow"]["days"]:
        trials[days] = t = defect_trials(forecasts, level, rules, quantiles, days, 0, "better", live_passes=True)
        if not t["bad"].any():
            raise SystemExit("No broken copy is worse than its original over the year, so a shadow cannot be tested")
        n, table = natural_trials(forecasts, rules, quantiles, days), defect_summary(t)
        against = [compare_origins(origin_rate(trials[0].loc[part]), origin_rate(t.loc[part]), boot, rules["origins"]["block"]) if days and t.loc[part, "bad"].any() else {}
                   for _, _, part in defect_parts(t)]  # against no shadow, for each defect as well as pooled
        table = table.join(pd.DataFrame(against, index=table.index).add_prefix("vs_none_"))
        good, worse = n[n["better_later"]], n[~n["better_later"]]
        seen = {"trials": len(n), "correct": int((n["used"] == n["better_later"]).sum()), "correct_rate": (n["used"] == n["better_later"]).mean(),
                "better_later": len(good), "better_rejected": int((~good["used"]).sum()), "not_better_later": len(worse), "not_better_used": int(worse["used"].sum())}
        pooled = table.iloc[-1]
        run_id = book.replayed(f"shadow {days} days", "2-shadow", {"shadow_days": days, "margin_percent": 0, "gate": "better", "service_only_defects": "taken to have passed the comparison", "model_order": list(forecasts)},
                               {"let_through_rate": pooled["let_through_rate"], "bad": pooled["bad"], "bad_let_through": pooled["bad_let_through"], "good_rejected": pooled["good_rejected"], "natural_correct_rate": seen["correct_rate"]},
                               {"by_defect.csv": table.to_csv(index=False), "decisions.csv": t.to_csv(index=False), "natural.csv": n.to_csv(index=False)})
        table.insert(0, "shadow_days", days)
        tables.append(table.assign(run_id=run_id))
        natural.append({"shadow_days": days, **seen, "run_id": run_id})
    result = shadow_choice(trials, boot, rules["origins"]["block"])
    return {"4_shadow_defects": pd.concat(tables, ignore_index=True), "4_shadow_natural": pd.DataFrame(natural)}, result


def gate_test(book, forecasts, level, rules, quantiles, days, margin) -> tuple[pd.DataFrame, dict]:
    tables = []
    for gate in rules["gate"]["options"]:
        t = defect_trials(forecasts, level, rules, quantiles, days, margin, gate, live_passes=False)
        table = defect_summary(t)
        pooled = table.iloc[-1]
        run_id = book.replayed(f"gate {gate}", "4-gate", {"shadow_days": days, "margin_percent": margin, "gate": gate, "service_only_defects": "judged by the gate"}, pooled.drop(["group", "defect"]).to_dict(),
                               {"by_defect.csv": table.to_csv(index=False), "decisions.csv": t.to_csv(index=False)})
        table.insert(0, "gate", gate)
        tables.append(table.assign(run_id=run_id))
    table = pd.concat(tables, ignore_index=True)
    groups = {"always": "bad copies broken all the time", "live": "bad copies that only break in service"}
    counts = ". ".join(f"Of {t['bad'].iloc[0]} {words}, " + "; ".join(f"{r.gate}: {r.bad_proposed} proposed, {r.bad_let_through} let through" for r in t.itertuples())
                       for g, words in groups.items() if len(t := table[(table["group"] == g) & (table["defect"] == "all")]))
    return table, {"chosen": "better", "verdict": "dropped",
                   "reason": f"The 5% tolerance is dropped: policy C was approved with 'must be better', which already refuses everything the tolerance would refuse. Measured, not chosen from. {counts}. A copy that only breaks in service ties with the original while compared, and a tie is not better."}


def calibration_test(book, forecasts, starting, rules, quantiles) -> tuple[pd.DataFrame, dict]:
    f, window, rows, inside = forecasts[starting], rules["calibration"]["window_days"], [], {}
    for w in (None, window, *rules["calibration"]["sensitivity"]):
        served = policy.served_quantiles(f[quantiles], f["y_true"], w).assign(y_true=f["y_true"]).loc[rules["period"]["start"] :]
        metrics = study.score(served, quantiles)
        inside[w] = metrics["days"] - metrics["days_above"] - metrics["days_below"]
        run_id = book.replayed(f"interval {'raw' if w is None else f'{w} days'}", "5-calibration", {"starting_model": starting, "interval_window_days": w}, metrics, {"daily.csv": served.to_csv(index_label="date")})
        rows.append({"window_days": "none" if w is None else w, "role": "decision" if w in (None, window) else "reference", **metrics, "run_id": run_id})
    return pd.DataFrame(rows), choose_calibration(inside, rows[0]["days"], window)


# --- the study ------------------------------------------------------------------------------------------------------
def run_study(pool, book: ThresholdBook, cfg: dict, rules: dict, frame: pd.DataFrame) -> dict:
    q, boot, tables = cfg["quantiles"], rules["bootstrap"], {}
    forecasts, starting, cadence = load_forecasts(pool, book, cfg, rules, frame)
    shadow_checks = {}
    replays, level = Replays(book, forecasts, starting, rules, q), frame[cfg["target_anchor"]]
    fixed = {"gate": "better", "monitor_days": rules["monitor_days"], "calibration_days": rules["calibration"]["window_days"]}
    recheck = rules["recheck_days"]

    def decide(test, table, result):
        book.decided(test, result, table)
        print(f"{test}: {result['chosen']} ({result['verdict']}). {result['reason']}", flush=True)
        return result

    tables["4_alert"], alert = alert_test(replays, "1-alert", rules, boot, shadow_days=rules["alert"]["start_from"], margin_percent=0, recheck_days=recheck, **fixed)
    decide("1-alert", tables["4_alert"], alert)

    shadow_tables, shadow = shadow_test(book, forecasts, level, rules, q, boot)
    tables |= shadow_tables
    if "without_missing_level" in shadow:
        shadow_checks = {"shadow_without_missing_level": shadow.pop("without_missing_level")}
    decide("2-shadow", tables["4_shadow_defects"], shadow)

    chosen = {"shadow_days": shadow["chosen"], **fixed}
    margins = {m: policy.Settings(alert_level=alert["chosen"], margin_percent=m, recheck_days=recheck, **chosen) for m in rules["margin"]["percent"]}
    tables["4_margin"], losses, runs = replays.options("3-margin", margins, boot)
    ended = sum(r["switches"] + r["rejections"] for r in runs[0].values()) if shadow["chosen"] else 0
    margin = decide("3-margin", tables["4_margin"], choose_margin(losses, ended, boot))

    tables["4_gate"], gate = gate_test(book, forecasts, level, rules, q, shadow["chosen"], margin["chosen"])
    decide("4-gate", tables["4_gate"], gate)
    tables["4_calibration"], interval_ = calibration_test(book, forecasts, starting, rules, q)
    decide("5-calibration", tables["4_calibration"], interval_)

    checks, parts = {}, []
    for days in (recheck, *rules["recheck_sensitivity"]):
        table, again = alert_test(replays, "6-recheck", rules, boot, margin_percent=margin["chosen"], recheck_days=days, **chosen)
        same_settings = days == recheck and (shadow["chosen"], margin["chosen"]) == (rules["alert"]["start_from"], 0)
        changed = (again["chosen"], again["verdict"]) != (alert["chosen"], alert["verdict"])
        checks[f"comparisons {days} days apart"] = {"level": again["chosen"], "verdict": again["verdict"], "conclusion_changed": changed, "same_settings_as_test_1": same_settings, "reason": again["reason"]}
        parts.append(table.assign(recheck_days=days))
    tables["4_recheck"] = pd.concat(parts, ignore_index=True)
    summary = "; ".join(f"{name}: level {c['level']}, {c['verdict']}, {'changed' if c['conclusion_changed'] else 'unchanged'}{' (same settings as test 1, so no new evidence)' if c['same_settings_as_test_1'] else ''}" for name, c in checks.items())
    decide("6-recheck", tables["4_recheck"], {"chosen": alert["chosen"], "verdict": alert["verdict"], "reason": f"The choice of test 1 stands whatever this check shows. Test 1 again with the chosen shadow and margin, {summary}."})

    def entry(options, result):
        return {"tested": ["none" if o is None else o for o in options], **result}

    selected = {
        "stage": "thresholds", "study_version": rules["study_version"], "evaluated_on": [rules["period"]["start"], rules["period"]["end"]],
        **{k: book.identity[k] for k in ("commit", "data_dvc_md5")}, "starting_model": starting, "cadence_days": cadence,
        "thresholds": {
            "alert_level": entry([None, *rules["alert"]["levels"]], alert),
            "shadow_days": entry(rules["shadow"]["days"], shadow),
            "minimum_margin_percent": entry(rules["margin"]["percent"], margin),
            "gate": entry(rules["gate"]["options"], gate),
            "calibration_window_days": entry([None, rules["calibration"]["window_days"]], interval_),
            "recheck_days": entry([], {"chosen": recheck, "verdict": "not tested", "reason": f"Set so that two comparisons share no day. Other spacings ({', '.join(map(str, rules['recheck_sensitivity']))} days) were only replayed to see whether the alert conclusion changes."}),
            "monitor_days": entry([], {"chosen": rules["monitor_days"], "verdict": "not tested", "reason": "Kept because it holds four whole weeks. No other length was replayed."}),
        },
        **shadow_checks, "recheck_of_alert_level": checks,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(OUT / f"{name}.csv", index=False, float_format="%.6f")
    (OUT / "4_selected_thresholds.yaml").write_text(yaml.safe_dump(selected, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return selected


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tracking-uri", required=True)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    commit, cfg, rules = study.clean_commit(), yaml.safe_load(study.CONFIG.read_text(encoding="utf-8")), yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    if study.git("status", "--porcelain", "--", str(PROTOCOL)):
        raise SystemExit(f"Commit {PROTOCOL.name} before running")
    holidays = study.file_hash(study.HOLIDAYS)
    identity = {"commit": commit, **study.data_version(), "code_sha256": study.code_version(), "settings_sha256": study.file_hash(study.CONFIG), "holidays_sha256": holidays,
                "features": {**cfg["features"], "holidays": holidays}, "threshold_settings_sha256": study.file_hash(CONFIG),
                "policy_sha256": policy_version()}
    frame, began = study.load_frame(cfg), time.perf_counter()
    book = ThresholdBook(args.tracking_uri, study.experiment_name(study.connect(args.tracking_uri), cfg, "thresholds"), identity, cfg, frame)
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        print(json.dumps(run_study(pool, book, cfg, rules, frame), indent=1, ensure_ascii=False))
    print(f"done in {time.perf_counter() - began:.0f} s")


if __name__ == "__main__":
    main()
