"""Save reproducible evaluation evidence and verify fitted models before publication."""

from __future__ import annotations

import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


@lru_cache
def code_sha256():
    """Identify the installed package even if the image was built without Git metadata."""
    root = Path(__file__).resolve().parent
    sha = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        sha.update(str(path.relative_to(root)).encode())
        sha.update(b"\0")
        sha.update(hashlib.sha256(path.read_bytes()).digest())
    return sha.hexdigest()


def json_bytes(value):
    return json.dumps(
        value, sort_keys=True, indent=2, default=str, allow_nan=False
    ).encode()


def csv_bytes(frame, *, index=False):
    return frame.to_csv(index=index, float_format="%.17g").encode()


def configuration(config):
    """Use only reproducibility settings. Credentials and storage paths are deployment details."""
    result = {
        k: config[k]
        for k in (
            "features",
            "validation",
            "series",
            "target_series",
            "backtest",
            "models",
            "ranges",
            "model",
            "quantiles",
            "monitoring",
            "retraining",
            "policy",
            "initial_validation",
            "simulation",
            "calibration",
        )
        if k in config
    }
    if "source" in config:
        result["source"] = {
            k: config["source"][k]
            for k in ("name", "start_date", "nrows")
            if k in config["source"]
        }
    return result


class FoldArchive:
    """One fitted model and input example per rolling origin, with its evaluation rows."""

    def __init__(self, path):
        self.path = path
        self.folds = []

    def __enter__(self):
        self.zip = ZipFile(self.path, "w", compression=ZIP_DEFLATED, compresslevel=3)
        return self.capture

    def capture(self, model, fold, origin, train, test, predictions):
        import cloudpickle
        import numpy as np

        key = f"folds/{fold:03d}"
        data = cloudpickle.dumps(model)
        reloaded = cloudpickle.loads(data)
        np.testing.assert_allclose(
            reloaded.predict(test), predictions, rtol=1e-10, atol=1e-10
        )
        # Keep exact input types and order for reloading. Strip no columns from ETS inputs.
        self.zip.writestr(key + "/model.pkl", data)
        self.zip.writestr(key + "/evaluation.pkl", cloudpickle.dumps(test))
        self.zip.writestr(key + "/predictions.npy", _array_bytes(predictions))
        self.folds.append(
            {
                "fold": fold,
                "origin": str(origin.date()),
                "train_start": str(train.index[0].date()),
                "train_end": str(train.index[-1].date()),
                "training_rows": len(train),
                "training_sha256": hashlib.sha256(
                    csv_bytes(train, index=True)
                ).hexdigest(),
                "validation_start": str(test.index[0].date()),
                "validation_end": str(test.index[-1].date()),
                "input_schema": {k: str(v) for k, v in test.dtypes.items()},
                "required_columns": list(
                    getattr(model, "required_columns", test.columns)
                ),
            }
        )

    def __exit__(self, *exc):
        try:
            self.zip.writestr("folds.json", json_bytes(self.folds))
        finally:
            self.zip.close()


def _array_bytes(array):
    from io import BytesIO

    import numpy as np

    buf = BytesIO()
    np.save(buf, array, allow_pickle=False)
    return buf.getvalue()


def archive_package(folder, output):
    """Package a previously fitted MLflow model and its original environment."""
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=3) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and not path.is_symlink():
                archive.write(path, path.relative_to(folder))


def evaluation_plot(data, title=""):
    """`title`: what stays true of the run whatever becomes of the model: the day of the check and the kind of the model."""
    from io import BytesIO

    import pandas as pd
    from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
    from matplotlib.figure import Figure

    frame = pd.read_csv(BytesIO(data))
    actual = next((k for k in ("actual", "y_true") if k in frame), None)
    date = next((k for k in ("date", "target_date") if k in frame), None)
    if not date or not actual or frame.empty or frame[date].duplicated().any():
        return None
    dates = pd.to_datetime(frame[date])
    figure = Figure(figsize=(9, 4), layout="constrained")
    show = figure.subplots(2, 1, sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    show[0].plot(dates, frame[actual], label="Real demand", color="#1d3557", linewidth=1)
    if {"lower", "upper"} <= set(frame):
        show[0].fill_between(
            dates,
            frame.lower,
            frame.upper,
            color="#69a297",
            alpha=0.25,
            label="Range, 10 % to 90 %",
        )
    point = next((k for k in ("forecast", "y_pred") if k in frame), None)
    if point:
        show[0].plot(
            dates, frame[point], label="Middle forecast", color="#bb5522", linewidth=1
        )
        show[1].plot(dates, frame[actual] - frame[point], color="#bb5522", linewidth=1)
        show[1].axhline(0, color="#52616b", linewidth=0.6)
        show[1].set_ylabel("Real − forecast\n(bags)")
    elif {"lower", "upper"} <= set(frame):
        show[1].plot(dates, frame.upper - frame.lower, color="#52616b", linewidth=1)
        show[1].set_ylabel("Width of range\n(bags)")
    show[0].set_ylabel("Demand (bags per day)")
    figure.legend(loc="outside lower center", ncols=3, fontsize="small", frameon=False)  # below the axes, so it covers no line
    show[0].set_title(f"{title}{' · ' if title else ''}{dates.min():%Y-%m-%d} to {dates.max():%Y-%m-%d}", fontsize="medium")
    places = AutoDateLocator(minticks=3, maxticks=8)
    show[1].xaxis.set_major_locator(places)
    show[1].xaxis.set_major_formatter(ConciseDateFormatter(places))
    buf = BytesIO()
    figure.savefig(buf, format="png", dpi=115)
    return buf.getvalue()


def publish(client, run_id, files):
    """Upload a checksummed bundle to the existing run. The manifest is the last write."""
    from .tracking import ARTIFACT_TAG, runtime

    run = client.get_run(run_id)
    files = {
        **files,
        "parameters.json": json_bytes(run.data.params),
        "metrics.json": json_bytes(
            {k: v if math.isfinite(v) else None for k, v in run.data.metrics.items()}
        ),
    }
    if "predictions.csv" in files:
        data = files["predictions.csv"]
        plot = evaluation_plot(data.read_bytes() if isinstance(data, Path) else data, " · ".join(
            filter(None, (run.data.params.get("day"), run.data.params.get("model_kind") or run.data.params.get("model")))))
        if plot:
            files["evaluation.png"] = plot
    with TemporaryDirectory() as tmp:
        target = Path(tmp)
        hashes = {}
        for name, payload in files.items():
            if Path(name).name != name or name in (".", "..", "manifest.json"):
                raise ValueError(f"Invalid artifact name {name!r}")
            data = payload.read_bytes() if isinstance(payload, Path) else payload
            (target / name).write_bytes(data)
            hashes[name] = {
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }
        client.log_artifacts(run_id, tmp)
        client.log_dict(
            run_id,
            {
                "schema": 1,
                "run_id": run_id,
                "files": hashes,
                "packaged_with": json.loads(runtime()),
                "packager_code_sha256": code_sha256(),
                "lineage": {
                    k: v
                    for k, v in run.data.tags.items()
                    if k
                    in (
                        "origin",
                        "run_type",
                        "git_commit",
                        "source_revision",
                        "source_sha256",
                        "source_run_id",
                        "verification_revision",
                        "replicated_by",
                        "study_id",
                        "initial_run",
                        "mlflow.parentRunId",
                    )
                },
            },
            "manifest.json",
        )
    client.set_tag(run_id, ARTIFACT_TAG, "1")
