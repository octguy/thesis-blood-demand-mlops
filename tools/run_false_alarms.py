"""How often does the life cycle act although nothing has changed? (docs/dac-ta-vong-doi.md, acceptance item 9)

    PYTHONPATH=src:tools python tools/run_false_alarms.py CSV --years 24 --out reports/thesis_study/config_driven/false_alarms.csv

Each simulated year has a steady level, a steady weekly pattern and nothing else: the days are whole weeks drawn at random, with
replacement, from what is left of the platelet demand of 2016 and 2017 (Zenodo 14651033) after the 90-day average and the mean of each
weekday are taken out, without the weeks around a holiday. So the size of the errors and how alike neighbouring days are stay real, and no
change can last. The system runs two years of history and then 365 nights at level C, all three horizons, with the numbers of
configs/public/ops_zenodo_auto2019.yaml, without weather. 2018 and 2019 are not read.
What it counts per year: actions by signal, comparisons by cause, trials, and models replaced: each of these was needless."""

from __future__ import annotations

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse
import json
import logging
import tempfile
import warnings
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from run_levels import CONFIG, MEMORY, ROOT, read

LEVEL, FIRST, BEGINS, NIGHTS = 65.0, pd.Timestamp("2016-01-04"), pd.Timestamp("2018-01-01"), 365


def weeks(csv: Path) -> tuple[np.ndarray, np.ndarray]:
    """(mean of each weekday around the level, whole weeks of what is left), from 2016 and 2017 only."""
    from bloodcast import sources

    y = sources.load({"name": "zenodo_platelet", "path": str(csv), "start_date": "2016-01-01", "nrows": 731}).demand.query("series == 'platelet_total'").set_index("date")["y"]
    left = (y - y.shift(1).rolling(90, min_periods=28).mean()).dropna()
    near = pd.Series(False, left.index)
    for h in read(ROOT / "configs/holidays_cn.yaml")["holidays"]:
        near |= (left.index >= pd.Timestamp(h["start"]) - pd.Timedelta(days=7)) & (left.index <= pd.Timestamp(h["end"]) + pd.Timedelta(days=7))
    calm = left[~near]
    weekday = calm.groupby(calm.index.day_of_week).mean().to_numpy()
    rest = (left - weekday[left.index.day_of_week]).to_numpy()
    first = int(np.argmax(left.index.day_of_week == 0))
    whole = [rest[k:k + 7] for k in range(first, len(rest) - 6, 7) if not near.iloc[k:k + 7].any()]
    whole = np.array(whole)
    return weekday - weekday.mean(), whole - whole.mean()


