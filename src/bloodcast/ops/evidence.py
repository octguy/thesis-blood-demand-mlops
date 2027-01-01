"""Evidence from the actual training and gate evaluations."""

import json
from contextlib import suppress
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

import mlflow
import pandas as pd

from ..artifacts import (
    FoldArchive,
    code_sha256,
    configuration,
    csv_bytes,
    json_bytes,
    publish,
)
from ..pipeline import _file_sha256, _git_commit
from .. import development, privacy
from ..run_tags import VERSION
from ..tracking import algorithm, environment_snapshot, model_name, model_tags
from . import baseline, records


def public(ctx):
    return ctx.pcfg["source"]["name"] == "zenodo_platelet" and not privacy.is_private(
        ctx.pcfg["source"], ctx.ops["pipeline_config"]
    )


def fit_params(ctx, before, train, tuned=False, window=None):
    """Account for each day once, at the fit cutoff even for a candidate registered later. `tuned`: the last step of this version
    added trees learned from new days; the days counted here are those of all its steps together."""
    if not public(ctx) or ctx.source_rows is None:
        return {}
    source = ctx.source_rows.index
    seen = source[source < before]
    reach = lambda index: int(((index < before) & (index >= (index[0] if window is None else before - pd.Timedelta(days=window)))).sum())  # noqa: E731
    days, features = reach(ctx.total.index), reach(ctx.frame.index)
    return {
        "fit_as_of": str(before.date()), "fit_method": "fine_tuned" if tuned else "from_scratch", "train_window": f"new days after {'an expanding history' if window is None else f'the last {window} days'}" if tuned else "expanding" if window is None else f"the last {window} days",
        "source_start": str(seen[0].date()), "source_end": str(seen[-1].date()), "n_source": len(seen),
        "history_days": days, "excluded_features": days - features, "excluded_labels": features - len(train),
    }


def training_experiment(name, private, evaluations=None):
    """Select the training experiment. Private artifacts may only be written to PRIVATE_REPORTS.

    Return False when an existing private experiment (training or evaluations) stores artifacts elsewhere: its
    runs still record parameters and scores, but no bundle containing daily values. `evaluations`: the name of that
    experiment, if the configuration gives one.
    """
    client = mlflow.MlflowClient()
    if private and client.get_experiment_by_name(name) is None:
        location = privacy.PRIVATE_REPORTS / "mlflow-artifacts" / name
        client.create_experiment(name, artifact_location=location.as_uri())
    experiment = mlflow.set_experiment(name)
    if not private:
        return True
    # A missing evaluations experiment is created next to this one, see auxiliary_experiment.
    evaluations = client.get_experiment_by_name(evaluations or f"{name}-evaluations")
    return all(_stored_privately(e.artifact_location) for e in (experiment, evaluations) if e is not None)


def _stored_privately(uri):
    parsed = urlsplit(uri)
    return parsed.scheme in ("", "file") and Path(unquote(parsed.path)).resolve().is_relative_to(
        privacy.PRIVATE_REPORTS
    )


RETENTION_TAG = "bloodcast.trace_retention"


def trace_policy(ops):
    """(share of forecasts traced, retention tag). Without the `tracing` key: 5 %, deleted after 30 days."""
    cfg = ops.get("tracing") or {}
    days = cfg.get("retention_days", 30)
    if days not in (None, 30):
        raise ValueError("tracing.retention_days must be 30, or null to keep every trace")
    rate = float(cfg.get("inference_sample_rate", 0.05))
    if not 0 <= rate <= 1:
        raise ValueError("tracing.inference_sample_rate must be between 0 and 1")
    return rate, "keep" if days is None else "inference-30d"


def _tag_retention(client, experiment, wanted):
    """`keep` is final: a default or older configuration never makes kept traces deletable again."""
    if experiment.tags.get(RETENTION_TAG) not in ("keep", wanted):
        client.set_experiment_tag(experiment.experiment_id, RETENTION_TAG, wanted)


