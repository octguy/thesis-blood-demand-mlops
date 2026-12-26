#!/usr/bin/env python3
"""Run the development stages of docs/giao-thuc-so-sanh.md, with every trial kept in MLflow.

    .venv/bin/python tools/run_thesis_study.py --stage predictors --tracking-uri http://127.0.0.1:15001

The rules come from configs/public/thesis_study.yaml, which is locked. This script only carries them out.
- One MLflow run per trial, also for trials that lost: data version (DVC), commit, settings, daily forecasts, the fitted
  models, what each refit learned from, scores with intervals, and the decision with its reason.
- One MLflow run per decision, listing every candidate it was taken from.
- Resumable: a trial with the same code, data and settings is read back from MLflow instead of being fitted again.
- Reads no row after 2018-12-31, and refuses to run from uncommitted code.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import argparse
import hashlib
import inspect
import io
import itertools
import json
import multiprocessing
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bloodcast import sources
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.evaluate import contiguous_block_indices, pinball_daily
from bloodcast.features import build_features
from bloodcast.models import LINEAR_RESQ_KINDS, quantile_model_spec

CONFIG = ROOT / "configs/public/thesis_study.yaml"
PROTOCOL = ROOT / "docs/giao-thuc-so-sanh.md"
DATA = ROOT / "data/external/All16-19_feature+demand.csv"
POINTER = ROOT / "data/external.dvc"
HOLIDAYS = ROOT / "configs/holidays_cn.yaml"
OUT = ROOT / "reports/thesis_study"
CONFIDENCE_PERCENT = 95  # of every comparison, unless the bootstrap settings say otherwise (only the basis study does)
ALL_HISTORY = 100_000  # more days than there are, so no error is left out
NO_RETRAIN_DAYS = 10_000  # larger than any test period, so rolling_origin fits once before start
LAST_ROW, LAST_DAY = 1096, pd.Timestamp("2018-12-31")
FORECAST_CODE = [ROOT / "src/bloodcast" / f"{n}.py" for n in ("sources", "features", "models", "backtest")]


# --- settings, data and identity ------------------------------------------------------------------------------------
def file_hash(path, kind="sha256") -> str:
    return hashlib.new(kind, Path(path).read_bytes()).hexdigest()


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def clean_commit() -> str:
    dirty = git("status", "--porcelain", "--", "src", "tools", "configs", "docs/giao-thuc-so-sanh.md")
    if dirty:
        raise SystemExit(f"Commit these before running, so every result names the code that made it:\n{dirty}")
    return git("rev-parse", "HEAD")


def data_version() -> dict:
    """The DVC version of the demand file. DVC names a file by its MD5 and a folder by the MD5 of its listing."""
    md5, folder = file_hash(DATA, "md5"), yaml.safe_load(POINTER.read_text())["outs"][0]["md5"]
    listing = ROOT / ".dvc/cache/files/md5" / folder[:2] / folder[2:]
    if listing.is_file():
        tracked = {x["relpath"]: x["md5"] for x in json.loads(listing.read_text())}
        if tracked.get(DATA.name) != md5:
            raise SystemExit(f"{DATA.name} is not the version that {POINTER.name} points to")
    return {"data_dvc_md5": md5, "data_dvc_folder_md5": folder, "data_sha256": file_hash(DATA)}


def load_frame(cfg: dict) -> pd.DataFrame:
    raw = sources.load({"name": "zenodo_platelet", "path": DATA, "start_date": "2016-01-01", "nrows": LAST_ROW})
    demand = raw.demand.query("series == 'platelet_total'").set_index("date")["y"]
    if demand.index.max() != LAST_DAY or len(demand) != LAST_ROW or len(pd.date_range("2016-01-01", LAST_DAY)) != LAST_ROW:
        raise ValueError("Expected every day from 2016-01-01 to 2018-12-31 and nothing later")
    holidays = yaml.safe_load(HOLIDAYS.read_text(encoding="utf-8"))["holidays"]
    return build_features(demand, raw.exog, {**cfg["features"], "holidays": holidays})


def model_spec(name: str, base: dict, columns: list[str], quantiles: list[float], params: dict | None = None) -> dict:
    """Model settings as the backtest takes them. A linear model gets one fixed penalty instead of its own search."""
    merged = {**base["params"], **(params or {})}
    if base["kind"] in LINEAR_RESQ_KINDS:
        alpha = float(merged.pop("alpha"))
        merged |= {"n_alphas": 1, "alpha_min": alpha, "alpha_max": alpha, "cv_splits": 2}
    return quantile_model_spec({**base, "name": name, "params": merged, "columns": list(columns)}, quantiles)


# --- one trial ------------------------------------------------------------------------------------------------------
def _learned(model) -> dict:
    """What one fitted model learned, in a form a person can read without loading the model."""
    anchor = getattr(model, "anchor", None)
    model = getattr(model, "inner", model)
    if hasattr(model, "coef_"):
        out = {"coefficients": model.coef_.to_dict(), "residual_quantiles": list(map(float, model.offsets_))}
        return {**out, "target_anchor": anchor} if anchor else out
    out = {}
    for q, member in zip(model.quantiles, model.members):
        inner = getattr(member, "model", None)
        step = getattr(inner, "named_steps", {}).get("quantile")
        values = getattr(step, "coef_", None) if step is not None else getattr(inner, "feature_importances_", None)
        if values is not None:
            out[str(q)] = dict(zip(member.columns, map(float, values)))
        elif hasattr(member, "offset"):
            out[str(q)] = {"offset": member.offset}
    return {**out, "target_anchor": anchor} if anchor else out


def fit_trial(job: dict) -> dict:
    """Walk forward over the evaluation days. Runs in a worker process and touches no store."""
    began, models, folds = time.perf_counter(), [], []

    def capture(model, fold, origin, train, test, preds):
        models.append(model)
        folds.append({"fold": fold, "fitted_on": str(origin.date()), "train_start": str(train.index[0].date()),
                      "train_end": str(train.index[-1].date()), "train_rows": len(train), "forecast_days": len(test),
                      "learned": json.dumps(_learned(model), sort_keys=True)})

    forecasts = rolling_origin_quantiles(job["frame"], job["spec"], job["start"], job["refit_days"], job["end"], capture=capture)
    forecasts = forecasts.astype(float)  # XGBoost answers in 32 bits, which would not survive being stored
    seconds, packed = time.perf_counter() - began, io.BytesIO()
    joblib.dump(models, packed, compress=3)
    return {"forecasts": forecasts, "folds": pd.DataFrame(folds), "models": packed.getvalue(), "seconds": seconds}


def read_forecasts(path) -> pd.DataFrame:
    """Daily forecasts exactly as they were written, to the last digit."""
    f = pd.read_csv(path, index_col="date", parse_dates=["date"])
    f.columns = [float(c) if c != "y_true" else c for c in f.columns]
    return f


def code_version() -> str:
    """Changes only when code that can change a forecast changes, so adding a stage does not repeat finished trials."""
    parts = [file_hash(p) for p in FORECAST_CODE] + [inspect.getsource(f) for f in (load_frame, model_spec, fit_trial)]
    return hashlib.sha256("".join(parts).encode()).hexdigest()


def trial_key(job: dict, identity: dict) -> str:
    what = {k: job[k] for k in ("spec", "start", "end", "refit_days")}
    what |= {"features": identity["features"], "data": identity["data_sha256"], "code": identity["code_sha256"]}
    return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()


# --- scores and decisions -------------------------------------------------------------------------------------------
def daily_loss(f: pd.DataFrame, quantiles) -> pd.Series:
    return pd.Series(pinball_daily(f["y_true"], f[quantiles].to_numpy(), quantiles), index=f.index)


def score(f: pd.DataFrame, quantiles) -> dict:
    low, mid, high = quantiles
    y, error = f["y_true"], f[mid] - f["y_true"]
    return {
        "pinball": float(daily_loss(f, quantiles).mean()), "mae": float(error.abs().mean()), "bias": float(error.mean()),
        "rmse": float((error**2).mean() ** 0.5), "coverage_80": float(((y >= f[low]) & (y <= f[high])).mean()),
        "days_above": int((y > f[high]).sum()), "days_below": int((y < f[low]).sum()),
        "mean_width": float((f[high] - f[low]).mean()), "worst_miss_above": float((y - f[high]).max()), "days": len(f),
        **{f"pinball_q{round(100 * q)}": float(pinball_daily(y, f[[q]].to_numpy(), [q]).mean()) for q in quantiles},
    }


def resampled_means(values: pd.Series, block: int, draws: int, seed: int) -> np.ndarray:
    """Means of the resampled series, one per draw. The same days, block and seed give the same draws of days for any
    series, so two calls are paired. Drawn in portions, which changes the memory used and not one digit of the result."""
    rng, portion = np.random.default_rng(seed), 1000
    return np.concatenate([values.to_numpy()[contiguous_block_indices(values.index, block, min(portion, draws - done), rng)].mean(axis=1) for done in range(0, draws, portion)])


def interval_ends(boot: dict) -> list[float]:
    """The two quantiles that hold the interval of a comparison: 0.025 and 0.975 for 95%."""
    outside = (100 - boot.get("confidence_percent", CONFIDENCE_PERCENT)) / 200
    return [outside, 1 - outside]


def compare(reference: pd.Series, candidate: pd.Series, boot: dict) -> dict:
    """Pinball saved by the candidate per day (positive is better), with 95% intervals from paired blocks of days."""
    if not reference.index.equals(candidate.index):
        raise ValueError("Both forecasts must cover the same days")
    saved, out = reference - candidate, {}
    for block in (boot["block_days"], *boot["sensitivity_block_days"]):
        low, high = np.quantile(resampled_means(saved, block, boot["draws"], boot["seed"]), interval_ends(boot))
        suffix = "" if block == boot["block_days"] else f"_block{block}"
        out |= {f"gain_low{suffix}": float(low), f"gain_high{suffix}": float(high)}
    return {"gain": float(saved.mean()), "gain_pct": float(100 * saved.mean() / reference.mean()), **out}


def best_helpful(rows: list[dict]) -> str | None:
    """Among candidates whose whole interval is above zero, the one that saves the most."""
    helpful = [r for r in rows if r["gain_low"] > 0]
    return max(helpful, key=lambda r: r["gain"])["candidate"] if helpful else None


def best_candidate(rows: list[dict], rule: str = "ci_above_zero") -> str | None:
    """Pick the next predictor unit according to the locked selection rule."""
    if rule == "ci_above_zero":
        return best_helpful(rows)
    if rule == "min_pinball":
        improved = [r for r in rows if r["gain"] > 0]
        return max(improved, key=lambda r: r["gain"])["candidate"] if improved else None
    raise ValueError(f"Unknown predictor selection_rule: {rule!r}")


def effective_refit_days(window: int, start: str, end: str) -> int:
    """Map cadence window (0 = no retrain over [start, end]) to a positive rolling_origin step."""
    if window < 0:
        raise ValueError(f"Cadence window must be non-negative, got {window}")
    if window == 0:
        return max(NO_RETRAIN_DAYS, (pd.Timestamp(end) - pd.Timestamp(start)).days + 1)
    return int(window)


def choose_cadence(rows: list[dict]) -> tuple[dict, dict]:
    """Find the lowest-pinball positive window, then choose the coarsest positive window not clearly worse.

    Clearly worse means that the whole interval of the extra loss is above zero. An interval wholly below zero (possible
    because days near the ends are drawn less often) says the opposite, so it does not rule a window out."""
    retrain = [r for r in rows if r["window"] > 0]
    if not retrain:
        raise ValueError("Need at least one positive retraining window")
    best = min(retrain, key=lambda r: (r["pinball"], -r["window"]))
    not_worse = [r for r in retrain if r is best or r["best_gain_low"] <= 0]
    chosen = max(not_worse, key=lambda r: r["window"])
    return best, chosen


def cadence_reason(model: str, chosen: dict, best: dict, no_retrain: dict | None, coarsest: int) -> str:
    """Why this cadence, in words that hold for the numbers at hand."""
    text = (f"Chose {chosen['window']}-day retraining for {model} ({chosen['pinball']:.4f}, {chosen['fits']} fits). ")
    if chosen is best:
        text += "It has the lowest pinball among the retraining cadences on 2018"
        text += ", and no coarser cadence was tried." if chosen["window"] == coarsest else ", and every coarser cadence is clearly worse."
    else:
        low, high = chosen["best_gain_low"], chosen["best_gain_high"]
        text += (f"The lowest pinball is at {best['window']} days ({best['pinball']:.4f}); {chosen['window']} days is the coarsest cadence "
                 f"not clearly worse (extra loss {chosen['best_gain']:.4f}, 95% CI {low:.4f} to {high:.4f}). ")
        text += "The interval contains 0: not told apart, which does not prove they are equal." if high >= 0 else "The interval lies below 0."
    if no_retrain is not None:
        gain, low, high = (chosen[f"vs_no_retrain_{k}"] for k in ("gain", "gain_low", "gain_high"))
        verdict = "clearly better than" if low > 0 else "clearly worse than" if high < 0 else "not told apart from"
        text += (f" It is {verdict} no retraining ({no_retrain['pinball']:.4f}): pinball lower by {gain:.4f} "
                 f"({chosen['vs_no_retrain_gain_pct']:.2f}%, 95% CI {low:.4f} to {high:.4f}; negative means higher).")
    return text


def cadence_outcome(row: dict, best: dict, chosen: dict, starting: bool) -> str:
    """Label of one cadence. An interval wholly below zero is not 'not told apart': resampled, that cadence lost less."""
    against = "clearly worse than" if row.get("best_gain_low", 0) > 0 else "interval wholly below 0 against" if row.get("best_gain_high", 0) < 0 else "not told apart from"
    if not starting:
        return "reference · " + ("no retrain" if row["window"] == 0 else "lowest pinball" if row is best else f"{against} model best")
    if row is chosen:
        why = "lowest pinball" if row is best else "coarsest not clearly worse than best" + ("; interval wholly below 0" if against.startswith("interval") else "")
        return f"chosen cadence ({why})"
    if row is best:
        return "lowest pinball, finer than chosen"
    if row["window"] == 0:
        return "no retrain reference"
    return f"{against} best" + ("" if against.startswith("clearly") else ", finer than chosen")


def check_model_stage(doc: dict, identity: dict, cfg: dict) -> None:
    """Refuse a model selection made by another study, on other data or on other days."""
    expected = {"study_version": cfg.get("study_version"), "data_dvc_md5": identity["data_dvc_md5"], "tuned_on": [cfg["predictors"]["start"], cfg["predictors"]["end"]],
                "scored_on": [cfg["score"]["start"], cfg["score"]["end"]]}
    wrong = [f"{k}: {doc.get(k)!r}, expected {v!r}" for k, v in expected.items() if doc.get(k) != v]
    if wrong:
        raise SystemExit("2_selected_models.yaml does not belong to this study: " + "; ".join(wrong))
    if doc["starting_model"] not in doc["pool"] or set(doc["pool"]) != set(cfg["models"]):
        raise SystemExit("The model stage must be finished for every model first")


def check_cadence_stage(doc: dict, identity: dict, cfg: dict, model_doc: dict) -> int:
    """Refuse a cadence chosen by another study, on other data, days, windows or starting model. Returns the cadence."""
    expected = {"study_version": cfg.get("study_version"), "data_dvc_md5": identity["data_dvc_md5"], "evaluated_on": [cfg["score"]["start"], cfg["score"]["end"]],
                "starting_model": model_doc["starting_model"], "windows": cfg["windows"]}
    wrong = [f"{k}: {doc.get(k)!r}, expected {v!r}" for k, v in expected.items() if doc.get(k) != v]
    days = doc.get("chosen_cadence_days")
    if days not in [w for w in cfg["windows"] if w > 0]:
        wrong.append(f"chosen_cadence_days: {days!r}, expected a retraining cadence among {cfg['windows']}")
    if (summary := (doc.get("starting_model_summary") or {}).get("coarsest_indistinguishable_days")) != days:
        wrong.append(f"chosen_cadence_days: {days!r}, but the summary of the starting model says {summary!r}")
    if wrong:
        raise SystemExit("3_selected_cadence.yaml does not belong to this study: " + "; ".join(wrong))
    return days


# --- MLflow ---------------------------------------------------------------------------------------------------------
def connect(uri: str):
    import mlflow

    return mlflow.MlflowClient(uri, uri)


class Book:
    """Writes trials and decisions to one MLflow experiment."""

    def __init__(self, uri: str, experiment: str, identity: dict, cfg: dict, frame: pd.DataFrame):
        import mlflow

        from bloodcast import development, tracking

        self.mlflow, self.identity, self.cfg, self.frame = mlflow, identity, cfg, frame
        self.runtime, self.environment = tracking.runtime(), tracking.environment_snapshot()
        self.log_dataset, self.marks = tracking.log_dataset, development.tags()
        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(experiment)
        self.client = mlflow.MlflowClient()
        self.experiment_id = self.client.get_experiment_by_name(experiment).experiment_id

    def find(self, key: str) -> dict | None:
        runs = self.client.search_runs([self.experiment_id], f"tags.trial_key = '{key}' and attributes.status = 'FINISHED'", max_results=1)
        if not runs:
            return None
        with tempfile.TemporaryDirectory() as tmp:
            path = self.client.download_artifacts(runs[0].info.run_id, "forecasts.csv", tmp)
            f = read_forecasts(path)
        return {
            "forecasts": f, "run_id": runs[0].info.run_id,
            "seconds": runs[0].data.metrics.get("fit_seconds"),
            "fits": int(runs[0].data.metrics["fits"]) if "fits" in runs[0].data.metrics else None,
        }

    def _artifacts(self, files: dict[str, str | bytes]):
        with tempfile.TemporaryDirectory() as tmp:
            for name, content in files.items():
                (Path(tmp) / name).write_bytes(content if isinstance(content, bytes) else content.encode())
            self.mlflow.log_artifacts(tmp)

    def _common(self) -> dict[str, str]:
        return {
            "environment.json": json.dumps(self.environment, indent=1, sort_keys=True),
            "study_settings.yaml": CONFIG.read_text(encoding="utf-8"), "protocol.md": PROTOCOL.read_text(encoding="utf-8"),
        }

    def trial(self, job: dict, result: dict, metrics: dict, comparison: dict | None, tags: dict) -> str:
        """Log a new trial. A trial read back from MLflow already has its run."""
        if "run_id" in result:
            return result["run_id"]
        f, q = result["forecasts"], self.cfg["quantiles"]
        table = f.rename(columns={q[0]: "lower", q[1]: "forecast", q[2]: "upper"})
        monthly = pd.DataFrame({str(m): score(part, q) for m, part in f.groupby(f.index.to_period("M"))}).T
        spec = job["spec"]
        inner = spec.get("model", spec)
        anchor = spec.get("target_anchor")
        input_cols = list(dict.fromkeys([*([anchor] if anchor else []), *job["columns"]]))
        with self.mlflow.start_run(run_name=job["name"], tags={**self.marks, **tags, "trial_key": job["key"], "kind": "trial"}) as run:
            self.mlflow.log_params({
                **{k: v for k, v in self.identity.items() if k != "features"}, "model": job["model"], "model_kind": inner["kind"],
                "columns": ",".join(job["columns"]), "n_columns": len(job["columns"]), "evaluate_from": job["start"],
                "evaluate_to": job["end"], "refit_days": job["refit_days"], "quantiles": ",".join(map(str, q)),
                "train_from": str(job["frame"].index[0].date()), "runtime": self.runtime,
                **({"cadence_days": job["cadence_days"]} if "cadence_days" in job else {}),
                **({"target_anchor": anchor} if anchor else {}),
                **({"lookback_days": "all" if inner["lookback_days"] is None else inner["lookback_days"]} if "lookback_days" in inner else {}),
                **{f"hp_{k}": v for k, v in (inner.get("params") or {}).items()},
                **{f"bootstrap_{k}": v for k, v in self.cfg["bootstrap"].items()},
            })
            self.mlflow.log_metrics({**metrics, "fit_seconds": result["seconds"], "fits": len(result["folds"]), **(comparison or {})})
            self.log_dataset(self.frame.loc[: job["end"], ["y", *input_cols]], name=f"zenodo-platelets-dvc-{self.identity['data_dvc_md5'][:8]}", context="evaluation")
            self._artifacts({
                **self._common(), "forecasts.csv": f.to_csv(index_label="date"),
                "daily_scores.csv": table.assign(pinball=daily_loss(f, q), error=f[q[1]] - f["y_true"]).to_csv(index_label="date"),
                "monthly_scores.csv": monthly.to_csv(index_label="month"), "refits.csv": result["folds"].to_csv(index=False),
                "inputs.csv": self.frame.loc[: job["end"], ["y", *input_cols]].to_csv(index_label="date"),
                "model_settings.json": json.dumps(spec, indent=1, sort_keys=True), "fitted_models.joblib": result["models"],
            })
            return run.info.run_id

    def close(self, run_id: str, tags: dict, metrics: dict | None = None):
        """Add what is only known once the other trials are in."""
        for k, v in tags.items():
            self.client.set_tag(run_id, k, v)
        for k, v in (metrics or {}).items():
            self.client.log_metric(run_id, k, v)

    def decision(self, name: str, key: str, chosen: str, reason: str, table: pd.DataFrame, tags: dict, files=None):
        """Log what was decided and from which candidates. The same decision is written once."""
        if self.client.search_runs([self.experiment_id], f"tags.decision_key = '{key}' and attributes.status = 'FINISHED'", max_results=1):
            return
        with self.mlflow.start_run(run_name=name, tags={**self.marks, **tags, "kind": "decision", "decision_key": key, "mlflow.note.content": reason}):
            self.mlflow.log_params({**{k: v for k, v in self.identity.items() if k != "features"}, "chosen": chosen, "candidates": len(table)})
            self._artifacts({**self._common(), "candidates.csv": table.to_csv(index=False), "reason.txt": reason, **(files or {})})


# --- stages ---------------------------------------------------------------------------------------------------------
def run_jobs(pool, book: Book, jobs: list[dict]) -> list[dict]:
    """Results in the order of the jobs, fitting only what MLflow does not hold yet."""
    for job in jobs:
        job["key"] = trial_key(job, book.identity)
    found = [book.find(job["key"]) for job in jobs]
    pending = [None if f else pool.submit(fit_trial, job) for f, job in zip(found, jobs)]
    return [f or p.result() for f, p in zip(found, pending)]


def stage_predictors(pool, book: Book, cfg: dict, frame: pd.DataFrame) -> dict:
    """Forward selection for each model: start from the same two columns, add the best unit, stop when none improves."""
    rules, q = cfg["predictors"], cfg["quantiles"]
    rule = rules.get("selection_rule", "ci_above_zero")
    units = {name: list(columns) for name, columns in rules["candidates"].items()}

    def job(model, added, candidate):
        columns = [*rules["initial"], *(c for u in (*added, *([candidate] if candidate else [])) for c in units[u])]
        return {"name": f"{model} · {' + '.join(['initial', *added, *([candidate] if candidate else [])])}", "model": model, "columns": columns,
                "spec": model_spec(model, cfg["models"][model]["base"], columns, q), "frame": frame.loc[: rules["end"]],
                "start": rules["start"], "end": rules["end"], "refit_days": cfg["development_refit_days"], "candidate": candidate}

    chosen, current, rows = {m: [] for m in cfg["models"]}, {}, []
    starts = [job(m, [], None) for m in cfg["models"]]
    for j, r in zip(starts, run_jobs(pool, book, starts)):
        metrics = score(r["forecasts"], q)
        run_id = book.trial(j, r, metrics, None, {"stage": "1-predictors", "round": "0", "candidate": "initial", "outcome": "reference"})
        current[j["model"]] = daily_loss(r["forecasts"], q)
        rows.append({"model": j["model"], "round": 0, "candidate": "initial", "outcome": "reference", **metrics, "run_id": run_id})

    active, step = list(cfg["models"]), 0
    while active:
        step += 1
        jobs = [job(m, chosen[m], u) for m in active for u in units if u not in chosen[m]]
        results = run_jobs(pool, book, jobs)
        for model in list(active):
            trials = []
            for j, r in zip(jobs, results):
                if j["model"] == model:
                    metrics, loss = score(r["forecasts"], q), daily_loss(r["forecasts"], q)
                    against = compare(current[model], loss, cfg["bootstrap"])
                    run_id = book.trial(j, r, metrics, against, {"stage": "1-predictors", "round": str(step), "candidate": j["candidate"], "compared_with": " + ".join(["initial", *chosen[model]])})
                    trials.append({"model": model, "round": step, "candidate": j["candidate"], **metrics, **against, "run_id": run_id, "loss": loss})
            winner = best_candidate(trials, rule)
            for t in trials:
                if rule == "min_pinball":
                    t["outcome"] = "added" if t["candidate"] == winner else "improved, but another saved more" if t["gain"] > 0 else "clearly worse" if t["gain_high"] < 0 else "did not improve"
                else:
                    t["outcome"] = "added" if t["candidate"] == winner else "helpful, but another saved more" if t["gain_low"] > 0 else "no clear benefit" if t["gain_high"] >= 0 else "clearly worse"
                book.close(t["run_id"], {"outcome": t["outcome"]})
            top = max(trials, key=lambda t: t["gain"])
            if rule == "min_pinball":
                reason = (f"Added {winner}: lowers 2017 pinball by {top['gain']:.4f} a day (95% interval {top['gain_low']:.4f} to {top['gain_high']:.4f}), the most among remaining groups."
                          if winner else
                          f"Stopped: no remaining group lowers 2017 pinball. The closest was {top['candidate']}, {top['gain']:.4f} (95% interval {top['gain_low']:.4f} to {top['gain_high']:.4f}).")
            else:
                reason = (f"Added {winner}: it saves {top['gain']:.4f} pinball a day (95% interval {top['gain_low']:.4f} to {top['gain_high']:.4f}), the most among those whose interval is above zero."
                          if winner == top["candidate"] else
                          f"Added {winner}: the largest saving among those whose interval is above zero." if winner else
                          f"Stopped: no interval is above zero. The largest saving was {top['candidate']}, {top['gain']:.4f} (95% interval {top['gain_low']:.4f} to {top['gain_high']:.4f}).")
            table = pd.DataFrame(trials).drop(columns="loss").sort_values("gain", ascending=False)
            rows += table.to_dict("records")
            key = hashlib.sha256(("predictors" + model + str(step) + "".join(sorted(t["run_id"] for t in trials))).encode()).hexdigest()
            book.decision(f"{model} · round {step} decision", key, winner or "stop", reason, table, {"stage": "1-predictors", "model": model, "round": str(step)})
            print(f"{model:20s} round {step}: {reason}", flush=True)
            if winner:
                chosen[model].append(winner)
                current[model] = next(t["loss"] for t in trials if t["candidate"] == winner)
            if not winner or len(chosen[model]) == len(units):
                active.remove(model)

    selected = {m: {"added": chosen[m], "columns": [*rules["initial"], *(c for u in chosen[m] for c in units[u])]} for m in cfg["models"]}
    payload = {"stage": "predictors", **({"study_version": cfg["study_version"]} if "study_version" in cfg else {}),
               "selection_rule": rule, "judged_on": [rules["start"], rules["end"]],
               **{k: book.identity[k] for k in ("commit", "data_dvc_md5")}, "models": selected}
    text = yaml.safe_dump(payload, sort_keys=False)
    table = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT / "1_predictor_trials.csv", index=False, float_format="%.6f")
    (OUT / "1_selected_predictors.yaml").write_text(text, encoding="utf-8")
    key = hashlib.sha256(("predictors-final" + "".join(sorted(table["run_id"]))).encode()).hexdigest()
    book.decision("selected predictors, all models", key, json.dumps(chosen), "Predictors of every model after forward selection on 2017.", table, {"stage": "1-predictors", "round": "final"}, {"selected_predictors.yaml": text})
    return selected


def settings_grid(grid: dict) -> list[dict]:
    return [dict(zip(grid, values)) for values in itertools.product(*grid.values())]


def at_edge(chosen: dict, grid: dict) -> list[str]:
    """Settings chosen at the end of their range: a wider range might have done better."""
    return [k for k, v in chosen.items() if len(grid[k]) > 2 and v in (min(grid[k]), max(grid[k]))]


def average_spec(quantiles, lookback_days: int | None = 365) -> dict:
    """The simple yardstick: last week's daily average, plus the quantiles of its own past errors."""
    return quantile_model_spec({"name": "ma7", "kind": "residual_quantile", "base": "moving_average_7", "lookback_days": lookback_days}, quantiles)


