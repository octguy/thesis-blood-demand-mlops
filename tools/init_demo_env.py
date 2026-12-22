"""Initialize the isolated Production store, Dev seed, and Dev replay SQLite stores.

Designed for clean-volume demo reproduction without ever overwriting existing stores unless
`--force` is explicitly passed. Uses Adaptive 6 (`upper_misses = 6`, `min_days_between = 14`,
`schedule_days = 90`, `trigger_rules = ["upper_misses"]`) for Production while keeping Dev
bootstrapped from the supplied profile config. Production history is built up to `--prod-milestone`.
The ordinary scheduler continues from there with the configuration published next to the store.

Example (disposable directory):
    python tools/init_demo_env.py \\
        --config configs/public/ops_zenodo_dev2018.yaml \\
        --out-dir /tmp/bloodcast-demo-ops \\
        --prod-milestone 2018-09-30 \\
        --dev-milestone 2018-04-25
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import yaml
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from bloodcast.ops.daily import bootstrap, flush_run_outcomes, load_context, run_day
from bloodcast.tracking import (
    OPERATING_EXPERIMENTS,
    apply_view_tags,
    study_inventory,
    training_view_tags,
)


def _parse_milestone(
    milestone: str | None, sim_start: str, sim_end: str, option: str = "--dev-milestone"
) -> pd.Timestamp:
    """Validate CLI milestone date strictly before touching stores or MLflow."""
    start = pd.Timestamp(sim_start)
    end = pd.Timestamp(sim_end)
    if milestone is None:
        return start
    if not isinstance(milestone, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}", milestone
    ):
        raise ValueError(
            f"Invalid {option} {milestone!r}; expected strict YYYY-MM-DD format."
        )
    try:
        target = pd.Timestamp(milestone)
    except ValueError as exc:
        raise ValueError(f"Invalid calendar date {milestone!r}: {exc}") from exc
    if target < start or target > end:
        raise ValueError(
            f"{option} {milestone} is outside simulation bounds "
            f"[{start.date()}, {end.date()}]."
        )
    return target


def _check_registry_clear(tracking_uri: str, model_names: list[str], force: bool) -> None:
    """Refuse to overwrite occupied MLflow registered models unless `force=True`."""
    if force:
        return
    client = MlflowClient(tracking_uri=tracking_uri)
    for name in model_names:
        try:
            client.get_registered_model(name)
        except MlflowException as exc:
            if getattr(exc, "error_code", None) == "RESOURCE_DOES_NOT_EXIST":
                continue
            raise
        raise FileExistsError(
            f"Refusing to overwrite existing MLflow registered model {name!r} at {tracking_uri}. "
            "Pass --force or use an isolated tracking URI / model namespace."
        )


@contextmanager
def _reserve_stores(paths: tuple[Path, ...], force: bool):
    reserved = []
    try:
        if not force:
            for path in paths:
                path.touch(exist_ok=False)
                reserved.append(path)
        yield
    finally:
        for path in reserved:
            if path.exists() and path.stat().st_size == 0:
                path.unlink()


def _publish_comparison(ctx) -> None:
    client = ctx.registry.client
    experiment = client.get_experiment_by_name(ctx.ops["experiment"])
    label = OPERATING_EXPERIMENTS.get(experiment.name, "Huấn luyện")
    apply_view_tags(client, experiment, training_view_tags(label))


def _publish_model(client: MlflowClient, staged: str, destination: str) -> None:
    # SQL-backed MLflow enforces destination uniqueness in the rename transaction.
    # Never try to roll back by deleting a name another writer may now be using.
    from bloodcast.ops.registry import publish_run_links

    versions = client.search_model_versions(f"name='{staged}'")
    try:
        client.rename_registered_model(staged, destination)
    except MlflowException as exc:
        if exc.error_code == "RESOURCE_ALREADY_EXISTS":
            raise FileExistsError(
                f"Refusing to overwrite existing MLflow registered model {destination!r}."
            ) from exc
        raise
    publish_run_links(client, staged, destination, versions)


def _prod_name(name: str, dev_suffix: str, suffix: str) -> str:
    return name.removesuffix(dev_suffix) + suffix


def _build_prod_config(base_cfg: Path, tmp_dir: Path) -> Path:
    ops = yaml.safe_load(base_cfg.read_text(encoding="utf-8"))
    ops["registered_model"] = _prod_name(ops.get("registered_model", "bloodcast"), "_dev2018", "_prod")
    ops["experiment"] = _prod_name(ops.get("experiment", "bloodcast"), "-dev2018", "-prod")
    ops["store_name"] = "prod_zenodo_2018"
    mon_rules = dict((ops.get("monitoring") or {}).get("rules") or {})
    mon_rules["upper_misses"] = 6
    ops.setdefault("monitoring", {})["rules"] = mon_rules
    ret = dict(ops.get("retraining") or {})
    ret["schedule_days"] = 90
    ret["min_days_between"] = 14
    ret["trigger_rules"] = ["upper_misses"]
    ops["retraining"] = ret
    disp = dict(ops.get("display") or {})
    disp["data_source"] = (
        "Dữ liệu công khai Zenodo 14651033 (tiểu cầu, 2016–2018) · Chính sách Adaptive 6."
    )
    ops["display"] = disp
    out = tmp_dir / "prod_zenodo_2018.yaml"
    out.write_text(yaml.safe_dump(ops, allow_unicode=True), encoding="utf-8")
    return out


def init_demo_env(
    config_path: str | Path,
    out_dir: str | Path,
    *,
    dev_milestone: str | None = "2018-04-25",
    prod_milestone: str | None = None,
    force: bool = False,
) -> dict[str, Path]:
    cfg = Path(config_path).resolve()
    out = Path(out_dir).resolve()

    prod_db = out / "prod_zenodo_2018.db"
    seed_db = out / "dev_replay_2018_seed.db"
    dev_db = out / "dev_replay_2018.db"

    for p in (prod_db, seed_db, dev_db):
        if p.exists() and not force:
            raise FileExistsError(
                f"Refusing to overwrite existing store {p}. Pass --force or choose a fresh --out-dir."
            )

    base_ops = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    sim_start = str(base_ops["simulation"]["start"])
    sim_end = str(base_ops["simulation"]["end"])
    target = _parse_milestone(dev_milestone, sim_start, sim_end)
    prod_target = _parse_milestone(prod_milestone or sim_end, sim_start, sim_end, "--prod-milestone")
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI") or str(base_ops["mlflow_tracking_uri"])
    dev_model_name = str(base_ops.get("registered_model", "bloodcast"))
    prod_model_name = _prod_name(dev_model_name, "_dev2018", "_prod")
    if dev_model_name == prod_model_name:
        raise ValueError("Production and Dev registered model names must differ.")

    destinations = (prod_db, seed_db, dev_db)
    names = [prod_model_name, dev_model_name]
    _check_registry_clear(tracking_uri, names, force)
    client = MlflowClient(tracking_uri=tracking_uri)
    out.mkdir(parents=True, exist_ok=True)
    with _reserve_stores(destinations, force), tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        if not force:
            # All training, replay and alias writes stay private until publication.
            # Keep SQLite private too, so a collision cannot expose a mismatched DB.
            staged_dev = f"bloodcast_init_{uuid.uuid4().hex}"
            staged_prod = f"{staged_dev}_prod"
            for name in (staged_prod, staged_dev):
                client.create_registered_model(name)
            cfg = work / f"{cfg.name}.stage.yaml"
            cfg.write_text(
                yaml.safe_dump({**base_ops, "registered_model": staged_dev}), encoding="utf-8"
            )
            prod_db, seed_db, dev_db = (work / path.name for path in destinations)

        # 1. Production history (Adaptive 6, isolated registered model name)
        prod_cfg = _build_prod_config(cfg, work)
        pctx = load_context(str(prod_cfg), reset=force, store_path=prod_db)
        try:
            pctx.defer_outcomes = True
            bootstrap(pctx, sim_start)
            for day in pd.date_range(sim_start, prod_target, freq="D"):
                run_day(pctx, str(day.date()))
            pctx.store.set_state(
                {
                    "run_mode": "demo",
                    "ops_end": sim_end,
                    "replay_completed": prod_target >= pd.Timestamp(sim_end),
                    "registered_model": prod_model_name,
                }
            )
            pctx.store.commit()
            # Publish gate evidence using the final environment name, even when staging.
            flush_run_outcomes(pctx, strict=True)
            _publish_comparison(pctx)
        finally:
            pctx.store.close()

        # 2. Dev clean seed (day-1 bootstrap)
        dctx = load_context(str(cfg), reset=force, store_path=seed_db)
        try:
            bootstrap(dctx, sim_start)
            dctx.store.set_state(
                {
                    "run_mode": "demo",
                    "ops_end": sim_end,
                    "replay_completed": False,
                    "registered_model": dev_model_name,
                }
            )
            dctx.store.commit()
        finally:
            dctx.store.close()

        # 3. Dev interactive replay store cloned from seed and optionally fast-forwarded
        shutil.copy2(seed_db, dev_db)
        rctx = load_context(str(cfg), store_path=dev_db)
        try:
            rctx.defer_outcomes = True
            for day in pd.date_range(sim_start, target, freq="D"):
                run_day(rctx, str(day.date()))
            flush_run_outcomes(rctx, strict=True)
            _publish_comparison(rctx)
            rctx.store.set_state(
                {
                    "run_mode": "demo",
                    "ops_end": sim_end,
                    "replay_completed": target >= pd.Timestamp(sim_end),
                }
            )
            rctx.store.commit()
        finally:
            rctx.store.close()

        if not force:
            # Avoid partial publication on known conflicts. The renames themselves
            # arbitrate writers arriving after this check.
            _check_registry_clear(tracking_uri, names, force=False)
            _publish_model(client, staged_prod, prod_model_name)
            _publish_model(client, staged_dev, dev_model_name)
            for staged, dest in zip((prod_db, seed_db, dev_db), destinations):
                os.replace(staged, dest)

        # The scheduler reads the final names, never the staged ones.
        published = yaml.safe_load(prod_cfg.read_text(encoding="utf-8"))
        published["registered_model"] = prod_model_name
        (out / "prod_zenodo_2018.yaml").write_text(
            yaml.safe_dump(published, allow_unicode=True), encoding="utf-8"
        )

    try:
        study_inventory(client, apply=True)
    except MlflowException as exc:
        print(
            f"Demo stores are ready. MLflow inventory refresh failed ({exc}). "
            "Retry with tools/track_zenodo.py --views --apply-views after approval.",
            file=sys.stderr,
        )
    prod_db, seed_db, dev_db = destinations
    return {"prod_db": prod_db, "seed_db": seed_db, "dev_db": dev_db}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Dev YAML ops profile (e.g. configs/public/ops_zenodo_dev2018.yaml)")
    parser.add_argument("--out-dir", required=True, help="Target directory for prod/seed/dev SQLite DBs")
    parser.add_argument("--dev-milestone", default="2018-04-25", help="YYYY-MM-DD to advance the dev DB to")
    parser.add_argument(
        "--prod-milestone", help="YYYY-MM-DD of the last night in the Production history (default: simulation end)"
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing DB files")
    args = parser.parse_args()
    paths = init_demo_env(
        args.config,
        args.out_dir,
        dev_milestone=args.dev_milestone,
        prod_milestone=args.prod_milestone,
        force=args.force,
    )
    for k, v in paths.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
