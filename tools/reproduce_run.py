"""Reproduce one MLflow run on its own: retrain from what the run logged and compare at 1e-8.

    python tools/reproduce_run.py --tracking-uri URI --run-id ID
    python tools/reproduce_run.py --tracking-uri URI --model NAME --version N
    python tools/reproduce_run.py --bundle DIR (--run-id ID | --model NAME --version N)

`--bundle` reads a sealed bundle instead of a server, wherever its folder was moved to.

Independent of bloodcast: standard library, numpy, pandas, scikit-learn and mlflow. Works the same on the
workbench and on Production. It only reads: artifacts are downloaded into a temporary folder, nothing is written
to the server.

Two kinds of run are understood.
- Model run (a registered version, training.csv and hp_* params): retrain on training.csv, compare with the
  logged model's predictions, and recompute the logged backtest metrics from predictions.csv.
- Evaluation or gate run (inputs.csv, configuration.json, predictions.csv): rebuild every refit fold from
  inputs.csv, retrain on rows before the fold, compare the candidate predictions, recompute the pinball.
  The initial validation run names the training run that holds these files (tag evidence_run_id).

Column types are lost in CSV; for a registered model they are taken from the model signature. A run that lacks
what is needed gets a clear message and exit code 2. Exit code 1 means any difference above the tolerance, in the
predictions or in a logged metric, or that no logged metric could be compared.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")  # as in the Docker image; more threads are far slower on small data

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

import numpy as np
import pandas as pd

TOLERANCE = 1e-8
KINDS = ("gradient_boosting", "ridge_resq")


def say(ok, text):
    print(("PASS  " if ok else "FAIL  ") + text)
    return ok


def need(condition, message):
    if not condition:
        print("CANNOT REPRODUCE: " + message)
        sys.exit(2)


def local_artifacts(location: str, root: Path) -> Path:
    """The folder under `root` of an artifact address recorded elsewhere: its longest tail that exists here."""
    parts = [p for p in unquote(urlparse(location).path).split("/") if p not in ("", "..")]
    for i in range(len(parts) - 1):  # one name alone, such as `artifacts`, says nothing
        if (here := root.joinpath(*parts[i:])).is_dir():
            return here
    raise FileNotFoundError(f"{'/'.join(parts[-3:])} not found in the bundle")


def quantile_models(params, quantiles):
    from sklearn.ensemble import HistGradientBoostingRegressor as H

    return [H(loss="quantile", quantile=q, **params) for q in quantiles]


def ridge_fit(X, y, alpha):
    """Standardize on these rows (constant column: scale 1), then ridge with a free intercept."""
    mean, scale = X.mean(axis=0), X.std(axis=0)
    scale = np.where(scale > 10 * np.finfo(float).eps * np.maximum(np.abs(mean), 1e-300), scale, 1.0)
    Z = (X - mean) / scale
    w = np.linalg.solve(Z.T @ Z + alpha * np.eye(X.shape[1]), Z.T @ (y - y.mean()))
    return mean, scale, w, y.mean()


def ridge_point(model, X):
    mean, scale, w, intercept = model
    return (X - mean) / scale @ w + intercept


def ridge_quantiles(X, y, params, lookback, quantiles):
    """Ridge with alpha chosen on expanding time folds, plus quantiles of the last `lookback` training errors.

    Returns a function from feature rows to sorted, non-negative quantiles."""
    p = {"cv_splits": 5, "n_alphas": 31, "alpha_min": 0.001, "alpha_max": 100.0, **(params or {})}
    n = len(y)
    if X.shape[1] == 0:
        model = None
        fitted = np.full(n, y.mean())
    else:
        splits = min(int(p["cv_splits"]), max(2, n // 20))
        size = n // (splits + 1)
        alphas = np.geomspace(float(p["alpha_max"]), float(p["alpha_min"]), int(p["n_alphas"]))
        errors = np.zeros(len(alphas))
        for start in range(n - splits * size, n, size):
            for i, alpha in enumerate(alphas):
                part = ridge_fit(X[:start], y[:start], alpha)
                errors[i] += np.mean((y[start:start + size] - ridge_point(part, X[start:start + size])) ** 2) / splits
        model = ridge_fit(X, y, alphas[int(np.argmin(errors))])  # a tie goes to the strongest penalty
        fitted = ridge_point(model, X)
    offsets = np.quantile((y - fitted)[-int(lookback):], quantiles)

    def predict(rows):
        base = np.full(len(rows), y.mean()) if model is None else ridge_point(model, rows)
        return np.sort(np.clip(base[:, None] + offsets[None, :], 0.0, None), axis=1)

    return predict


def predict_set(train, test, cols, target, params, quantiles, kind="gradient_boosting", lookback=365):
    if kind == "ridge_resq":
        fit = ridge_quantiles(train[cols].to_numpy(float), train[target].to_numpy(float), params, lookback, quantiles)
        return fit(test[cols].to_numpy(float))
    fitted = [m.fit(train[cols], train[target]) for m in quantile_models(params, quantiles)]
    raw = np.column_stack([m.predict(test[cols]) for m in fitted])
    return np.sort(np.clip(raw, 0.0, None), axis=1)


def pinball(y, q, quantiles):
    y = np.asarray(y, float)[:, None]
    q = np.asarray(q, float)
    t = np.asarray(quantiles, float)[None, :]
    d = y - q
    return np.mean(np.maximum(t * d, (t - 1) * d), axis=1)


def parse_columns(text):
    text = text.strip()
    cols = json.loads(text) if text.startswith("[") else text.split(",")
    return [c.strip() for c in cols]


def parse_params(params):
    out = {}
    for key, value in params.items():
        if key.startswith("hp_"):
            try:
                out[key[3:]] = int(value)
            except ValueError:
                try:
                    out[key[3:]] = float(value)
                except ValueError:
                    out[key[3:]] = value
    return out


def recompute_metrics(run, preds, quantiles):
    """Metrics that follow from predictions.csv alone; a logged value that is absent is not invented.

    True only when at least one logged metric was compared and every comparison held."""
    metrics = run.data.metrics
    # Older gate runs logged scores rounded to 3 decimals; newer ones say that they did not.
    gate_tol = TOLERANCE if run.data.params.get("score_precision") == "full" else 5e-4
    checks, compared = [], 0
    cols = set(preds.columns)
    if {"actual", "lower", "forecast", "upper"} <= cols:
        q = preds[["lower", "forecast", "upper"]].to_numpy()
        loss = pinball(preds["actual"], q, quantiles)
        if "pinball" in preds:
            checks.append(say(np.allclose(loss, preds["pinball"], atol=TOLERANCE, rtol=0),
                              "predictions.csv: pinball column recomputed per day"))
        got = {
            "backtest_pinball": loss.mean(),
            "backtest_mae": np.abs(preds["actual"] - preds["forecast"]).mean(),
            "backtest_raw_coverage": ((preds["actual"] >= preds["lower"]) & (preds["actual"] <= preds["upper"])).mean(),
            "pinball": loss.mean(),
            "candidate_pinball": loss.mean(),
        }
        for name, value in got.items():
            if name in metrics:
                logged = metrics[name]
                tol = gate_tol if name == "candidate_pinball" else TOLERANCE
                checks.append(say(abs(value - logged) <= tol, f"metric {name}: logged {logged:.10g}, recomputed {value:.10g}"))
                compared += 1
        if "champion_pinball" in preds and "champion_pinball" in metrics:
            value, logged = preds["champion_pinball"].mean(), metrics["champion_pinball"]
            checks.append(say(abs(value - logged) <= gate_tol,
                              f"metric champion_pinball: logged {logged:.10g}, recomputed {value:.10g}"))
            compared += 1
    if not compared:
        checks.append(say(False, "no logged metric could be recomputed from predictions.csv"))
    return bool(all(checks))


def listed(folder, name, bundle):
    """A file the run logged. A bundle must hold everything the server held, so there its absence is damage."""
    where = "not found in the bundle" if bundle else "was not logged by this run"
    need((folder / name).exists(), f"{name} {where}")
    return folder / name


def model_address(client, run, name, version, bundle):
    if not bundle:
        return f"models:/{name}/{version}" if name else f"runs:/{run.info.run_id}/model"
    if name:
        model_id = client.get_model_version(name, version).source.removeprefix("models:/")
    else:
        model_id = run.outputs.model_outputs[0].model_id
    return str(local_artifacts(client.get_logged_model(model_id).artifact_location, bundle / "mlflow/artifacts"))


def reproduce_model_run(client, run, folder, name=None, version=None, bundle=None):
    import mlflow

    p = run.data.params
    train_path = listed(folder, "training.csv", bundle)
    need("selected_columns" in p and "quantiles" in p, "the run lacks selected_columns or quantiles params")
    train = pd.read_csv(train_path)
    cols = parse_columns(p["selected_columns"])
    need(set(cols) <= set(train.columns), f"training.csv lacks columns {sorted(set(cols) - set(train.columns))[:5]}")
    target = next((c for c in ("y", "actual", "target") if c in train), None)
    need(target, "training.csv has no target column (y)")
    params = parse_params(p)
    kind = p.get("model_kind", "gradient_boosting")
    kind = {"Ridge": "ridge_resq", "HistGBDT": "gradient_boosting"}.get(kind, kind)
    need(kind in KINDS, f"model kind {kind!r}: only {' and '.join(KINDS)} are rebuilt here")
    need(params, "the run has no hp_* params")
    window = p.get("quantile_window_days") or p.get("lookback_days")  # its name in runs before 27/12/2026
    need(kind != "ridge_resq" or window, "the run lacks the quantile_window_days param")
    quantiles = [float(q) for q in p["quantiles"].strip("[]").split(",")]
    rows_ok = say(len(train) == int(p.get("n_train", len(train))), f"training rows: {len(train)} (run says {p.get('n_train', 'n/a')})")
    try:
        model = mlflow.pyfunc.load_model(model_address(client, run, name, version, bundle))
    except Exception as exc:  # noqa: BLE001
        need(False, f"the logged model cannot be loaded ({type(exc).__name__}: {str(exc)[:120]})")
    schema = model.metadata.get_input_schema()
    X = train[cols]
    if schema is not None:
        X = X.astype({c.name: c.type.to_numpy() for c in schema.inputs if c.name in X})
    mine = predict_set(train.assign(**{c: X[c] for c in cols}), train.assign(**{c: X[c] for c in cols}), cols, target, params, quantiles,
                       kind, int(window or 365))
    served = np.asarray(model.predict(X), float)
    diff = float(np.abs(mine - served).max())
    ok = say(diff <= TOLERANCE, f"retrained model equals the logged model on {len(train)} training rows: max difference {diff:.3g}")
    metrics_ok = recompute_metrics(run, pd.read_csv(listed(folder, "predictions.csv", bundle)), quantiles)
    return bool(rows_ok and ok and metrics_ok)


def reproduce_evaluation_run(run, folder, bundle=None):
    for f in ("inputs.csv", "configuration.json", "predictions.csv"):
        listed(folder, f, bundle)
    cfg = json.loads((folder / "configuration.json").read_text())
    spec = cfg.get("model") or {}
    kind = spec.get("kind")
    need(kind in KINDS, f"model kind {kind!r}: only {' and '.join(KINDS)} are rebuilt here")
    params = {k: v for k, v in (spec.get("params") or {}).items() if k != "loss"}
    quantiles = cfg.get("operations", {}).get("quantiles") or cfg.get("pipeline", {}).get("quantiles") or [0.1, 0.5, 0.9]
    refit = int(cfg.get("refit_every_days") or run.data.params.get("refit_days", 0))
    need(refit > 0 and cfg.get("evaluation_start"), "no refit_every_days or evaluation_start recorded")
    frame = pd.read_csv(folder / "inputs.csv", parse_dates=["date"]).set_index("date")
    cols = spec.get("columns") or [c for c in frame.columns if c != "y"]
    excluded = {pd.Timestamp(d) for d in cfg.get("excluded_dates", [])}
    preds = pd.read_csv(folder / "predictions.csv", parse_dates=["date"]).set_index("date")
    start = pd.Timestamp(cfg["evaluation_start"])
    end = preds.index.max()
    rows, fold, folds = [], start, 0
    while fold <= end:
        stop = fold + pd.Timedelta(days=refit)
        test = frame[(frame.index >= fold) & (frame.index < stop) & (frame.index <= end)]
        test = test[~test.index.isin(excluded)]
        train = frame[(frame.index < fold) & ~frame.index.isin(excluded)].dropna(subset=["y"])
        if len(test):
            q = predict_set(train, test, cols, "y", params, quantiles, kind, spec.get("lookback_days", 365))
            rows.append(pd.DataFrame(q, index=test.index, columns=["lower", "forecast", "upper"]))
            folds += 1
        fold = stop
    mine = pd.concat(rows)
    need(set(mine.index) == set(preds.index), f"fold dates differ: rebuilt {len(mine)} days, logged {len(preds)}")
    diff = float(np.abs(mine.loc[preds.index, ["lower", "forecast", "upper"]].to_numpy()
                        - preds[["lower", "forecast", "upper"]].to_numpy()).max())
    ok = say(diff <= TOLERANCE, f"{folds} folds retrained from inputs.csv; max difference to predictions.csv {diff:.3g}")
    return bool(recompute_metrics(run, preds, quantiles) and ok)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--tracking-uri", help="an MLflow server or sqlite:///file.db")
    where.add_argument("--bundle", type=Path, help="a sealed bundle folder")
    ap.add_argument("--run-id")
    ap.add_argument("--model")
    ap.add_argument("--version")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        if args.bundle:  # MLflow works on a copy, so that a sealed file never changes
            need((args.bundle / "mlflow/mlflow.db").is_file(), "mlflow/mlflow.db not found in the bundle")
            shutil.copyfile(args.bundle / "mlflow/mlflow.db", Path(tmp, "mlflow.db"))
            args.tracking_uri = f"sqlite:///{tmp}/mlflow.db"
        ok = reproduce(args, Path(tmp, "artifacts"))
    print("RESULT: " + ("REPRODUCED" if ok else "NOT REPRODUCED"))
    sys.exit(0 if ok else 1)


def reproduce(args, tmp):
    import mlflow
    from mlflow import MlflowClient

    mlflow.set_tracking_uri(args.tracking_uri)
    client = MlflowClient(args.tracking_uri, registry_uri=args.tracking_uri)
    if args.model:
        need(args.version, "give --version with --model")
        mv = client.get_model_version(args.model, args.version)
        run_id = mv.run_id
    else:
        need(args.run_id, "give --run-id, or --model and --version")
        run_id = args.run_id
    run = client.get_run(run_id)
    print(f"run {run_id} ({run.info.run_name}) status {run.info.status}")
    evaluation, evidence_id = None, run.data.tags.get("evidence_run_id")
    if evidence_id and evidence_id != run_id:  # the initial validation keeps its files in the training run it led to
        print(f"evidence is in run {evidence_id}")
        evaluation, run_id = run, evidence_id
        run = client.get_run(run_id)
    p = run.data.params
    if p.get("git_head"):
        print(f"release {p['git_head'][:12]} dirty={p.get('git_dirty')} config {str(p.get('config_sha256'))[:12]} data {str(p.get('data_sha256'))[:12]}")
    try:
        if args.bundle:
            folder = local_artifacts(run.info.artifact_uri, args.bundle / "mlflow/artifacts")
        else:
            tmp.mkdir()
            folder = Path(client.download_artifacts(run_id, "", str(tmp)))
    except FileNotFoundError as exc:
        need(False, str(exc))
    except Exception as exc:  # noqa: BLE001
        need(False, f"artifacts cannot be downloaded ({type(exc).__name__})")
    if evaluation is not None:
        return reproduce_evaluation_run(evaluation, folder, args.bundle)
    if (folder / "training.csv").exists() or (args.bundle and args.model):
        return reproduce_model_run(client, run, folder, args.model, args.version, args.bundle)
    if (folder / "inputs.csv").exists():
        return reproduce_evaluation_run(run, folder, args.bundle)
    need(False, "the run has neither training.csv nor inputs.csv; this kind of run is not reproducible from MLflow")


if __name__ == "__main__":
    main()