def auxiliary_experiment(ctx, suffix):
    client = ctx.registry.client
    tags = {RETENTION_TAG: trace_policy(ctx.ops)[1]} if suffix == "inference" else None
    base = ctx.ops["experiment"]
    name = records.experiment_name(ctx.ops, suffix)
    page = records.page(ctx.ops, suffix) if suffix in records.SUFFIXES and public(ctx) else None
    experiment = client.get_experiment_by_name(name)
    if experiment is not None:
        if tags:
            _tag_retention(client, experiment, tags[RETENTION_TAG])
        if page:
            with suppress(mlflow.exceptions.MlflowException):  # an evaluation is part of a night, and its page is not
                records.complete(client, experiment, page)
        return experiment.experiment_id
    parent = client.get_experiment_by_name(base)
    uri = parent.artifact_location
    location = None if uri.startswith("mlflow-artifacts:") else f"{uri.rstrip('/')}-{suffix}"
    try:
        return client.create_experiment(
            name, artifact_location=location,
            tags=tags or page,
        )
    except mlflow.exceptions.MlflowException:
        experiment = client.get_experiment_by_name(name)
        if experiment is None:
            raise
        if tags:  # another process created it, maybe under another configuration
            _tag_retention(client, experiment, tags[RETENTION_TAG])
        return experiment.experiment_id


def evaluate(ctx, backtest, hist, start, refit_days, end=None, model_cfg=None, *, day, phase="quality_gate", champion=None):
    """Record every rolling evaluation as its own MLflow run, including candidates that fail."""
    stream, spec = BytesIO(), model_cfg or ctx.ops["model"]
    begins, ends = pd.Timestamp(start), pd.Timestamp(end) if end is not None else hist.index[-1]
    first = phase == "initial_validation"
    common, kind = records.labels(ctx, "evaluation", day, trigger="initial" if first else "", outcome="scored"), algorithm(spec.get("kind"), spec.get("name"))
    with (
        mlflow.start_run(
            experiment_id=auxiliary_experiment(ctx, "evaluations"), run_name=records.run_name(day, "candidate", "reference year" if first else "scored"),
            nested=mlflow.active_run() is not None, tags={"phase": phase, **(model_tags(kind) if public(ctx) else {}), **development.tags(), **common},
        ) as run,
        FoldArchive(stream) as capture,
    ):
        attempt_id = run.info.run_id
        if public(ctx):  # hospital runs carry no dataset input
            ctx.registry.client.log_inputs(attempt_id, [records.dataset(ctx, ctx.data, records.data_version(ctx), "evaluation", begins, ends)])
        mlflow.log_params({
            "evaluation_start": str(begins.date()), "evaluation_end": str(ends.date()),
            "refit_days": refit_days, "score_precision": "full",
            "model_spec": json_bytes(spec).decode(),
            "model_kind": model_name(kind),
            **({"compared_with": records.shown_version(champion)} if champion else {}),
            **records.fixed(ctx, day), **(getattr(ctx, "identity", None) or {}),
        })
        preds = backtest(ctx, hist, start, refit_days, end, model_cfg, capture=capture)
        simple = baseline.score(ctx, preds.index)
        mlflow.log_metrics({"pinball": ctx.scorer.period(preds[ctx.quantiles]), "days": len(preds), **({} if simple is None else {"average_pinball": simple})})
    if not ctx.save_bundles:
        return preds, {}
    return preds, {
        "evaluation-attempt.json": json_bytes({"run_id": attempt_id, "phase": phase}),
        **({"gate-id.json": json_bytes(attempt_id)} if phase == "quality_gate" else {}),
        "fold-models.zip": stream.getvalue(),
        **origin(ctx, spec, hist.index[-1], champion_version=champion,
                 evaluation_start=str(pd.Timestamp(start).date()), refit_every_days=refit_days),
        "inputs.csv": csv_bytes(hist.rename_axis("date"), index=True),
    }


