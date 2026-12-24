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
import json
import multiprocessing
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_thesis_study as study  # first: it sets the thread limits and the path to src

import numpy as np
import pandas as pd
import yaml

from bloodcast import policy

CONFIG = ROOT / "configs/public/threshold_study.yaml"
PROTOCOL = ROOT / "docs/giao-thuc-nguong.md"
OUT = study.OUT
EXPERIMENT = "4-thresholds"
OLD_LEVEL = 6  # the protocol keeps it when no level could be tested
TARGET_COVERAGE = 0.8
POLICY_CODE = [ROOT / "src/bloodcast/policy.py", ROOT / "src/bloodcast/ops/calibration.py", ROOT / "src/bloodcast/evaluate.py", Path(__file__).resolve()]


class ThresholdBook(study.Book):
    """The study's MLflow book, with the threshold rules beside the study settings and a trial that fits nothing."""

    sources: dict = {}  # run ids of the forecasts that every replay uses

    def _common(self):
        return {**super()._common(), "threshold_settings.yaml": CONFIG.read_text(encoding="utf-8"),
                "threshold_protocol.md": PROTOCOL.read_text(encoding="utf-8"), "source_runs.json": json.dumps(self.sources, indent=1)}

    def replayed(self, name: str, test: str, settings: dict, metrics: dict, files: dict) -> str:
        """Log one trial made from stored forecasts. The same settings on the same forecasts have one run."""
        what = {"settings": settings, "sources": self.sources, "code": self.identity["policy_sha256"]}
        key = hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()
        runs = self.client.search_runs([self.experiment_id], f"tags.trial_key = '{key}' and attributes.status = 'FINISHED'", max_results=1)
        if runs:
            return runs[0].info.run_id
        tags = {**self.marks, "stage": EXPERIMENT, "test": test, "trial_key": key, "kind": "trial"}
        with self.mlflow.start_run(run_name=name, tags=tags) as run:
            self.mlflow.log_params({**{k: v for k, v in self.identity.items() if k != "features"}, **settings, "runtime": self.runtime})
            self.mlflow.log_metrics({k: float(v) for k, v in metrics.items()})
            self._artifacts({**self._common(), **files})
            return run.info.run_id

    def decided(self, test: str, result: dict, table: pd.DataFrame):
        key = hashlib.sha256(json.dumps([test, self.sources, self.identity["policy_sha256"], result], sort_keys=True).encode()).hexdigest()
        self.decision(f"{test} decision", key, str(result["chosen"]), result["reason"], table, {"stage": EXPERIMENT, "test": test, "verdict": result["verdict"]})


# --- forecasts ------------------------------------------------------------------------------------------------------
def load_forecasts(pool, book: ThresholdBook, cfg: dict, rules: dict, frame: pd.DataFrame) -> tuple[dict, str, int]:
    """Warm-up and 2018 forecasts of every model at the chosen cadence. Only the warm-up may be fitted here."""
    if not (OUT / "3_selected_cadence.yaml").is_file():
        raise SystemExit("3_selected_cadence.yaml is missing: run the cadence stage first")
    chosen = yaml.safe_load((OUT / "2_selected_models.yaml").read_text(encoding="utf-8"))
    cadence_doc = yaml.safe_load((OUT / "3_selected_cadence.yaml").read_text(encoding="utf-8"))
    starting, cadence = chosen["starting_model"], int(cadence_doc["chosen_cadence_days"])
    if cadence_doc["starting_model"] != starting or set(chosen["pool"]) != set(cfg["models"]):
        raise SystemExit("The model and cadence stages must be finished for the same starting model and every model")

    def job(model, period):
        info = chosen["pool"][model]
        spec = study.model_spec(model, cfg["models"][model]["base"], info["columns"], cfg["quantiles"], info["params"])
        return {"name": f"{model} · warm-up", "model": model, "columns": info["columns"], "spec": spec, "frame": frame.loc[: period["end"]],
                "start": period["start"], "end": period["end"], "cadence_days": cadence,
                "refit_days": study.effective_refit_days(cadence, period["start"], period["end"])}

    source, name = copy.copy(book), study.experiment_name(cfg, "cadence")
    experiment = book.client.get_experiment_by_name(name)
    if experiment is None:
        raise SystemExit(f"MLflow has no experiment {name}: run the cadence stage first")
    source.experiment_id = experiment.experiment_id
    year = {m: source.find(study.trial_key(job(m, rules["period"]), book.identity)) for m in cfg["models"]}
    missing = [m for m, found in year.items() if found is None]
    if missing:
        raise SystemExit(f"{name} has no finished {cadence}-day trial with this data, code and settings for: {', '.join(missing)}")

    jobs = [job(m, rules["warm_up"]) for m in cfg["models"]]
    for j, r in zip(jobs, study.run_jobs(pool, book, jobs)):
        book.trial(j, r, study.score(r["forecasts"], cfg["quantiles"]), None, {"stage": EXPERIMENT, "test": "warm-up"})
    warm = {j["model"]: book.find(j["key"]) for j in jobs}  # as stored, so that a resumed run sees the same digits
    days = pd.date_range(rules["warm_up"]["start"], rules["period"]["end"])
    forecasts = {m: pd.concat([warm[m]["forecasts"], year[m]["forecasts"]]) for m in cfg["models"]}
    if any(not f.index.equals(days) for f in forecasts.values()):
        raise SystemExit("The warm-up and the cadence trials must cover every day once")
    book.sources = {m: {"warm_up": warm[m]["run_id"], "cadence_trial": year[m]["run_id"]} for m in cfg["models"]}
    return forecasts, starting, cadence


