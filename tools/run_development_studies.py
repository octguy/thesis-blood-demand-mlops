#!/usr/bin/env python3
"""Run the public 2018 development studies into the engineer's workbench MLflow (mlflow-dev), with one command.

The target must be the workbench, never the Production server: the script refuses a store that already holds the
Production experiment or registered model named in configs/public/ops_zenodo_prod2019.yaml.

    python tools/run_development_studies.py --tracking-uri http://127.0.0.1:5001
    docker run --rm -v "$PWD/data/external:/app/data/external:ro" --network host --entrypoint python \\
        bloodcast:demo tools/run_development_studies.py --tracking-uri http://127.0.0.1:5001

Studies, in order (the same commands that docs/nghien-cuu.md lists one by one):
  backtest   tools/track_zenodo.py --backtest      rolling-origin backtest of 2018, nine models, three series
  selection  notebooks/freeze_predictors.py --tracking-uri   predictor screening and model selection (418 fits)
  policies   bloodcast.ops.compare + tools/track_zenodo.py --policies   fixed, scheduled, adaptive_4, adaptive_6, adaptive_6_retry
  views      study inventory and the named MLflow views for the experiments above

Guarantees, checked by this script and not only promised:
- Resumable. Each finished study leaves a run in the experiment `development-studies-ledger` keyed by the SHA-256 of
  the code, the configuration files and the data file. A second run with the same key skips it. Another key
  (changed code, config or data) runs again. `--force` ignores the ledger.
- Reads no 2019 row. The Zenodo file holds 2016-2019; every read of it through pandas is refused unless it limits
  the rows to the first 1096 (01/01/2016 to 31/12/2018). Hashing the file for its identity reads bytes only.
- Never changes files in reports/ or configs/. Their hashes are compared before and after each study.
- Needs a clean source revision (BLOODCAST_SOURCE_REVISION in the image, or a clean git checkout): the studies
  record that revision and refuse to run when it is unknown or dirty.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import argparse
import hashlib
import json
import runpy
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = "development-studies-ledger"
MAX_ROWS = 1096  # 2016-01-01 .. 2018-12-31
ZENODO_FILE = "All16-19_feature+demand.csv"

# Seconds, measured on 2026-12-22 on a 4-core aarch64 host running one job at a time (see docs/nghien-cuu.md).
EXPECTED = {"backtest": 180, "selection": 3 * 3600, "policies": 1800, "recovered": 1800, "views": 60}  # rough, 4 cores

PHASES = ("backtest", "selection", "policies", "recovered", "views")
RECOVERED = ("06_retrain_schedule", "07_calibration", "08_alert_thresholds", "10_decision_hindsight", "09_threshold_variants")
CONFIGS = {
    "backtest": ["configs/public/zenodo_daily.yaml", "configs/holidays_cn.yaml"],
    "selection": ["configs/public/zenodo_daily.yaml", "configs/holidays_cn.yaml"],
    "policies": ["configs/public/zenodo_daily.yaml", "configs/holidays_cn.yaml", "configs/public/ops_zenodo_dev2018.yaml"],
    "recovered": ["configs/public/zenodo_daily.yaml", "configs/holidays_cn.yaml", "configs/public/ops_zenodo_dev2018.yaml"],
    "views": [],
}
CODE_FILES = [
    "tools/track_zenodo.py", "tools/run_development_studies.py", "notebooks/freeze_predictors.py",
    "notebooks/_fit_tracking.py", "notebooks/_selection_core.py", "notebooks/_selection_study.py",
    "notebooks/_study_sources.py", "notebooks/_recovered.py",
    *[f"notebooks/{n}.py" for n in RECOVERED],
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_hashes(*folders: str) -> dict[str, str]:
    out = {}
    for folder in folders:
        base = ROOT / folder
        if base.exists():
            for p in sorted(base.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    out[str(p.relative_to(ROOT))] = sha256_file(p)
    return out


def guard_zenodo_reads() -> None:
    """Refuse any pandas read of the Zenodo file that is not limited to the development rows."""
    import pandas as pd

    original = pd.read_csv

    def read_csv(path, *args, **kwargs):
        if ZENODO_FILE in str(path):
            n = kwargs.get("nrows")
            if n is None or n > MAX_ROWS:
                raise RuntimeError(f"Refused: {ZENODO_FILE} must be read with nrows <= {MAX_ROWS} (2018 and earlier)")
        return original(path, *args, **kwargs)

    pd.read_csv = read_csv


def data_path() -> Path:
    for p in (
        ROOT / "data/external/zenodo_procurement/extracted/data+code" / ZENODO_FILE,
        ROOT / "data/external" / ZENODO_FILE,
    ):
        if p.is_file():
            return p
    raise SystemExit(
        f"Cannot find {ZENODO_FILE}. Put it under {ROOT}/data/external/ (in Docker: mount the folder read-only)."
    )


def study_keys(data: Path) -> dict[str, str]:
    from bloodcast.artifacts import code_sha256

    code = {f: sha256_file(ROOT / f) for f in CODE_FILES if (ROOT / f).is_file()}
    data_sha = sha256_file(data)
    keys = {}
    for phase in PHASES[:4]:
        payload = {
            "phase": phase, "package": code_sha256(), "code": code, "data_sha256": data_sha,
            "configs": {c: sha256_file(ROOT / c) for c in CONFIGS[phase]},
        }
        keys[phase] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    keys["views"] = hashlib.sha256(json.dumps(["views", *keys.values()]).encode()).hexdigest()
    return keys


def finished(client, phase: str, key: str):
    exp = client.get_experiment_by_name(LEDGER)
    if exp is None:
        return None
    runs = client.search_runs(
        [exp.experiment_id],
        f"tags.phase = '{phase}' AND tags.study_key = '{key}' AND attributes.status = 'FINISHED'",
        max_results=1,
    )
    return runs[0] if runs else None


def run_backtest(uri: str, work: Path) -> None:
    import track_zenodo

    track_zenodo.backtest(uri)


def run_selection(uri: str, work: Path) -> None:
    sys.path.insert(0, str(ROOT / "notebooks"))
    argv = sys.argv
    sys.argv = ["freeze_predictors.py", "--tracking-uri", uri]
    try:
        runpy.run_path(str(ROOT / "notebooks/freeze_predictors.py"), run_name="__main__")
    except SystemExit as stop:
        if stop.code not in (None, 0):
            raise
    finally:
        sys.argv = argv
        sys.path.remove(str(ROOT / "notebooks"))


def run_policies(uri: str, work: Path) -> None:
    import mlflow
    import track_zenodo

    from bloodcast.ops.compare import compare

    for name in ("MLFLOW_TRACKING_URI", "MLFLOW_REGISTRY_URI", "MLFLOW_RUN_ID", "BLOODCAST_STORE_DIR", "BLOODCAST_STORE_URL"):
        os.environ.pop(name, None)  # compare needs an isolated store
    out = work / "policies"
    summary = compare(out)
    print(summary.to_string())
    mlflow.set_tracking_uri(uri)
    track_zenodo.publish_policies(mlflow.MlflowClient(tracking_uri=uri), out)


def run_views(uri: str, work: Path) -> None:
    import mlflow

    from bloodcast.tracking import study_inventory

    for row in study_inventory(mlflow.MlflowClient(tracking_uri=uri), apply=True):
        print(f"{row['experiment'].name} · {row['finished']} finished · {row['manifests']} with artifact manifests")


def run_recovered(uri: str, work: Path) -> None:
    """Replay 2018 once with the present code, then the five recovered protocols (06 to 10) on that replay."""
    import yaml

    from bloodcast.ops import simulate

    for name in ("MLFLOW_TRACKING_URI", "MLFLOW_REGISTRY_URI", "MLFLOW_RUN_ID", "BLOODCAST_STORE_DIR", "BLOODCAST_STORE_URL"):
        os.environ.pop(name, None)
    ops = yaml.safe_load((ROOT / "configs/public/ops_zenodo_dev2018.yaml").read_text(encoding="utf-8"))
    # Derived configuration: results, store and MLflow all outside the tracked tree; own model name in the workbench.
    ops.update(output_dir=str(work / "recovered"), store_dir=str(work / "store"), mlflow_tracking_uri=uri,
               store_name="recovered_dev2018", registered_model="recovered_replay_dev2018",
               experiment="zenodo-2018-recovered-replay")
    # The recovered scripts load the source themselves, so the row cap goes into the pipeline configuration they read.
    pipeline = yaml.safe_load((ROOT / ops["pipeline_config"]).read_text(encoding="utf-8"))
    pipeline["source"]["nrows"] = MAX_ROWS
    capped = work / "recovered_pipeline.yaml"
    capped.write_text(yaml.safe_dump(pipeline, allow_unicode=True, sort_keys=False), encoding="utf-8")
    ops["pipeline_config"] = str(capped)
    config = work / "recovered_ops.yaml"
    config.write_text(yaml.safe_dump(ops, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (work / "recovered").mkdir(parents=True, exist_ok=True)
    simulate.run(str(config))
    sys.path.insert(0, str(ROOT / "notebooks"))
    argv = sys.argv
    try:
        for name in RECOVERED:
            print(f"--- recovered protocol {name}", flush=True)
            sys.argv = [f"{name}.py", "--config", str(config)]
            try:
                runpy.run_path(str(ROOT / f"notebooks/{name}.py"), run_name="__main__")
            except SystemExit as stop:
                if stop.code not in (None, 0):
                    raise
    finally:
        sys.argv = argv
        sys.path.remove(str(ROOT / "notebooks"))


RUNNERS = {"backtest": run_backtest, "selection": run_selection, "policies": run_policies,
           "recovered": run_recovered, "views": run_views}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tracking-uri", required=True, help="MLflow store to write to (a server URL or sqlite:///path.db)")
    ap.add_argument("--only", default="", help="comma list of studies to run: " + ",".join(PHASES))
    ap.add_argument("--force", action="store_true", help="run even when the ledger shows the same key finished")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and the keys, run nothing")
    args = ap.parse_args()
    wanted = [p for p in PHASES if not args.only or p in args.only.split(",")]
    if bad := set(args.only.split(",")) - set(PHASES) - {""}:
        ap.error(f"unknown study: {sorted(bad)}")

    os.chdir(ROOT)
    sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "src")]
    guard_zenodo_reads()

    import mlflow

    from bloodcast import development
    from bloodcast.pipeline import _git_commit, source_identity

    revision = _git_commit()
    if revision == "unknown" or revision.endswith("-dirty"):
        print(f"Refused: the source revision is {revision!r}. Studies need a clean, known revision "
              "(clean git checkout, or an image built with BLOODCAST_SOURCE_REVISION=<40-hex HEAD>).", file=sys.stderr)
        return 2
    data = data_path()
    keys = study_keys(data)
    import track_zenodo

    track_zenodo.refuse_production(args.tracking_uri)
    client = mlflow.MlflowClient(tracking_uri=args.tracking_uri)
    identity = source_identity("configs/public/zenodo_daily.yaml", data=str(data))

    plan = []
    for phase in wanted:
        done = None if args.force else finished(client, phase, keys[phase])
        plan.append((phase, done))
    todo = [p for p, done in plan if done is None]
    print(f"revision {identity['git_head'][:12]} · data {identity['data_sha256'][:12]} · store {args.tracking_uri}")
    for phase, done in plan:
        state = f"finished earlier (run {done.info.run_id}), skipped" if done else f"expected about {EXPECTED[phase] / 60:.0f} min"
        print(f"  {phase:10} key {keys[phase][:12]}  {state}")
    print(f"expected total for this run: about {sum(EXPECTED[p] for p in todo) / 60:.0f} min "
          "(reference host: 4 cores, one job at a time)")
    if args.dry_run or not todo:
        return 0

    before_all = time.time()
    with tempfile.TemporaryDirectory(prefix="bloodcast-studies-") as tmp:
        for phase in todo:
            before = tree_hashes("reports", "configs")
            exp = client.get_experiment_by_name(LEDGER)
            exp_id = exp.experiment_id if exp else client.create_experiment(LEDGER)
            run = client.create_run(exp_id, run_name=f"{phase} · {keys[phase][:12]}", tags={
                "phase": phase, "study_key": keys[phase], **development.tags(),
                "mlflow.note.content": "Ledger entry. FINISHED means the study completed for this exact code, configuration and data.",
            })
            run_id = run.info.run_id
            client.log_batch(run_id, params=[mlflow.entities.Param(k, v) for k, v in identity.items()])
            start = time.time()
            print(f"\n=== {phase} ===", flush=True)
            status = "FAILED"
            try:
                RUNNERS[phase](args.tracking_uri, Path(tmp))
                after = tree_hashes("reports", "configs")
                if after != before:
                    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
                    raise RuntimeError(f"The study changed files that must stay untouched: {changed[:5]}")
                status = "FINISHED"
            except KeyboardInterrupt:
                status = "KILLED"
                raise
            finally:
                took = time.time() - start
                client.log_metric(run_id, "duration_seconds", took)
                client.log_metric(run_id, "expected_seconds", EXPECTED[phase])
                client.set_terminated(run_id, status)
                print(f"=== {phase}: {status} in {took / 60:.1f} min (expected about {EXPECTED[phase] / 60:.0f} min)", flush=True)
    print(f"\nall done in {(time.time() - before_all) / 60:.1f} min "
          f"(expected about {sum(EXPECTED[p] for p in todo) / 60:.0f} min)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
