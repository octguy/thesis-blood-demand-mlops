"""Exploratory: how much history, retrain or fine-tune, and does a short history make retraining look better?

    python tools/run_update_study.py CSV --out reports/thesis_study/exploratory/updates

Public platelets only. Rules written before the first run, after both years had been seen by earlier studies:
- One-day forecasts of 2018 and 2019. Each year starts again on 1 January after 112 warm-up days; updates every 90 days.
  Models and settings are those already in use (quantile regression and LightGBM, on the 90-day level). Nothing is tuned here,
  except the rounds of fine-tuning, which are chosen on 2017 by raw pinball.
- windows: learn again from everything, or from the last 90, 180 or 365 calendar days, against the copy of 1 January.
- finetune: LightGBM keeps its trees and adds 10, 20 or 50 rounds learnt from the labels since the last update.
- history: hide everything older than 180, 270 or 365 days before the year, then compare refitting (which grows) with not.
- Pinball after the 56-day calibration; paired 14-day block bootstrap within years; positive gain favours the first option.
"""

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import run_robustness_study as t
from probe_retraining import Q, probe

from bloodcast import policy
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.evaluate import pinball_daily
from bloodcast.models import make_model

DAY = pd.Timedelta(days=1)
MODELS, WINDOWS, ROUNDS, HISTORIES = ("quantile_regression", "lightgbm"), (90, 180, 365), (10, 20, 50), (180, 270, 365)
STEP, WARM, CAL = 90, 112, 56
seconds = []


def continued(rounds):
    """Fit once on 1 January, then only add trees learnt from the labels since the last update."""
    def make(frame, spec, first, step, last, gaps):
        import lightgbm

        first, last, observed, parts = pd.Timestamp(first), pd.Timestamp(last), ~frame.index.isin(gaps), []
        for origin in pd.date_range(first, last, freq=step * DAY):
            if origin == first:
                model = make_model(spec).fit(frame[(frame.index < origin) & observed])
            else:
                new = frame[(frame.index >= origin - step * DAY) & (frame.index < origin) & observed]
                began = time.perf_counter()
                for member in model.inner.members:
                    params = {**member.model.get_params(), "n_estimators": rounds}
                    member.model = lightgbm.LGBMRegressor(**params).fit(
                        new[member.columns], new["y"] - new[model.anchor], init_model=member.model)
                seconds.append(("finetune", origin, len(new), time.perf_counter() - began))
            days = frame.loc[origin:min(origin + (step - 1) * DAY, last)]
            parts.append(pd.DataFrame(model.predict(days), index=days.index, columns=Q))
        return pd.concat(parts)
    return make


def whole(frame, spec, first, step, last, gaps):
    return rolling_origin_quantiles(frame, spec, first, step, last, gaps)