# --- decision rules -------------------------------------------------------------------------------------------------
def interval(c: dict) -> str:
    return f"{c['gain']:.4f}, 95% CI {c['gain_low']:.4f} to {c['gain_high']:.4f}"


def choose_alert(losses: dict, opened: dict[int, int], boot: dict) -> dict:
    """losses: daily loss per level, None = no alert. opened: comparisons each level opened from the starting model."""
    levels = sorted(opened)
    tested, silent = [k for k in levels if opened[k]], [k for k in levels if not opened[k]]
    note = f" Not tested, because no comparison opened from the starting model: {', '.join(map(str, silent))}." if silent else ""
    if not tested:
        return {"chosen": OLD_LEVEL, "verdict": "not tested", "reason": f"No level opened a comparison from the starting model, so the old level {OLD_LEVEL} is kept untested."}
    best = min(tested, key=lambda k: (losses[k].mean(), -k))
    behind = {k: study.compare(losses[k], losses[best], boot) for k in tested if k != best}
    chosen = max(k for k in tested if k == best or behind[k]["gain_low"] <= 0)
    if chosen == best:
        why = f"Level {best} has the lowest pinball of the tested levels ({losses[best].mean():.4f})" + (", and every higher tested level is clearly worse." if best < max(tested) else " and is the highest of them.")
    else:
        why = f"Level {chosen} is the highest tested level not clearly worse than level {best}, which has the lowest pinball (behind by {interval(behind[chosen])})."
    gain = study.compare(losses[None], losses[chosen], boot)
    if gain["gain_low"] > 0:
        verdict, against = "keep", "It is clearly better than no alert"
    else:
        verdict = "practical choice"
        against = "It is clearly worse than no alert" if gain["gain_high"] < 0 else "It is not clearly better than no alert"
    use = "" if verdict == "keep" else " It is still used in policy C, which needs a level."
    return {"chosen": chosen, "verdict": verdict, "reason": f"{why} {against} (saves {interval(gain)}).{use}{note}"}


def compare_origins(reference: pd.Series, candidate: pd.Series, boot: dict, block: int) -> dict:
    """How much the candidate lowers a rate, resampling blocks of consecutive origins instead of days."""
    order = pd.date_range("2018-01-01", periods=len(reference))  # one step per origin, so a block is a run of origins
    # The added 1 cancels out; it only keeps the percentage that compare also makes away from a division by zero.
    saved = study.compare(1 + reference.set_axis(order), 1 + candidate.set_axis(order), {**boot, "block_days": block, "sensitivity_block_days": []})
    return {k: saved[k] for k in ("gain", "gain_low", "gain_high")}


def choose_shadow(rates: dict[int, pd.Series], boot: dict, block: int) -> dict:
    """rates: per origin, the share of bad candidates let through. 0 days = no shadow."""
    lengths = sorted(d for d in rates if d)
    saved = {d: compare_origins(rates[0], rates[d], boot, block) for d in lengths}
    if all(c["gain_low"] <= 0 for c in saved.values()):
        return {"chosen": 0, "verdict": "dropped", "reason": f"No shadow length clearly lowers the share of bad models let through ({rates[0].mean():.4f} without a shadow)."}
    best = min(lengths, key=lambda d: (round(rates[d].mean(), 12), d))  # equal counts on other origins are still a tie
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
    gains = {m: study.compare(losses[0], losses[m], boot) for m in losses if m}
    helpful = [m for m in gains if gains[m]["gain_low"] > 0]
    if not helpful:
        return {"chosen": 0, "verdict": "dropped", "reason": f"No margin above 0% is clearly better than 0% (pinball {losses[0].mean():.4f}), so none is added."}
    chosen = min(helpful, key=lambda m: (losses[m].mean(), m))
    return {"chosen": chosen, "verdict": "keep", "reason": f"{chosen}% has the lowest pinball of the margins clearly better than 0% (saves {interval(gains[chosen])})."}


