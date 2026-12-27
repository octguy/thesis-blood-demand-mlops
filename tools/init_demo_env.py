"""Prepare the Dev sandbox for the demo: a clean seed store and the replay store the presenter drives.

Production is NOT built here. It starts empty: the bootstrap service measures the reference and every night is a
Prefect `nightly` run. This tool only makes `dev_replay_2018_seed.db` (day-1 bootstrap) and `dev_replay_2018.db`
(the seed advanced to `--dev-milestone`), from the Dev configuration. It reads rows up to the end of the Dev year only:
the configuration must cap the Zenodo rows (`source_nrows`) so that 2019 stays out of reach of Dev.
Existing stores are never overwritten unless `--force` is passed.

Example (disposable directory):
    python tools/init_demo_env.py \
        --config configs/public/ops_zenodo_dev2018.yaml \
        --out-dir /tmp/bloodcast-demo-ops \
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


def _check_row_cap(base_ops: dict, config: Path) -> None:
    """A Zenodo configuration used by Dev must not be able to read rows after its simulation end."""
    if not Path(base_ops.get("pipeline_config") or "").is_file():
        return  # load_context reports the missing file
    pipeline = yaml.safe_load(Path(base_ops["pipeline_config"]).read_text(encoding="utf-8"))
    source = pipeline.get("source") or {}
    if source.get("name") != "zenodo_platelet":
        return
    rows = base_ops.get("source_nrows")
    if type(rows) is not int or rows < 1:
        raise ValueError(f"{config}: Dev must cap the Zenodo rows with source_nrows; only Production reads 2019.")
    last = pd.Timestamp(source["start_date"]) + pd.Timedelta(days=rows - 1)
    if last > pd.Timestamp(base_ops["simulation"]["end"]):
        raise ValueError(
            f"{config}: source_nrows={rows} reaches {last.date()}, after the simulation end "
            f"{base_ops['simulation']['end']}."
        )


def init_demo_env(
    config_path: str | Path,
    out_dir: str | Path,
    *,
    dev_milestone: str | None = "2018-04-25",
    force: bool = False,
) -> dict[str, Path]:
    cfg = Path(config_path).resolve()
    out = Path(out_dir).resolve()

    seed_db = out / "dev_replay_2018_seed.db"
    dev_db = out / "dev_replay_2018.db"

    for p in (seed_db, dev_db):
        if p.exists() and not force:
            raise FileExistsError(
                f"Refusing to overwrite existing store {p}. Pass --force or choose a fresh --out-dir."
            )

    base_ops = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    sim_start = str(base_ops["simulation"]["start"])
    sim_end = str(base_ops["simulation"]["end"])
    target = _parse_milestone(dev_milestone, sim_start, sim_end)
    _check_row_cap(base_ops, cfg)
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI") or str(base_ops["mlflow_tracking_uri"])
    dev_model_name = str(base_ops.get("registered_model", "bloodcast"))

    destinations = (seed_db, dev_db)
    names = [dev_model_name]
    _check_registry_clear(tracking_uri, names, force)
    client = MlflowClient(tracking_uri=tracking_uri)
    out.mkdir(parents=True, exist_ok=True)
    with _reserve_stores(destinations, force), tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        if not force:
            # All training, replay and alias writes stay private until publication.
            # Keep SQLite private too, so a collision cannot expose a mismatched DB.
            staged_dev = f"bloodcast_init_{uuid.uuid4().hex}"
            client.create_registered_model(staged_dev)
            cfg = work / f"{cfg.name}.stage.yaml"
            cfg.write_text(
                yaml.safe_dump({**base_ops, "registered_model": staged_dev}), encoding="utf-8"
            )
            seed_db, dev_db = (work / path.name for path in destinations)

        # 1. Dev clean seed (day-1 bootstrap)
        dctx = load_context(str(cfg), reset=force, store_path=seed_db)
        try:
            bootstrap(dctx, sim_start)
            dctx.store.set_state(
                {
                    "run_mode": "replay",
                    "ops_end": sim_end,
                    "replay_completed": False,
                }
            )
            dctx.store.commit()
            # The copy is still trained under the staging name until publication.
            shutil.copy2(seed_db, dev_db)
            dctx.store.set_state({"registered_model": dev_model_name})
        finally:
            dctx.store.close()

        # 2. Dev interactive replay store cloned from seed and optionally fast-forwarded
        rctx = load_context(str(cfg), store_path=dev_db)
        try:
            rctx.defer_outcomes = True
            for day in pd.date_range(sim_start, target, freq="D"):
                run_day(rctx, str(day.date()))
            flush_run_outcomes(rctx, strict=True)
            _publish_comparison(rctx)
            rctx.store.set_state(
                {
                    "run_mode": "replay",
                    "ops_end": sim_end,
                    "replay_completed": target >= pd.Timestamp(sim_end),
                    "registered_model": dev_model_name,
                }
            )
            rctx.store.commit()
        finally:
            rctx.store.close()

        if not force:
            # Avoid partial publication on known conflicts. The rename itself arbitrates writers arriving later.
            _check_registry_clear(tracking_uri, names, force=False)
            _publish_model(client, staged_dev, dev_model_name)
            for staged, dest in zip((seed_db, dev_db), destinations):
                os.replace(staged, dest)

    try:
        study_inventory(client, apply=True)
    except MlflowException as exc:
        print(
            f"Demo stores are ready. MLflow inventory refresh failed ({exc}). "
            "Retry with tools/track_zenodo.py --views --apply-views after approval.",
            file=sys.stderr,
        )
    seed_db, dev_db = destinations
    return {"seed_db": seed_db, "dev_db": dev_db}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Dev YAML ops profile (e.g. configs/public/ops_zenodo_dev2018.yaml)")
    parser.add_argument("--out-dir", required=True, help="Target directory for the seed and replay SQLite DBs")
    parser.add_argument("--dev-milestone", default="2018-04-25", help="YYYY-MM-DD to advance the dev DB to")
    parser.add_argument("--force", action="store_true", help="Overwrite existing DB files")
    args = parser.parse_args()
    paths = init_demo_env(args.config, args.out_dir, dev_milestone=args.dev_milestone, force=args.force)
    for k, v in paths.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