def stage_models(pool, book: Book, cfg: dict, frame: pd.DataFrame) -> dict:
    """Tune every model with the same number of settings on 2017, then score all of them on 2018."""
    q, tune, test, boot = cfg["quantiles"], cfg["predictors"], cfg["score"], cfg["bootstrap"]
    pred_doc = yaml.safe_load((OUT / "1_selected_predictors.yaml").read_text(encoding="utf-8"))
    columns = {m: v["columns"] for m, v in pred_doc["models"].items()}
    added_map = {m: v.get("added", []) for m, v in pred_doc["models"].items()}
    if set(columns) != set(cfg["models"]):
        raise SystemExit("The predictor stage must be finished for every model first")

    def job(model, spec, cols, period, label):
        return {"name": f"{model} · {label}", "model": model, "columns": cols, "spec": spec, "frame": frame.loc[: period["end"]],
                "start": period["start"], "end": period["end"], "refit_days": cfg["development_refit_days"]}

    jobs = []
    for m, settings in cfg["models"].items():
        for params in settings_grid(settings["grid"]):
            label = ", ".join(f"{k}={v}" for k, v in params.items())
            jobs.append(job(m, model_spec(m, settings["base"], columns[m], q, params), columns[m], tune, f"2017 · {label}") | {"params": params, "label": label})
    rows = []
    for j, r in zip(jobs, run_jobs(pool, book, jobs)):
        metrics = score(r["forecasts"], q)
        run_id = book.trial(j, r, metrics, None, {"stage": "2-models", "step": "tuning on 2017", "settings": j["label"]})
        rows.append({"step": "tuning", "model": j["model"], "settings": j["label"], **metrics, "run_id": run_id, "params": j["params"]})
    chosen = {}
    for m, settings in cfg["models"].items():
        trials = [r for r in rows if r["model"] == m]
        chosen[m] = best = min(trials, key=lambda r: r["pinball"])
        for r in trials:
            r["outcome"] = "chosen" if r is best else "not chosen"
            book.close(r["run_id"], {"outcome": r["outcome"]})
        edge = at_edge(best["params"], settings["grid"])
        best["at_edge"] = ",".join(edge)
        reason = f"{best['settings']} has the lowest pinball of 12 settings on 2017, {best['pinball']:.4f}; the highest is {max(r['pinball'] for r in trials):.4f}." + (f" At the end of its range: {', '.join(edge)}." if edge else "")
        table = pd.DataFrame(trials).drop(columns="params").sort_values("pinball")
        key = hashlib.sha256(("tuning" + m + "".join(sorted(r["run_id"] for r in trials))).encode()).hexdigest()
        book.decision(f"{m} · tuning decision", key, best["settings"], reason, table, {"stage": "2-models", "step": "tuning on 2017", "model": m})
        print(f"{m:20s} {reason}", flush=True)

    ma7_lookback = cfg.get("lookback_days", 365)
    finals = [job(m, model_spec(m, cfg["models"][m]["base"], columns[m], q, chosen[m]["params"]), columns[m], test, f"2018 · {chosen[m]['settings']}") for m in cfg["models"]]
    finals.append(job("ma7", average_spec(q, ma7_lookback), ["roll_mean_7"], test, "2018 · average of the last 7 days"))
    scored, scored_forecasts = [], {}
    for j, r in zip(finals, run_jobs(pool, book, finals)):
        metrics = score(r["forecasts"], q)
        run_id = book.trial(j, r, metrics, None, {"stage": "2-models", "step": "score on 2018"})
        scored_forecasts[j["model"]] = r["forecasts"]
        scored.append({"step": "score", "model": j["model"], "settings": chosen[j["model"]]["settings"] if j["model"] in chosen else "", **metrics, "run_id": run_id, "loss": daily_loss(r["forecasts"], q)})
    leader = min((r for r in scored if r["model"] != "ma7"), key=lambda r: r["pinball"])
    average = next(r for r in scored if r["model"] == "ma7")
    for r in scored:
        against = {}
        if r is not leader:
            against |= {f"leader_{k}": v for k, v in compare(r["loss"], leader["loss"], boot).items()}
        if r is not average:
            against |= {f"vs_ma7_{k}": v for k, v in compare(average["loss"], r["loss"], boot).items()}
        r["outcome"] = "starting model" if r is leader else "yardstick" if r is average else "in the pool, clearly worse than the starting model" if against["leader_gain_low"] > 0 else "in the pool, not told apart from the starting model"
        r |= against
        book.close(r["run_id"], {"outcome": r["outcome"]}, against)
    unsure = [r["model"] for r in scored if r["outcome"].endswith("not told apart from the starting model")]
    reason = f"{leader['model']} has the lowest pinball on 2018, {leader['pinball']:.4f}. Not told apart from it: {', '.join(unsure) or 'none'}. Every model stays in the pool."
    table = pd.DataFrame(scored).drop(columns="loss").sort_values("pinball")

    # Step 1 verification on 2018 (protocol section 1.4): compare selected predictors vs initial 2 predictors on 2018.
    initial_cols = list(tune["initial"])
    scored_by_model = {r["model"]: r for r in scored}
    init_jobs = [
        job(m, model_spec(m, cfg["models"][m]["base"], initial_cols, q, chosen[m]["params"]), initial_cols, test, f"2018 · initial · {chosen[m]['settings']}")
        for m in cfg["models"] if columns[m] != initial_cols
    ]
    init_results = {j["model"]: (j, r) for j, r in zip(init_jobs, run_jobs(pool, book, init_jobs))} if init_jobs else {}
    feat_check_rows = []
    for m in cfg["models"]:
        sel_row = scored_by_model[m]
        if m in init_results:
            j_init, r_init = init_results[m]
            m_init = score(r_init["forecasts"], q)
            loss_init = daily_loss(r_init["forecasts"], q)
            against = compare(loss_init, sel_row["loss"], boot)
            init_run_id = book.trial(j_init, r_init, m_init, against, {"stage": "2-models", "step": "feature check on 2018", "outcome": "verifies step 1, decides nothing"})
            outcome = "helped on 2018" if against["gain_low"] > 0 else "worse on 2018" if against["gain_high"] < 0 else "not told apart on 2018"
        else:
            m_init, init_run_id, outcome = score(scored_forecasts[m], q), sel_row["run_id"], "same as initial"
            against = {k: 0.0 for k in ("gain", "gain_pct", "gain_low", "gain_high", "gain_low_block7", "gain_high_block7", "gain_low_block28", "gain_high_block28")}
        feat_check_rows.append({
            "model": m, "added_groups": ",".join(added_map[m]), "n_columns": len(columns[m]), "settings": chosen[m]["settings"],
            "initial_pinball": m_init["pinball"], "selected_pinball": sel_row["pinball"],
            "initial_bias": m_init["bias"], "selected_bias": sel_row["bias"],
            **against, "outcome": outcome, "initial_run_id": init_run_id, "selected_run_id": sel_row["run_id"],
        })

    selected = {"stage": "models", **({"study_version": cfg["study_version"]} if "study_version" in cfg else {}),
                "tuned_on": [tune["start"], tune["end"]], "scored_on": [test["start"], test["end"]],
                **{k: book.identity[k] for k in ("commit", "data_dvc_md5")},
                "starting_model": leader["model"], "pool": {m: {"columns": columns[m], "params": chosen[m]["params"]} for m in cfg["models"]}}
    text = yaml.safe_dump(selected, sort_keys=False)
    OUT.mkdir(parents=True, exist_ok=True)
    pd.concat([pd.DataFrame(rows).drop(columns="params"), table]).to_csv(OUT / "2_model_trials.csv", index=False, float_format="%.6f")
    pd.DataFrame(feat_check_rows).to_csv(OUT / "2_feature_check_2018.csv", index=False, float_format="%.6f")
    if "roll_sum_7" in frame.columns:
        high_demand(frame, scored_forecasts, q).to_csv(OUT / "2_high_demand_2018.csv", index=False, float_format="%.6f")
    (OUT / "2_selected_models.yaml").write_text(text, encoding="utf-8")
    key = hashlib.sha256(("models-final" + "".join(sorted(table["run_id"]))).encode()).hexdigest()
    book.decision("starting model and pool", key, leader["model"], reason, table, {"stage": "2-models", "step": "score on 2018"}, {"selected_models.yaml": text})
    print(reason, flush=True)
    return selected


