"""Locked G15 comparison. Keep forecasts outside the repository in --work."""

import argparse
import hashlib
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
from pathlib import Path

import run_gaps_b as b  # isort: split

import numpy as np
import pandas as pd
import usage_tables as usage
from gaps_e_models import GRID, SEEDS, Q, predict
from run_gaps_b import DAY, nightly, policy, rob, study

LOCK = "f87b5428d591e0850657f2c5017539b672b894c5"
COMMAND = 'nice -n 15 python tools/run_gaps_e.py --source "$SOURCE" --work "$WORK" --references "$REFS"'
OUT = study.OUT / "gaps/E"
REFS = ["B", "C", "average", "ARIMA"]


def save(name, rows):
    rob.save(OUT, name, pd.DataFrame(rows).assign(protocol_commit=LOCK, command=COMMAND))


def periods(run):
    start = pd.Timestamp(run.s["start"])
    if start.year != 2017:
        yield nightly.warm_up_start(run.s), start - DAY, 90
    yield start, pd.Timestamp(run.s["end"]), 90


def forecast(job):
    run, family, trial, seed, repeat = job
    params = GRID[family][trial]
    path = run.cache / ("repeat" if repeat else "first") / f"{run.s['year']}-{family}-{trial}-{seed}.csv"
    if not path.exists():
        parts = []
        for start, end, step in periods(run):
            for origin in pd.date_range(start, end, freq=step * DAY):
                frame = run.frame.loc[:min(end, origin + (step-1)*DAY)]
                pred, info = predict(frame, run.gaps, origin, family, params, seed)
                parts.append(pred.assign(origin=origin, **info))
        csv = pd.concat(parts).to_csv(index_label="date")
        nightly.write(path.with_suffix(".sha256"), hashlib.sha256(csv.encode()).hexdigest())
        nightly.write(path, csv)
        print(path.parent.name, path.stem, flush=True)
    if study.file_hash(path) != path.with_suffix(".sha256").read_text():
        raise ValueError(f"Corrupt forecast {path}")
    data = pd.read_csv(path, index_col="date", parse_dates=["date"])
    data = data.rename(columns={str(q): q for q in Q})
    expected = pd.date_range(next(periods(run))[0], run.s["end"])
    if not data.index.equals(expected) or not np.isfinite(data[Q]).all(axis=None):
        raise ValueError(f"Invalid dates or values in {path}")
    return data


def jobs(run, trials, repeat=False):
    for family, trial in trials:
        for seed in SEEDS if family == "LSTM" else [42]:
            yield run, family, trial, seed, repeat


def bundle(workers, run, trials, repeat=False):
    raw, fits = {}, []
    for family in GRID:
        group = [trial for trial in trials if trial[0] == family]
        tasks = list(jobs(run, group, repeat))
        for (_, family, trial, seed, _), data in zip(tasks, workers.map(forecast, tasks), strict=True):
            key = family, trial
            raw.setdefault(key, []).append(data[Q])
            fits.append(data.drop(columns=Q).drop_duplicates().assign(year=run.s["year"], family=family,
                                                                     trial=trial, seed=seed, repeat=repeat))
    return raw, pd.concat(fits, ignore_index=True)


def mean_forecast(parts):
    return pd.concat(parts).groupby(level=0).mean()


def winners(scores):
    return scores.index[scores <= scores.min() + 1e-12][0]


def tune(workers, run):
    grid = [(family, i) for family in GRID for i in range(len(GRID[family]))]
    raw, fits = bundle(workers, run, grid)
    rows = []
    for (family, trial), parts in raw.items():
        pred = mean_forecast(parts)
        params = GRID[family][trial]
        target = params[0] if family in ("LSTM", "RF") else "direct"
        rows.append({"family": family, "trial": trial, "target": target, "params": str(params),
                     "pinball": study.pinball_daily(run.frame.loc[pred.index, "y"], pred, Q).mean()})
    table = pd.DataFrame(rows)
    for flag, keys in [("retained", ["family", "target"]), ("selected", ["family"])]:
        table[flag] = table.index.isin(table.groupby(keys).pinball.apply(winners))
    if not table.loc[table.selected, "retained"].all():
        raise ValueError("Inconsistent selection")
    save("grid", table)
    return table[table.retained], fits


def references(run):
    s = run.s
    pool = run.pool(s["cadence_days"])
    frames = {name: run.replay(pool, s["starting_model"], nightly.settings(s, s["policies"][name]))[0]
              for name in ("B", "C")}
    frames["average"] = b.baseline(run, "average", run.average(90), run.frame.y)
    arima = nightly.forecast(run.cache, f"arima-{s['year']}", usage.arima_spec(s), list(periods(run)),
                             run.frame, run.gaps, usage.arima_quantiles)
    frames["ARIMA"] = b.baseline(run, "ARIMA", arima, run.frame.y)
    return frames


