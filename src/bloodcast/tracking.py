"""Named MLflow views and replay-safe publication of measured evaluation results."""

from __future__ import annotations

import hashlib
import json
import math
import time


# Keep comparable units together. A gate is an evaluation, even when training stops.
VIEWS = {
    "backtest": (
        "Backtest",
        "params.series params.model metrics.mae metrics.rmse metrics.pinball params.range metrics.interval_score metrics.coverage",
    ),
    "screening": (
        "Sàng lọc biến",
        "params.model params.n_features metrics.pinball metrics.mae metrics.coverage_80 metrics.mean_width params.features",
    ),
    "selection": (
        "Chọn mô hình",
        "metrics.pinball metrics.mae metrics.rmse metrics.coverage metrics.width params.features",
    ),
    "enrichment": (
        "Bổ sung biến",
        "params.model metrics.baseline_pinball metrics.variant_pinball metrics.gain_pct params.additions",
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


def experiment(client, group):
    from mlflow.exceptions import MlflowException

    label, fields = VIEWS[group]
    name = f"zenodo-2018-{group}"
    columns = {"tags.`origin`": 150}
    for field in fields.split():
        namespace, key = field.split(".")
        columns[f"{namespace}.`{key}`"] = max(110, len(key) * 8 + 24)
    tags = {
        "mlflow.experimentKind": "custom_model_development",
        "mlflow.note.content": f"{label} · Zenodo 14651033 · Development 2018",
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


def record(client, experiment_id, name, params, metrics, tags, *, evidence=None):
    """Retry a report import or committed gate without duplicating finished evidence."""
    from mlflow.entities import Metric, Param, RunTag

    if not metrics or not all(math.isfinite(v) for v in metrics.values()):
        raise ValueError(f"Missing or invalid metrics for {name}")
    payload = json.dumps(
        [name, params, metrics, tags, evidence], sort_keys=True, allow_nan=False
    )
    digest = hashlib.sha256(payload.encode()).hexdigest()
    found = client.search_runs(
        [experiment_id],
        f"tags.evidence_sha256 = '{digest}' AND attributes.status = 'FINISHED'",
        max_results=1,
    )
    if found:
        return found[0].info.run_id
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
        if evidence is not None:
            client.log_dict(run_id, evidence, "evidence.json")
    except Exception:
        client.set_terminated(run_id, "FAILED")
        raise
    client.set_terminated(run_id)
    return run_id


def publish_gates(client, environment, state, events):
    """Record the observed comparison separately from any registered training run."""
    gates = [
        e
        for e in events
        if e["event"] in ("gate_pass", "gate_fail") and e["date"].startswith("2018-")
    ]
    if not gates:
        return
    exp = experiment(client, "gates")
    for event in gates:
        d = json.loads(event["details"])
        if not d.get("gate_start") or not d.get("gate_end"):
            continue  # Legacy events do not establish the evaluation window.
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
                **{k: d[k] for k in ("gate_start", "gate_end", "model_kind", "reason")},
            },
            metrics,
            {
                "origin": "committed_gate",
                "verdict": verdict,
                "initial_run": state["runs"][state["initial_version"]]["run_id"],
            },
        )
