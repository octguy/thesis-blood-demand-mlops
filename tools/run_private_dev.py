"""Dev from scratch on a private source: choose predictors, tune every model, then the starting model and the cadence.

    python tools/run_private_dev.py --config configs/hospital_rbc_production.yaml

The stages, the candidate predictors, the models with their 12 settings each and every rule are those of the public study
(configs/public/thesis_study.yaml, tools/run_thesis_study.py); no choice made on the public data is used. `dev` in the
configuration names the periods: before `choose_from` the models only learn, up to `score_from` predictors and settings
are chosen, and up to `end` the tuned models are scored. All of it lies before the first day of operation, and no later
row is read. The alert, the shadow and the refit gate need more history than that and stay as locked.

Written to <output>/dev: trials.csv (every trial, also those that lost), selected.yaml (what tools/run_private_policy.py
takes) and mlflow.db (one run per trial).
"""

from __future__ import annotations

import argparse
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import run_thesis_study as study  # first: it sets the thread limits and the path to src

import pandas as pd
import yaml

from bloodcast import privacy
from bloodcast.ops import daily, received
from bloodcast.pipeline import _file_sha256, _resolve_config


def day_before(day) -> str:
    return str((pd.Timestamp(day) - pd.Timedelta(days=1)).date())


def load_frame(private: dict, cfg: dict) -> pd.DataFrame:
    """The features of every day up to the end of Dev, from the rows up to that day."""
    dev, first_later = private["dev"], pd.Timestamp(private["dev"]["end"]) + pd.Timedelta(days=1)
    if not pd.Timestamp(dev["choose_from"]) < pd.Timestamp(dev["score_from"]) <= pd.Timestamp(dev["end"]) < pd.Timestamp(private["start"]):
        raise SystemExit("Dev must be choose_from < score_from <= end, and end before the first day of operation")
    data = received.read(private["source"], received.file_until(private["source"], {}, first_later))
    features = _resolve_config({"features": {**cfg["features"], "holidays_file": private["holidays_file"]}})["features"]
    _, unknown, frame = daily._demand_frame(data, private["target_series"], features)
    if unknown or frame.index[-1] != first_later:
        raise SystemExit("Dev needs a number for every day of its period")
    return frame[frame.index < first_later]


class Trials:
    """Fits the trials of one stage side by side and keeps every one of them."""

    def __init__(self, pool, frame: pd.DataFrame, quantiles: list, client=None, experiment=None):
        self.pool, self.frame, self.quantiles, self.client, self.experiment, self.rows = pool, frame, quantiles, client, experiment, []

    def __call__(self, stage: str, wanted: list[tuple[str, str, dict, list]], start: str, end: str, refit_days: int | None = None) -> list[pd.Series]:
        """wanted: (model, label, spec, columns), or with refit days of its own as a fifth value. Returns the daily losses."""
        jobs = [{"frame": self.frame.loc[:end], "spec": w[2], "start": start, "end": end, "refit_days": w[4] if len(w) > 4 else refit_days} for w in wanted]
        losses = []
        for (model, label, spec, columns, *_), job, done in zip(wanted, jobs, list(self.pool.map(study.fit_trial, jobs))):
            metrics = study.score(done["forecasts"], self.quantiles)
            self.rows.append({"stage": stage, "model": model, "trial": label, **metrics, "fits": len(done["folds"]), "from": start, "to": end, "columns": " ".join(columns)})
            losses.append(study.daily_loss(done["forecasts"], self.quantiles))
            if self.client:
                run = self.client.create_run(self.experiment, run_name=f"{stage} · {model} · {label}", tags={"stage": stage, "model": model})
                for k, v in {"columns": ",".join(columns), "from": start, "to": end, "refit_days": job["refit_days"], **{f"hp_{k}": v for k, v in (spec.get("model", spec).get("params") or {}).items()}}.items():
                    self.client.log_param(run.info.run_id, k, v)
                for k, v in metrics.items():
                    self.client.log_metric(run.info.run_id, k, v)
                self.client.set_terminated(run.info.run_id)
        return losses


def choose_predictors(run: Trials, cfg: dict, start: str, end: str) -> dict[str, list[str]]:
    """Forward selection per model, as stage 1 of the public study: add the group that lowers the loss most, stop when none does."""
    rules, q = cfg["predictors"], cfg["quantiles"]
    columns_of = lambda groups: [*rules["initial"], *(c for g in groups for c in rules["candidates"][g])]  # noqa: E731
    trial = lambda m, groups: (m, " + ".join(["initial", *groups]), study.model_spec(m, cfg["models"][m]["base"], columns_of(groups), q), columns_of(groups))  # noqa: E731
    chosen = {m: [] for m in cfg["models"]}
    current = dict(zip(chosen, run("1 predictors", [trial(m, []) for m in chosen], start, end, cfg["development_refit_days"])))
    active = list(chosen)
    while active:
        tried = [(m, g) for m in active for g in rules["candidates"] if g not in chosen[m]]
        losses = dict(zip(tried, run("1 predictors", [trial(m, [*chosen[m], g]) for m, g in tried], start, end, cfg["development_refit_days"])))
        for m in list(active):
            rows = [{"candidate": g, **study.compare(current[m], loss, cfg["bootstrap"])} for (model, g), loss in losses.items() if model == m]
            if winner := study.best_candidate(rows, rules["selection_rule"]):
                chosen[m].append(winner)
                current[m] = losses[m, winner]
            if not winner or len(chosen[m]) == len(rules["candidates"]):
                active.remove(m)
                print(f"{m:20s} {' + '.join(chosen[m]) or 'nothing added'}", flush=True)
    return {m: columns_of(groups) for m, groups in chosen.items()}


