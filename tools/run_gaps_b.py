"""Replay G5 and G6 of docs/giao-thuc-bo-sung-B.md. Work and model weights stay outside the repository."""

import argparse
import hashlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import run_robustness_study as rob  # isort: split

import numpy as np
import pandas as pd
from gaps_b_bolt import MODELS, stem, total
from run_robustness_study import DAY, nightly, policies, study

from bloodcast import policy

LOCK = "89bd1b04134f420d004d48c82ac248dd0298a04e"
SOURCE = "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4"
OUT = study.OUT / "gaps/B"
Q = [0.1, 0.5, 0.9]
YEARS = (2018, 2019)
SCOPE = "fd96ec79ed6c000a87ce988d5c56bc6106227431"
ADDITION = "fb56645b14ebccbed4e7fccae606b9ac967652c5"
BOLT = {"tiny": "Chronos", "small": "Chronos-Small", "base": "Chronos-Base"}
COMMAND = 'python tools/run_gaps_b.py --source "$SOURCE" --work "$WORK" --references "$REFS" --workers 5'


def save(name, table):
    table = pd.DataFrame(table).assign(protocol_commit=LOCK, scope_commit=SCOPE, command=COMMAND)
    if name in ("scores", "descriptive", "baselines"):
        labels = table["reference" if name == "descriptive" else "policy"]
        table["addition_commit"] = np.where(labels.isin([BOLT["small"], BOLT["base"]]), ADDITION, "")
    rob.save(OUT, name, table)


def inputs(source):
    study.DATA = source
    identity = study.data_version()
    if identity["data_sha256"] != SOURCE:
        raise ValueError("Expected Zenodo 14651033 as in docs/tai-lap.md")
    plan, cfg, rules = map(nightly.read, [nightly.CONFIG, study.CONFIG, nightly.THRESHOLDS])
    settings = {y: nightly.resolve(y, plan, cfg, rules, identity) for y in YEARS}
    for s in settings.values():
        nightly.check_source(s)
    return settings


def verify(settings, cache, refs, workers):
    runs = [rob.Run(s, *nightly.make_frame(s), cache) for s in settings.values()]
    list(workers.map(rob.generate, forecast_jobs(runs)))
    rows = []
    for run, folder in zip(runs, ["R2018_paid", "R2019/P"], strict=True):
        path = refs / folder / "daily_scores.csv"
        for row in rob.agreement(run, path):
            rows.append(dict(row, reference_sha256=study.file_hash(path)))
    return runs, rows


def starts(base, cache, workers):
    runs = [rob.Run(dict(base.s, start=f"2018-{month:02d}-01"), base.frame, base.gaps, cache / "starts")
            for month in range(1, 13)]
    list(workers.map(rob.generate, forecast_jobs(runs)))
    return runs


def forecast_jobs(runs):
    return [(r, m, n, "level") for r in runs for n in (0, r.s["cadence_days"])
            for m in (r.s["specs"] if n else [r.s["starting_model"]])]


def weekday(y):
    filled = y.fillna(y.shift(7))
    center = sum(filled.shift(7*i) for i in range(1, 5)) / 4
    prior = (y - center).shift().expanding()
    return pd.DataFrame({0.1: center + prior.quantile(0.1).clip(upper=0), 0.5: center,
                         0.9: center + prior.quantile(0.9).clip(lower=0)})


def ets(y, first, last, step):
    from statsmodels.tsa.statespace.exponential_smoothing import ExponentialSmoothing

    def model(values):
        return ExponentialSmoothing(values, seasonal=7, initialization_method="heuristic", concentrate_scale=False)

    parts, failures = [], []
    for t in pd.date_range(first, last, freq=step * DAY):
        past = y.loc[:t-DAY]
        train = model(past)
        params = train.start_params
        params[-1] = np.nanvar(past)
        fit = train.fit(start_params=params, maxiter=200, disp=False)
        if not fit.mle_retvals["converged"]:
            failures.append(str(t.date()))
        # Freeze variance too. Only one-step predictions from the filter, never the smoother.
        data = y.loc[:min(last, t+(step-1)*DAY)]
        pred = model(data).filter(fit.params).get_prediction(start=t)
        interval = pred.conf_int(alpha=0.2)
        parts.append(pd.DataFrame({0.1: interval.iloc[:, 0], 0.5: pred.predicted_mean, 0.9: interval.iloc[:, 1]}))
    return pd.concat(parts), failures