def choose_calibration(inside: dict, days: int, window: int) -> dict:
    """inside: days within the served interval, per window, None = no adjustment."""
    off = {w: round(abs(inside[w] - TARGET_COVERAGE * days), 6) for w in (None, window)}
    helps = off[window] < off[None]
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
            s = policy.Settings(None, 0, 0, "better", 0, s.monitor_days, s.calibration_days)
        if (model, s) in self.done:
            return self.done[model, s]
        table, events = policy.replay(self.raw, self.demand, model, s, self.start)
        view = {name: table[[*columns, "y_true"]].set_axis([*self.q, "y_true"], axis=1) for name, columns in (("served", policy.SERVED), ("raw", policy.RAW))}
        count = pd.Series([e["event"] for e in events], dtype=object).value_counts()
        metrics = {**study.score(view["served"], self.q), **{f"raw_{k}": v for k, v in study.score(view["raw"], self.q).items() if k in ("pinball", "coverage_80")},
                   "alert_days": int(table["alert_open"].sum()), **{name: int(count.get(event, 0)) for name, event in (("comparisons", "comparison"), ("proposals", "proposal"), ("switches", "switch"), ("rejections", "rejection"))}}
        label = "no alert" if s.alert_level is None else f"level {s.alert_level}, shadow {s.shadow_days}, margin {s.margin_percent}%, recheck {s.recheck_days}"
        run_id = self.book.replayed(f"{model} · {label}", test, {"starting_model": model, **asdict(s)}, metrics,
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
                        row |= {f"vs_first_{k}": v for k, v in study.compare(base["loss"], loss["loss"], boot).items()}
                        row |= {f"vs_first_raw_{k}": v for k, v in study.compare(base["raw_loss"], loss["raw_loss"], boot).items()}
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
    out = {("always", f"shift {p:+d}%"): raw * (1 + p / 100) for p in injected["always_shift_percent"]}
    if injected["always_half_interval"]:
        out["always", "half interval"] = half
    out |= {("live", f"shift {p:+d}%"): raw * (1 + p / 100) for p in injected["live_shift_percent"]}
    if injected["live_one_day_late"]:
        out["live", "one day late"] = raw.shift(1)
    if injected["live_missing_level"]:
        out["live", "missing level"] = raw.sub(level, axis=0).clip(lower=0)
    return out


def try_candidate(active: np.ndarray, candidate: np.ndarray, t: int, days: int, margin: float, gate: str, monitor: int, looked_good=False) -> tuple[bool, bool]:
    """(proposed, put into use) for one candidate at one origin, given daily losses. `looked_good` = the candidate was
    good while it was compared, so the comparison lets it pass and only the shadow can stop it."""
    window, shadow = slice(t - monitor, t), slice(t, t + days)
    proposed = looked_good or policy.passes_gate(candidate[window].mean(), active[window].mean(), gate)
    return proposed, proposed and (not days or policy.wins_shadow(candidate[shadow].mean(), active[shadow].mean(), margin))


def origin_days(rules: dict) -> pd.DatetimeIndex:
    o = rules["origins"]
    return pd.date_range(o["start"], o["end"], freq=pd.Timedelta(days=o["every_days"]))


def defect_trials(forecasts: dict, level: pd.Series, rules: dict, quantiles: list, days: int, margin: float, gate: str) -> pd.DataFrame:
    """One row per model in use, defect and origin. A copy is bad if it loses more over the whole year."""
    rows, period = [], slice(rules["period"]["start"], rules["period"]["end"])
    for model, f in forecasts.items():
        original = study.daily_loss(f.loc[period], quantiles)
        for (group, defect), q in broken(f[quantiles], level.loc[f.index], rules["injected"]).items():
            loss = study.daily_loss(q.assign(y_true=f["y_true"]).loc[period], quantiles)
            bad = bool(loss.mean() > original.mean())
            for origin in origin_days(rules):
                proposed, used = try_candidate(original.to_numpy(), loss.to_numpy(), original.index.get_loc(origin), days, margin, gate, rules["monitor_days"], group == "live")
                rows.append({"model": model, "group": group, "defect": defect, "origin": origin, "bad": bad, "proposed": proposed, "used": used})
    return pd.DataFrame(rows)


def defect_parts(trials: pd.DataFrame) -> list[tuple[str, str, pd.Index]]:
    """Rows of each defect, of each group and of all trials pooled (last)."""
    parts = [(g, d, t.index) for (g, d), t in trials.groupby(["group", "defect"], sort=False)]
    return parts + [(g, "all", t.index) for g, t in trials.groupby("group", sort=False)] + [("all", "all", trials.index)]


def defect_summary(trials: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for group, defect, part in defect_parts(trials):
        t = trials.loc[part]
        bad, good = t[t["bad"]], t[~t["bad"]]
        rows.append({"group": group, "defect": defect, "bad": len(bad), "bad_proposed": int(bad["proposed"].sum()), "bad_let_through": int(bad["used"].sum()),
                     "let_through_rate": bad["used"].mean() if len(bad) else np.nan, "good": len(good), "good_rejected": int((~good["used"]).sum())})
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
            candidate = recent.drop(model).idxmin()
            _, used = try_candidate(loss[model].to_numpy(), loss[candidate].to_numpy(), t, days, 0, "better", monitor)
            rows.append({"origin": origin, "model": model, "candidate": candidate, "used": used, "better_later": bool(future[candidate] < future[model])})
    return pd.DataFrame(rows)


def shadow_test(book, forecasts, level, rules, quantiles, boot) -> tuple[dict[str, pd.DataFrame], dict]:
    tables, natural, trials = [], [], {}
    for days in rules["shadow"]["days"]:
        trials[days] = t = defect_trials(forecasts, level, rules, quantiles, days, 0, "better")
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
        run_id = book.replayed(f"shadow {days} days", "2-shadow", {"shadow_days": days, "margin_percent": 0, "gate": "better"},
                               {"let_through_rate": pooled["let_through_rate"], "bad": pooled["bad"], "bad_let_through": pooled["bad_let_through"], "good_rejected": pooled["good_rejected"], "natural_correct_rate": seen["correct_rate"]},
                               {"by_defect.csv": table.to_csv(index=False), "decisions.csv": t.to_csv(index=False), "natural.csv": n.to_csv(index=False)})
        table.insert(0, "shadow_days", days)
        tables.append(table.assign(run_id=run_id))
        natural.append({"shadow_days": days, **seen, "run_id": run_id})
    result = choose_shadow({d: origin_rate(t) for d, t in trials.items()}, boot, rules["origins"]["block"])
    return {"4_shadow_defects": pd.concat(tables, ignore_index=True), "4_shadow_natural": pd.DataFrame(natural)}, result


def gate_test(book, forecasts, level, rules, quantiles, days, margin) -> tuple[pd.DataFrame, dict]:
    tables = []
    for gate in rules["gate"]["options"]:
        t = defect_trials(forecasts, level, rules, quantiles, days, margin, gate)
        table = defect_summary(t)
        pooled = table.iloc[-1]
        run_id = book.replayed(f"gate {gate}", "4-gate", {"shadow_days": days, "margin_percent": margin, "gate": gate}, pooled.drop(["group", "defect"]).to_dict(),
                               {"by_defect.csv": table.to_csv(index=False), "decisions.csv": t.to_csv(index=False)})
        table.insert(0, "gate", gate)
        tables.append(table.assign(run_id=run_id))
    table = pd.concat(tables, ignore_index=True)
    pooled = table[table["group"] == "all"]
    counts = "; ".join(f"{r.gate}: {r.bad_proposed} proposed, {r.bad_let_through} let through" for r in pooled.itertuples())
    return table, {"chosen": "better", "verdict": "dropped",
                   "reason": f"The 5% tolerance is dropped: policy C was approved with 'must be better', which already refuses everything the tolerance would refuse. Measured, not chosen from, on {pooled['bad'].iloc[0]} bad candidates ({counts}). Copies that only break in service count as good while compared, so they pass every option."}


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
        "recheck_of_alert_level": checks,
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
                "policy_sha256": hashlib.sha256("".join(map(study.file_hash, POLICY_CODE)).encode()).hexdigest()}
    frame, began = study.load_frame(cfg), time.perf_counter()
    book = ThresholdBook(args.tracking_uri, f"{cfg['experiment_prefix']}-{EXPERIMENT}", identity, cfg, frame)
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        print(json.dumps(run_study(pool, book, cfg, rules, frame), indent=1, ensure_ascii=False))
    print(f"done in {time.perf_counter() - began:.0f} s")


if __name__ == "__main__":
    main()