def tune(run: Trials, cfg: dict, columns: dict, start: str, end: str) -> dict[str, dict]:
    """The setting with the lowest loss among the 12 of each model, as stage 2 of the public study."""
    wanted = [(m, params) for m, v in cfg["models"].items() for params in study.settings_grid(v["grid"])]
    losses = run("2 tuning", [(m, ", ".join(f"{k}={v}" for k, v in p.items()), study.model_spec(m, cfg["models"][m]["base"], columns[m], cfg["quantiles"], p), columns[m]) for m, p in wanted],
                 start, end, cfg["development_refit_days"])
    best = {}
    for (m, params), loss in zip(wanted, losses):
        if m not in best or loss.mean() < best[m][0]:
            best[m] = (loss.mean(), params)
    return {m: params for m, (_, params) in best.items()}


def choose(run: Trials, cfg: dict, private: dict) -> dict:
    dev, q = private["dev"], cfg["quantiles"]
    middle, first, last = str(dev["choose_from"]), str(dev["score_from"]), str(dev["end"])
    columns = choose_predictors(run, cfg, middle, day_before(first))
    params = tune(run, cfg, columns, middle, day_before(first))
    specs = {m: study.model_spec(m, cfg["models"][m]["base"], columns[m], q, params[m]) for m in cfg["models"]}
    finals = [*((m, "tuned", spec, columns[m]) for m, spec in specs.items()), ("ma7", "average of the last 7 days", study.average_spec(q, cfg["lookback_days"]), ["roll_mean_7"])]
    losses = dict(zip([f[0] for f in finals], run("3 models", finals, first, last, cfg["development_refit_days"])))
    start = min(specs, key=lambda m: losses[m].mean())
    against = {m: study.compare(losses[m], losses[start], cfg["bootstrap"]) for m in losses if m != start}
    for row in run.rows:
        if row["stage"] == "3 models" and row["model"] in against:
            row |= {f"start_{k}": v for k, v in against[row["model"]].items() if k in ("gain", "gain_low", "gain_high")}
    # The cadence: the least frequent one that is not clearly worse than the best, as stage 3 of the public study.
    windows = cfg["windows"]
    by_window = run("4 cadence", [(start, f"every {w} days" if w else "never again", specs[start], columns[start], study.effective_refit_days(w, first, last)) for w in windows], first, last)
    best = min((w for w in windows if w), key=lambda w: (by_window[windows.index(w)].mean(), -w))
    same = [w for w in windows if w and (w == best or study.compare(by_window[windows.index(w)], by_window[windows.index(best)], cfg["bootstrap"])["gain_low"] <= 0)]
    return {"starting_model": start, "not_told_apart": [m for m, v in against.items() if m != "ma7" and v["gain_low"] <= 0], "cadence_days": max(same), "lowest_loss_cadence_days": best,
            "at_the_edge_of_the_range": {m: edge for m in specs if (edge := study.at_edge(params[m], cfg["models"][m]["grid"]))},
            "pool": {m: {"columns": columns[m], "params": params[m]} for m in specs}}


def main() -> None:
    import mlflow

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    private, cfg = (yaml.safe_load(p.read_text(encoding="utf-8")) for p in (args.config, study.CONFIG))
    out = Path(private["output"]).resolve() / "dev"
    privacy.check_output_dir(out, private["source"], str(args.config))
    if (out / "selected.yaml").exists():
        raise SystemExit(f"{out} is finished. Dev is run once: choose another output for another one")
    commit, frame = study.clean_commit(), load_frame(private, cfg)
    out.mkdir(parents=True, exist_ok=True)
    client = mlflow.MlflowClient(f"sqlite:///{out / 'mlflow.db'}")
    experiment = client.get_experiment_by_name("dev")
    experiment = experiment.experiment_id if experiment else client.create_experiment("dev", artifact_location=(out / "artifacts").as_uri())
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        run = Trials(pool, frame, cfg["quantiles"], client, experiment)
        found = choose(run, cfg, private)
    pd.DataFrame(run.rows).to_csv(out / "trials.csv", index=False)
    text = {"commit": commit, "table_sha256": _file_sha256(private["source"]["path"]), "series": private["target_series"], "dev": {k: str(v) for k, v in private["dev"].items()}, "trials": len(run.rows), **found}
    (out / "selected.yaml").write_text(yaml.safe_dump(text, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(pd.DataFrame([r for r in run.rows if r["stage"] in ("3 models", "4 cadence")])[["stage", "model", "trial", "pinball", "mae", "coverage_80"]].to_string(index=False))
    print(yaml.safe_dump({k: v for k, v in found.items() if k != "pool"}, sort_keys=False))


if __name__ == "__main__":
    main()
