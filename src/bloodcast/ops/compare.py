"""Replay the public Zenodo development year under matched retraining policies."""

from __future__ import annotations

import argparse
import json
import os
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path

import mlflow
import pandas as pd
import yaml

from .. import development
from ..artifacts import configuration, json_bytes, publish
from ..evaluate import pinball_daily
from ..pipeline import _file_sha256, _git_commit
from ..privacy import is_private
from ..tracking import runtime, trace_work
from .daily import bootstrap, load_context, run_day

PROFILE = Path("configs/public/ops_zenodo_dev2018.yaml")


def score_issued(issued: pd.DataFrame, actual: pd.Series, imputed: set, quantiles: list[float]) -> pd.DataFrame:
    """Score stored champion forecasts on every day with a real observation: raw quantiles, and the range as served."""
    rows = issued.loc[issued.role == "champion"].set_index("target_date")
    rows.index = pd.to_datetime(rows.index)
    rows = rows.loc[~rows.index.isin(imputed)].copy()
    rows["actual"] = actual.reindex(rows.index)
    if rows.empty or rows.actual.isna().any():
        raise ValueError("No matched observations or missing final actual")
    rows["raw_pinball"] = pinball_daily(rows.actual, rows[["lower", "forecast", "upper"]], quantiles)
    lo = rows.served_lower.fillna(rows.lower)
    hi = rows.served_upper.fillna(rows.upper)
    rows["pinball"] = pinball_daily(rows.actual, pd.concat([lo, rows.forecast, hi], axis=1), quantiles)
    rows["covered"] = rows.actual.between(lo, hi)
    rows["width"] = hi - lo
    rows["upper_miss"] = (rows.actual - hi).clip(lower=0)
    return rows


def _score(ctx, days, out):
    # Score after replay so the final observed target is included without issuing a
    # forecast outside the experiment or feeding a future actual back to the model.
    issued = pd.DataFrame(
        ctx.store.query("SELECT * FROM forecasts ORDER BY target_date, role")
    )
    issued.to_csv(out / "forecasts.csv", index=False)
    champions = issued.loc[issued.role == "champion", "target_date"]
    if not pd.DatetimeIndex(champions).equals(days):
        raise ValueError("Expected one champion forecast on every replay date")
    rows = score_issued(issued, ctx.total, ctx.imputed, ctx.quantiles)
    rows.to_csv(out / "scores.csv")
    return rows


def _same_start(rows, baseline) -> bool:
    """Two policies are comparable when they saw the same days and observations and issued the same first forecast.
    When and by which run a row was made is not part of the comparison."""
    columns = ["actual", "lower", "forecast", "upper", "served_lower", "served_upper"]
    return rows.actual.equals(baseline.actual) and rows[columns].iloc[0].equals(baseline[columns].iloc[0])


def _replay(config, days, out):
    with ExitStack() as cleanup, mlflow.start_run(run_name=out.name, tags=development.tags()) as trial:
        with trace_work("policy inputs", enabled=True, run_id=trial.info.run_id):
            ctx = load_context(str(config))
            cleanup.callback(ctx.store.conn.close)
        mlflow.log_params({"policy": out.name, "evaluation_start": str(days[0].date()),
                           "evaluation_end": str(days[-1].date()), "runtime": runtime(),
                           "retraining": json.dumps(ctx.ops["retraining"], sort_keys=True)})
        bootstrap(ctx, days[0]).to_csv(out / "initial_validation.csv", index=False)
        for day in days:
            run_day(ctx, day)
        with trace_work("policy evaluation", enabled=True, run_id=trial.info.run_id):
            rows = _score(ctx, days, out)
        events = pd.DataFrame(
            ctx.store.query("SELECT * FROM model_events ORDER BY rowid")
        )
        events.to_csv(out / "events.csv", index=False)
        gates = events[events.event.isin(["gate_pass", "gate_fail"])]
        scheduled = sum(
            json.loads(d)["reason"] == "schedule" for d in gates.details
        )
        metrics = {
            "days": len(rows),
            "raw_pinball": rows.raw_pinball.mean(),
            "served_pinball": rows.pinball.mean(),
            "coverage": rows.covered.mean(),
            "mean_width": rows.width.mean(),
            "upper_misses": (rows.upper_miss > 0).sum(),
            "worst_upper_miss": rows.upper_miss.max(),
            "scheduled_searches": scheduled,
            "alert_searches": len(gates) - scheduled,
            "challengers": (events.event == "gate_pass").sum(),
            "promotions": (events.event == "promote").sum() - 1,
            "rejections": (events.event == "reject").sum(),
            "pending": int(ctx.store.get_state()["challenger"] is not None),
        }
        mlflow.log_metrics(metrics)
        publish(ctx.registry.client, trial.info.run_id, {
            "configuration.json": json_bytes({"ops": configuration(ctx.ops), "pipeline": configuration(ctx.pcfg)}),
            "predictions.csv": out / "scores.csv", "events.csv": out / "events.csv",
            "forecasts.csv": out / "forecasts.csv", "initial_validation.csv": out / "initial_validation.csv",
            "version-runs.json": json_bytes(ctx.store.get_state()["runs"]),
        })
        return metrics, rows