def high_demand(frame: pd.DataFrame, forecasts: dict[str, pd.DataFrame], quantiles) -> pd.DataFrame:
    """Errors on days whose last seven days add up to more than anything seen before the evaluation year, and on the others."""
    rows = []
    for model, f in forecasts.items():
        before, week = frame.loc[frame.index < f.index[0]], frame["roll_sum_7"].reindex(f.index)
        high, loss, error = week > before["roll_sum_7"].max(), daily_loss(f, quantiles), f[quantiles[1]] - f["y_true"]
        rows.append({"model": model, "days": len(f), "high_days": int(high.sum()), "mean_demand_training": before["y"].mean(), "mean_demand_2018": f["y_true"].mean(),
                     "highest_forecast": f[quantiles[1]].max(), "bias_high": error[high].mean(), "bias_other": error[~high].mean(), "pinball_high": loss[high].mean(), "pinball_other": loss[~high].mean()})
    return pd.DataFrame(rows)


def stage_checks(pool, book: Book, cfg: dict, frame: pd.DataFrame) -> dict:
    """Checks added after stages 1 and 2 were seen (see "Thay đổi" in the protocol). They explain results and change no decision."""
    q, tune, test, boot = cfg["quantiles"], cfg["predictors"], cfg["score"], cfg["bootstrap"]
    pool_models = yaml.safe_load((OUT / "2_selected_models.yaml").read_text(encoding="utf-8"))["pool"]

    def job(check, model, spec, cols, period, variant):
        return {"name": f"{model} · {check} · {variant}", "model": model, "columns": cols, "spec": spec, "frame": frame.loc[: period["end"]], "start": period["start"],
                "end": period["end"], "refit_days": cfg["development_refit_days"], "check": check, "variant": variant}

    jobs = []
    # 1. The residual models take their range from the last 365 errors; the others learn theirs from all history.
    for m, v in pool_models.items():
        base = cfg["models"][m]["base"]
        jobs.append(job("range history", m, model_spec(m, base, v["columns"], q, v["params"]), v["columns"], test, "as locked"))
        if base.get("lookback_days") is not None:
            jobs.append(job("range history", m, model_spec(m, {**base, "lookback_days": ALL_HISTORY}, v["columns"], q, v["params"]), v["columns"], test, "all history"))
    jobs += [job("range history", "ma7", average_spec(q), ["roll_mean_7"], test, "as locked"),
             job("range history", "ma7", average_spec(q, ALL_HISTORY), ["roll_mean_7"], test, "all history")]
    # 2. Predictors were judged before tuning. Judge them again, one at a time, with the tuned settings.
    for m, v in pool_models.items():
        for unit, extra in {"initial": [], **tune["candidates"]}.items():
            cols = [*tune["initial"], *extra]
            jobs.append(job("tuned predictors", m, model_spec(m, cfg["models"][m]["base"], cols, q, v["params"]), cols, tune, unit))

    results = run_jobs(pool, book, jobs)
    loss = {(j["check"], j["model"], j["variant"]): daily_loss(r["forecasts"], q) for j, r in zip(jobs, results)}
    rows = []
    for j, r in zip(jobs, results):
        check, m, variant = j["check"], j["model"], j["variant"]
        # positive = this trial is better than the reference
        reference = {"range history": "as locked", "tuned predictors": "initial"}[check]
        against = {} if variant == reference else compare(loss[check, m, reference], loss[check, m, variant], boot)
        if check == "range history" and m != "ma7" and (variant == "all history" or cfg["models"][m]["base"].get("lookback_days") is None):
            # like with like: every range learned from all history
            against |= {f"vs_ma7_{k}": x for k, x in compare(loss[check, "ma7", "all history"], loss[check, m, variant], boot).items()}
            if m != "ridge":
                against |= {f"vs_ridge_{k}": x for k, x in compare(loss[check, "ridge", "all history"], loss[check, m, variant], boot).items()}
        metrics = score(r["forecasts"], q)
        run_id = book.trial(j, r, metrics, against, {"stage": "checks", "check": check, "variant": variant, "outcome": "explains a result, decides nothing"})
        rows.append({"check": check, "model": m, "variant": variant, **metrics, "run_id": run_id, **against})
    table = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT / "checks_after_stage_2.csv", index=False, float_format="%.6f")
    locked = {j["model"]: r["forecasts"] for j, r in zip(jobs, results) if j["check"] == "range history" and j["variant"] == "as locked"}
    high_demand(frame, locked, q).to_csv(OUT / "checks_high_demand_2018.csv", index=False, float_format="%.6f")
    tried = table[(table["check"] == "tuned predictors") & (table["variant"] != "initial")]
    helpful = [f"{m} + {v}" for m, v, low in zip(tried["model"], tried["variant"], tried["gain_low"]) if low > 0]
    return {"trials": len(table), "candidates tried with tuned settings": len(tried), "interval above zero": helpful}


