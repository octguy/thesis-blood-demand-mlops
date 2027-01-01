"""Exploratory matched refits. CLI accepts only the public T5 source and prints aggregate CSV."""

import argparse
import sys
from itertools import combinations, permutations
from pathlib import Path

import numpy as np
import pandas as pd

from bloodcast import policy
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.evaluate import pinball_daily

Q = [0.1, 0.5, 0.9]
PARTS = ("shift", "conditional", "spread")


def matched(frame, gaps, spec, start, end, cadence):
    """Freeze the first fit of this period. Compare every later fit on the same initial training panel."""
    fixed, shifts = [], []

    def capture(model, fold, origin, train, test, preds):
        nonlocal initial, panel, baseline
        if fold == 0:
            initial, panel = model, train
            baseline = initial.predict(panel)[:, 1]
        fixed.append(initial.predict(test))
        shift = (model.predict(panel)[:, 1] - baseline).mean()
        shifts.append(np.full(len(test), shift))

    initial = panel = baseline = None
    refit = rolling_origin_quantiles(frame, spec, start, cadence, end, gaps, capture=capture)
    return np.vstack(fixed), refit[Q].to_numpy(), np.concatenate(shifts)


def decompose(fixed, refit, shift, score):
    """Score all eight hybrids and average marginal gains over all six orders (Shapley)."""
    delta = refit - fixed
    median = delta[:, [1]]
    effects = {"shift": shift[:, None], "conditional": median - shift[:, None], "spread": delta - median}
    losses = {}
    for size in range(4):
        for subset in combinations(PARTS, size):
            hybrid = fixed + sum(effects[name] for name in subset)
            losses[frozenset(subset)] = score(np.maximum(0, hybrid) if size < 3 else refit)

    before, after = losses[frozenset()], losses[frozenset(PARTS)]
    parts = {name: 0 for name in PARTS}
    for order in permutations(PARTS):
        active = frozenset()
        for name in order:
            extra = active | {name}
            parts[name] += (losses[active] - losses[extra]) / 6
            active = extra
    np.testing.assert_allclose(sum(parts.values()), before - after, atol=1e-10, rtol=0)
    return {"fixed": before, "refit": after, "gain": before - after, **parts}