def baseline(r, name, raw, y):
    s = r.s
    dates = pd.date_range(nightly.warm_up_start(s), s["end"])
    values = np.sort(raw.loc[dates, Q].to_numpy(dtype=float), axis=1).clip(min=0)
    if not np.isfinite(values).all():
        raise ValueError(f"Invalid {name} forecasts")
    forecasts = {name: pd.DataFrame(values, index=dates, columns=Q)}
    rules = nightly.settings(s, s["policies"]["B"])
    return policy.replay(forecasts, y.fillna(y.shift(7)).loc[dates], name, rules, s["start"], r.gaps)[0]


def benchmarks(r, y, bolts):
    s = r.s
    start = pd.Timestamp(s["start"])
    warm, w = ets(y, nightly.warm_up_start(s), start - DAY, s["cadence_days"])
    live, l = ets(y, start, pd.Timestamp(s["end"]), s["cadence_days"])
    raw = {"weekday": weekday(y), "ETS": pd.concat([warm, live]), **bolts}
    return {m: baseline(r, m, f, y) for m, f in raw.items()}, w + l


def read_bolt(work, size):
    bolt = pd.read_csv(work / f"{stem(size)}.csv", index_col="date", parse_dates=["date"])
    if not bolt.pop("revision").eq(MODELS[size]["revision"]).all() or not bolt.index.equals(pd.date_range("2017-09-11", "2019-12-31")):
        raise ValueError("Wrong Chronos revision or forecast dates")
    bolt.columns = bolt.columns.astype(float)
    return bolt


def collect(run, gap, name, frame):
    year = run.s["year"]
    expected = pd.date_range(f"{year}-01-01", f"{year}-12-31").difference(run.gaps)
    scored = frame.loc[str(year)].dropna(subset=["y_true"]).copy()
    if not scored.index.equals(expected) or not np.isfinite(scored[nightly.SHOWN]).all(axis=None):
        raise ValueError(f"Incomplete results for {run.s['start']} {name}")
    np.testing.assert_array_equal(scored.y_true, run.frame.loc[expected, "y"])
    scored["pinball"] = study.pinball_daily(scored.y_true, scored[policy.SERVED], Q)
    switches = frame.model.ne(frame.model.shift()) & (frame.index != frame.index[0])
    meta = {"gap": gap, "start": run.s["start"], "year": year, "policy": name}
    scores = dict(**meta, days=len(scored), **rob.metrics(scored.rename(columns=dict(zip(policy.SERVED, Q))), Q),
                  prior_switches=int(switches[switches.index.year < year].sum()),
                  switches=int(switches[switches.index.year == year].sum()))
    daily = frame.assign(**meta, pinball=scored.pinball).rename_axis("date").reset_index()
    return scores, daily


def evaluate(monthly, runs, work, base_timed_out):
    y = total(study.DATA)
    bolts = {label: read_bolt(work, size) for size, label in BOLT.items() if size != "base" or not base_timed_out}
    scores, daily, baseline_info = [], [], []
    for gap, group in [("G5", monthly), ("G6", runs)]:
        for run in group:
            s = run.s
            model = s["starting_model"]
            fixed = run.pool(0, [model])
            scheduled = run.pool(s["cadence_days"])
            frames = {}
            for name, kind in s["policies"].items():
                if gap == "G6" and name not in ("B", "C"):
                    continue
                pool = fixed if kind in policies.FIXED else scheduled
                frames[name], _ = run.replay(pool, model, nightly.settings(s, kind))
            if gap == "G6":
                extra, failed = benchmarks(run, y, bolts)
                frames.update(extra)
                baseline_info.append({"year": s["year"], "policy": "ETS", "ets_nonconverged": len(failed),
                                      "dates": " ".join(failed)})
                for size, label in BOLT.items():
                    baseline_info.append({
                        "year": s["year"], "policy": label, "revision": MODELS[size]["revision"],
                        "weights_sha256": MODELS[size]["model.safetensors"],
                        "status": "complete" if label in bolts else "CPU timeout 600s, unscored",
                        "forecast_sha256": study.file_hash(work / f"{stem(size)}.csv") if label in bolts else "",
                        "bolt_command": f'timeout 600 python tools/gaps_b_bolt.py --source "$SOURCE" --work "$WORK" --size {size}',
                    })
            for name, frame in frames.items():
                row, days = collect(run, gap, name, frame)
                scores.append(row)
                daily.append(days)
    raw = pd.concat(daily, ignore_index=True)
    raw.to_csv(work / "daily.csv.gz", index=False, compression="gzip")
    save("scores", scores)
    save("baselines", baseline_info)
    return raw


