"""When did the level of weekly platelet demand change? PELT, as fixed in docs/phan-tich-bo-sung-2018.md.

    .venv/bin/python notebooks/11_change_points.py --tracking-uri URI --out reports/zenodo_change_points
    .venv/bin/python notebooks/11_change_points.py --tracking-uri URI --out DIR --bundle BUNDLE_2019

The penalty is chosen once, on 2016-2017, and written to `penalty.json`. With `--bundle`, 2019 is added using that same
penalty, and only from a sealed bundle whose verification is COMPLETE. The result marks dates for the reader. It takes
no part in forecasts, alerts or retraining.
"""

import argparse
import json
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import yaml

from bloodcast import development, sources
from bloodcast.pipeline import _resolve_config, _series_frame, source_identity

CONFIG = "configs/public/ops_zenodo_dev2018.yaml"
PENALTY_FILE = Path("reports/zenodo_change_points/penalty.json")
SHORTEST = 4  # weeks in a segment
GRID = np.arange(1, 10.5, 0.5)
FALSE_ALARMS, SIMULATIONS, SEED = 0.05, 2000, 42
SPRING_END = pd.Timestamp("2018-05-31")


def pelt(y, penalty, shortest=SHORTEST):
    """Exact optimal partition for squared error around segment means (Killick et al. 2012): start of each new segment.

    With a minimum segment length, a start `s` beaten at time `t` can be dropped only from `t + shortest` on, because
    the better alternative, a change at `t`, is not allowed earlier than that.
    """
    y = np.asarray(y, dtype=float)
    n = len(y)
    total, squares = np.concatenate([[0], np.cumsum(y)]), np.concatenate([[0], np.cumsum(y * y)])
    best, last = np.full(n + 1, np.inf), np.zeros(n + 1, dtype=int)
    best[0] = -penalty
    starts, dropped_from = np.array([0]), {}
    for t in range(shortest, n + 1):
        starts = np.array([s for s in starts if dropped_from.get(s, n + 1) > t])
        if (new := t - shortest) and np.isfinite(best[new]):
            starts = np.append(starts, new)
        cost = best[starts] + squares[t] - squares[starts] - (total[t] - total[starts]) ** 2 / (t - starts)
        i = int(np.argmin(cost))
        best[t], last[t] = cost[i] + penalty, starts[i]
        for s in starts[cost > best[t] + 1e-9]:
            dropped_from.setdefault(int(s), t + shortest)
    changes, t = [], n
    while t := int(last[t]):
        changes.append(t)
    return changes[::-1]


def noise_variance(y):
    """From week-to-week differences, so that a change of level does not count as noise."""
    d = np.diff(y)
    return float((1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2)) ** 2)


def change_points(y, c):
    return pelt(np.asarray(y) / np.sqrt(noise_variance(y)), c * np.log(len(y)))


def choose_penalty(y, simulations=SIMULATIONS):
    """The smallest c that flags at most 5% of change-free series as long and as autocorrelated as `y`."""
    y = np.asarray(y, dtype=float)
    centred = y - y.mean()
    rho = float((centred[1:] * centred[:-1]).sum() / (centred ** 2).sum())
    rng = np.random.default_rng(SEED)
    shocks = rng.normal(size=(simulations, len(y)))
    series = np.empty_like(shocks)
    series[:, 0] = shocks[:, 0] / np.sqrt(1 - rho ** 2)
    for t in range(1, len(y)):
        series[:, t] = rho * series[:, t - 1] + shocks[:, t]
    rates = {}
    for c in map(float, GRID):
        rates[c] = float(np.mean([bool(change_points(s, c)) for s in series]))
        if rates[c] <= FALSE_ALARMS:
            break
    return c, rates


def weekly(demand, holidays):
    """Monday-to-Sunday totals of full weeks, split into ordinary weeks and weeks that touch a holiday."""
    week = demand.index - pd.to_timedelta(demand.index.dayofweek, unit="D")
    grouped = demand.groupby(week)
    totals = grouped.sum()[grouped.count() == 7]
    touched = {d - pd.Timedelta(days=d.dayofweek) for a, b in holidays for d in pd.date_range(a, b)}
    apart = totals.index.isin(list(touched))
    return totals[~apart], totals[apart]


