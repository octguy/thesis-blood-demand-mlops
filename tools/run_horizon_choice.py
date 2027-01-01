"""Which model of the pool for the next 7 and 30 days, and how many trees an update adds to each model of trees.

    PYTHONPATH=src:tools python tools/run_horizon_choice.py CSV --out reports/thesis_study/config_driven

Written before the first run:
- Trees: 5, 10, 20 or 50 more at each 90-day update, for each model of trees, next-day forecasts of 2017, lowest raw pinball.
  One number for all of them, the lowest mean over the three, because the configuration names a rule for the kind and not for a model.
- Models for 7 and 30 days: every model of the pool with its settings for the next day, on the mean demand per day of the period.
  Updates every 90 days by the rule for the kind (linear: fitted again; trees: more trees). An interval moved by the last 365
  finished periods (first run: 56, which covered too few 30-day totals of 2017 and 2018; changed on those years). The lowest pinball of 2017 and 2018 together is chosen; 2019 is only reported.
- A period is known when it is over: a fit at T uses periods that end before T.
"""

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import run_robustness_study as t
import yaml

from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.evaluate import pinball_daily
from bloodcast.models import TREE_KINDS, finetuned, make_model, quantile_model_spec
from bloodcast.ops import calibration

Q, DAY, STEP, TREES, DAYS, YEARS, WARM, ERRORS = [0.1, 0.5, 0.9], pd.Timedelta(days=1), 90, (5, 10, 20, 50), (7, 30), (2017, 2018, 2019), 112, 365


def table(frame, gaps, days):
    real = frame["y"].mask(frame.index.isin(gaps))
    return frame.assign(y=real.rolling(days).sum().shift(1 - days) / days)


def year_of(rows, spec, days, year, trees):
    """Pinball, error and coverage of the totals of the periods that begin in `year`, as the nightly pipeline makes them."""
    first, last = pd.Timestamp(f"{year}-01-01"), min(pd.Timestamp(f"{year}-12-31"), rows["y"].last_valid_index())
    model = since = None
    parts = []
    for begin, end in ((first - WARM * DAY, first - DAY), (first, last)):
        for origin in pd.date_range(begin, end, freq=STEP * DAY):
            known = rows[rows.index <= origin - days * DAY].dropna(subset=["y"])
            new = known[known.index > since - days * DAY] if since is not None else known[:0]
            restart = origin == first or model is None  # operation begins with a new fit, as in the nightly loop
            more = finetuned(model, new, trees) if trees and not restart and len(new) else None
            model, since = more or make_model(spec).fit(known), origin
            block = rows.loc[origin:min(origin + (STEP - 1) * DAY, end)]
            parts.append(pd.DataFrame(model.predict(block), index=block.index, columns=Q))
    raw, y = pd.concat(parts), rows["y"]
    scores = np.maximum(raw[0.1] - y.reindex(raw.index), y.reindex(raw.index) - raw[0.9])
    shown = []
    for day in raw.loc[first:last].index:
        over = scores.loc[:day - days * DAY].dropna().tail(ERRORS)
        low, high = calibration.serve(*raw.loc[day], calibration.conformal_q(list(over), 0.2))
        shown.append([low, raw.at[day, 0.5], high])
    shown = pd.DataFrame(shown, index=raw.loc[first:last].index, columns=Q)
    good = y.reindex(shown.index).notna()
    f, y = shown[good] * days, y.reindex(shown.index)[good] * days
    return pd.DataFrame({"pinball": pinball_daily(y, f, Q), "abs_error": (f[0.5] - y).abs(), "inside": ((f[0.1] <= y) & (y <= f[0.9])).astype(float), "total": y})


def job(args):
    what, name, spec, frame, gaps, *rest = args
    if what == "trees":
        trees, = rest
        f = rolling_origin_quantiles(frame, spec, "2017-01-01", STEP, "2017-12-31", gaps, finetune=trees)
        good = ~f.index.isin(gaps)
        return {"model": name, "trees_added": trees or 0, "pinball": float(np.mean(pinball_daily(f["y_true"][good], f[Q][good], Q)))}
    days, year, trees = rest
    return name, days, year, year_of(table(frame, gaps, days), spec, days, year, trees)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    identity = t.read(t.OUT / "T5/result.yaml")
    if t.study.file_hash(a.csv) != identity["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    plan, cfg, rules = map(t.read, (t.nightly.CONFIG, t.study.CONFIG, t.nightly.THRESHOLDS))
    s = t.nightly.resolve(2019, plan, cfg, rules, identity)
    s["source"]["path"] = str(a.csv)
    frame, gaps = t.nightly.make_frame(s)
    models = yaml.safe_load(Path("configs/public/ops_zenodo_prod2019.yaml").read_text(encoding="utf-8"))["policy"]["models"]
    specs, trees = {n: quantile_model_spec(m, Q) for n, m in models.items()}, [n for n, m in models.items() if m["kind"] in TREE_KINDS]
    a.out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.workers) as pool:
        tried = pd.DataFrame(pool.map(job, [("trees", n, specs[n], frame.loc[:"2017-12-31"], gaps, k) for n in trees for k in (None, *TREES)]))
        tried.to_csv(a.out / "trees_2017.csv", index=False, float_format="%.6f")
        mean = tried[tried.trees_added > 0].groupby("trees_added").pinball.mean()
        chosen = int(mean.idxmin())
        print(tried.pivot(index="model", columns="trees_added", values="pinball").round(4), "\nchosen:", chosen, flush=True)
        got = list(pool.map(job, [("total", n, specs[n], frame, gaps, d, year, chosen if n in trees else None) for d in DAYS for n in models for year in YEARS]))
    rows = [{"days": d, "model": n, "year": year, "periods": len(f), **f.mean().to_dict()} for n, d, year, f in got]
    out = pd.DataFrame(rows)
    before = out[out.year < 2019].assign(sum=lambda x: x.pinball * x.periods).groupby(["days", "model"])[["sum", "periods"]].sum()
    score = before["sum"] / before["periods"]
    best = {d: score[d].idxmin() for d in DAYS}
    out["chosen_on_2017_2018"] = [best[r.days] == r.model for r in out.itertuples()]
    out.to_csv(a.out / "horizon_choice.csv", index=False, float_format="%.6f")
    for d in DAYS:
        print(d, "days, chosen", best[d], "\n", out[out.days == d].pivot(index="model", columns="year", values=["pinball", "abs_error", "inside"]).round(3).loc[score[d].sort_values().index].to_string(), flush=True)


if __name__ == "__main__":
    main()