def pairs(raw):
    loss = raw.dropna(subset=["pinball"]).pivot(index="date", columns=["gap", "start", "policy"], values="pinball")
    months = [f"2018-{m:02d}-01" for m in range(1, 13)]
    starts = loss["G5"].loc["2019"]
    for month in months:
        block = starts[month]
        yield "G5", month, "C", "B", block.B - block.C, False
        if month != months[0]:
            for name in block:
                yield "G5", month, name, name + "_Jan", starts[months[0]][name] - block[name], False
    c = starts.xs("C", axis=1, level="policy")
    other = c[months[1:]].mean(axis=1, skipna=False)
    yield "G5", "2018-02..12", "C_mean", "C_Jan", c[months[0]] - other, True
    for year in YEARS:
        start = f"{year}-01-01"
        block = loss["G6"][start].loc[str(year)]
        refs = ["weekday", "ETS", BOLT["tiny"], BOLT["small"]]
        if BOLT["base"] in block:
            refs.append(BOLT["base"])
        for name in ["B", "C"]:
            for ref in refs:
                main = year == 2019 and name == "C" and ref == "Chronos"
                yield "G6", start, name, ref, block[ref] - block[name], main


def comparison(job):
    boot, (gap, start, name, ref, gain, main) = job
    result = rob.compare(gain, boot, 50000 if main else None)
    result.pop("conclusion")
    return dict(gap=gap, start=start, year=gain.index.year[0], candidate=name, reference=ref,
                days=len(gain), identical=bool((gain == 0).all()), main=main, **result)


def results(rows):
    main = pd.DataFrame([r for r in rows if r["main"]])
    if list(main.gap) != ["G5", "G6"]:
        raise ValueError("Expected both primary comparisons")
    main["p_holm"] = rob.statistics.adjust(main.p)[0]
    main["verdict"] = np.select([main.identical, main.p_holm > 0.05, main.gain > 0],
                                ["identical", "inconclusive", "benefit"], default="harm")
    save("primary", main)
    save("descriptive", [r for r in rows if not r["main"]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--references", required=True, type=Path)
    parser.add_argument("--source", type=Path, default=study.DATA)
    parser.add_argument("--workers", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--base-timed-out", action="store_true",
                        help="Record the 600-second CPU timeout instead of scoring Base.")
    args = parser.parse_args()
    if args.base_timed_out:
        if (args.work / "bolt-base.csv").exists():
            parser.error("A Base forecast file exists. Check it before declaring a timeout.")
        global COMMAND
        COMMAND += " --base-timed-out"
    settings = inputs(args.source)
    key = hashlib.sha256((LOCK + study.code_version() + nightly.in_order(settings)).encode()).hexdigest()
    cache = args.work / key
    with ProcessPoolExecutor(args.workers) as workers:
        runs, agreement = verify(settings, cache, args.references, workers)
        print("Verified all ten replays", max(r["max_abs_error"] for r in agreement), flush=True)
        if args.verify_only:
            return
        monthly = starts(runs[-1], cache, workers)
        save("agreement", agreement)
        raw = evaluate(monthly, runs, args.work, args.base_timed_out)
        print("Finished forecasts", flush=True)
        results(list(workers.map(comparison, [(settings[2019]["bootstrap"], pair) for pair in pairs(raw)])))


if __name__ == "__main__":
    main()
