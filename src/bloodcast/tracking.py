"""Named MLflow views and replay-safe publication of measured evaluation results."""

from __future__ import annotations

import hashlib
import json
import math
import time
import platform
from importlib.metadata import PackageNotFoundError, version
from functools import lru_cache


# Keep comparable units together. A gate is an evaluation, even when training stops.
VIEWS = {
    "backtest": (
        "Backtest",
        "params.git_commit metrics.model_evaluations metrics.interval_evaluations metrics.mae metrics.rmse metrics.pinball metrics.interval_score metrics.coverage",
    ),
    "screening": (
        "Sàng lọc biến",
        "params.model params.n_features metrics.pinball metrics.mae metrics.coverage_80 metrics.mean_width params.features",
    ),
    "selection": (
        "Chọn mô hình",
        "metrics.pinball metrics.mae metrics.rmse metrics.coverage_80 metrics.mean_width params.features",
    ),
    "enrichment": (
        "Bổ sung biến",
        "params.model metrics.baseline_pinball metrics.pinball metrics.gain_pct params.additions",
    ),
    "policies": (
        "Chính sách",
        "metrics.served_pinball metrics.raw_pinball metrics.coverage metrics.mean_width metrics.upper_misses metrics.promotions",
    ),
    "versions": (
        "Phiên bản nghiên cứu",
        "params.policy params.version tags.outcome metrics.served_days metrics.raw_pinball metrics.shadow_days metrics.shadow_pinball metrics.champion_pinball",
    ),
    "gates": (
        "Quality gate",
        "params.environment tags.verdict metrics.candidate_pinball metrics.champion_pinball metrics.delta_pct metrics.tolerance_pct params.reason params.gate_start params.gate_end",
    ),
}


ARTIFACT_TAG = "bloodcast.artifact_manifest"


def experiment_overview(post, public_url):
    """Read the two operating experiments and the public studies in display order."""
    names = {
        "ops-public-zenodo-dev2018-prod-adaptive6": "Huấn luyện Prod",
        "ops-public-zenodo-dev2018": "Huấn luyện Dev",
        **{f"zenodo-2018-{group}": label for group, (label, _) in VIEWS.items()},
    }
    experiments = {}
    params = {"max_results": 100}
    while True:
        page = post("experiments/search", params)
        experiments.update(
            {
                exp["name"]: str(int(exp["experiment_id"]))
                for exp in page.get("experiments", [])
                if exp["name"] in names
            }
        )
        if set(experiments) == set(names) or not page.get("next_page_token"):
            break
        params["page_token"] = page["next_page_token"]
    rows = {
        experiments[name]: {
            "label": label,
            "runs": 0,
            "bundles": 0,
            "url": f"{public_url}/#/experiments/{experiments[name]}/runs?viewStateShareKey=bloodcast&workflowType=machine_learning",
        }
        for name, label in names.items()
        if name in experiments
    }
    if not rows:
        return []
    params = {
        "experiment_ids": list(rows),
        "max_results": 1000,
        "filter": "attributes.status = 'FINISHED'",
    }
    while True:
        page = post("runs/search", params)
        for run in page.get("runs", []):
            row = rows[run["info"]["experiment_id"]]
            row["runs"] += 1
            row["bundles"] += any(
                t["key"] == ARTIFACT_TAG and t["value"] == "1"
                for t in run["data"].get("tags", [])
            )
        if not page.get("next_page_token"):
            return list(rows.values())
        params["page_token"] = page["next_page_token"]


@lru_cache
def runtime():
    """Only numerical dependencies and the platform, never arbitrary environment values."""
    versions = {"python": platform.python_version(), "machine": platform.machine()}
    for package in (
        "mlflow",
        "numpy",
        "scipy",
        "pandas",
        "scikit-learn",
        "lightgbm",
        "xgboost",
        "xgboost-cpu",
        "statsforecast",
        "cloudpickle",
        "joblib",
        "threadpoolctl",
    ):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            continue
    return json.dumps(versions, sort_keys=True)