def stage_cadence(pool, book: Book, cfg: dict, frame: pd.DataFrame) -> dict:
    """Compare retraining cadences on 2018 for the starting model (decision) and the rest of the pool (reference)."""
    q, period, boot = cfg["quantiles"], cfg["score"], cfg["bootstrap"]
    windows = [int(w) for w in cfg["windows"]]
    model_doc = yaml.safe_load((OUT / "2_selected_models.yaml").read_text(encoding="utf-8"))
    check_model_stage(model_doc, book.identity, cfg)
    starting_model, pool_models = model_doc["starting_model"], model_doc["pool"]

    ordered_models = [starting_model, *(m for m in cfg["models"] if m != starting_model)]
    jobs = []
    # Schedule by window first so the slowest 1-day refit jobs start immediately across workers.
    for window in windows:
        refit_days = effective_refit_days(window, period["start"], period["end"])
        cadence_label = "no_retrain" if window == 0 else f"{window}d"
        for m in ordered_models:
            info = pool_models[m]
            cols, params = info["columns"], info["params"]
            settings_label = ", ".join(f"{k}={v}" for k, v in params.items())
            spec = model_spec(m, cfg["models"][m]["base"], cols, q, params)
            role = "starting_model" if m == starting_model else "reference"
            jobs.append({
                "name": f"{m} · {'no retrain' if window == 0 else f'every {window}d'}",
                "model": m, "role": role, "window": window, "cadence_days": window, "cadence_label": cadence_label,
                "columns": cols, "settings": settings_label, "spec": spec,
                "frame": frame.loc[: period["end"]], "start": period["start"], "end": period["end"], "refit_days": refit_days,
            })

    records, future_to_job = {}, {}
    for j in jobs:
        j["key"] = trial_key(j, book.identity)
        cached = book.find(j["key"])
        if cached is not None:
            metrics = score(cached["forecasts"], q)
            fits = cached["fits"] if cached.get("fits") is not None else len(pd.date_range(j["start"], j["end"], freq=pd.Timedelta(days=j["refit_days"])))
            if j["window"] == 0 and fits != 1:
                raise ValueError(f"Expected 1 fit for no-retrain trial {j['name']}, got {fits}")
            records[(j["model"], j["window"])] = {
                "role": j["role"], "model": j["model"], "window": j["window"], "cadence_label": j["cadence_label"],
                "refit_days": j["refit_days"], "fits": int(fits), "fit_seconds": float(cached["seconds"] or 0.0),
                "settings": j["settings"], **metrics, "run_id": cached["run_id"], "loss": daily_loss(cached["forecasts"], q),
            }
            print(f"  [cached] {j['model']:20s} {j['cadence_label']:>10s}  fits={fits:>3d}  pinball={metrics['pinball']:.4f}", flush=True)
        else:
            future_to_job[pool.submit(fit_trial, j)] = j

    for fut in as_completed(future_to_job):
        j = future_to_job[fut]
        r = fut.result()
        fits = len(r["folds"])
        if j["window"] == 0 and fits != 1:
            raise ValueError(f"Expected 1 fit for no-retrain trial {j['name']}, got {fits}")
        metrics = score(r["forecasts"], q)
        run_id = book.trial(j, r, metrics, None, {
            "stage": "3-cadence", "role": j["role"], "cadence_days": str(j["window"]),
            "cadence_label": j["cadence_label"], "retrain": "no" if j["window"] == 0 else "yes",
        })
        records[(j["model"], j["window"])] = {
            "role": j["role"], "model": j["model"], "window": j["window"], "cadence_label": j["cadence_label"],
            "refit_days": j["refit_days"], "fits": int(fits), "fit_seconds": float(r["seconds"]),
            "settings": j["settings"], **metrics, "run_id": run_id, "loss": daily_loss(r["forecasts"], q),
        }
        print(f"  [fitted] {j['model']:20s} {j['cadence_label']:>10s}  fits={fits:>3d}  pinball={metrics['pinball']:.4f}  ({r['seconds']:.1f}s)", flush=True)

    all_rows, summaries = [], {}
    for m in ordered_models:
        m_rows = [records[(m, w)] for w in windows]
        retrain_rows = [r for r in m_rows if r["window"] > 0]
        no_retrain = next((r for r in m_rows if r["window"] == 0), None)
        best_pre = min(retrain_rows, key=lambda r: (r["pinball"], -r["window"]))
        comparisons = {}
        for r in m_rows:
            against = {}
            if r is not best_pre:
                against |= {f"best_{k}": v for k, v in compare(r["loss"], best_pre["loss"], boot).items()}
            if no_retrain is not None and r is not no_retrain:
                against |= {f"vs_no_retrain_{k}": v for k, v in compare(no_retrain["loss"], r["loss"], boot).items()}
            r |= against
            comparisons[r["window"]] = against

        best_m, chosen_m = choose_cadence(m_rows)
        for r in m_rows:
            r["outcome"] = cadence_outcome(r, best_m, chosen_m, m == starting_model)
            book.close(r["run_id"], {"outcome": r["outcome"]}, comparisons[r["window"]])
            all_rows.append(r)

        beats_no_retrain = bool(no_retrain is not None and chosen_m.get("vs_no_retrain_gain_low", float("-inf")) > 0)
        summaries[m] = {
            "best_cadence_days": int(best_m["window"]),
            "coarsest_indistinguishable_days": int(chosen_m["window"]),
            "best_pinball": float(best_m["pinball"]),
            "chosen_pinball": float(chosen_m["pinball"]),
            "chosen_fits": int(chosen_m["fits"]),
            "chosen_fit_seconds": float(chosen_m["fit_seconds"]),
            **({"no_retrain_pinball": float(no_retrain["pinball"])} if no_retrain is not None else {}),
            "beats_no_retrain": beats_no_retrain,
            **{k: float(chosen_m[k]) for k in chosen_m if k.startswith("vs_no_retrain_")},
        }

    start_summary = summaries[starting_model]
    chosen_row = records[(starting_model, start_summary["coarsest_indistinguishable_days"])]
    best_row = records[(starting_model, start_summary["best_cadence_days"])]
    no_retrain_row = records.get((starting_model, 0))
    reason = cadence_reason(starting_model, chosen_row, best_row, no_retrain_row, max(windows))

    table = pd.DataFrame([{k: v for k, v in r.items() if k != "loss"} for r in all_rows])
    selected = {
        "stage": "cadence",
        **({"study_version": cfg["study_version"]} if "study_version" in cfg else {}),
        "evaluated_on": [period["start"], period["end"]],
        **{k: book.identity[k] for k in ("commit", "data_dvc_md5")},
        "starting_model": starting_model,
        "windows": windows,
        "best_cadence_days": start_summary["best_cadence_days"],
        "chosen_cadence_days": start_summary["coarsest_indistinguishable_days"],
        "beats_no_retrain": start_summary["beats_no_retrain"],
        "starting_model_summary": start_summary,
        "reference_models": {m: summaries[m] for m in ordered_models if m != starting_model},
    }
    text = yaml.safe_dump(selected, sort_keys=False)
    OUT.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT / "3_cadence_trials.csv", index=False, float_format="%.6f")
    (OUT / "3_selected_cadence.yaml").write_text(text, encoding="utf-8")
    key = hashlib.sha256(json.dumps(["cadence-final", starting_model, windows, boot, reason, sorted(table["run_id"])], sort_keys=True).encode()).hexdigest()
    book.decision("cadence decision", key, str(selected["chosen_cadence_days"]), reason, table, {"stage": "3-cadence", "model": starting_model}, {"selected_cadence.yaml": text})
    print(reason, flush=True)
    return selected


