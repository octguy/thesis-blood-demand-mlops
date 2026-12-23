"""Record study fits in MLflow.

Notebook and hospital fits go to a store under data/private_reports/, which git ignores. They are
never traced. Predictions read from the study cache create no run.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from _selection_core import clean_quantiles, score_predictions
from _selection_study import StudyRunner, study_forecaster

BASELINE_LABELS = {"weekday_avg": "WeekdayAvg + ResQ", "ma7": "MA7 + ResQ"}


def local_store(root: Path) -> tuple[str, str]:
    """Return the tracking URI and artifact location shared by local studies."""
    folder = Path(root).resolve() / "data/private_reports/.selection_tracking"
    folder.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{folder / 'mlflow.db'}", (folder / "artifacts").as_uri()


def fit_params(runner: StudyRunner, kind: str, cols) -> dict:
    return {
        "model": {**runner.models, **BASELINE_LABELS}[kind],
        "features": ", ".join(cols),
        "refit_every_days": runner.refit_days,
        **{f"hp_{k}": v for k, v in study_forecaster(kind).base.get("params", {}).items()},
    }


def log_result(client, run_id, actual: pd.Series, predicted) -> None:
    """Log scores and the exact predictions they came from."""
    scored = pd.DataFrame(
        clean_quantiles(predicted),
        columns=["lower", "forecast", "upper"],
        index=actual.index.rename("date"),
    ).assign(actual=actual)
    for key, value in score_predictions(actual, predicted).items():
        client.log_metric(run_id, key, value)
    client.log_text(run_id, scored.to_csv(float_format="%.17g"), "predictions.csv")


def _local_experiment(root, name):
    from mlflow import MlflowClient

    uri, artifacts = local_store(root)
    client = MlflowClient(uri)  # leaves the notebook's global tracking URI alone
    experiment = client.get_experiment_by_name(name)
    if experiment:
        return client, experiment.experiment_id
    return client, client.create_experiment(name, artifact_location=f"{artifacts}/{name}")


def _record(client, experiment_id, name, tags, params, finish) -> str:
    from bloodcast import development
    from bloodcast.pipeline import _git_commit
    from bloodcast.tracking import runtime

    run_id = client.create_run(experiment_id, run_name=name, tags={**tags, **development.tags()}).info.run_id
    try:
        for key, value in {**params, "git_commit": _git_commit(), "runtime": runtime()}.items():
            client.log_param(run_id, key, value)
        finish(run_id)
    except BaseException:
        client.set_terminated(run_id, "FAILED")
        raise
    client.set_terminated(run_id)
    return run_id


def track_local_fits(runner: StudyRunner, root: Path, origin: str) -> StudyRunner:
    """Record every newly computed rolling fit. Parallel fitting and the cache are unchanged."""
    client, experiment_id = _local_experiment(root, "notebook-predictor-fits")

    def record(product, kind, cols, predicted):
        params = fit_params(runner, kind, cols)
        actual = runner.targets[product]
        _record(
            client, experiment_id, f"{product} · {params['model']}",
            {"study_role": "fit", "origin": origin},
            {
                "product": product,
                **params,
                "inputs_sha256": runner.fingerprint(product, kind, cols),
                "evaluation_start": str(actual.index[0].date()),
                "evaluation_end": str(actual.index[-1].date()),
            },
            lambda run_id: log_result(client, run_id, actual, predicted),
        )

    runner.record_fit = record
    return runner


def record_exploratory_fit(root, model, series, history, params, metrics) -> str:
    """Record a descriptive fit that produces plots but no forecast evaluation."""
    import hashlib

    client, experiment_id = _local_experiment(root, "exploratory-fits")
    digest = hashlib.sha256(history.to_csv(index=False, float_format="%.17g").encode()).hexdigest()

    def finish(run_id):
        for key, value in metrics.items():
            client.log_metric(run_id, key, value)

    return _record(
        client, experiment_id, f"{series} · {model}", {"study_role": "exploration"},
        {"model": model, "series": series, "n_days": len(history), "inputs_sha256": digest, **params},
        finish,
    )
