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
from ..run_tags import HIDDEN, rule_words
from ..tracking import declare_source, in_words, model_name
from . import baseline, evidence, explained, lineage, notes, records, shadow

KEY = HIDDEN + "decision_key"  # the same decision of the same history; a history that starts over has other times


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
            r["trial"] |= {"certainty": t["certainty"], "average": simple, "base": t["means"][1] if t["means"] else None}
            r["trial"]["text"] = " · ".join(filter(None, (r["trial"]["text"], baseline.said(t["certainty"], t["means"][1] if t["means"] else None), f"{baseline.NAME} {lineage.signed(simple)}" if simple is not None else "")))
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
        "model_kind": r["kind"] or "none", "quality_check": check["verdict"], "check_certainty": (check.get("certainty") or {}).get("verdict", "not used"), "check_days": " to ".join(filter(None, (check.get("first_day"), check.get("last_day")))) or "not checked on past days",
        "dataset": r["dataset"] or "not recorded",
        **({"shadow_trial": "used" if "nights" in trial else trial["text"], "trial_certainty": (trial.get("certainty") or {}).get("verdict", "not used")} if settled else {}),
    }
    share = lambda part, end: None if (v := (part.get("certainty") or {}).get(end)) is None or not part.get("base") else 100 * v / part["base"]  # noqa: E731
    sure = {f"{k}_{end}_pct": share(part, end) for k, part in (("check", check), ("trial", trial)) for end in ("low", "high")}
    metrics = {**sure, "check_7day_average_pct": check.get("average"), "trial_7day_average_pct": trial.get("average"), "check_difference_pct": check.get("difference"), "check_nights": check.get("nights"), "check_distance": check.get("distance"),
               "trial_difference_pct": trial.get("difference"), "trial_nights": trial.get("nights", 0), "service_nights": service.get("nights", 0)}
    for name, value in metrics.items():
        if value is None and settled and name not in ("check_nights", "check_distance"):
            part = check if name.startswith("check") else trial
            params[name] = "too few nights" if part.get("certainty") and name.endswith(("_low_pct", "_high_pct")) else "not used"
    tags = {
        **records.labels(ctx, "decision", r["started"], version=version, trigger=r["trigger"], outcome=r["outcome"], decision=r["id"]),
        "mlflow.runName": records.run_name(r["started"], "decision", version, r["outcome"]), KEY: key, "in_service": period,
        "replaces": f"v{r['compared_with']}" if service and r["compared_with"] else "none", "steps": "; ".join(r["steps"]),
        "training_run": ctx.store.get_state().get("runs", {}).get(r["versions"][-1], {}).get("run_id", "none") if r["versions"] else "none",
    }
    tags.pop("config_file")  # `write` says it once, when the run is made
    tags[records.NOTE] = explained.noted(ctx, describe(r, public), tags["config_sha256"], r["started"])
    return {"params": params, "metrics": {k: round(float(v), 3) for k, v in metrics.items() if v is not None}, "tags": tags}


def _vn(value: float | None, digits: int = 1) -> str:
    return "" if value is None else f"{value:+.{digits}f}".replace("-", "−").replace(".", ",") + " %"


def _compared(part: dict) -> str:
    """The numbers of a check or a trial, as a Vietnamese sentence."""
    sure, base = part.get("certainty"), part.get("base")
    words = {"clearly better": "tốt hơn rõ ràng", "clearly worse": "kém hơn rõ ràng", "not certain": "chưa chắc chắn"}
    said = [f"chênh lệch {_vn(part['difference'])}"] if part.get("difference") is not None else []
    if sure and sure["low"] is not None and base:
        said.append(f"khoảng tin cậy 95 % từ {_vn(100 * sure['low'] / base)} đến {_vn(100 * sure['high'] / base)}, {words[sure['verdict']]}")
    elif sure:
        said.append(f"{sure['nights']} ngày là quá ít để tính khoảng tin cậy, {words[sure['verdict']]}")
    if part.get("average") is not None:
        said.append(f"trung bình 7 ngày: {_vn(part['average'])}")
    return "; ".join(said)


def sentences(r: dict) -> dict[str, str]:
    check, trial, kept = r["check"], r["trial"], r["compared_with"]
    verdict = {"passed": "đạt", "failed": "không đạt", "none better": "không mô hình nào tốt hơn", "failed, first forecast not valid": "không đạt, dự báo đầu tiên không hợp lệ",
               "first model": "chưa có bản nào để so", "not used": "không dùng, do người quyết định"}[check["verdict"]]
    if check.get("limit") is not None:
        verdict += f" (được kém tối đa {check['limit']:g} %)".replace(".", ",")
    if check.get("distance") is not None:
        gate = check.get("gate") or {}
        verdict += (f", dự báo {'cho ' + str(gate['window_days']) + ' ngày trước đó ' if gate.get('window_days') else ''}khác bản trước trung bình {check['distance']:.2f} túi"
                    + (f", mức cho phép {gate['tolerance']:.2f}" if gate else "")).replace(".", ",")
    if check.get("ranked"):
        verdict += (f", đề xuất {model_name(check['proposed'])}" if check["proposed"] else "") + f". Đã so {in_words(check['models'])} mô hình (pinball): " + "; ".join(
            f"{model_name(m)} {v:.2f}".replace(".", ",") for m, v in check["ranked"])
    days = f"trên {check['first_day']} – {check['last_day']}" if check.get("last_day") else ""
    reason = {"initial": "mô hình đầu tiên", "schedule": "đến lịch", "manual": "người vận hành yêu cầu"}.get(r["trigger"]) or f"cảnh báo {rule_words(r['rule'], 1)}"
    if r["follows"]:
        reason += f", thử lại sau quyết định ngày {r['follows']}"
    return {
        "Lý do": reason, "Kiểm tra": "; ".join(filter(None, (verdict, _compared(check), days))),
        "Chạy thử": f"{trial['nights']} trên {trial['planned']} đêm; {_compared(trial)}" if "nights" in trial else "không có",
        "Quyết định": {
            "promoted": f"đưa vào dùng ngày {r['on']}", "discarded": f"loại ngày {r['on']}", "stopped": f"dừng ngày {r['on']}" if r["on"] else "kết thúc, không có quyết định được lưu",
            "kept": f"giữ v{kept}", "trial": f"đang chạy thử, đêm {trial.get('nights')} trên {trial.get('planned')}", "pause": "tạm dừng tự đổi mô hình", "resume": "cho phép tự đổi mô hình trở lại",
            "rollback": "quay về bản trước"}[r["status"]],
    }


def describe(r: dict, public: bool = True) -> str:
    said, words, service = lineage.shown(r), sentences(r), r["service"]
    lines = {"Bắt đầu": said["started"], "Ứng viên": "không có" if said["candidate"] == "none" else said["candidate"].replace("not registered", "không đăng ký"), "So với": f"v{r['compared_with']}" if r["compared_with"] else "không có",
             **{k: v for k, v in words.items() if public or k == "Quyết định"},
             "Thời gian dùng": f"{service['from']} đến {'nay' if service['current'] else service['to']}, {service['nights']} đêm" if service else "chưa dùng"}
    return ("Một quyết định, từ lúc kiểm tra ứng viên đến khi dùng hoặc loại.\n\n" + "\n".join(f"- **{a}:** {b}" for a, b in lines.items())
            + f"\n\nChênh lệch là pinball của ứng viên so với bản đang dùng, số âm là tốt hơn. Lọc `tags.decision_id = '{r['id']}'` để thấy mọi bước.")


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
    found = client.search_runs([experiment], f"tags.`{KEY}` = '{key}'", max_results=1)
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