def scores(make, frame, gaps, spec, start, end, step=STEP):
    """Daily losses of one way of updating: a warm-up and a year, each with its own calendar."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    periods = ((start - WARM * DAY, start - DAY), (start, end))
    raw = pd.concat([make(frame, spec, str(a.date()), step, str(b.date()), gaps)[Q] for a, b in periods])
    y = frame["y"].mask(frame.index.isin(gaps)).loc[raw.index]
    served, days = policy.served_quantiles(raw, y, CAL), y.loc[start:].dropna().index
    f, y = served.loc[days], y.loc[days]
    return pd.DataFrame({"pinball": pinball_daily(y, f, Q), "raw_pinball": pinball_daily(y, raw.loc[days], Q),
                         "abs_error": (f[0.5] - y).abs(), "inside": ((f[0.1] <= y) & (y <= f[0.9])).astype(float),
                         "above": (y > f[0.9]).astype(float)}, index=days)


def job(args):
    label, year, model, kind, value, frame, gaps, spec, start, end = args
    if kind == "history":
        got = probe(frame.loc[pd.Timestamp(start) - value * DAY:] if value else frame, gaps, spec, start, end)
        return label, year, model, pd.DataFrame({"pinball": got["gain", "served"]}), []
    make, step = {"full": (whole, STEP), "fixed": (whole, 10_000)}.get(kind) or (t.last_days(value) if kind == "window" else continued(value), STEP)
    seconds.clear()
    return label, year, model, scores(make, frame, gaps, spec, start, end, step), list(seconds)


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
    boot, years = rules["bootstrap"], {}
    for year in plan["years"]:
        s = t.nightly.resolve(year, plan, cfg, rules, identity)
        s["source"]["path"] = str(a.csv)
        years[year] = (*t.nightly.make_frame(s), s)
    frame, gaps, s = years[2018]
    jobs = [(f"finetune_{r}", 2017, "lightgbm", "finetune", r, frame.loc[:"2017-12-31"], gaps, s["specs"]["lightgbm"], "2017-01-01", "2017-12-31") for r in ROUNDS]
    for year, (frame, gaps, s) in years.items():
        for model in MODELS:
            base = (frame, gaps, s["specs"][model], s["start"], s["end"])
            jobs += [("fixed", year, model, "fixed", None, *base), ("full", year, model, "full", None, *base)]
            jobs += [(f"window_{w}", year, model, "window", w, *base) for w in WINDOWS]
            jobs += [(f"history_{h or 'full'}", year, model, "history", h, *base) for h in (*HISTORIES, None)]
        jobs += [(f"finetune_{r}", year, "lightgbm", "finetune", r, frame, gaps, s["specs"]["lightgbm"], s["start"], s["end"]) for r in ROUNDS]
    got, timing = {}, []
    with ProcessPoolExecutor(a.workers) as pool:
        for label, year, model, daily, took in pool.map(job, jobs):
            got[label, model, year] = daily
            timing += [(label, year, *row) for row in took]
    chosen = min(ROUNDS, key=lambda r: got[f"finetune_{r}", "lightgbm", 2017]["raw_pinball"].mean())
    ref = pd.read_csv(t.OUT / "T3/daily_losses.csv", index_col="date", parse_dates=True)
    joined = lambda label, model, column="pinball": pd.concat([got[label, model, y][column] for y in years])
    for label, code in (("fixed", "S2"), ("full", "B")):  # the same numbers as the locked study
        for model in MODELS:
            np.testing.assert_allclose(joined(label, model), ref[f"{code}__{model}"], atol=1e-8, rtol=0)
    rows = [{"option": k, "model": m, "year": y, "days": len(d), **d.mean().to_dict(), "chosen_on_2017": k == f"finetune_{chosen}"}
            for (k, m, y), d in got.items() if not k.startswith("history")]
    pairs = []

    def compare(name, versus, gain, who):
        parts = [*gain.groupby(gain.index.year), ("pooled", gain)]
        pairs.extend({"option": name, "against": versus, "model": who, "year": y, "days": len(g), **t.compare(g, boot, boot["draws"])} for y, g in parts)

    mean = lambda label: sum(joined(label, m) for m in MODELS) / len(MODELS)
    compare("full", "fixed", mean("fixed") - mean("full"), "mean of 2")
    for w in WINDOWS:
        compare("full", f"window_{w}", mean(f"window_{w}") - mean("full"), "mean of 2")
        for m in MODELS:
            compare("full", f"window_{w}", joined(f"window_{w}", m) - joined("full", m), m)
    best = f"finetune_{chosen}"
    for other in ("fixed", "full"):
        compare(best, other, joined(other, "lightgbm") - joined(best, "lightgbm"), "lightgbm")
    for h in (*HISTORIES, "full"):
        compare("refit", f"no refit, history {h}", mean(f"history_{h}"), "mean of 2")
    a.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(a.out / "scores.csv", index=False, float_format="%.6f")
    pd.DataFrame(pairs).to_csv(a.out / "comparisons.csv", index=False, float_format="%.6f")
    print("rounds chosen on 2017:", chosen)
    print(pd.DataFrame(timing, columns=["option", "year", "way", "origin", "labels", "seconds"]).groupby("option")["seconds"].median())


if __name__ == "__main__":
    main()
