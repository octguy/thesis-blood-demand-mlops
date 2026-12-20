"""Initialize isolated Production snapshot, Dev seed, and Dev replay SQLite stores.

Designed for clean-volume demo reproduction without ever overwriting existing stores unless
`--force` is explicitly passed. Uses Adaptive 6 (`upper_misses = 6`, `min_days_between = 14`,
`schedule_days = 90`, `trigger_rules = ["upper_misses"]`) for the completed Production snapshot
while keeping Dev bootstrapped from the supplied profile config.

Example (disposable directory):
    python tools/init_demo_env.py \\
        --config configs/public/ops_zenodo_dev2018.yaml \\
        --out-dir /tmp/bloodcast-demo-ops \\
        --dev-milestone 2018-04-25
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient
import pandas as pd
import yaml

from bloodcast.ops.daily import bootstrap, load_context, run_day


def _parse_milestone(
    dev_milestone: str | None, sim_start: str, sim_end: str
) -> pd.Timestamp:
    """Validate CLI milestone date strictly before touching stores or MLflow."""
    start = pd.Timestamp(sim_start)
    end = pd.Timestamp(sim_end)
    if dev_milestone is None:
        return start
    if not isinstance(dev_milestone, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}", dev_milestone
    ):
        raise ValueError(
            f"Invalid --dev-milestone {dev_milestone!r}; expected strict YYYY-MM-DD format."
        )
    try:
        target = pd.Timestamp(dev_milestone)
    except ValueError as exc:
        raise ValueError(f"Invalid calendar date {dev_milestone!r}: {exc}") from exc
    if target < start or target > end:
        raise ValueError(
            f"--dev-milestone {dev_milestone} is outside simulation bounds "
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


def _release_empty_reservations(
    tracking_uri: str, model_names: list[str], token: str
) -> None:
    """Best-effort cleanup of empty registered models created by this invocation."""
    client = MlflowClient(tracking_uri=tracking_uri)
    for name in model_names:
        try:
            rm = client.get_registered_model(name)
            if (rm.tags or {}).get("bloodcast.init_token") != token:
                continue
            if rm.aliases:
                continue
            if list(client.search_model_versions(f"name='{name}'")):
                continue
            client.delete_registered_model(name)
        except Exception:
            pass


def _reserve_registry_models(
    tracking_uri: str, model_names: list[str], token: str
) -> list[str]:
    """Atomically reserve fresh MLflow registered model names with an owner tag."""
    client = MlflowClient(tracking_uri=tracking_uri)
    reserved: list[str] = []
    for name in model_names:
        try:
            client.create_registered_model(name, tags={"bloodcast.init_token": token})
            reserved.append(name)
        except MlflowException as exc:
            if getattr(exc, "error_code", None) == "RESOURCE_ALREADY_EXISTS":
                _release_empty_reservations(tracking_uri, reserved, token)
                raise FileExistsError(
                    f"Refusing to overwrite existing MLflow registered model {name!r} at {tracking_uri}. "
                    "Pass --force or use an isolated tracking URI / model namespace."
                ) from exc
            _release_empty_reservations(tracking_uri, reserved, token)
            raise
    return reserved


def _assert_model_unpopulated(tracking_uri: str, model_name: str, token: str) -> None:
    """Ensure a reserved model still belongs to this run and has no concurrent versions/aliases."""
    client = MlflowClient(tracking_uri=tracking_uri)
    rm = client.get_registered_model(model_name)
    versions = list(client.search_model_versions(f"name='{model_name}'"))
    if (rm.tags or {}).get("bloodcast.init_token") != token or rm.aliases or versions:
        raise FileExistsError(
            f"Refusing to adopt or overwrite MLflow registered model {model_name!r}: "
            "found concurrent versions, aliases, or external owner."
        )


def _build_prod_adaptive6_config(base_cfg: Path, tmp_dir: Path) -> Path:
    ops = yaml.safe_load(base_cfg.read_text(encoding="utf-8"))
    ops["registered_model"] = f"{ops.get('registered_model', 'bloodcast')}_prod_adaptive6"
    ops["experiment"] = f"{ops.get('experiment', 'bloodcast')}-prod-adaptive6"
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
        "Production Ops Snapshot (chỉ đọc) · Dữ liệu công khai Zenodo 14651033 "
        "(tiểu cầu, 2016–2018) · Chính sách Adaptive 6 (365 ngày tiến hóa đầy đủ)."
    )
    ops["display"] = disp
    out = tmp_dir / "ops_prod_adaptive6.yaml"
    out.write_text(yaml.safe_dump(ops, allow_unicode=True), encoding="utf-8")
    return out


def init_demo_env(
    config_path: str | Path,
    out_dir: str | Path,
    *,
    dev_milestone: str | None = "2018-04-25",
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
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI") or str(base_ops["mlflow_tracking_uri"])
    dev_model_name = str(base_ops.get("registered_model", "bloodcast"))
    prod_model_name = f"{dev_model_name}_prod_adaptive6"
    if dev_model_name == prod_model_name:
        raise ValueError("Production and Dev registered model names must differ.")

    token = uuid.uuid4().hex
    reserved_models: list[str] = []
    reserved_files: list[Path] = []
    try:
        if not force:
            # Fail closed and atomically reserve identities BEFORE creating directories or stores.
            # On the ordinary path we NEVER pass reset=True (which deletes MLflow registered models).
            _check_registry_clear(tracking_uri, [prod_model_name, dev_model_name], force=False)
            reserved_models = _reserve_registry_models(
                tracking_uri, [prod_model_name, dev_model_name], token
            )
            out.mkdir(parents=True, exist_ok=True)
            for p in (prod_db, seed_db, dev_db):
                try:
                    fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                except FileExistsError as exc:
                    raise FileExistsError(
                        f"Refusing to overwrite existing store {p}. Pass --force or choose a fresh --out-dir."
                    ) from exc
                os.close(fd)
                reserved_files.append(p)
        else:
            out.mkdir(parents=True, exist_ok=True)

        # 1. Production completed snapshot (Adaptive 6, isolated registered model name)
        with tempfile.TemporaryDirectory() as tmp:
            prod_cfg = _build_prod_adaptive6_config(cfg, Path(tmp))
            pctx = load_context(str(prod_cfg), reset=force, store_path=prod_db)
            try:
                if not force:
                    _assert_model_unpopulated(tracking_uri, prod_model_name, token)
                bootstrap(pctx, sim_start)
                for day in pd.date_range(sim_start, sim_end, freq="D"):
                    run_day(pctx, str(day.date()))
                pctx.store.set_state(
                    {
                        "run_mode": "demo",
                        "ops_end": sim_end,
                        "replay_completed": True,
                    }
                )
                pctx.store.commit()
            finally:
                pctx.store.close()

        # 2. Dev clean seed (day-1 bootstrap)
        dctx = load_context(str(cfg), reset=force, store_path=seed_db)
        try:
            if not force:
                _assert_model_unpopulated(tracking_uri, dev_model_name, token)
            bootstrap(dctx, sim_start)
            dctx.store.set_state(
                {
                    "run_mode": "demo",
                    "ops_end": sim_end,
                    "replay_completed": False,
                }
            )
            dctx.store.commit()
        finally:
            dctx.store.close()

        # 3. Dev interactive replay store cloned from seed and optionally fast-forwarded
        shutil.copy2(seed_db, dev_db)
        rctx = load_context(str(cfg), store_path=dev_db)
        try:
            for day in pd.date_range(sim_start, target, freq="D"):
                run_day(rctx, str(day.date()))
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
    except Exception:
        if not force:
            for p in reserved_files:
                try:
                    if p.exists() and p.stat().st_size == 0:
                        p.unlink()
                except OSError:
                    pass
            _release_empty_reservations(tracking_uri, reserved_models, token)
        raise

    return {"prod_db": prod_db, "seed_db": seed_db, "dev_db": dev_db}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Dev YAML ops profile (e.g. configs/public/ops_zenodo_dev2018.yaml)")
    parser.add_argument("--out-dir", required=True, help="Target directory for prod/seed/dev SQLite DBs")
    parser.add_argument("--dev-milestone", default="2018-04-25", help="YYYY-MM-DD to advance the dev DB to")
    parser.add_argument("--force", action="store_true", help="Overwrite existing DB files")
    args = parser.parse_args()
    paths = init_demo_env(
        args.config,
        args.out_dir,
        dev_milestone=args.dev_milestone,
        force=args.force,
    )
    for k, v in paths.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