def check_repeat(run, name, raw, repeated, first, daily):
    other = b.baseline(run, name, repeated, run.frame.y)
    second, days = b.collect(run, "G15", name, other)
    diff = {"raw_max": np.abs(raw - repeated).to_numpy().max(),
            "served_max": np.abs(days[policy.SERVED] - daily[policy.SERVED]).to_numpy().max(),
            "loss_max": (days.pinball - daily.pinball).abs().max(),
            "metrics_max": max(abs(first[k]-second[k]) for k in rob.METRICS)}
    if first["coverage_80"] != second["coverage_80"] or not all(x <= 1e-5 for x in diff.values()):
        raise ValueError(f"Repeat mismatch for {name}: {diff}")
    return dict(year=run.s["year"], policy=name, forecasts=len(raw),
                covered=round(first["coverage_80"]*first["days"]), **diff)


def pairs(daily, names, primary):
    block = daily.dropna(subset=["pinball"]).pivot(index="date", columns="policy", values="pinball")
    for year in b.YEARS:
        loss = block.loc[str(year)]
        for name in names:
            for ref in REFS:
                main = year == 2019 and name == primary and ref == "C"
                yield "G15", f"{year}-01-01", name, ref, loss[ref]-loss[name], main


def evaluate(workers, runs, retained, fits):
    trials = list(zip(retained.family, retained.trial))
    names = {(r.family, r.trial): r.family + ("-" + r.target if r.family in ("RF", "LSTM") else "")
             for r in retained.itertuples()}
    selected = {r.family: names[r.family, r.trial] for r in retained.itertuples() if r.selected}
    scores, daily, checks, records = [], [], [], [fits]
    for run in runs:
        raw, original = bundle(workers, run, trials)
        repeat, repeated = bundle(workers, run, trials, True)
        records.extend([original, repeated])
        for name, frame in references(run).items():
            score, days = b.collect(run, "G15", name, frame)
            scores.append(score)
            daily.append(days)
        for key, name in names.items():
            outputs = [(name, mean_forecast(raw[key]), mean_forecast(repeat[key]))]
            if key[0] == "LSTM":
                outputs.extend((f"{name}-{seed}", a, c) for seed, a, c in zip(SEEDS, raw[key], repeat[key], strict=True))
            for label, pred, again in outputs:
                score, days = b.collect(run, "G15", label, b.baseline(run, label, pred, run.frame.y))
                checks.append(check_repeat(run, label, pred, again, score, days))
                scores.append(dict(score, selected=label in selected.values(), trial=key[1]))
                daily.append(days)
    save("repeat", checks)
    save("fits", pd.concat(records, ignore_index=True))
    save("scores", scores)
    table = pd.DataFrame(scores)
    seeds = table[table.policy.str.match(r"LSTM-.*-\d+$")].copy()
    seeds["ensemble"] = seeds.policy.str.rsplit("-", n=1).str[0]
    spread = seeds.groupby(["year", "ensemble"]).pinball.agg(["count", "mean", "std", "min", "max"]).reset_index()
    save("seeds", spread)
    day = pd.concat(daily, ignore_index=True)
    day.to_csv(runs[0].cache.parent / "daily.csv.gz", index=False)
    comparisons = pd.DataFrame(workers.map(b.comparison, [(runs[0].s["bootstrap"], p)
                               for p in pairs(day, names.values(), selected["LSTM"])]))
    main = comparisons[comparisons.main].copy()
    if len(main) != 1:
        raise ValueError("Expected one primary comparison")
    main["p_holm"] = rob.statistics.adjust(main.p)[0]
    main["verdict"] = np.select([main.identical, main.p_holm > 0.05, main.gain > 0],
                                ["identical", "inconclusive", "benefit"], default="harm")
    save("primary", main)
    save("descriptive", comparisons[~comparisons.main].drop(columns=["p", "p_circular"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["work", "source", "references"]:
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    for pkg, pin in {"torch": "2.9.1", "prophet": "1.6.0", "cmdstanpy": "1.3.2"}.items():
        if version(pkg).split("+")[0] != pin:
            raise ValueError(f"Expected {pkg}=={pin}")
    settings = b.inputs(args.source)
    key = hashlib.sha256((LOCK + study.code_version() + nightly.in_order(settings) +
                          study.file_hash(Path(__file__).with_name("gaps_e_models.py"))).encode()).hexdigest()
    cache = args.work / key
    with ProcessPoolExecutor(2) as workers:
        runs, agreement = b.verify(settings, cache, args.references, workers)
        save("agreement", agreement)
        print("Verified all ten replays", max(r["max_abs_error"] for r in agreement), flush=True)
        development = rob.Run(dict(runs[0].s, year=2017, start="2017-01-01", end="2017-12-31"),
                              runs[0].frame.loc[:"2017"], runs[0].gaps, cache)
        retained, fits = tune(workers, development)
        evaluate(workers, runs, retained, fits)


if __name__ == "__main__":
    main()
