"""Is a finished replay complete enough to seal? Reads the store and the Production MLflow, changes nothing."""

import pandas as pd

from .. import development
from ..tracking import production_experiment_name, trace_gaps
from .evidence import trace_policy


# What makes a release. The environment hash also changes with the host kernel or Docker, which run the same image:
# the store records that change, but it is not another release.
RELEASE = ("commit", "dirty", "config_bundle_sha256", "data_sha256", "image_id")


def _absent(what, wanted, found):
    days = sorted(set(wanted) - set(found))
    more = f" (+{len(days) - 5} more)" if len(days) > 5 else ""
    return [f"no {what}: {', '.join(days[:5])}{more}"] if days else []


def _published_days(client, ops, state):
    """(version, day) of every daily pinball that MLflow holds."""
    experiment = client.get_experiment_by_name(production_experiment_name(ops))
    if experiment is None:
        return set()
    runs = client.search_runs([experiment.experiment_id], "attributes.status = 'FINISHED'", max_results=1000)
    start = pd.Timestamp(state["ops_start"])
    return {
        (run.data.tags.get("production_version") or str(int(run.data.metrics["version"])), str((start + pd.Timedelta(days=point.step)).date()))
        for run in runs if run.data.tags.get("registered_model") == state["registered_model"]
        and (run.data.tags.get("run_type") == "monitoring" or run.data.tags.get("origin") == "version_daily")
        for point in client.get_metric_history(run.info.run_id, "daily_pinball")
    }


def missing_evidence(store, client, ops) -> list[str]:
    """What the history still lacks, one line per kind. An empty list means that it can be sealed."""
    state = store.get_state()
    if not state:
        return ["the store is empty"]
    missing = []
    if state.get("evidence"):
        missing.append(f"{development.MARK}: at least one night was made in development mode")
    if state["last_run_day"] != state["ops_end"] or not state.get("replay_completed"):
        missing.append(f"the replay is not finished: last night {state['last_run_day']}, planned end {state['ops_end']}")
    missing += [f"{key} is not empty: MLflow is behind" for key in sorted(state) if key.endswith("_pending") and state[key]]
    if (n := len({tuple(r.get(k) for k in RELEASE) for r in state.get("releases", [])})) != 1:
        missing.append(f"the history was made by {n} releases, not one")
    planned = [str(d.date()) for d in pd.date_range(state["ops_start"], state["last_run_day"] or state["ops_start"])]
    nights = store.query("SELECT attempt_id, forecast_date, flow_run_id FROM night_runs WHERE status = 'ok'")
    missing += _absent("successful night", planned, [r["forecast_date"] for r in nights])
    missing += _absent("night_details", planned,
                       [r["forecast_date"] for r in store.query("SELECT forecast_date FROM night_details")])
    if trace_policy(ops)[0] >= 1:
        attempts = {(r["forecast_date"], r["flow_run_id"]): r["attempt_id"] for r in nights}
        rows = store.query("SELECT target_date, role, model_version, flow_run_id, trace_id FROM forecasts ORDER BY rowid")
        gaps = trace_gaps(client, [{**r, "attempt_id": attempts.get((r["target_date"], r["flow_run_id"]))} for r in rows])
        missing += _absent("trace", [f"{day} {role}" for day, role in gaps], [])
    scored = {(str(r["model_version"]), r["date"]) for r in store.query(
        "SELECT model_version, date FROM monitoring WHERE actual IS NOT NULL")}
    missing += _absent("version_daily point in MLflow", [f"{day} v{version}" for version, day in
                                                         scored - _published_days(client, ops, state)], [])
    return missing
