"""Did each automatic decision help? Part 3.4 of docs/dac-ta-vong-doi.md: what was chosen against what was given up, on the days that followed.

    PYTHONPATH=src:tools python tools/judge_decisions.py FOLDER... --out FILE.csv

FOLDER: runs of tools/run_levels.py at level B or C. For every decision about the forecast of tomorrow both versions stay as they are and forecast
the next 28 days with a real number; the loss is that of their own interval. An update that was refused is made again as it would have been.
Only read: nothing is written into a run. This looks at days that came later, so it says how the decisions turned out and never enters one."""

from __future__ import annotations

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse
import json
import logging
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

AFTER, LEAST = 28, 14
KINDS = {"update used": "new", "update refused": "old", "model replaced": "new", "model kept": "old"}  # what was chosen


def outcome(kind: str, new: np.ndarray, old: np.ndarray) -> dict:
    """`new`, `old`: the loss of each on the days that followed. Positive: what was chosen did better."""
    a, b = float(np.mean(new)), float(np.mean(old))
    chosen, other = (a, b) if KINDS[kind] == "new" else (b, a)
    return {"kind": kind, "days": len(new), "loss_chosen": chosen, "loss_given_up": other, "better_percent": 100 * (1 - chosen / other), "chosen_was_better": chosen < other}


def judged(folder: Path) -> list[dict]:
    logging.disable(logging.WARNING)
    from bloodcast.models import finetuned, make_model
    from bloodcast.ops import policies
    from bloodcast.ops.daily import _train, load_context, model_spec
    from bloodcast.ops.lifecycle import loss

    ctx = load_context(str(folder / "ops.yaml"), sync_aliases=False)
    try:
        real = ctx.frame["y"][~ctx.frame.index.isin(list(ctx.imputed))].dropna()
        real = real[: ctx.ops["simulation"]["end"]]
        rows = [{**json.loads(r["details"]), "event": r["event"], "version": r["model_version"], "date": r["date"]} for r in ctx.store.query("SELECT * FROM model_events ORDER BY rowid")]
        specs = ctx.ops["policy"]["models"]

        def after(model, T):
            days = real.index[real.index >= T][:AFTER]
            return loss(real[days], model.predict(ctx.frame.loc[days]), ctx.quantiles)

        out = []
        for e in rows:
            T = pd.Timestamp(e["date"])
            if len(real.index[real.index >= T][:AFTER]) < LEAST:
                continue
            if e["event"] == "train" and e.get("role") == "champion" and e.get("replaced"):
                kind, new, old = "update used", ctx.registry.model(e["version"]), ctx.registry.model(e["replaced"])
            elif e["event"] == "update_refused":
                old, spec, since = ctx.registry.model(e["version"]), specs[e["model"]], policies._as_of(ctx, e["version"])
                known, trees = _train(ctx, T), policies.trees(ctx.ops, e["model"])
                kind, new = "update refused", (finetuned(old, known[known.index >= since], trees) if trees else None) or make_model(model_spec(ctx, spec)).fit(known)
            elif e["event"] in ("promote", "reject") and "challenger_pinball" in e:
                kind, new, old = "model replaced" if e["event"] == "promote" else "model kept", ctx.registry.model(e["version"]), ctx.registry.model(e["active_version"])
            else:
                continue
            reason = str(e.get("reason", ""))
            out.append({"run": folder.name, "date": e["date"], "model": e["model"], "asked_by": "calendar" if reason == "calendar" else "signal", **outcome(kind, after(new, T), after(old, T))})
        return out
    finally:
        ctx.store.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    with ProcessPoolExecutor(2, mp_context=get_context("spawn"), max_tasks_per_child=1) as ex:  # MLflow keeps the registry of the first run it opened
        table = pd.DataFrame([row for rows in ex.map(judged, [f.resolve() for f in a.folder]) for row in rows])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(a.out, index=False, float_format="%.6f")
    print(table.groupby(["run", "kind", "asked_by"]).agg(decisions=("days", "size"), chosen_was_better=("chosen_was_better", "sum"), mean_better_percent=("better_percent", "mean")).round(2).to_string())


if __name__ == "__main__":
    main()