def experiment(client, group):
    from mlflow.exceptions import MlflowException

    label, fields = VIEWS[group]
    name = f"zenodo-2018-{group}"
    columns = {}
    for field in fields.split():
        namespace, key = field.split(".")
        columns[f"{namespace}.`{key}`"] = max(110, len(key) * 8 + 24)
    description = f"{label} · Zenodo 14651033 · Development 2018"
    if group == "backtest":
        description += " · Mở từng dòng pipeline để xem điểm theo chuỗi và mô hình."
    tags = {
        "mlflow.experimentKind": "custom_model_development",
        "mlflow.note.content": description,
        "mlflow.sharedViewState.bloodcast": json.dumps(
            {
                "selectedColumns": list(columns),
                "columnOrder": list(columns),
                "columnWidths": columns,
            }
        ),
    }
    existing = client.get_experiment_by_name(name)
    if not existing:
        try:
            return client.create_experiment(name, tags=tags)
        except MlflowException:
            existing = client.get_experiment_by_name(name)
            if not existing:
                raise
    for key, value in tags.items():
        if existing.tags.get(key) != value:
            client.set_experiment_tag(existing.experiment_id, key, value)
    return existing.experiment_id


def record(
    client, experiment_id, name, params, metrics, tags, *, evidence=None, artifacts=None
):
    """Retry a report import or committed gate without duplicating finished evidence."""
    from mlflow.entities import Metric, Param, RunTag

    from .artifacts import json_bytes, publish

    if not params or not metrics or not all(math.isfinite(v) for v in metrics.values()):
        raise ValueError(f"Missing or invalid metrics for {name}")
    params = {
        "dataset": "Zenodo 14651033",
        "series": "platelet_total",
        "quantiles": "0.1,0.5,0.9",
        **params,
    }
    payload = json.dumps(
        [name, params, metrics, tags, evidence], sort_keys=True, allow_nan=False
    )
    digest = hashlib.sha256(payload.encode()).hexdigest()
    found = client.search_runs(
        [experiment_id],
        f"tags.evidence_sha256 = '{digest}' AND attributes.status = 'FINISHED'",
        max_results=1,
    )
    if artifacts is not None and evidence is not None:
        artifacts = {**artifacts, "evidence.json": json_bytes(evidence)}
    if found:
        run_id = found[0].info.run_id
        if artifacts:
            publish(client, run_id, artifacts)
        return run_id
    run = client.create_run(
        experiment_id, run_name=name, tags={"evidence_sha256": digest}
    )
    run_id = run.info.run_id
    try:
        now = time.time_ns() // 1_000_000
        client.log_batch(
            run_id,
            params=[Param(k, str(v)) for k, v in params.items()],
            metrics=[Metric(k, float(v), now, 0) for k, v in metrics.items()],
            tags=[RunTag(k, str(v)) for k, v in tags.items()],
        )
        if artifacts:
            publish(client, run_id, artifacts)
        elif evidence is not None:
            client.log_dict(run_id, evidence, "evidence.json")
    except Exception:
        client.set_terminated(run_id, "FAILED")
        raise
    client.set_terminated(run_id)
    return run_id


