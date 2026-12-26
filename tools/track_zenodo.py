"""Publish development evaluations to the engineer's workbench MLflow (mlflow-dev).

Never to the Production server: it refuses a store that holds the Production experiment or registered model.
"""

import argparse
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

import mlflow
import numpy as np
import pandas as pd
import yaml

from bloodcast import pipeline, sources
from bloodcast.artifacts import archive_package, configuration, csv_bytes, json_bytes
from bloodcast.evaluate import pinball_daily
from bloodcast.privacy import is_private
from bloodcast.run_tags import EXPERIMENTS
from bloodcast.tracking import experiment, record, study_inventory


PRODUCTION_CONFIG = Path(__file__).resolve().parents[1] / "configs/public/ops_zenodo_prod2019.yaml"


OLD_PRODUCTION = ("ops-public-zenodo-prod", "ops-public-zenodo-prod-evaluations", "ops-public-zenodo-prod-inference")  # before 27/12/2026


def refuse_production(uri):
    """The workbench is not Production. Both use the same generic names, so Production is known by what only it has: the
    experiment of its monitoring, or a description that says which system the server holds (ops/records.py, system)."""
    if not PRODUCTION_CONFIG.is_file():
        return
    client = mlflow.MlflowClient(tracking_uri=uri, registry_uri=uri)
    try:
        found = [
            f"experiment {e.name!r}" for e in client.search_experiments()
            if e.name in (EXPERIMENTS["production"], *OLD_PRODUCTION) or "Hệ thống: Production" in e.tags.get("mlflow.note.content", "")
        ]
    except mlflow.exceptions.MlflowException as error:  # no answer is not the answer "no"
        raise SystemExit(f"Refused: {uri} does not say whether it holds Production ({error.error_code})") from error
    if found:
        raise SystemExit(
            f"Refused: {uri} holds Production ({', '.join(found)}). "
            "Studies go to the engineer's workbench MLflow (mlflow-dev), never to the Production server."
        )


def development_config():
    profile = Path("configs/public/zenodo_daily.yaml")
    cfg = yaml.safe_load(profile.read_text())
    src = cfg["source"]
    if src["name"] != "zenodo_platelet" or is_private(src, str(profile)):
        raise ValueError("Only public Zenodo inputs are allowed")
    src["nrows"] = (pd.Timestamp("2019-01-01") - pd.Timestamp(src["start_date"])).days
    data = sources.load(src).demand
    if data.date.max() != pd.Timestamp("2018-12-31"):
        raise ValueError("Unexpected development boundary")
    cfg["backtest"]["test_start"] = "2018-01-01"
    cfg["experiment"] = "zenodo-2018-backtest"
    return cfg


def backtest(uri):
    cfg = development_config()
    revision = pipeline._git_commit()
    if revision.endswith("-dirty") or revision == "unknown":
        raise ValueError("Run backtests from a clean checkout")
    experiment(mlflow.MlflowClient(tracking_uri=uri), "backtest")
    with TemporaryDirectory() as tmp:
        cfg["output_dir"] = str(Path(tmp) / "results")
        config = Path(tmp) / "development.yaml"
        config.write_text(yaml.safe_dump(cfg))
        pipeline.run(str(config), tracking_uri=uri)
    study_inventory(mlflow.MlflowClient(tracking_uri=uri), apply=True)