STAGES = {
    "predictors": ("1-predictors", stage_predictors),
    "models": ("2-models", stage_models),
    "cadence": ("3-cadence", stage_cadence),
    "checks": ("checks", stage_checks),
}


# How the names of the experiments ended until 27/12/2026, after `experiment_prefix` of the settings.
OLD_ENDINGS = {"predictors": "1-predictors", "models": "2-models", "cadence": "3-cadence", "thresholds": "4-thresholds"}


def experiment_name(client, cfg: dict, stage: str) -> str:
    """The plain name of the experiment of a stage. A store that still has it under the old name goes on with that one:
    its finished trials are found by their data, code and settings, not by the name."""
    old = f"{cfg.get('experiment_prefix', 'thesis')}-{OLD_ENDINGS.get(stage, stage)}"
    here = [n for n in (stage, old) if (e := client.get_experiment_by_name(n)) and e.lifecycle_stage == "active"]
    if len(here) == 2:
        raise SystemExit(f"MLflow has both {stage} and {old}, so it is not known which one holds the finished trials. Rename or delete the wrong one")
    if here == [old]:
        print(f"This MLflow still has the old name {old}, which is used now. tools/organize_mlflow.py renames it to {stage}", flush=True)
    return here[0] if here else stage


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", choices=STAGES, required=True)
    ap.add_argument("--tracking-uri", required=True)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    commit, cfg = clean_commit(), yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    identity = {"commit": commit, **data_version(), "code_sha256": code_version(), "settings_sha256": file_hash(CONFIG), "holidays_sha256": file_hash(HOLIDAYS),
                "features": {**cfg["features"], "holidays": file_hash(HOLIDAYS)}}
    frame, (_, stage) = load_frame(cfg), STAGES[args.stage]
    book = Book(args.tracking_uri, experiment_name(connect(args.tracking_uri), cfg, args.stage), identity, cfg, frame)
    began = time.perf_counter()
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        print(json.dumps(stage(pool, book, cfg, frame), indent=1, ensure_ascii=False))
    print(f"done in {time.perf_counter() - began:.0f} s")


if __name__ == "__main__":
    main()
