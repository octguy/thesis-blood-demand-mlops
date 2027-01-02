"""Exploratory: why does refitting help one series more than another? All seven models, two ways of stating the target.

    python tools/compare_refit_gain.py CSV --out refit_gain.csv

Refit every 90 days against the kept copy, pinball after the 56-day calibration, as in probe_retraining.py. The functions take
any causal daily frame, so a private series can be tested where it is kept; this command reads the public file only.
`weekday_change`: did the weekday profile change between the first training period and the year? Demand is divided by its own
90-day level and centred within 28-day blocks; whole blocks change period in the permutations.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import run_robustness_study as t
from probe_retraining import probe

WAYS = ("level", "direct")


def without_level(spec):
    """Learn demand itself from raw lags, instead of the distance to the 90-day level."""
    if "model" in spec:
        return t.direct(spec)
    return {**{k: v for k, v in spec.items() if k != "target_anchor"}, "columns": [c.removeprefix("dev_") for c in spec["columns"]]}


def one(job):
    way, model, frame, gaps, spec, start, end, cadence = job
    got = probe(frame, gaps, without_level(spec) if way == "direct" else spec, start, end, cadence=cadence)
    return way, model, got.xs("served", axis=1, level=1)[["fixed", "gain"]]


def all_models(frame, gaps, specs, start, end, cadence=90, workers=3):
    """Daily pinball of the kept copy and the gain of refitting: columns way, model, term."""
    jobs = [(w, m, frame, gaps, s, start, end, cadence) for w in WAYS for m, s in specs.items()]
    with ProcessPoolExecutor(workers) as pool:
        return pd.concat({(w, m): d for w, m, d in pool.map(one, jobs)}, axis=1)


def mean_of_models(daily, way, term):
    return daily[way].xs(term, axis=1, level=1).mean(axis=1)


def relative(gain, kept, block, boot, seed):
    """Draws of the gain as a share of the pinball of the kept copy. Both are resampled on the same days."""
    return t.resampled(gain, block, boot["draws"], seed) / t.resampled(kept, block, boot["draws"], seed)


def weekday_change(frame, gaps, start, end, draws=10_000, seed=42, block=28):
    ratio = (frame["y"] / frame["level_90"]).mask(frame.index.isin(gaps)).loc[:end]
    start = pd.Timestamp(start)
    number = (ratio.index - start).days // block  # a block never holds days of both periods
    centred = ratio - ratio.groupby(number).transform("mean")
    table = pd.DataFrame({"v": centred.to_numpy(), "b": number, "d": ratio.index.day_of_week}).dropna()
    sums = table.pivot_table(index="b", columns="d", values="v", aggfunc="sum", fill_value=0).to_numpy()
    counts = table.pivot_table(index="b", columns="d", values="v", aggfunc="count", fill_value=0).to_numpy()
    later = np.sort(table["b"].unique()) >= 0

    def distance(chosen):
        a, b = (sums[c].sum(0) / counts[c].sum(0) for c in (chosen, ~chosen))
        return float(np.sqrt(np.mean((a - b) ** 2)))

    seen, rng = distance(later), np.random.default_rng(seed)
    null = np.array([distance(rng.permutation(later)) for _ in range(draws)])
    return seen, float((1 + (null >= seen).sum()) / (draws + 1))


def public(path, workers=3):
    identity = t.read(t.OUT / "T5/result.yaml")
    if t.study.file_hash(path) != identity["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    plan, cfg, rules = map(t.read, (t.nightly.CONFIG, t.study.CONFIG, t.nightly.THRESHOLDS))
    parts, change = [], {}
    for year in plan["years"]:
        s = t.nightly.resolve(year, plan, cfg, rules, identity)
        s["source"]["path"] = str(path)
        frame, gaps = t.nightly.make_frame(s)
        parts.append(all_models(frame, gaps, s["specs"], s["start"], s["end"], workers=workers))
        change[year] = weekday_change(frame, gaps, s["start"], s["end"])
    return pd.concat(parts), change, rules["bootstrap"]


def table(daily, boot):
    rows = []
    for way in WAYS:
        for model in daily[way].columns.get_level_values(0).unique():
            rows.append({"way": way, "model": model, **t.compare(daily[way, model, "gain"], boot, boot["draws"])})
        rows.append({"way": way, "model": "mean of 7", **t.compare(mean_of_models(daily, way, "gain"), boot, boot["draws"])})
    contrast = mean_of_models(daily, "direct", "gain") - mean_of_models(daily, "level", "gain")
    rows.append({"way": "direct minus level", "model": "mean of 7", **t.compare(contrast, boot, boot["draws"])})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    daily, change, boot = public(a.csv)
    ref = pd.read_csv(t.OUT / "T3/daily_losses.csv", index_col="date", parse_dates=True)
    for model in daily["level"].columns.get_level_values(0).unique():
        np.testing.assert_allclose(daily["level", model, "gain"], ref[f"S2__{model}"] - ref[f"B__{model}"], atol=1e-8, rtol=0)
    table(daily, boot).to_csv(a.out, index=False, float_format="%.6f")
    pd.DataFrame([{"year": y, "distance": d, "p": p} for y, (d, p) in change.items()]).to_csv(a.out.with_name("weekday_change.csv"), index=False, float_format="%.6f")