def publish_gates(client, environment, state, events, *, files=None):
    """Record the observed comparison separately from any registered training run."""
    gates = [
        e
        for e in events
        if e["event"] in ("gate_pass", "gate_fail") and e["date"].startswith("2018-")
    ]
    exp = None
    for event in gates:
        d = json.loads(event["details"])
        if not d.get("gate_start") or not d.get("gate_end"):
            continue  # Legacy events do not establish the evaluation window.
        if exp is None:
            exp = experiment(client, "gates")
        candidate, champion = d["candidate_pinball"], d["champion_pinball"]
        metrics = {
            "candidate_pinball": candidate,
            "champion_pinball": champion,
            "tolerance_pct": 100 * state["policy"]["gate"]["tolerance"],
            "gate_days": d["gate_days"],
        }
        if champion:
            metrics["delta_pct"] = 100 * (candidate - champion) / champion
        verdict = "pass" if event["event"] == "gate_pass" else "fail"
        record(
            client,
            exp,
            f"{event['date']} · {environment} · {verdict}",
            {
                "environment": environment,
                "decision_date": event["date"],
                **(
                    {"candidate_spec": json.dumps(d["candidate_spec"], sort_keys=True)}
                    if "candidate_spec" in d
                    else {}
                ),
                "refit_days": state["policy"]["gate"]["refit_days"],
                "tolerance": state["policy"]["gate"]["tolerance"],
                **{k: d[k] for k in ("gate_start", "gate_end", "model_kind", "reason")},
            },
            metrics,
            {
                "origin": "committed_gate",
                "verdict": verdict,
                "mlflow.note.content": "Committed rolling gate. Lower pinball wins. Delta uses rounded event scores. A pass only authorizes shadow evaluation.",
                "initial_run": state["runs"][state["initial_version"]]["run_id"],
            },
            artifacts=files(event) if files else None,
        )


def publish_selection(client, reports, tags, specs, fits, protocol, *, files=None):
    """Log each fitted model/input set once, with the relevant comparison evidence."""
    groups = {
        g: experiment(client, g) for g in ("selection", "enrichment", "screening")
    }
    shortlists = reports["shortlists"]["Primary predictors"].to_dict()
    ledger = reports["conditional"]
    variants = {}
    for model, row in reports["enrichment"].iterrows():
        if row["Gain [95% interval]"] != "Same inputs":
            features = shortlists[model] + ", " + row["Additions"]
            variants[model, frozenset(features.split(", "))] = row
    for model, cols, metrics in fits:
        features = ", ".join(cols) or "Training quantiles"
        spec = specs[model]
        params = {
            **protocol,
            "model": model,
            "features": features,
            "n_features": len(cols),
            "runtime": runtime(),
            "model_spec": json.dumps(spec, sort_keys=True),
            **{f"hp_{k}": v for k, v in spec.get("params", {}).items()},
        }
        group, name, evidence = "screening", f"{model} · {features}", None
        variant = variants.get((model, frozenset(cols)))
        if model not in shortlists or set(features.split(", ")) == set(
            shortlists[model].split(", ")
        ):
            group, name = "selection", model
            row = reports["selection"].loc[model]
            if not math.isclose(row["Pinball"], metrics["pinball"], abs_tol=1e-6):
                raise ValueError(f"Shortlist score mismatch for {name}")
            metrics = {
                **metrics,
                "below_q10_pct": row["Below Q10 %"],
                "above_q90_pct": row["Above Q90 %"],
            }
            evidence = {
                "conditional": json.loads(
                    ledger[ledger.index == model].to_json(orient="records")
                )
            }
        elif variant is not None:
            group, name = "enrichment", f"{model} · {variant['Variant']}"
            params["additions"] = variant["Additions"]
            base = variant["Shortlist pinball"]
            if not math.isclose(
                variant["Variant pinball"], metrics["pinball"], abs_tol=1e-6
            ):
                raise ValueError(f"Variant score mismatch for {name}")
            metrics = {
                **metrics,
                "baseline_pinball": base,
                "gain_pct": 100 * (base - metrics["pinball"]) / base,
                "delta_mae": variant["Δ MAE"],
                "delta_coverage_pp": variant["Δ coverage (pp)"],
            }
            evidence = json.loads(variant.to_json())
        record(
            client,
            groups[group],
            name,
            params,
            metrics,
            {
                **tags,
                "mlflow.note.content": "Rolling development study. Lower pinball is better. Coverage is a fraction for Q10–Q90. Inputs are study column names.",
            },
            evidence=evidence,
            artifacts=files(model, cols) if files else None,
        )
