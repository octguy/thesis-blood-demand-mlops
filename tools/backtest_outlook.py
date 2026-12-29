"""Exploratory replay of the public 2019 staff forecasts in a new local store."""

import argparse
import os
from pathlib import Path

import pandas as pd
import yaml

from bloodcast import sources
from bloodcast.ops.outlook import HORIZONS
from bloodcast.reliability import DAY


def replay(csv: Path, work: Path, *, multi_horizon=False):
    work.mkdir(parents=True, exist_ok=False)
    os.environ.update(
        BLOODCAST_STORE_URL="", BLOODCAST_STORE_DIR=str(work), BLOODCAST_DIRECT="1",
        BLOODCAST_DEVELOPMENT_MODE="1", BLOODCAST_TRACE_PUBLIC="0", OPS_MODE="demo",
        MLFLOW_TRACKING_URI=f"sqlite:///{work}/mlflow.db", MLFLOW_REGISTRY_URI=f"sqlite:///{work}/mlflow.db",
        _MLFLOW_SERVER_ARTIFACT_ROOT=str(work / "artifacts"), DVC_NO_ANALYTICS="1",
    )
    from bloodcast import flows
    from bloodcast.ops import daily, policies, received

    ops = yaml.safe_load(Path("configs/public/ops_zenodo_prod2019.yaml").read_text())
    if multi_horizon:
        ops["multi_horizon"] = True
    pipe = yaml.safe_load(Path(ops["pipeline_config"]).read_text())
    pipe["source"]["path"] = str(csv)
    ops["pipeline_config"] = str(work / "pipe.yaml")
    Path(ops["pipeline_config"]).write_text(yaml.safe_dump(pipe))
    config = work / "ops.yaml"
    config.write_text(yaml.safe_dump(ops))
    data = sources.load(pipe["source"])
    days = pd.date_range(ops["simulation"]["start"], ops["simulation"]["end"])
    initial = work / "initial.csv"
    initial.write_bytes(received.file_until(pipe["source"], {}, days[0]))
    ctx = daily.load_context(str(config), source_path=initial)
    ctx.defer_outcomes = True
    try:
        daily.bootstrap(ctx, days[0])
        features = ctx.pcfg["features"]
        for first in days:
            ctx.data = sources.SourceData(data.demand[data.demand.date < first], data.exog[data.exog.index < first])
            ctx.source_rows = daily._source_rows(ctx.data, ctx.target, features["exogenous"])
            ctx.total, ctx.imputed, ctx.frame = daily._demand_frame(ctx.data, ctx.target, features, first - DAY)
            ctx.scorer.actual = ctx.total
            try:
                daily.run_day(ctx, first)
            except (policies.UnknownDays, policies.UnusualValue) as stop:
                if not flows._answer(str(config), ops, stop):
                    raise
                daily.run_day(ctx, first)
            if first.day == 1:
                print(first.date(), flush=True)
        issued = ctx.store.outlooks()
    finally:
        ctx.store.close()
    actual = data.demand[data.demand.series == ctx.target].set_index("date").y.asfreq("D")
    return actual, [issued[str(day.date())] for day in days]


def scores(actual, plans, n):
    for plan in plans:
        first = pd.Timestamp(plan["first"])
        y = actual.reindex(pd.date_range(first, periods=n))
        if y.isna().any():
            continue
        last = actual.reindex(pd.date_range(end=first - DAY, periods=7)).dropna()
        if last.empty:
            continue
        baseline = last.mean()
        period = plan["periods"][str(n)]
        total = y.sum()
        result = {
            "origin": first - DAY, "through": y.index[-1],
            "actual": total, "forecast": period["total"], "baseline": n * baseline,
            "total_mae": abs(total - period["total"]), "baseline_total_mae": abs(total - n * baseline),
            "daily_mae": (y - plan["daily"][:n]).abs().mean(), "baseline_daily_mae": (y - baseline).abs().mean(),
        }
        if "lower" in period:
            result.update(covered=period["lower"] <= total <= period["upper"], width=period["upper"] - period["lower"])
        yield result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("work", type=Path, help="new directory outside the repository")
    parser.add_argument("--multi-horizon", action="store_true", help="also issue the adaptive planning forecasts")
    args = parser.parse_args()
    actual, plans = replay(args.csv.resolve(), args.work.resolve(), multi_horizon=args.multi_horizon)
    for n in HORIZONS:
        frame = pd.DataFrame(scores(actual, plans, n))
        frame.to_csv(args.work / f"{n}.csv", index=False)
        print(n, len(frame), frame.origin.min().date(), frame.origin.max().date(), frame.through.max().date())
        print(frame.filter(regex="_mae$|^width$").mean())
        print("intervals", frame.covered.count(), "coverage", frame.covered.dropna().mean())
