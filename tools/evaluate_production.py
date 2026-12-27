"""Compare a verified Production history with fixed, scheduled and MA7 forecasts of the same days.

    python tools/evaluate_production.py --export export.zip --verified verified.json \
        --config configs/public/ops_zenodo_prod2019.yaml --source data/.../platelet.csv --out DIR

Production is read from its export and never run again. `scheduled` and `fixed` are replayed from the same configuration,
each in its own temporary store, MLflow and registry, so nothing here can reach Production. `verified.json` comes from
`verify_production.py --report-json`: the comparison starts only when the history is COMPLETE and every file is the one
that was verified, so nobody sees a comparison before the run is over.

Exit status: 0 done, 1 the replay does not match Production's start, 2 refused.
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import zipfile
from contextlib import chdir
from copy import deepcopy
from io import BytesIO
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import yaml

from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.evaluate import contiguous_block_indices
from bloodcast.ops.compare import score_issued
from bloodcast.ops.daily import bootstrap, load_context, model_spec, run_day
from bloodcast.privacy import is_private

PRODUCTION = "adaptive_6_retry"
PAIRS = [("primary", "scheduled", "fixed"), ("primary", PRODUCTION, "scheduled"),
         ("secondary", PRODUCTION, "ma7"), ("secondary", PRODUCTION, "fixed")]
BLOCK_DAYS = (14, 7, 28)  # 14 is the planned interval, 7 and 28 show how much it depends on that choice
RESAMPLES, SEED = 2000, 42
MA7 = {"kind": "residual_quantile", "base": "moving_average_7"}
MA7_REFIT_DAYS = 30
OVERRIDES = ("MLFLOW_TRACKING_URI", "MLFLOW_REGISTRY_URI", "MLFLOW_RUN_ID", "BLOODCAST_STORE_DIR", "BLOODCAST_STORE_URL")
ISSUED = ["lower", "forecast", "upper", "served_lower", "served_upper"]


class Refused(Exception):
    pass


def check_inputs(args):
    """The configuration, once every given file is known to be the one the verifier called COMPLETE."""
    if found := [k for k in OVERRIDES if os.getenv(k)]:
        raise Refused(f"unset {', '.join(found)}: the replays must not reach another MLflow or store")
    report = json.loads(args.verified.read_text(encoding="utf-8"))
    if report.get("verdict") != "COMPLETE":
        raise Refused(f"the history is {report.get('verdict', 'not verified by this version')}, not COMPLETE")
    ops = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    if ops.get("policy"):
        raise Refused("this comparison belongs to the earlier design, one kind of model with a retraining block. The policies of the present one "
                      "are compared by tools/run_policy_study.py")
    pipeline = Path(ops["pipeline_config"]).resolve()
    given = {"export_sha256": args.export.read_bytes(), "data_sha256": args.source.read_bytes(),
             "config_sha256": args.config.read_bytes() + pipeline.read_bytes()}
    for name, content in given.items():
        if report.get(name) != hashlib.sha256(content).hexdigest():
            raise Refused(f"{name} differs from the verified one")
    pipe = yaml.safe_load(pipeline.read_text(encoding="utf-8"))
    if pipe["source"]["name"] != "zenodo_platelet" or is_private(pipe["source"], str(args.config), str(pipeline)):
        raise Refused("this comparison is for the public Zenodo data only")
    pipe["source"]["path"] = str(args.source.resolve())
    if holidays := pipe["features"].get("holidays_file"):
        pipe["features"]["holidays_file"] = str(Path(holidays).resolve())
    return ops, pipe


def context(root, name, ops, pipe):
    """One policy's own store, MLflow, registry, model name and artifacts, all under its own temporary folder."""
    home = root / name
    home.mkdir()
    (home / "pipeline.yaml").write_text(yaml.safe_dump(pipe, allow_unicode=True), encoding="utf-8")
    uri = f"sqlite:///{home / 'mlflow.db'}"
    ops = {k: v for k, v in deepcopy(ops).items() if k not in ("tracking_role", "tracing")}  # a replay is not Production
    ops.update(pipeline_config=str(home / "pipeline.yaml"), store_dir=str(home), store_name=name,
               output_dir=str(home / "out"), mlflow_tracking_uri=uri, registered_model=f"evaluation_{name}")
    if name in ("scheduled", "fixed"):
        ops["retraining"]["trigger_rules"] = []
    if name == "fixed":
        ops["retraining"]["schedule_days"] = None
    (home / "ops.yaml").write_text(yaml.safe_dump(ops, allow_unicode=True), encoding="utf-8")
    mlflow.set_tracking_uri(uri)
    mlflow.create_experiment(ops["experiment"], artifact_location=str(home / "artifacts"))
    return load_context(str(home / "ops.yaml"))


def replay(ctx, days):
    try:
        bootstrap(ctx, days[0])
        for day in days:
            run_day(ctx, day)
        return pd.DataFrame(ctx.store.query("SELECT * FROM forecasts ORDER BY target_date, role"))
    finally:
        ctx.store.close()


