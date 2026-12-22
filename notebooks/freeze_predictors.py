"""Generate development-only predictor proposals and evidence, or check a catalog offline."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import yaml
from _selection_core import QUANTILES, STUDY_FEATURES
from _selection_study import (
    StudyRunner,
    run_backward_verification,
    run_baseline_scores,
    run_combinations,
    run_enrichment_tests,
    run_extensive_audit,
    run_individual_core,
    run_stage1_solo,
    study_forecaster,
)
from _study_sources import find_repo_root, hospital_source, zenodo_source


def feature_name(column: str) -> str:
    """Map paper labels to the columns produced by bloodcast.features."""
    if column.startswith("weather_"):
        return "exog_" + column.removeprefix("weather_")
    return {"yesterday_Usage": "lag_1", "lastWeek_Usage": "roll_sum_7"}.get(
        column, column
    )


def analyze_candidates(runner: StudyRunner, product: str, *, benchmarks=False):
    solo, _ = run_stage1_solo(runner)
    core, _ = run_individual_core(runner, solo)
    bundles, _, general, _ = run_combinations(runner, solo, core)
    selected = run_backward_verification(runner, solo, general)["selected"]
    ledger = run_extensive_audit(runner, solo, selected, bundles)["ledger"]
    enriched, challengers, promising = run_enrichment_tests(runner, selected, ledger)
    catalog, scores, _ = run_baseline_scores(runner, selected, challengers, promising)
    if benchmarks:
        from _selection_study import run_group_first_benchmarks
        from _study_sources import GROUP_FIRST_BENCHMARKS

        run_group_first_benchmarks(runner, selected, GROUP_FIRST_BENCHMARKS)
    ledger["Feature"] = ledger["Column"].map(feature_name)
    candidates = {}
    for kind in runner.models:
        candidates[kind] = {
            "status": "proposed",
            **study_forecaster(kind).base,
            "columns": [feature_name(c) for c in selected[product, kind]],
        }
    _, weather, _, start, cutoff = runner.sources[product]
    columns = {c for spec in candidates.values() for c in spec["columns"]}
    lags = sorted(int(c[4:]) for c in columns if c.startswith("lag_"))
    config = {
        "product": product,
        "development_start": start,
        "holdout_start": cutoff,
        "refit_every_days": runner.refit_days,
        "quantiles": list(QUANTILES),
        "features": {
            "lags": lags,
            "rolling_windows": [7, 28] if {"lag_28", "roll_mean_28"} & columns else [7],
            "rolling_sums": [7],
            **STUDY_FEATURES,
            "exogenous": list(weather.columns) if weather is not None else [],
        },
        "candidates": candidates,
    }
    return config, {
        "selection": scores.loc[product].sort_values("Pinball"),
        "shortlists": catalog.loc[product],
        "conditional": ledger.set_index(["Product", "Model"]).loc[product],
        "enrichment": enriched.set_index(["Product", "Model"]).loc[product],
    }


def select_candidates(runner: StudyRunner, product: str):
    config, reports = analyze_candidates(runner, product)
    return config, reports["selection"]


def write_proposal(path: Path, config: dict) -> Path:
    text = (
        "# Development proposal only. Review evidence and set status: approved per entry.\n"
        "# Copy an entry under a new name for a variant. Record the rationale in notes.\n"
        + yaml.safe_dump(config, sort_keys=False)
    )
    if path.exists() and path.read_text(encoding="utf-8") != text:
        # Never replace a developer's changes, including comments and named alternatives.
        path = path.with_name(path.name.replace("_candidates.yaml", "_proposals.yaml"))
    path.write_text(text, encoding="utf-8")
    return path


def check_catalog(config: dict, root: Path, name: str = "") -> int:
    """Exercise the real feature builder and MLflow wrapper without a registry or labels."""
    from bloodcast.features import build_features
    from bloodcast.models import make_model, quantile_model_spec
    from bloodcast.ops.candidates import validate_candidate
    from bloodcast.ops.registry import FeatureModel

    entries = config.get("candidates")
    if not isinstance(entries, dict) or not entries or (name and name not in entries):
        raise ValueError(
            "Expected a non-empty candidates mapping and a valid candidate name"
        )
    features = dict(config["features"])
    if features.get("same_day_exogenous") or any(
        k < 1 for k in features.get("lags", [])
    ):
        raise ValueError("Only past demand and lagged exogenous inputs are permitted")
    if features.get("holidays_file"):
        path = root / features["holidays_file"]
        features["holidays"] = yaml.safe_load(path.read_text(encoding="utf-8"))[
            "holidays"
        ]
    if config.get("quantiles") != list(QUANTILES):
        raise ValueError("Expected study quantiles Q10, Q50, Q90")
    dates = pd.date_range("2016-01-01", periods=180)
    y = pd.Series(np.random.default_rng(42).poisson(20, len(dates)), index=dates)
    weather = pd.DataFrame(1.0, index=dates, columns=features.get("exogenous", []))
    frame = build_features(y, weather, features)
    for key in [name] if name else entries:
        spec = entries[key]
        validate_candidate(spec, frame.columns, preview=True)
        model = make_model(quantile_model_spec(spec, list(QUANTILES))).fit(
            frame.iloc[:-1]
        )
        wrapper = FeatureModel(model)
        if "columns" in spec and wrapper.columns != spec["columns"]:
            raise ValueError(f"{key}: required_columns differ from declared columns")
        pred = wrapper.predict(None, frame.iloc[-1:].drop(columns="y"))
        if (
            pred.shape != (1, 3)
            or not np.isfinite(pred).all()
            or (np.diff(pred) < 0).any()
        ):
            raise ValueError(f"{key}: invalid quantile prediction")
    return 1 if name else len(entries)


def track_study(uri, runner, reports, product, revision, data_sha256, study_id, fit_runs):
    import mlflow
    from _selection_core import score_predictions

    from bloodcast.artifacts import csv_bytes, json_bytes
    from bloodcast.tracking import publish_selection, study_inventory

    labels = {**runner.models, "weekday_avg": "WeekdayAvg + ResQ", "ma7": "MA7 + ResQ"}
    kinds = {label: kind for kind, label in labels.items()}
    y = runner.targets[product]
    protocol = {
        "evaluation_start": str(y.index[0].date()),
        "evaluation_end": str(y.index[-1].date()),
        "refit_every_days": runner.refit_days,
        "bootstrap_seed": runner.seed,
        "bootstrap_samples": runner.n_boot,
        "block_days": runner.block_days,
    }
    fits = [
        (labels[k], cols, score_predictions(y, pred))
        for (_, k, cols), pred in runner.predictions_by_columns.items()
    ]

    def files(label, cols):
        kind = kinds[label]
        X, history, names = runner.design(product, cols)
        forecaster = study_forecaster(kind)
        frame = forecaster.features(X[names]).assign(y=history).loc[: y.index[-1]]
        pred = runner.predictions_by_columns[product, kind, tuple(names)]
        scored = pd.DataFrame(
            pred, index=y.index, columns=["lower", "forecast", "upper"]
        ).assign(actual=y)
        return {
            "configuration.json": json_bytes(
                {
                    **protocol,
                    "product": product,
                    "data_sha256": data_sha256,
                    "model": forecaster.spec_for(X[names]),
                }
            ),
            "fold-models.zip": runner.fold_archive(product, kind, names),
            "inputs.csv": csv_bytes(frame.rename_axis("date"), index=True),
            "predictions.csv": csv_bytes(scored.rename_axis("date"), index=True),
        }

    mlflow.set_tracking_uri(uri)
    client = mlflow.MlflowClient()
    publish_selection(
        client,
        reports,
        {
            "origin": "rerun",
            "study_id": study_id,
            "git_commit": revision,
            "source_sha256": data_sha256,
        },
        {label: study_forecaster(k).base for k, label in labels.items()},
        fits,
        protocol,
        files=files,
        fit_runs=fit_runs,
    )
    study_inventory(client, apply=True)


def run_tracked_study(uri, root, product, revision, source_path, *, artifact_location=None):
    """Track original data preparation and every fit before classifying its use."""
    import mlflow
    from _selection_core import clean_quantiles, score_predictions

    from bloodcast.pipeline import _file_sha256
    from bloodcast.tracking import trace_work, tracked_attempt

    mlflow.set_tracking_uri(uri)
    name = "zenodo-2018-predictor-fit-attempts"
    client = mlflow.MlflowClient()
    experiment = client.get_experiment_by_name(name)
    experiment_id = (
        experiment.experiment_id if experiment else client.create_experiment(name, artifact_location=artifact_location)
    )
    mlflow.set_experiment(experiment_id=experiment_id)
    fit_runs = {}
    with TemporaryDirectory() as tmp, tracked_attempt(run_name="Predictor study") as parent:
        study_id = parent.info.run_id
        with trace_work("predictor study inputs", enabled=True, run_id=study_id):
            source_sha = _file_sha256(source_path)
            mlflow.log_params({"git_commit": revision, "source_sha256": source_sha})
            runner = StudyRunner.from_sources({product: zenodo_source(root)}, repo=root)
        runner.archive_dir = Path(tmp)
        labels = {**runner.models, "weekday_avg": "WeekdayAvg + ResQ", "ma7": "MA7 + ResQ"}

        def track_fit(target, kind, cols, compute):
            label = labels[kind]
            with tracked_attempt(run_name=label, nested=True, tags={"study_role": "fit"}) as run:
                mlflow.log_params({
                    "model": label, "features": ", ".join(cols),
                    "refit_every_days": runner.refit_days,
                    **{f"hp_{k}": v for k, v in study_forecaster(kind).base.get("params", {}).items()},
                })
                with trace_work("predictor fit", enabled=True, run_id=run.info.run_id):
                    predicted = compute()
                actual = runner.targets[target]
                scored = pd.DataFrame(
                    clean_quantiles(predicted), columns=["lower", "forecast", "upper"],
                    index=actual.index.rename("date"),
                ).assign(actual=actual)
                mlflow.log_metrics(score_predictions(actual, predicted))
                mlflow.log_text(scored.to_csv(float_format="%.17g"), "predictions.csv")
                fit_runs[label, tuple(cols)] = run.info.run_id
                return predicted

        runner.track_fit = track_fit
        proposed, reports = analyze_candidates(runner, product, benchmarks=True)
        track_study(uri, runner, reports, product, revision, source_sha, study_id, fit_runs)
        return proposed, reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--hospital",
        action="store_true",
        help="Use local data and private outputs only",
    )
    parser.add_argument(
        "--validate",
        nargs="?",
        const="",
        metavar="YAML",
        help="Smoke-test the default or specified catalog without approving it",
    )
    parser.add_argument(
        "--candidate-name", default="", help="Check just this named entry"
    )
    parser.add_argument(
        "--tracking-uri", help="Track fresh public Zenodo development fits in MLflow"
    )
    args = parser.parse_args()
    if args.tracking_uri and (args.hospital or args.validate is not None):
        parser.error("Tracking requires a public Zenodo study")
    root = find_repo_root()
    if args.hospital:
        product, prefix = "Hospital red cells", "hospital"
        config = root / "configs/hospital_candidates.yaml"
        output = root / "data/private_reports"
    else:
        product, prefix = "Zenodo platelets", "zenodo"
        config = root / "configs/public/zenodo_candidates.yaml"
        output = root / "reports"

    if args.validate is not None:
        path = Path(args.validate) if args.validate else config
        count = check_catalog(
            yaml.safe_load(path.read_text(encoding="utf-8")), root, args.candidate_name
        )
        print(
            f"Validated {count} candidate(s) on synthetic data. No approval or registration."
        )
        return
    if args.candidate_name:
        parser.error("--candidate-name requires --validate")
    if not args.hospital:
        from _study_sources import public_zenodo_path, zenodo_config

        from bloodcast.pipeline import _git_commit
        from bloodcast.privacy import is_private

        cfg = zenodo_config(root)
        revision = _git_commit()
        if (
            is_private(cfg)
            or cfg["name"] != "zenodo_platelet"
            or revision.endswith("-dirty")
            or revision == "unknown"
        ):
            parser.error(
                "Use a clean checkout and public Zenodo source for tracked fits"
            )
        local = root / "data/private_reports/.selection_tracking"
        if not args.tracking_uri:
            local.mkdir(parents=True, exist_ok=True)
        proposed, reports = run_tracked_study(
            args.tracking_uri or f"sqlite:///{local / 'mlflow.db'}",
            root, product, revision, public_zenodo_path(root, cfg),
            artifact_location=None if args.tracking_uri else (local / "artifacts").as_uri(),
        )
        if args.tracking_uri:
            return
    else:
        runner = StudyRunner.from_sources(
            {product: hospital_source(root)},
            cache_dir=root / "data/private_reports/.selection_cache",
            repo=root,
        )
        proposed, reports = analyze_candidates(runner, product)
    proposed["features"]["holidays_file"] = (
        "configs/holidays_vn.yaml" if args.hospital else "configs/holidays_cn.yaml"
    )
    print(write_proposal(config, proposed))
    output.mkdir(parents=True, exist_ok=True)
    for label, table in reports.items():
        path = output / f"{prefix}_{label}.csv"
        table.to_csv(path, float_format="%.6f")
        print(path)


if __name__ == "__main__":
    main()