def compare(output: Path):
    """Use a fresh local registry and separate operational stores for every run."""
    if any(
        os.getenv(k)
        for k in (
            "MLFLOW_TRACKING_URI", "MLFLOW_REGISTRY_URI", "MLFLOW_RUN_ID",
            "BLOODCAST_STORE_DIR", "BLOODCAST_STORE_URL",
        )
    ):
        raise ValueError(
            "Unset MLflow and store overrides for the isolated development replay"
        )
    root = output.resolve()
    base = yaml.safe_load(PROFILE.read_text())
    pipe_path = base["pipeline_config"]
    pipe = yaml.safe_load(Path(pipe_path).read_text())
    source = pipe["source"]
    if source["name"] != "zenodo_platelet" or is_private(source, pipe_path):
        raise ValueError("This comparison is for public Zenodo data only")
    days = pd.date_range(base["simulation"]["start"], base["simulation"]["end"])
    if days[0].year != 2018 or days[-1].year != 2018:
        raise ValueError("Use the 2018 development profile")
    root.mkdir(parents=True, exist_ok=False)
    source["nrows"] = (days[-1] - pd.Timestamp(source["start_date"])).days + 1
    (root / "pipeline.yaml").write_text(yaml.safe_dump(pipe, allow_unicode=True))
    uri = f"sqlite:///{root / 'mlflow.db'}"
    mlflow.set_tracking_uri(uri)
    experiment = base["experiment"]
    mlflow.set_experiment(experiment_id=mlflow.create_experiment(
        experiment, artifact_location=str(root / "artifacts")
    ))
    metadata = {
        "git_commit": _git_commit(),
        "runtime": runtime(),
        "source_sha256": _file_sha256(source["path"]),
    }
    (root / "lineage.json").write_text(json.dumps(metadata, indent=2))
    results = {}
    for policy, threshold in (
        ("fixed", None),
        ("scheduled", None),
        ("adaptive_4", 4),
        ("adaptive_6", 6),
        ("adaptive_6_retry", 6),
    ):
        out = root / policy
        out.mkdir()
        ops = deepcopy(base)
        ops.update(
            pipeline_config=str(root / "pipeline.yaml"),
            store_dir=str(root),
            store_name=policy,
            output_dir=str(out),
            mlflow_tracking_uri=uri,
            registered_model=f"{base['registered_model']}_{policy}",
        )
        ops["display"]["data_source"] = "Zenodo 14651033 · 2018 development replay"
        rt = ops["retraining"]
        rt["trigger_rules"] = ["upper_misses"] if threshold else []
        if policy == "fixed":
            rt["schedule_days"] = None
        if threshold:
            ops["monitoring"]["rules"]["upper_misses"] = threshold
        if policy == "adaptive_6_retry":
            # Adaptive 6 plus: retry while the alert stays open, and count misses below the lower bound (report only).
            rt["retry_while_open"] = True
            ops["monitoring"]["rules"]["lower_misses"] = 6
        config = root / f"{policy}.yaml"
        config.write_text(yaml.safe_dump(ops, allow_unicode=True))
        metrics, rows = _replay(config, days, out)
        if policy == "fixed":
            baseline = rows
        elif not _same_start(rows, baseline):
            raise ValueError(
                "Mismatched evaluation dates, observations or initial forecast"
            )
        results[policy] = metrics
        print(policy, metrics, flush=True)
    summary = pd.DataFrame.from_dict(results, orient="index").rename_axis("policy")
    summary.to_csv(root / "comparison.csv")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    compare(parser.parse_args().output)