def holiday_report(ordinary, holiday, weeks=4):
    """Each holiday week next to the mean of the four ordinary weeks before and after it."""
    return pd.DataFrame({
        "total": holiday,
        "before": [ordinary[ordinary.index < w].tail(weeks).mean() for w in holiday.index],
        "after": [ordinary[ordinary.index > w].head(weeks).mean() for w in holiday.index]}).rename_axis("week")


def segments(ordinary, c):
    """One row per stretch with a stable level."""
    edges = [0, *change_points(ordinary, c), len(ordinary)]
    return pd.DataFrame([{"first_week": ordinary.index[a].date(), "last_week": ordinary.index[b - 1].date(),
                          "weeks": b - a, "mean_weekly_demand": ordinary.iloc[a:b].mean()}
                         for a, b in zip(edges, edges[1:])])


def load(source, nrows):
    ops = yaml.safe_load(Path(CONFIG).read_text(encoding="utf-8"))
    pipe = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8")))
    pipe["source"] = {**pipe["source"], "nrows": nrows, **({"path": str(source)} if source else {})}
    demand, imputed = _series_frame(sources.load(pipe["source"]), ops["target_series"])
    holidays = yaml.safe_load(Path(pipe["features"]["holidays_file"]).read_text(encoding="utf-8"))["holidays"]
    return demand, imputed, [(h["start"], h["end"]) for h in holidays if h["name"] == "spring_festival"], ops


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tracking-uri", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--bundle", type=Path, help="sealed and verified 2019 bundle; adds 2019 with the 2018 penalty")
    args = ap.parse_args()
    source, nrows = None, 1096  # to 2018-12-31
    if args.bundle:
        if "RESULT: COMPLETE" not in (args.bundle / "verify.txt").read_text(encoding="utf-8"):
            ap.error("the bundle is not COMPLETE: 2019 is analysed only after it is sealed and verified")
        source, nrows = next((args.bundle / "data").rglob("*.csv")), 1461
    demand, imputed, holidays, ops = load(source, nrows)
    ordinary, holiday = weekly(demand, holidays)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.bundle:
        chosen = json.loads(PENALTY_FILE.read_text(encoding="utf-8"))
    else:
        c, rates = choose_penalty(ordinary[ordinary.index < "2018-01-01"].to_numpy())
        chosen = {"c": c, "false_alarm_rates": rates, "reached_5_percent": rates[c] <= FALSE_ALARMS}
        (args.out / "penalty.json").write_text(json.dumps(chosen, indent=1) + "\n", encoding="utf-8")
    c = chosen["c"]
    tables = {}
    for factor in (1.0, 0.5, 2.0):
        tables[factor] = segments(ordinary, factor * c)
    found = [pd.Timestamp(d) for d in tables[1.0].first_week[1:]]
    after_holiday = max(w for w in holiday.index if w.year == 2018) + pd.Timedelta(days=7)
    in_spring = [str(d.date()) for d in found if after_holiday <= d <= SPRING_END]
    pd.concat([t.assign(penalty_factor=f) for f, t in tables.items()]).to_csv(args.out / "segments.csv", index=False)
    holiday_report(ordinary, holiday).to_csv(args.out / "spring_festival.csv")

    year = 2019 if args.bundle else 2018
    mlflow.set_tracking_uri(args.tracking_uri)
    mlflow.set_experiment("zenodo-change-points")
    with mlflow.start_run(run_name=f"PELT to {year}", tags=development.tags()):
        mlflow.log_params({**source_identity(CONFIG, ops["pipeline_config"], data=str(source) if source else None),
                           "c": c, "shortest_segment_weeks": SHORTEST, "simulations": SIMULATIONS, "seed": SEED,
                           "weeks": len(ordinary), "imputed_days": len(imputed)})
        mlflow.log_metrics({"changes": len(found), "changes_spring_2018": len(in_spring),
                            "changes_half_penalty": len(tables[0.5]) - 1, "changes_double_penalty": len(tables[2.0]) - 1})
        mlflow.log_artifacts(str(args.out))
    print(json.dumps({**chosen, "changes": [str(d.date()) for d in found], "spring_2018": in_spring}, indent=1))
    print((args.out / "segments.csv").read_text(), (args.out / "spring_festival.csv").read_text(), sep="\n")


if __name__ == "__main__":
    main()
