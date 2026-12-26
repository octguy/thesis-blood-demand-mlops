"""Common helper of the five recovered protocols (06 to 10): log every trial to the workbench MLflow.

The studies were removed from the tree in commit d329509 and are restored from 8f983a4. Protocol, grids and criteria
are unchanged. Every run carries the tag `protocol_status=recovered_from_8f983a4` and the identity of this code.
"""
from __future__ import annotations

import math

import mlflow
import yaml

REVISION = "8f983a4"
_experiment_id = None  # set by start: loading a replay makes the replay's own experiment the active one


def start(config_path: str, study: str):
    """Point MLflow at the tracking URI of the (derived) config and return (ops, experiment name)."""
    ops = yaml.safe_load(open(config_path, encoding="utf-8"))
    mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
    global _experiment_id
    name = f"zenodo-2018-{study}"
    _experiment_id = mlflow.set_experiment(name).experiment_id
    return ops, name


def trial(config_path: str, ops: dict, name: str, params: dict, metrics: dict, tags: dict | None = None):
    from bloodcast import development
    from bloodcast.pipeline import source_identity

    identity = source_identity(config_path, ops["pipeline_config"])
    with mlflow.start_run(experiment_id=_experiment_id, run_name=name, tags=development.tags()):
        mlflow.set_tags({"protocol_status": f"recovered_from_{REVISION}", "study_role": "trial", **(tags or {})})
        mlflow.log_params({**identity, **{k: ("" if v is None else v) for k, v in params.items()}})
        mlflow.log_metrics({k: float(v) for k, v in metrics.items() if v is not None and math.isfinite(float(v))})