def probe(frame, gaps, spec, start, end, *, cadence=90, warmup=112, window=56):
    """In-memory daily losses. Supply causal daily features, filled y and dates without observed labels."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    first = start - pd.Timedelta(days=warmup)
    dates = pd.date_range(first, end)
    gaps = pd.DatetimeIndex(gaps)
    if spec["quantiles"] != Q or frame.empty or not frame.index.equals(pd.date_range(frame.index.min(), frame.index.max())):
        raise ValueError("Expected a continuous daily frame and quantiles 0.1, 0.5, 0.9")
    y = frame.loc[:end, "y"]
    if not np.isfinite(y).all() or (y < 0).any() or window <= 0:
        raise ValueError("Expected filled, nonnegative demand and a positive calibration window")
    y = y.mask(y.index.isin(gaps)).loc[dates]
    if y[y.index < start].count() < window:
        raise ValueError("Too few observed warm-up days")
    days = y.loc[start:].dropna().index

    def score(preds):
        if not np.isfinite(preds).all() or (np.diff(preds, axis=1) < -1e-10).any():
            raise ValueError("Invalid quantile forecast")
        raw = pd.DataFrame(preds, index=dates, columns=Q)
        served = policy.served_quantiles(raw, y, window)
        return pd.DataFrame({key: pinball_daily(y.loc[days], f.loc[days], Q)
                             for key, f in (("raw", raw), ("served", served))}, index=days)

    warm = matched(frame, gaps, spec, first, start - pd.Timedelta(days=1), cadence)
    test = matched(frame, gaps, spec, start, end, cadence)
    fixed, refit, shift = (np.concatenate(pair) for pair in zip(warm, test, strict=True))
    result = pd.concat(decompose(fixed, refit, shift, score), axis=1)
    if result.empty or not np.isfinite(result).all(axis=None):
        raise ValueError("Missing or non-finite scores")
    return result


def variants(spec):
    from run_robustness_study import direct

    raw = direct(spec)
    return {"direct": raw, "lags_only": {**raw, "model": spec["model"]},
            "target_only": {**raw, "target_anchor": spec["target_anchor"]}, "level": spec}


def public_replay(path):
    import run_robustness_study as t

    identity = t.read(t.OUT / "T5/result.yaml")
    if t.study.file_hash(path) != identity["data_sha256"]:
        raise ValueError("Expected the original public Zenodo CSV used by T5")
    plan, cfg, rules = map(t.read, (t.nightly.CONFIG, t.study.CONFIG, t.nightly.THRESHOLDS))
    models = t.read(t.CONFIG)["direct_models"]
    runs = []
    for year in plan["years"]:
        s = t.nightly.resolve(year, plan, cfg, rules, identity)
        s["source"]["path"] = str(path)
        frame, gaps = t.nightly.make_frame(s)
        if not gaps.equals(pd.DatetimeIndex(s["calendar"]["missing_dates"])):
            raise ValueError("Unexpected source gaps")
        runs.append(pd.concat({
            (variant, model): probe(frame, gaps, spec, s["start"], s["end"], cadence=s["cadence_days"],
                                    warmup=s["warm_up_days"], window=s["calibration_days"])
            for model in models for variant, spec in variants(s["specs"][model]).items()
        }, axis=1))
    daily = pd.concat(runs)
    for stage, mapping in (("T5", {"fixed": "fixed", "refit": "refit"}), ("T3", {"fixed": "S2", "refit": "B"})):
        ref = pd.read_csv(t.OUT / stage / "daily_losses.csv", index_col="date", parse_dates=True)
        if not ref.index.equals(daily.index):
            raise ValueError(f"Unpaired dates for {stage}")
        replay = {}
        for model in models:
            for fit, label in mapping.items():
                if stage == "T5":
                    for variant in ("direct", "level"):
                        replay[f"{variant}_{label}__{model}"] = daily[variant, model, fit, "raw"]
                else:
                    replay[f"{label}__{model}"] = daily["level", model, fit, "served"]
        error = (pd.DataFrame(replay) - ref[list(replay)]).abs().to_numpy()
        np.testing.assert_allclose(error, 0, atol=s["agreement_tolerance"], rtol=0, equal_nan=False)
        print(f"{stage}: {error.size} daily losses, max error {error.max():.3g}", file=sys.stderr)
    return daily, rules["bootstrap"]


def summarize(daily, boot):
    import run_robustness_study as t

    daily.columns.names = ["variant", "model", "term", "score"]
    if daily.isna().any(axis=None):
        raise ValueError("Unpaired losses")
    mean = daily.T.groupby(level=["variant", "term", "score"]).mean().T
    rows = []
    for year, data in [*daily.groupby(daily.index.year), ("pooled", daily)]:
        for (variant, model, term, score), value in data.mean().items():
            rows.append([year, model, score, variant, term, len(data), value])
    points = pd.DataFrame(rows, columns=["year", "model", "score", "variant", "term", "days", "estimate"])
    pooled = []
    for score in ("raw", "served"):
        gains = mean.xs(("gain", score), axis=1, level=("term", "score"))
        for name, a, b in (("direct-level", "direct", "level"), ("direct-target", "direct", "target_only"),
                           ("direct-lags", "direct", "lags_only"), ("target-level", "target_only", "level"),
                           ("lags-level", "lags_only", "level")):
            mean[name, "contrast", score] = gains[a] - gains[b]
        mean["interaction", "contrast", score] = mean["lags-level", "contrast", score] - mean["direct-target", "contrast", score]
        for part in PARTS:
            mean["direct-level", part, score] = mean["direct", part, score] - mean["level", part, score]
    for (variant, term, score), values in mean.items():
        row = {"year": "pooled", "model": "mean", "score": score, "variant": variant, "term": term,
               "days": len(values), "estimate": values.mean()}
        if term not in ("fixed", "refit"):
            for block in (boot["block_days"], *boot["sensitivity_block_days"]):
                samples = t.resampled(values, block, boot["draws"], boot["seed"])
                row[f"low_{block}"], row[f"high_{block}"] = np.quantile(samples, t.study.interval_ends(boot))
        pooled.append(row)
    return pd.concat([points, pd.DataFrame(pooled)], ignore_index=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    summarize(*public_replay(parser.parse_args().csv)).to_csv(sys.stdout, index=False, float_format="%.10f")