def moving_average(ctx, days):
    """MA7 plus the quantiles of its own past errors. It serves this interval as it is: no recalibration."""
    try:
        out = rolling_origin_quantiles(ctx.frame, model_spec(ctx, MA7), str(days[0].date()), MA7_REFIT_DAYS,
                                       str(days[-1].date()), exclude_train=ctx.imputed)
    finally:
        ctx.store.close()
    issued = out[ctx.quantiles].set_axis(["lower", "forecast", "upper"], axis=1)
    issued = issued.assign(served_lower=np.nan, served_upper=np.nan, role="champion", target_date=out.index)
    return issued.reset_index(drop=True)


def interval(difference, block_days):
    """95% paired block bootstrap of the mean daily difference. Blocks never cross the missing day."""
    rows = contiguous_block_indices(difference.index, block_days, RESAMPLES, np.random.default_rng(SEED))
    return np.quantile(difference.to_numpy()[rows].mean(axis=1), [0.025, 0.975])


def evaluate(args):
    ops, pipe = check_inputs(args)
    with zipfile.ZipFile(args.export) as z:
        def table(name):
            return pd.read_csv(BytesIO(z.read(name)), float_precision="round_trip")
        production, observed = table("forecasts.csv"), table("actuals.csv")
    days = pd.date_range(ops["simulation"]["start"], ops["simulation"]["end"])

    args.out = args.out.resolve()
    with tempfile.TemporaryDirectory(prefix="evaluate-") as tmp, chdir(tmp):  # a stray relative path stays in here too
        root = Path(tmp)
        ctx = context(root, "ma7", ops, pipe)
        actual, imputed, quantiles = ctx.total, ctx.imputed, ctx.quantiles
        issued = {PRODUCTION: production, "ma7": moving_average(ctx, days)}
        for policy in ("scheduled", "fixed"):
            issued[policy] = replay(context(root, policy, ops, pipe), days)

    planned = days[~days.isin(imputed)]
    scores, summary = {}, {}
    for policy in (PRODUCTION, "scheduled", "fixed", "ma7"):
        champions = issued[policy][issued[policy].role == "champion"]
        if not pd.DatetimeIndex(champions.target_date).equals(days):
            raise ValueError(f"{policy}: expected one champion forecast on every planned day")
        rows = score_issued(issued[policy], actual, imputed, quantiles)
        if not rows.index.equals(planned):
            raise ValueError(f"{policy}: scored days differ from the plan")
        endless = rows.index[~np.isfinite(rows[["raw_pinball", "pinball", "width"]]).all(axis=1)]
        if len(endless):
            raise ValueError(f"{policy}: the bounds of {endless[0].date()} are not finite numbers")
        scores[policy] = rows.assign(absolute_error=(rows.actual - rows.forecast).abs())
        summary[policy] = {
            "forecasts": len(champions), "days": len(rows), "served_pinball": rows.pinball.mean(),
            "raw_pinball": rows.raw_pinball.mean(), "coverage": rows.covered.mean(),
            "mae": scores[policy].absolute_error.mean(), "width": rows.width.mean(),
            "scored_nightly": len(observed) if policy == PRODUCTION else None,
        }
    first = {p: scores[p][ISSUED].iloc[0].to_numpy(dtype=float) for p in (PRODUCTION, "scheduled", "fixed")}
    for policy in ("scheduled", "fixed"):
        if not np.allclose(first[policy], first[PRODUCTION], rtol=1e-9, atol=1e-9, equal_nan=True):
            raise ValueError(f"{policy}: its first forecast is not Production's, so the policies did not start equal")

    pairs = []
    for kind, a, b in PAIRS:
        difference = scores[a].pinball - scores[b].pinball
        for block_days in BLOCK_DAYS:
            low, high = interval(difference, block_days)
            pairs.append({"pair": f"{a} - {b}", "kind": kind, "metric": "served_pinball", "days": len(difference),
                          "mean_difference": difference.mean(), "block_days": block_days, "low": low, "high": high})
    names = {"pinball": "served_pinball"}
    columns = ["actual", *ISSUED, "pinball", "raw_pinball", "covered", "absolute_error", "width"]
    daily = pd.concat([s[columns].rename(columns=names).rename_axis("date").reset_index().assign(policy=p)
                       for p, s in scores.items()])
    args.out.mkdir(parents=True)
    daily.to_csv(args.out / "daily.csv", index=False)
    pd.DataFrame.from_dict(summary, orient="index").rename_axis("policy").to_csv(args.out / "summary.csv")
    pd.DataFrame(pairs).to_csv(args.out / "pairs.csv", index=False)
    print((args.out / "summary.csv").read_text(), (args.out / "pairs.csv").read_text(), sep="\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name, text in (("export", "export.zip of the Production history"), ("verified", "verify_production.py --report-json"),
                       ("config", "operations YAML used by the run"), ("source", "raw Zenodo CSV"),
                       ("out", "new folder for daily.csv, summary.csv and pairs.csv")):
        ap.add_argument(f"--{name}", required=True, type=Path, help=text)
    args = ap.parse_args()
    try:
        if args.out.exists():
            raise Refused(f"{args.out} already exists")
        evaluate(args)
    except (Refused, OSError, json.JSONDecodeError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