def origin(ctx, spec, last_day, **more):
    """The environment and the configuration of a fitted model, whose inputs end on `last_day`."""
    return {
        "environment.json": json_bytes(environment_snapshot()),
        "configuration.json": json_bytes({
            "pipeline": configuration(ctx.pcfg),
            "operations": configuration(ctx.ops),
            # In the order of the settings, which decides between equal scores. The keys of this file are sorted.
            **({"model_pool_order": list(pool)} if (pool := (ctx.ops.get("policy") or {}).get("models")) else {}),
            "model": spec,
            "source_sha256": _file_sha256(ctx.pcfg["source"]["path"]),
            "git_commit": _git_commit(),
            "code_sha256": code_sha256(),
            "identity": getattr(ctx, "identity", None),
            "excluded_dates": sorted(str(d.date()) for d in ctx.imputed if d <= last_day),
            **more,
        }),
    }


def scores(ctx, preds, *, champion=None, served=None):
    table = preds[ctx.quantiles].copy()
    table.columns = ["lower", "forecast", "upper"]
    table["actual"] = ctx.total.reindex(table.index)
    table["pinball"] = ctx.scorer._loss(table.actual, preds[ctx.quantiles])
    table["covered"] = table.actual.between(table.lower, table.upper)
    if champion is not None:
        table[["champion_lower", "champion_forecast", "champion_upper"]] = champion[
            ctx.quantiles
        ]
        table["champion_pinball"] = ctx.scorer._loss(
            table.actual, champion[ctx.quantiles]
        )
    if served is not None:
        table[["served_lower", "served_upper"]] = served
        table["served_covered"] = table.actual.between(
            table.served_lower, table.served_upper
        )
    return csv_bytes(table.rename_axis("date"), index=True)


def stage_gate(ctx, files, champion, candidate, incumbent, passed):
    """Keep artifact writes tied to the committed event and retry after tracking errors."""
    if not files:
        return
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED, compresslevel=3) as archive:
        for name, payload in {
            **files,
            "predictions.csv": scores(ctx, candidate, champion=incumbent),
            "decision.json": json_bytes(
                {
                    "passed": bool(passed),
                    "champion": champion,
                    "champion_run": ctx.store.get_state()["runs"][champion]["run_id"],
                }
            ),
        }.items():
            archive.writestr(name, payload)
    ctx.store.conn.execute(
        "INSERT INTO gate_evidence(event_row, files) VALUES ((SELECT MAX(rowid) FROM model_events), ?)",
        (stream.getvalue(),),
    )


def gate_files(row):
    if row["files"] is None:
        return None
    with ZipFile(BytesIO(row["files"])) as archive:
        return {f: archive.read(f) for f in archive.namelist()}


def publish_gate_attempts(ctx, gates, decisions):
    """Attach committed decisions and fold evidence to the actual evaluation runs. `decisions`: lineage.Decisions."""
    for gate in gates:
        files = gate_files(gate)
        if files is None or "evaluation-attempt.json" not in files:
            continue
        client, run_id = ctx.registry.client, json.loads(files["evaluation-attempt.json"])["run_id"]
        said, d = decisions.id[gate["rowid"]], json.loads(gate["details"])
        version, verdict = decisions.version.get(said, d.get("champion_version", "")), "passed" if gate["event"] == "gate_pass" else "failed"
        for key, value in {**records.labels(ctx, "evaluation", gate["date"], trigger=records.trigger(d.get("reason", "")), outcome=verdict, decision=said),
                           "mlflow.runName": records.run_name(gate["date"], version, verdict if verdict == "passed" else "kept, candidate failed"),
                           "mlflow.note.content": "Đạt thì ứng viên mới được chạy thử, chưa được dùng. Mỗi đợt kiểm tra dùng một mô hình riêng, chỉ học từ dữ liệu trước đợt đó."}.items():
            if key != "config_file":
                client.set_tag(run_id, key, value)
        numbers = {"champion_pinball": d.get("champion_pinball"), "tolerance_pct": None if (limit := d.get("tolerance")) is None else 100 * limit,
                   VERSION: int(version) if str(version).isdigit() else None}
        for key, value in numbers.items():
            if value is not None:
                client.log_metric(run_id, key, float(value))
        publish(ctx.registry.client, run_id, files)