def version_scores(frame, actual):
    """Pair each shadow forecast with the champion on that exact target day."""
    if (
        frame.duplicated(["target_date", "role"]).any()
        or not frame.role.isin(["champion", "challenger"]).all()
    ):
        raise ValueError("Ambiguous forecast roles")
    frame = frame.set_index("target_date")
    frame["loss"] = pinball_daily(
        actual.loc[frame.index], frame[["lower", "forecast", "upper"]], [0.1, 0.5, 0.9]
    )
    champion = frame[frame.role == "champion"]
    if not champion.index.equals(actual.index):
        raise ValueError("Incomplete champion history")
    for version, rows in frame.groupby("model_version"):
        served = rows[rows.role == "champion"]
        shadow = rows[rows.role == "challenger"]
        metrics = {"served_days": len(served), "shadow_days": len(shadow)}
        if len(served):
            metrics["raw_pinball"] = served.loss.mean()
        if len(shadow):
            metrics.update(
                shadow_pinball=shadow.loss.mean(),
                champion_pinball=champion.loc[shadow.index].loss.mean(),
            )
        spans = {}
        for role, part in (("served", served), ("shadow", shadow)):
            if not part.empty:
                spans[f"{role}_start"] = part.index.min()
                spans[f"{role}_end"] = part.index.max()
        yield version, metrics, spans


