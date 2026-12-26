"""One MLflow run per decision, from the same records as the Decisions table of Grafana (lineage.build).

The run is made when the decision starts and brought up to date until the candidate is promoted or discarded, and as long as
it is in service. The gate, the training, the comparison and the daily scores stay runs of their own; all carry the same
`decision_id`. Every decision fills the same params, metrics and tags, so no column is half empty: what cannot exist for a
kind of decision says so in a param.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time

from mlflow.entities import LoggedModelOutput, Metric, Param, RunTag

from .. import development
from ..tracking import declare_source
from . import baseline, evidence, explained, lineage, notes, records, shadow

KEY = "decision_key"  # the same decision of the same history; a history that starts over has other times


def refresh(ctx) -> None:
    """Keep the records in the state, where Grafana and the page at /operations read them. After the night is committed and in
    a transaction of its own: a mistake here can never cost a forecast."""
    try:
        with ctx.store.write():
            store_records(ctx.store)
    except Exception:  # noqa: BLE001 - these are views of what is stored already
        logging.getLogger("bloodcast.night").exception("The decision records could not be brought up to date")


def records_of(store) -> tuple[list[dict], list[dict]]:
    """The decisions, each with how certain its trial is and how the 7-day average did on the same nights, and the trials."""
    built = lineage.build(store)
    found = shadow.trials(store, built)
    trial = {t["id"]: t for t in found}
    for r in built:
        if t := trial.get(r["id"]):
            simple = lineage.percent(t["average"], t["means"][1]) if t["average"] is not None and t["means"] else None
            r["trial"] |= {"certainty": t["certainty"], "average": simple}
            r["trial"]["text"] = " · ".join(filter(None, (r["trial"]["text"], baseline.said(t["certainty"]), f"{baseline.NAME} {lineage.signed(simple)}" if simple is not None else "")))
    return built, found


def store_records(store) -> list[dict]:
    built, found = records_of(store)
    store.set_state({"shadow_trials": found, "shadow_flag": shadow.flag(store.get_state(), built, found), "notes": notes.build(store.get_state())})
    store.set_state({"decision_records": [{**lineage.shown(r), "version": r["versions"][-1] if r["versions"] else None, "status": r["status"], "on": r["on"],
                                           "from": r["service"].get("from"), "rows": r["rows"]} for r in built]})
    return built


def _wanted(ctx, r: dict, key: str) -> dict:
    """What the run of one decision says: params that are settled, metrics, tags. No number of a hospital outside the metrics."""
    public, check, trial, service = evidence.public(ctx), r["check"], r["trial"], r["service"]
    version = r["versions"][-1] if r["versions"] else r["compared_with"] or ""
    settled = r["status"] != "trial"
    period = f"{service['from']} – {'now' if service['current'] else service['to']}" if service else "not yet" if r["status"] == "trial" else "never"
    params = {
        "started": r["started"], "trigger": r["why"] if public else r["trigger"], "compared_with": f"v{r['compared_with']}" if r["compared_with"] else "none",
        "model_kind": r["kind"] or "none", "quality_check": check["verdict"], "check_certainty": (check.get("certainty") or {}).get("verdict", "not used"), "check_days": " to ".join(filter(None, (check.get("first_day"), check.get("last_day")))) or "see the gate run",
        "dataset": r["dataset"] or "not recorded",
        **({"shadow_trial": "used" if "nights" in trial else trial["text"], "trial_certainty": (trial.get("certainty") or {}).get("verdict", "not used")} if settled else {}),
    }
    sure = {f"{k}_{end}": (part.get("certainty") or {}).get(end) for k, part in (("check", check), ("trial", trial)) for end in ("low", "high")}
    metrics = {**sure, "check_7day_average_pct": check.get("average"), "trial_7day_average_pct": trial.get("average"), "check_difference_pct": check.get("difference"), "check_nights": check.get("nights"), "check_distance": check.get("distance"),
               "trial_difference_pct": trial.get("difference"), "trial_nights": trial.get("nights", 0), "service_nights": service.get("nights", 0)}
    for name, value in metrics.items():
        if value is None and settled and name not in ("check_nights", "check_distance"):
            part = check if name.startswith("check") else trial
            params[name] = "too few nights" if part.get("certainty") and name.endswith(("_low", "_high")) else "not used"
    tags = {
        **records.labels(ctx, "decision", r["started"], version=version, trigger=r["trigger"], outcome=r["outcome"], decision=r["id"]),
        "mlflow.runName": records.run_name(r["started"], "decision", version, r["outcome"]), KEY: key, "in_service": period,
        "replaces": f"v{r['compared_with']}" if service and r["compared_with"] else "none", "steps": "; ".join(r["steps"]),
        "training_run": ctx.store.get_state().get("runs", {}).get(r["versions"][-1], {}).get("run_id", "none") if r["versions"] else "none",
    }
    tags.pop("config_file")  # `write` says it once, when the run is made
    tags[records.NOTE] = explained.noted(ctx, describe(r, public), tags["config_sha256"], r["started"])
    return {"params": params, "metrics": {k: float(v) for k, v in metrics.items() if v is not None}, "tags": tags}


def describe(r: dict, public: bool = True) -> str:
    said = lineage.shown(r)
    lines = [("Bắt đầu", said["started"]), ("Ứng viên", said["candidate"] or "không có"), ("So với", said["compared with"] or "không có"), ("Quyết định", r["outcome"])]
    if public:
        lines[3:3] = [("Lý do", r["why"]), ("Kiểm tra", said["quality check"]), ("Chạy thử song song", said["shadow trial"])]
    lines += [("Thời gian dùng", said["in service"] or "chưa bao giờ")]
    return ("Một quyết định, từ lúc kiểm tra ứng viên đến khi dùng hoặc loại.\n\n" + "\n".join(f"- **{a}:** {b}" for a, b in lines)
            + f"\n\nChênh lệch là ứng viên so với bản đang dùng, số âm là tốt hơn. Lọc `tags.decision_id = '{r['id']}'` để thấy mọi bước.")


def publish(ctx) -> dict[str, str]:
    """Write what MLflow lacks. Returns decision id -> run id. A run is found again by its key, so nothing is written twice."""
    client, state = ctx.registry.client, ctx.store.get_state()
    kept, experiment = dict(state.get("decision_runs", {})), None
    at = {e["rowid"]: e["recorded_at"] for e in ctx.store.query("SELECT rowid, recorded_at FROM model_events")}
    for r in reversed(records_of(ctx.store)[0]):
        key = f"{r['id']}@{at[r['rows'][0]]}"
        wanted = _wanted(ctx, r, key)
        digest = hashlib.sha256(json.dumps(wanted, sort_keys=True).encode()).hexdigest()
        if kept.get(r["id"], {}).get("key") == key and kept[r["id"]]["sha256"] == digest:
            continue
        experiment = experiment or evidence.auxiliary_experiment(ctx, "decisions")
        run_id = write(client, experiment, key, wanted)
        if r["versions"] and not kept.get(r["id"], {}).get("linked") == r["versions"][-1]:
            _link(ctx, client, run_id, r)
        kept[r["id"]] = {"key": key, "sha256": digest, "run": run_id, "linked": r["versions"][-1] if r["versions"] else None}
        ctx.store.set_state({"decision_runs": kept})
    return {name: k["run"] for name, k in kept.items()}


def write(client, experiment: str, key: str, wanted: dict) -> str:
    """Make or complete the run with this key. Params are written once, metrics and tags whenever they changed."""
    found = client.search_runs([experiment], f"tags.{KEY} = '{key}'", max_results=1)
    run = found[0] if found else client.create_run(experiment, run_name=wanted["tags"]["mlflow.runName"], tags={**development.tags(), KEY: key, explained.FILE: explained.WAITING})
    now, data = time.time_ns() // 1_000_000, run.data
    client.log_batch(
        run.info.run_id, params=[Param(k, str(v)) for k, v in wanted["params"].items() if k not in data.params],
        metrics=[Metric(k, v, now, 0) for k, v in wanted["metrics"].items() if data.metrics.get(k) != v],
        tags=[RunTag(k, str(v)) for k, v in wanted["tags"].items() if data.tags.get(k) != str(v)])
    if not found:
        client.set_terminated(run.info.run_id)
    return run.info.run_id


def _link(ctx, client, run_id: str, r: dict) -> None:
    """Fill MLflow's own Dataset and Models columns."""
    name, version = ctx.registry.name, r["versions"][-1]
    there = {m.model_id for m in getattr(client.get_run(run_id).outputs, "model_outputs", None) or []}
    if (source := client.get_model_version(name, version).source or "").startswith("models:/m-") and source.removeprefix("models:/") not in there:
        client.log_outputs(run_id, models=[LoggedModelOutput(source.removeprefix("models:/"), 0)])
    if evidence.public(ctx):
        inputs = records.earlier_dataset(ctx, r["dataset"], "decision") if ctx.data_version else []
        if inputs:
            client.log_inputs(run_id, inputs)
        elif sha256 := (ctx.identity or {}).get("data_sha256"):
            declare_source(client, run_id, sha256, context="decision")
