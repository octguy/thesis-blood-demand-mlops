"""Track the fixed nine-candidate Zenodo development comparison in a new workspace."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from contextlib import suppress
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import mlflow
import numpy as np
import pandas as pd
import yaml
from _selection_core import clean_quantiles, score_predictions
from _selection_study import MODELS, StudyRunner, study_forecaster
from _study_sources import (
    find_repo_root,
    public_zenodo_path,
    zenodo_config,
    zenodo_source,
)
from mlflow.models import infer_signature
from threadpoolctl import threadpool_limits

from bloodcast import artifacts
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.ops.registry import FeatureModel
from bloodcast.pipeline import _file_sha256, _git_commit
from bloodcast.tracking import (
    PILOT_EXPERIMENT,
    pilot_view_tags,
    study_inventory,
    trace_work,
    tracked_attempt,
)

MODEL_LABELS = {
    **MODELS,
    "weekday_avg": "WeekdayAvg + ResQ",
    "ma7": "MA7 + ResQ",
}
PRODUCT = "Zenodo platelets"
DATA_RELATIVE = Path("data/external/All16-19_feature+demand.csv")
DEVELOPMENT_ROWS = 1096
START, END = "2018-01-01", "2018-12-31"
REPRODUCTION_TOLERANCE = 1e-8
PILOT_FILES = (
    "requirements.lock.txt",
    "configs/public/zenodo_daily.yaml",
    "configs/public/zenodo_candidates.yaml",
    "configs/holidays_cn.yaml",
    "notebooks/_selection_core.py",
    "notebooks/_selection_study.py",
    "notebooks/_study_sources.py",
    "notebooks/track_model_pilot.py",
)


def source_snapshot(root, dest):
    """Preserve the original input records and exclude the 2019 holdout."""
    config = zenodo_config(root)
    source = public_zenodo_path(root, config)
    if config["start_date"] != "2016-01-01":
        raise ValueError("Unexpected public Zenodo source configuration")
    target = dest / DATA_RELATIVE
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as src:
        rows = list(islice(src, DEVELOPMENT_ROWS + 1))
    if len(rows) != DEVELOPMENT_ROWS + 1:
        raise ValueError("The public Zenodo development snapshot is incomplete")
    target.write_bytes(b"".join(rows))
    return target


def build_bundle(root, wheelhouse, work):
    if wheelhouse is None or not (wheels := sorted(wheelhouse.glob("*.whl"))):
        raise ValueError("Supply an offline wheelhouse for requirements.lock.txt")
    bundle = work / "source"
    source_snapshot(root, bundle)
    for relative in PILOT_FILES:
        target = bundle / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        source = root / relative
        if source.resolve() != source:
            raise ValueError(f"Refusing symlinked pilot dependency: {relative}")
        shutil.copyfile(source, target)
    files = (
        subprocess.check_output(
            ["git", "ls-files", "-z", "--", "src/bloodcast"], cwd=root
        )
        .decode()
        .split("\0")
    )
    for relative in (p for p in files if p.endswith(".py")):
        target = bundle / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        source = root / relative
        if source.resolve() != source:
            raise ValueError(f"Refusing symlinked pilot dependency: {relative}")
        shutil.copyfile(source, target)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-index",
            "--dry-run",
            "--ignore-installed",
            "--find-links",
            str(wheelhouse.resolve()),
            "-r",
            str(bundle / "requirements.lock.txt"),
        ],
        check=True,
    )
    (bundle / "platform.json").write_bytes(
        artifacts.json_bytes(
            {"python": platform.python_version(), "platform": platform.platform()}
        )
    )
    (bundle / "REPRODUCE.md").write_text(
        "# Reproduce the nine-candidate pilot\n\n"
        "The source snapshot contains public Zenodo 14651033 development data only "
        "(CC BY 4.0). Download reproduction.zip from the source run's Artifacts. "
        "Compare its SHA-256 with reproduction_sha256 in the run parameters. "
        "Extract into a new directory. From that directory, use the matching Python "
        "version shown in platform.json.\n\n"
        "```bash\n"
        "python3 -m venv .venv\n"
        ".venv/bin/python -m pip install --no-index --find-links wheels -r requirements.lock.txt\n"
        "PYTHONPATH=src .venv/bin/python notebooks/track_model_pilot.py "
        '--workspace /path/to/new-workspace --reference-uri "$SOURCE_MLFLOW_URI" '
        '--reference-run "$SOURCE_RUN_ID"\n'
        "```\n",
        encoding="utf-8",
    )
    package = work / "reproduction.zip"
    with ZipFile(package, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(bundle.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(bundle))
        for wheel in wheels:
            archive.write(wheel, f"wheels/{wheel.name}", compress_type=ZIP_STORED)
    return bundle, package


def pilot_columns(runner, catalog):
    if set(catalog["candidates"]) != set(MODELS):
        raise ValueError("The frozen catalog must contain the seven study models")
    if catalog["refit_every_days"] != runner.refit_days:
        raise ValueError("The pilot refit interval differs from the frozen catalog")
    if (catalog["development_start"], catalog["holdout_start"]) != (
        START,
        "2019-01-01",
    ):
        raise ValueError("The pilot dates differ from the frozen catalog")
    selected = {
        "weekday_avg": runner.families[PRODUCT]["Weekday"],
        "ma7": ("lastWeek_Usage",),
    }
    aliases = {"lag_1": "yesterday_Usage", "roll_sum_7": "lastWeek_Usage"}
    for kind, entry in catalog["candidates"].items():
        names = [
            aliases.get(name, name.removeprefix("exog_")) for name in entry["columns"]
        ]
        _, _, columns = runner.design(PRODUCT, names)
        # The frozen operational catalog and original study must describe the same model.
        spec = {
            k: v for k, v in entry.items() if k not in {"status", "columns", "notes"}
        }
        if spec != study_forecaster(kind).base:
            raise ValueError(f"{kind} differs from the frozen selection protocol")
        selected[kind] = columns
    return selected


def candidate(client, runner, kind, names, work, dataset, requirements, reference=None):
    label = MODEL_LABELS[kind]
    parent = mlflow.active_run()
    if parent is None:
        raise RuntimeError("Start the pilot protocol run before logging a candidate")
    with tracked_attempt(
        experiment_id=parent.info.experiment_id,
        run_name=label,
        nested=True,
        tags={"study_role": "candidate"},
    ) as run:
        run_id = run.info.run_id
        with trace_work("candidate evaluation", enabled=True, run_id=run_id) as span:
            mlflow.log_input(dataset, context="source")
            X, history, columns = runner.design(PRODUCT, names)
            forecaster = study_forecaster(kind)
            frame = forecaster.features(X[columns]).assign(y=history).loc[:END]
            dates = runner.targets[PRODUCT].index
            spec = forecaster.spec_for(X[columns])
            mlflow.log_params(
                {
                    "model": label,
                    "kind": kind,
                    "features": ", ".join(columns),
                    **{
                        f"hp_{k}": v
                        for k, v in forecaster.base.get("params", {}).items()
                    },
                }
            )
            archive = work / f"{kind}.zip"
            folds = FoldArchiveWithReference(archive)
            with folds as capture, threadpool_limits(limits=1):
                predictions = rolling_origin_quantiles(
                    frame,
                    spec,
                    START,
                    runner.refit_days,
                    evaluation_dates=dates,
                    capture=capture,
                )
                last_fit = folds.last
                fold_rows = folds.folds
            if span is not None:
                with suppress(Exception):
                    span.set_attribute(
                        "folds",
                        [
                            {"fold": row["fold"], "training_rows": row["training_rows"]}
                            for row in fold_rows
                        ],
                    )
            quantiles = clean_quantiles(predictions[list(forecaster.quantiles)])
            scored = pd.DataFrame(
                quantiles, index=dates, columns=["lower", "forecast", "upper"]
            ).assign(actual=predictions["y_true"])
            scores = score_predictions(predictions["y_true"], quantiles)
            if reference:
                verify_candidate(reference, scored, scores, archive)
                mlflow.set_tag("reproduced_run_id", reference[0].info.run_id)
            model, sample = last_fit
            date_column = "forecast_date" if kind == "weekday_avg" else None
            wrapper = FeatureModel(model, date_column=date_column)
            example = sample[wrapper.columns].head(1)
            if date_column:
                example = example.assign(
                    forecast_date=example.index.strftime("%Y-%m-%d")
                )
            info = mlflow.pyfunc.log_model(
                name=kind,
                python_model=wrapper,
                code_paths=[str(requirements.parent / "src/bloodcast")],
                input_example=example,
                signature=infer_signature(example, wrapper.predict(None, example)),
                tags={
                    "study_role": "last_evaluation_fold",
                    "qualification": "research",
                },
                pip_requirements=str(requirements),
            )
            mlflow.log_metrics(scores, model_id=info.model_id, dataset=dataset)
            artifacts.publish(
                client,
                run_id,
                {
                    "fold-models.zip": archive,
                    "predictions.csv": artifacts.csv_bytes(
                        scored.rename_axis("date"), index=True
                    ),
                    "configuration.json": artifacts.json_bytes(spec),
                    "model.json": artifacts.json_bytes(
                        {"model_id": info.model_id, "last_fold": fold_rows[-1]}
                    ),
                },
            )
    return label, scores["pinball"]


class FoldArchiveWithReference(artifacts.FoldArchive):
    """Keep only the final fitted fold for Logged Models."""

    def capture(self, model, fold, origin, train, test, predictions):
        super().capture(model, fold, origin, train, test, predictions)
        self.last = model, test


def verify_candidate(reference, scored, scores, archive):
    reference, expected = reference
    manifest = json.loads((expected / "manifest.json").read_text())
    for name in ("predictions.csv", "fold-models.zip"):
        if _file_sha256(expected / name) != manifest["files"][name]["sha256"]:
            raise ValueError(f"Reference file failed checksum validation: {name}")
    old = pd.read_csv(
        expected / "predictions.csv",
        index_col="date",
        parse_dates=True,
        float_precision="round_trip",
    )
    pd.testing.assert_index_equal(scored.index.rename("date"), old.index)
    np.testing.assert_array_equal(scored.actual.to_numpy(), old.actual.to_numpy())
    np.testing.assert_allclose(
        scored[["lower", "forecast", "upper"]],
        old[["lower", "forecast", "upper"]],
        rtol=REPRODUCTION_TOLERANCE,
        atol=REPRODUCTION_TOLERANCE,
    )
    np.testing.assert_allclose(
        list(scores.values()),
        [reference.data.metrics[name] for name in scores],
        rtol=REPRODUCTION_TOLERANCE,
        atol=REPRODUCTION_TOLERANCE,
    )
    with ZipFile(archive) as actual, ZipFile(expected / "fold-models.zip") as original:
        if actual.read("folds.json") != original.read("folds.json"):
            raise ValueError("Fold inputs and boundaries differ")


def run_pilot(
    root,
    workspace,
    wheelhouse,
    source_run=None,
    reference_runs=None,
    reference_order=None,
):
    if mlflow.active_run() or any(
        os.environ.get(key)
        for key in (
            "MLFLOW_TRACKING_URI",
            "MLFLOW_REGISTRY_URI",
            "MLFLOW_RUN_ID",
            "MLFLOW_EXPERIMENT_ID",
            "MLFLOW_EXPERIMENT_NAME",
        )
    ):
        raise ValueError(
            "Unset MLflow destinations and run overrides before starting the isolated pilot"
        )
    workspace = workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=False)
    mlflow.set_tracking_uri(f"sqlite:///{workspace / 'mlflow.db'}")
    client = mlflow.MlflowClient()
    experiment_id = client.create_experiment(
        PILOT_EXPERIMENT if source_run is None else PILOT_EXPERIMENT + "-reproduction",
        artifact_location=(workspace / "artifacts").as_uri(),
        tags=pilot_view_tags(),
    )
    mlflow.set_experiment(experiment_id=experiment_id)
    tags = {
        "study_role": "pilot",
        "origin": "fresh" if source_run is None else "reproduction",
    }
    with (
        TemporaryDirectory() as temporary,
        tracked_attempt(
            experiment_id=experiment_id, run_name="2018 study protocol", tags=tags
        ) as run,
    ):
        work = Path(temporary)
        if source_run is None:
            revision = _git_commit()
            if revision == "unknown" or revision.endswith("-dirty"):
                raise ValueError(
                    "The public pilot requires a clean tracked code and configuration checkout"
                )
            root, package = build_bundle(root, wheelhouse, work)
            mlflow.log_params(
                {"git_commit": revision, "reproduction_sha256": _file_sha256(package)}
            )
            client.log_artifact(run.info.run_id, str(package))
        else:
            mlflow.set_tag("reproduced_run_id", source_run.info.run_id)
        path = public_zenodo_path(root, zenodo_config(root))
        code = root / "src/bloodcast"
        if code.resolve() != code or any(path.is_symlink() for path in code.rglob("*")):
            raise ValueError("Refusing symlinked model code")
        source_sha = _file_sha256(path)
        if (
            source_run is not None
            and source_run.data.params["development_sha256"] != source_sha
        ):
            raise ValueError("Development source checksum differs")
        mlflow.log_params(
            {
                "dataset": "Zenodo 14651033",
                "target": "platelet_total",
                "development_sha256": source_sha,
                "evaluation_start": START,
                "evaluation_end": END,
                "evaluation_days": 365,
                "horizon_days": 1,
            }
        )
        dataset = mlflow.data.from_pandas(
            pd.read_csv(path),
            source="https://doi.org/10.5281/zenodo.14651033",
            name="Zenodo development source",
            digest=source_sha[:32],
        )
        mlflow.log_input(dataset, context="source")
        with trace_work("pilot prerequisites", enabled=True, run_id=run.info.run_id):
            runner = StudyRunner.from_sources({PRODUCT: zenodo_source(root)})
        if not runner.targets[PRODUCT].index.equals(pd.date_range(START, END)):
            raise ValueError(
                "The candidate cohort must share all 365 development dates"
            )
        catalog = yaml.safe_load(
            (root / "configs/public/zenodo_candidates.yaml").read_text()
        )
        columns = pilot_columns(runner, catalog)
        comparison = []
        for kind, names in columns.items():
            comparison.append(
                candidate(
                    client,
                    runner,
                    kind,
                    names,
                    work,
                    dataset,
                    root / "requirements.lock.txt",
                    None if reference_runs is None else reference_runs[kind],
                )
            )
        order = [label for label, _ in sorted(comparison, key=lambda row: row[1])]
        if reference_order is not None and order != reference_order:
            raise ValueError("Reproduction changed the pinball ranking")
        artifacts.publish(
            client, run.info.run_id, {"ranking.json": artifacts.json_bytes(order)}
        )
    study_inventory(client, apply=True)
    return run.info.run_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=lambda x: Path(x).resolve(), required=True)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--reference-uri")
    parser.add_argument("--reference-run")
    args = parser.parse_args()
    if bool(args.reference_run) != bool(args.reference_uri):
        parser.error("--reference-uri and --reference-run must be used together")
    root = find_repo_root()
    if not args.reference_run:
        print(run_pilot(root, args.workspace, args.wheelhouse))
        return

    with TemporaryDirectory() as downloads:
        source = mlflow.MlflowClient(tracking_uri=args.reference_uri)
        source_run = source.get_run(args.reference_run)
        if (
            source_run.info.status != "FINISHED"
            or source_run.data.tags.get("study_role") != "pilot"
            or source_run.data.tags.get("origin") != "fresh"
        ):
            raise ValueError("Reference must be a completed original pilot run")
        children = source.search_runs(
            [source_run.info.experiment_id],
            f"tags.mlflow.parentRunId = '{source_run.info.run_id}' AND attributes.status = 'FINISHED'",
        )
        references = {run.data.params["kind"]: run for run in children}
        if len(children) != len(MODEL_LABELS) or set(references) != set(MODEL_LABELS):
            raise ValueError(
                "Reference study does not contain the nine pilot candidates"
            )

        def fetch(run, name):
            target = Path(downloads) / run.info.run_id
            target.mkdir(exist_ok=True)
            return Path(source.download_artifacts(run.info.run_id, name, str(target)))

        order = json.loads(fetch(source_run, "ranking.json").read_text())
        for kind, run in references.items():
            for name in ("manifest.json", "predictions.csv", "fold-models.zip"):
                fetch(run, name)
            references[kind] = run, Path(downloads) / run.info.run_id
        print(run_pilot(root, args.workspace, None, source_run, references, order))


if __name__ == "__main__":
    main()
