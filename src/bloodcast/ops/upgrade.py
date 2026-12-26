"""Bring a history of an older version up to this one, before a night or a backup continues it (cloud.py).

Three things, each safe to repeat: the tables get their new columns, MLflow's experiments and model get the names of this
configuration (renamed, so every id, run and version stays), and the decision records are worked out from the stored events.
Nothing that a night computed or decided is changed.
"""

from __future__ import annotations

from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

from ..run_tags import EXPERIMENTS, experiment_name
from . import decisions
from .store import Store

OLD_ENDINGS = {part: "" if part == "training" else f"-{part}" for part in EXPERIMENTS}  # `ops-x`, `ops-x-inference`, ...


def _missing(error: MlflowException) -> bool:
    return error.error_code == "RESOURCE_DOES_NOT_EXIST"


def rename(client: MlflowClient, ops: dict, state: dict) -> list[str]:
    """Give MLflow's records the names of the configuration. The old ones are found through what the store points at."""
    done, new = [], ops["registered_model"]
    first = (state.get("runs") or {}).get(state.get("initial_version")) or {}
    base = client.get_experiment(first["experiment_id"]).name if first.get("experiment_id") else None
    if base and base != experiment_name(ops, "training"):
        # The training experiment last: as long as it has its old name, an interrupted renaming is taken up again.
        for part in sorted(EXPERIMENTS, key=lambda p: p == "training"):
            old, wanted = client.get_experiment_by_name(base + OLD_ENDINGS[part]), experiment_name(ops, part)
            if old is None or old.name == wanted:
                continue
            if client.get_experiment_by_name(wanted) is not None:
                raise RuntimeError(f"MLflow has both {old.name!r} and {wanted!r}. Nothing more was renamed; see infra/ecs/CD.md")
            client.rename_experiment(old.experiment_id, wanted)
            done.append(f"{old.name} -> {wanted}")
    if (known := state.get("registered_model")) and known != new:
        try:
            client.rename_registered_model(known, new)
            done.append(f"{known} -> {new}")
        except MlflowException as error:
            if not _missing(error):
                raise
            client.get_registered_model(new)  # renamed by an attempt that stopped before the store was told
    return done


def bring_up_to_date(place, ops: dict, tracking_uri: str) -> list[str]:
    store = Store(place)  # opening it for writing adds the columns
    try:
        state = store.get_state()
        if not state:
            return []
        done = rename(MlflowClient(tracking_uri), ops, state)
        with store.write():
            if state.get("registered_model") != ops["registered_model"]:
                store.set_state({"registered_model": ops["registered_model"]})
            decisions.store_records(store)
        return done
    finally:
        store.close()
