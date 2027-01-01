"""Exploratory: which relation between an input and demand has changed, so that retraining has something to learn?

    python tools/run_relation_drift.py CSV --out reports/thesis_study/exploratory/updates

The first detector (ops/feature_drift.py) asks whether an input moved. Here the question is whether the errors of the copy in
use still depend on an input. If they do, that relation is out of date. Rules written before the first run:
- Every 7 days, take the errors (actual minus median, over the 90-day level) of the last 84 days, 12 whole weeks.
- For each group (weekday, recent demand, weather): R2 of the errors on that group alone. Weekday p-value: shuffle days inside
  each week. Others: shift the errors in time, all shifts of at least 7 days, which keeps their own dependence.
- Alarm: the same group at p <= 0.02 in two checks running. The smallest p of the shifts is 1/72.
- False alarms: the same rule on errors whose days are shuffled inside each week and whose weeks are shuffled in the period.
  Added after a review: "blocks kept" only moves whole 28-day blocks, so days near each other stay alike; and "any group".
- Power: from a random day on, the errors of Saturday and Sunday fall and those of Tuesday and Wednesday rise by a share of
  the level. Forecasts do not react. The day lies between day 84 and day 196, or anywhere up to the end ("any day"); demand
  itself is changed in run_changed_demand_study.py.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import run_robustness_study as t

from bloodcast.backtest import rolling_origin_quantiles

DAY, WINDOW, LIMIT, SHUFFLES, RUNS = pd.Timedelta(days=1), 84, 0.02, 499, 200
GROUPS = ("weekday", "recent demand", "weather")
SIZES = (0.1, 0.2, 0.3)


def share_explained(errors, basis):
    """R2 for every row of errors on an orthonormal basis without the mean."""
    e = errors - errors.mean(1, keepdims=True)
    total = (e**2).sum(1)
    return np.divide(((e @ basis) ** 2).sum(1), total, out=np.zeros(len(e)), where=total > 0)


def basis_of(x):
    x = x - x.mean(0)
    u, s, _ = np.linalg.svd(x, full_matrices=False)
    return u[:, s > 1e-9 * max(s.max(), 1e-12)]


def p_values(errors, inputs, rng):
    n = len(errors)
    order = np.argsort(rng.random((SHUFFLES, n // 7, 7)), axis=2) + 7 * np.arange(n // 7)[None, :, None]
    shuffled = errors[order.reshape(SHUFFLES, n)]
    shifted = np.array([np.roll(errors, k) for k in range(7, n - 6)])
    out = {}
    for group, x in inputs.items():
        null, basis = (shuffled if group == "weekday" else shifted), basis_of(x)
        seen = share_explained(errors[None], basis)[0]
        out[group] = (1 + (share_explained(null, basis) >= seen - 1e-12).sum()) / (len(null) + 1)
    return out


def inputs_of(frame, days):
    f = frame.loc[days]
    return {"weekday": np.eye(7)[days.day_of_week], "recent demand": f[["dev_lag_1", "dev_lag_2", "dev_lag_3", "dev_roll_mean_7"]].to_numpy(float),
            "weather": f[["exog_max_temp", "exog_min_temp", "exog_rainy"]].to_numpy(float)}


def watch(errors, prepared, seed=0):
    """All weekly checks of one run. errors: a daily series without gaps."""
    rng, before, rows = np.random.default_rng(seed), {}, []
    for day, days, inputs in prepared:
        p = p_values(errors.loc[days].to_numpy(), inputs, rng)
        rows.append({"check": day, **p, **{f"alarm {g}": p[g] <= LIMIT and before.get(g, 1) <= LIMIT for g in p}})
        before = p
    return pd.DataFrame(rows)


def prepare(frame, index):
    checks = pd.date_range(index[0] + WINDOW * DAY, index[-1] + DAY, freq="7D")
    return [(day, days, inputs_of(frame, days)) for day in checks for days in [pd.date_range(day - WINDOW * DAY, day - DAY)]]


def errors_of(frame, gaps, spec, start, end, step=10_000):
    """Errors of the copy in use, as a share of the level. A day without a number has no error: 0, the middle."""
    median = rolling_origin_quantiles(frame, spec, start, step, end, gaps)[0.5]
    level = frame["level_90"].loc[median.index]
    return ((frame["y"].loc[median.index] - median) / level).mask(median.index.isin(gaps)).fillna(0.0), median / level


def job(args):
    kind, size, seed, errors, prepared = args
    rng, e = np.random.default_rng(seed), errors.copy()
    n = len(e) // 7 * 7
    weeks = e.to_numpy()[:n].reshape(-1, 7)
    if kind == "no change, blocks kept":
        whole = len(weeks) // 4 * 4
        weeks = np.concatenate([weeks[:whole].reshape(-1, 4, 7)[rng.permutation(whole // 4)].reshape(-1, 7), weeks[whole:]])
        e.iloc[:n] = weeks.ravel()
    else:
        weeks = weeks[rng.permutation(len(weeks))]
        e.iloc[:n] = np.take_along_axis(weeks, np.argsort(rng.random(weeks.shape), axis=1), axis=1).ravel()
    begin = None
    if size:
        begin = e.index[0] + int(rng.integers(WINDOW, len(e) if kind.endswith("any day") else len(e) - 2 * WINDOW)) * DAY
        push = e.index.day_of_week.map({5: -size, 6: -size, 1: size, 2: size}).to_numpy(dtype=float, na_value=0.0)
        e += np.where(e.index >= begin, push, 0.0)
    seen = watch(e, prepared, seed)
    after = seen if begin is None else seen[seen["check"] > begin]
    first = {g: after.loc[after[f"alarm {g}"], "check"].min() for g in GROUPS}
    return {"kind": kind, "size": size, **{g: pd.notna(first[g]) for g in GROUPS}, "any group": any(pd.notna(v) for v in first.values()),
            "days_to_alarm": (first["weekday"] - begin).days if begin is not None and pd.notna(first["weekday"]) else np.nan}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    identity = t.read(t.OUT / "T5/result.yaml")
    if t.study.file_hash(a.csv) != identity["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    plan, cfg, rules = map(t.read, (t.nightly.CONFIG, t.study.CONFIG, t.nightly.THRESHOLDS))
    natural, simulated = [], []
    with ProcessPoolExecutor(4) as pool:
        for year in plan["years"]:
            s = t.nightly.resolve(year, plan, cfg, rules, identity)
            s["source"]["path"] = str(a.csv)
            frame, gaps = t.nightly.make_frame(s)
            errors, _ = errors_of(frame, gaps, s["specs"][t.QR], s["start"], s["end"])
            prepared = prepare(frame, errors.index)
            natural.append(watch(errors, prepared, year).assign(year=year))
            jobs = [("no change" if not size else "weekday effect changed", size, 1000 * year + i, errors, prepared) for size in (0, *SIZES) for i in range(RUNS)]
            jobs += [("weekday effect changed, any day", 0.1, 9000 * year + i, errors, prepared) for i in range(RUNS)]
            jobs += [("no change, blocks kept", 0, 5000 * year + i, errors, prepared) for i in range(RUNS)]
            simulated += [{"year": year, **r} for r in pool.map(job, jobs, chunksize=10)]
    natural, simulated = pd.concat(natural), pd.DataFrame(simulated)
    a.out.mkdir(parents=True, exist_ok=True)
    natural.to_csv(a.out / "relation_checks.csv", index=False, float_format="%.4f")
    rates = simulated.groupby(["kind", "size"]).agg(runs=("weekday", "size"), **{g.replace(" ", "_"): (g, "mean") for g in (*GROUPS, "any group")}, median_days=("days_to_alarm", "median")).reset_index()
    rates.to_csv(a.out / "relation_power.csv", index=False, float_format="%.4f")
    print(rates.to_string())
    print(natural.groupby("year")[[f"alarm {g}" for g in GROUPS]].agg(["sum", "size"]).to_string())


if __name__ == "__main__":
    main()