def policy_batches(root):
    cfg = development_config()
    lineage = json.loads((root / "lineage.json").read_text())
    if lineage["source_sha256"] != pipeline._file_sha256(cfg["source"]["path"]):
        raise ValueError("Study data differs from public Zenodo")
    if not lineage.get("runtime") or lineage["git_commit"].endswith("-dirty"):
        raise ValueError(
            "Rerun ops.compare from a clean revision with runtime metadata"
        )
    raw = sources.load(cfg["source"]).demand
    actual = raw[raw.series == "platelet_total"].set_index("date").y.loc["2018"]
    actual.index = actual.index.strftime("%Y-%m-%d")
    comparison = pd.read_csv(root / "comparison.csv", index_col="policy")
    batches = []
    with closing(
        sqlite3.connect((root / "mlflow.db").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        policies = ("fixed", "scheduled", "adaptive_4", "adaptive_6", "adaptive_6_retry")
        for policy in (p for p in policies if (root / p).is_dir()):
            folder = root / policy
            forecasts = pd.read_csv(folder / "forecasts.csv")
            scores = pd.read_csv(folder / "scores.csv", index_col="target_date")
            if not scores.index.equals(actual.index) or not np.array_equal(
                scores.actual, actual
            ):
                raise ValueError("Mismatched development observations")
            (original,) = db.execute(
                "SELECT run_uuid FROM runs WHERE name=? AND status='FINISHED'",
                (policy,),
            ).fetchone()
            metrics = dict(
                db.execute(
                    "SELECT key, value FROM latest_metrics WHERE run_uuid=?",
                    (original,),
                )
            )
            if metrics.keys() != set(comparison.columns) or not np.allclose(
                list(metrics.values()), comparison.loc[policy, list(metrics)]
            ):
                raise ValueError("Policy scores disagree with original tracking data")
            tags = {
                "source_sha256": lineage["source_sha256"],
                "source_revision": lineage["git_commit"],
                "source_run_id": original,
            }
            events = pd.read_csv(folder / "events.csv", dtype={"model_version": str})
            config = yaml.safe_load((root / f"{policy}.yaml").read_text())
            settings = {
                k: config[k]
                for k in (
                    "monitoring",
                    "retraining",
                    "calibration",
                    "initial_validation",
                    "model",
                )
            }
            params = {
                "policy": policy,
                "runtime": lineage["runtime"],
                "settings": json.dumps(settings, sort_keys=True),
                "schedule_days": config["retraining"]["schedule_days"],
                "upper_misses_threshold": config["monitoring"]["rules"].get(
                    "upper_misses", "off"
                ),
                "shadow_required_days": config["retraining"]["shadow_days"],
                "evaluation_start": actual.index[0],
                "evaluation_end": actual.index[-1],
            }
            versions = []
            for version, measured, spans in version_scores(forecasts, actual):
                (run_id,) = db.execute(
                    "SELECT run_id FROM model_versions WHERE name=? AND version=?",
                    (f"platelet_total_forecast_dev2018_{policy}", int(version)),
                ).fetchone()
                training = dict(
                    db.execute(
                        """SELECT key, value FROM params WHERE run_uuid=? AND
                           (key IN ('model_kind','as_of','train_start','train_end','n_train','n_features',
                               'reason','evaluation','evaluation_start','evaluation_end','selected_columns')
                            OR key LIKE 'hp_%' OR key LIKE 'n_split_features%')""",
                        (run_id,),
                    )
                )
                history = events[events.model_version == str(version)]
                if history[history.event == "train"].date.tolist() != [
                    training["as_of"]
                ]:
                    raise ValueError("Training date mismatch")
                decisions = history[history.event.isin(["promote", "reject"])]
                outcome = (
                    "initial"
                    if version == 1
                    else decisions.iloc[-1].event
                    if len(decisions)
                    else "pending"
                )
                if outcome in ("promote", "reject"):
                    decision = json.loads(decisions.iloc[-1].details)
                    for key, source in [
                        ("shadow_pinball", "challenger_pinball"),
                        ("champion_pinball", "champion_pinball"),
                        ("shadow_days", "shadow_days"),
                    ]:
                        if abs(measured[key] - decision[source]) > 0.00051:
                            raise ValueError(
                                "Reconstructed shadow scores disagree with decision"
                            )
                for k, v in db.execute(
                    "SELECT key, value FROM latest_metrics WHERE run_uuid=? AND (key LIKE 'backtest_%' OR key='gate_champion_pinball')",
                    (run_id,),
                ):
                    measured[k] = v
                if (
                    "backtest_pinball" not in measured
                    or "evaluation_start" not in training
                ):
                    raise ValueError(
                        "Missing out-of-sample training evidence. Rerun ops.compare"
                    )
                versions.append(
                    (
                        f"{policy} · v{version}",
                        {
                            **params, "version": int(version), **training, **spans,
                            # Full specification in one place, to copy into a committed configuration file.
                            "candidate_spec": json.dumps({
                                **config["model"],
                                "columns": training["selected_columns"].split(","),
                                "quantiles": config["quantiles"],
                            }, sort_keys=True),
                        },
                        measured,
                        {**tags, "source_run_id": run_id, "outcome": outcome},
                    )
                )
            origin = "policy_replay"
            policy_files = {
                "configuration.json": json_bytes(
                    {
                        "ops": configuration(config),
                        "pipeline": configuration(cfg),
                        "lineage": lineage,
                    }
                ),
                "events.csv": folder / "events.csv",
                "forecasts.csv": folder / "forecasts.csv",
                "predictions.csv": folder / "scores.csv",
                "initial_validation.csv": folder / "initial_validation.csv",
                "comparison.csv": root / "comparison.csv",
                "version-runs.json": json_bytes(
                    {x[0]: x[3]["source_run_id"] for x in versions}
                ),
            }
            batches.append(
                (
                    "policies",
                    policy,
                    params,
                    metrics,
                    {**tags, "origin": origin},
                    policy_files,
                    None,
                )
            )
            for name, parameters, measured, version_tags in versions:
                run_id = version_tags["source_run_id"]
                version = parameters["version"]
                source, location = db.execute(
                    "SELECT source, storage_location FROM model_versions WHERE run_id=?",
                    (run_id,),
                ).fetchone()
                if not re.fullmatch(r"models:/m-[0-9a-f]{32}", source):
                    raise ValueError("Unsupported study model location")
                package = local_artifacts(root, location)
                (artifact_uri,) = db.execute(
                    "SELECT artifact_uri FROM runs WHERE run_uuid=?", (run_id,)
                ).fetchone()
                train_files = local_artifacts(root, artifact_uri)
                batches.append(
                    (
                        "versions",
                        name,
                        parameters,
                        measured,
                        {**version_tags, "origin": origin},
                        {
                            "configuration.json": policy_files["configuration.json"],
                            "events.csv": csv_bytes(events),
                            "replay-forecasts.csv": csv_bytes(
                                forecasts[forecasts.model_version == version]
                            ),
                            "served-scores.csv": csv_bytes(
                                scores[scores.model_version == version], index=True
                            ),
                            "initial_validation.csv": policy_files[
                                "initial_validation.csv"
                            ],
                            "model.json": json_bytes(
                                {
                                    "original_model_id": source.split("/")[-1],
                                    "source_run_id": run_id,
                                }
                            ),
                            **{
                                key: train_files / key
                                for key in (
                                    "inputs.csv",
                                    "predictions.csv",
                                    "training.csv",
                                    "fold-models.zip",
                                )
                                if (train_files / key).is_file()
                            },
                        },
                        package,
                    )
                )
    return batches


def local_artifacts(root, location):
    parsed = urlsplit(location)
    if parsed.scheme not in ("", "file") or parsed.netloc:
        raise ValueError("Policy evidence must be from an isolated local store")
    folder = Path(unquote(parsed.path)).resolve()
    if not folder.is_relative_to(root.resolve()):
        raise ValueError("Policy artifact path escapes the study directory")
    return folder


def publish_policies(client, root):
    batches = policy_batches(root)
    required = {"training.csv", "inputs.csv", "predictions.csv", "fold-models.zip"}
    if any(
        package is not None and not required <= files.keys()
        for *_, files, package in batches
    ):
        raise ValueError(
            "Missing fitted validation folds. Rerun ops.compare before publishing."
        )
    ids = {g: experiment(client, g) for g in ("policies", "versions")}
    policy_run_ids = []
    study_id = hashlib.sha256(
        "|".join(batch[4]["source_run_id"] for batch in batches if batch[0] == "policies").encode()
    ).hexdigest()
    for group, name, params, metrics, tags, files, package in batches:
        tags["mlflow.note.content"] = (
            "Offline replay including the final actual. Raw pinball uses Q10/Q50/Q90. "
            "Served pinball uses calibrated limits. Shadow comparisons use matching dates."
        )
        with TemporaryDirectory() as tmp:
            if package is not None:
                if not (package / "MLmodel").is_file():
                    raise ValueError("Missing fitted study model")
                model = Path(tmp) / "model.zip"
                archive_package(package, model)
                files["model.zip"] = model
            run_id = record(client, ids[group], name, params, metrics, tags, artifacts=files)
            if group == "policies":
                policy_run_ids.append(run_id)
    for run_id in policy_run_ids:
        client.set_tag(run_id, "study_id", study_id)
    study_inventory(client, apply=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tracking-uri", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--backtest", action="store_true")
    mode.add_argument(
        "--policies", type=Path, help="Completed public ops.compare directory"
    )
    mode.add_argument("--views", action="store_true", help="Preview native views for existing studies")
    mode.add_argument("--engineer-review", action="store_true", help="Publish verdicts, daily curves and diagnostics from recorded evidence")
    parser.add_argument("--ops-snapshot", type=Path, action="append", default=[], help="Read-only 2018 operational evidence JSON")
    parser.add_argument("--apply-views", action="store_true", help="Apply the previewed metadata to the existing store")
    parser.add_argument("--mlflow-url", default="", help="Optional browser base URL for cross-study links")
    args = parser.parse_args()
    refuse_production(args.tracking_uri)
    if args.apply_views and not args.views:
        parser.error("--apply-views requires --views")
    if args.backtest:
        backtest(args.tracking_uri)
    elif args.views or args.engineer_review:
        if args.tracking_uri.startswith("sqlite:"):
            from sqlalchemy.engine import make_url

            database = make_url(args.tracking_uri).database
            if not database or not Path(database).is_file():
                parser.error("--views needs an existing SQLite tracking database")
        client = mlflow.MlflowClient(tracking_uri=args.tracking_uri)
        for row in study_inventory(client, apply=args.apply_views or args.engineer_review, public_url=args.mlflow_url):
            print(
                f"{row['experiment'].name} · {row['finished']} finished · "
                f"{row['manifests']} with artifact manifests · {row['url']}"
            )
        if args.engineer_review:
            from bloodcast.study_review import publish_review

            publish_review(client, args.mlflow_url, args.ops_snapshot)
    else:
        publish_policies(
            mlflow.MlflowClient(tracking_uri=args.tracking_uri), args.policies
        )