def year(job) -> dict:
    seed, weekday, whole, memory = job
    warnings.filterwarnings("ignore")
    logging.disable(logging.WARNING)
    import mlflow

    from bloodcast.ops.daily import bootstrap, load_context, run_day

    mlflow.utils.environment._infer_requirements = lambda *a, **k: ["mlflow"]  # listing the packages of each version takes seconds and changes nothing here
    rng, days = np.random.default_rng(seed), pd.date_range(FIRST, BEGINS + pd.Timedelta(days=NIGHTS - 1))
    noise = whole[rng.integers(0, len(whole), len(days) // 7 + 1)].ravel()[: len(days)]
    y = np.maximum(np.round(LEVEL + weekday[days.day_of_week] + noise), LEVEL // 4).astype(int)  # never so low that a person is asked about it
    with tempfile.TemporaryDirectory(prefix="false-alarms-") as tmp:
        home, ops = Path(tmp), read(CONFIG)
        pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "total": y}).to_csv(home / "data.csv", index=False)
        if memory:
            ops["policy"]["training_window"] = MEMORY[memory]
        pipeline = read(ROOT / ops["pipeline_config"])
        pipeline["source"] = {"name": "public_totals", "path": str(home / "data.csv"), "column": "total", "start_date": str(FIRST.date()), "published_at": "https://doi.org/10.5281/zenodo.14651033"}
        pipeline["features"] |= {"exogenous": [], "holidays_file": str(ROOT / pipeline["features"]["holidays_file"])}
        for spec in ops["policy"]["models"].values():
            spec["columns"] = [c for c in spec["columns"] if not c.startswith("exog_")]
        for key in ("source_nrows", "daily_feed", "tracing"):
            ops.pop(key)
        ops |= {"target_series": "total", "simulation": {"start": str(BEGINS.date()), "end": str(days[-1].date())}, "store_dir": tmp, "output_dir": tmp, "mlflow_tracking_uri": f"sqlite:///{home}/m.db", "pipeline_config": str(home / "pipe.yaml")}
        ops["initial_validation"] |= {"start": str((BEGINS - pd.Timedelta(days=112)).date()), "end": str((BEGINS - pd.Timedelta(days=1)).date())}
        for name, content in (("pipe.yaml", pipeline), ("ops.yaml", ops)):
            (home / name).write_text(yaml.safe_dump(content, sort_keys=False))
        mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
        mlflow.create_experiment(ops["experiment"], artifact_location=str(home / "artifacts"))
        ctx = load_context(str(home / "ops.yaml"))
        ctx.defer_outcomes, ctx.data_version = True, {"dvc_md5": "d" * 32, "size": 1, "sha256": "s", "file": "f"}
        bootstrap(ctx, BEGINS)
        for T in pd.date_range(BEGINS, periods=NIGHTS):
            run_day(ctx, T)
        seen, state = Counter(), ctx.store.get_state()
        for r in ctx.store.query("SELECT event, details FROM model_events"):
            d = json.loads(r["details"])
            if r["event"] in ("signal", "comparison"):
                seen.update(f"signal {s if s in ('upper_misses', 'error_rise') else 'depends'}" for s in {x if x in ("upper_misses", "error_rise") else "depends" for x in d["signals"]} if r["event"] == "signal" or d["opened_by"] == "cannot_judge")
            if r["event"] == "comparison":
                seen[f"comparison {d['opened_by']}"] += 1
            elif r["event"] == "train" and d["reason"].startswith(("alert", "change")) and d.get("role") == "champion":
                seen["update used after a signal"] += 1
            elif r["event"] in ("proposal", "reject", "life_cycle_failed") or (r["event"] == "promote" and "challenger_pinball" in d):
                seen[r["event"]] += 1
        for name, lane in state["horizons_in_use"].items():
            seen.update(f"{name} {d['event']}" for d in lane["decisions"] if d["event"] in ("comparison", "promote", "reject", "life_cycle_failed"))
        if memory:  # how often the version in use learned from another memory than the one before it
            had = [json.loads(r["details"]) for r in ctx.store.query("SELECT t.details FROM model_events t JOIN (SELECT DISTINCT model_version, MIN(target_date) AS since FROM forecasts WHERE role = 'champion' GROUP BY model_version) f "
                                                                     "ON f.model_version = t.model_version WHERE t.event = 'train' ORDER BY f.since")]
            seen["memory changed"] = sum(a["learns_from"] != b["learns_from"] for a, b in zip(had, had[1:]))
            for name, lane in state["horizons_in_use"].items():
                seen[f"{name} memory changed"] = sum(a["learns_from"] != b["learns_from"] for a, b in zip(lane["log"], lane["log"][1:]))
        looks = [x for x in state["life"]["looks"]]
        covered = ctx.store.query("SELECT AVG(served_covered) AS c FROM monitoring")[0]["c"]
        ctx.store.close()
    return {"seed": seed, "starting_model": state["starting_models"]["day"]["model"], "coverage": covered, "looks": len(looks), **seen}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--years", type=int, default=24)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--memory", choices=[*MEMORY], help="as in run_levels.py prepare")
    a = ap.parse_args()
    weekday, whole = weeks(a.csv)
    with ProcessPoolExecutor(a.workers, max_tasks_per_child=1) as ex:
        rows = list(ex.map(year, [(seed, weekday, whole, a.memory) for seed in range(a.years)]))
    table = pd.DataFrame(rows).fillna(0)
    counts = table.drop(columns=["starting_model", "coverage", "looks"]).set_index("seed").astype(int)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    table[["seed", "starting_model", "coverage"]].merge(counts[sorted(counts)], on="seed").to_csv(a.out, index=False, float_format="%.4f")
    print(pd.DataFrame({"per year": counts.mean(), "share of years with any": (counts > 0).mean()}).round(2).sort_index().to_string())


if __name__ == "__main__":
    main()
