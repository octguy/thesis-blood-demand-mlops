"""Which configuration a run used, in words and as a file, without internet.

Every run gets `config.yaml` (the settings that decide a result, no path and no secret) and a short summary in its description,
with what changed since the configuration before. A new run says `config_file = to be written`; the end of each night completes
all of these, so a run that MLflow missed is completed by a later night.
"""

from __future__ import annotations

import yaml

from .. import run_tags
from ..artifacts import configuration
from . import records

FILE, WAITING, DONE, HEAD = "config_file", "to be written", "config.yaml", "**Cấu hình"
RULES = {
    "error_too_high": "pinball trung bình", "score_ratio_warning": "pinball vượt mức tham chiếu, cảnh báo", "score_ratio_critical": "pinball vượt mức tham chiếu, nghiêm trọng",
    "coverage_drop": "độ phủ giảm, cảnh báo", "coverage_drop_critical": "độ phủ giảm, nghiêm trọng", "psi_warning": "nhu cầu lệch (PSI), cảnh báo",
    "psi_critical": "nhu cầu lệch (PSI), nghiêm trọng", "upper_misses": "số ngày vượt mức cao", "lower_misses": "số ngày dưới mức thấp"}


MEASURED = {"validation_max": "(mức xấu nhất trong giai đoạn kiểm tra trước khi vận hành)", "validation_p95": "(mức mà 95 % giai đoạn kiểm tra trước khi vận hành không vượt)"}


def settings(ctx) -> dict:
    return {"operations": configuration(ctx.ops), "pipeline": configuration(ctx.pcfg)}


def remember(ctx, day) -> None:
    """Keep each configuration this history used, in order, in the state. Called in the transaction of a night."""
    digest = (ctx.identity or {}).get("config_sha256")
    known = ctx.store.get_state().get("configurations", [])
    if digest and digest != (known[-1]["sha256"] if known else None):  # also when an earlier one comes back
        ctx.store.set_state({"configurations": [*known, {"sha256": digest, "name": ctx.config_file, "since": str(day), "settings": settings(ctx)}]})


def _flat(value, prefix="") -> dict[str, str]:
    if not isinstance(value, dict):
        return {prefix: str(value)}
    return {k: v for name, part in value.items() for k, v in _flat(part, f"{prefix}.{name}" if prefix else str(name)).items()}


def changes(before: dict, after: dict) -> list[str]:
    a, b = _flat(before), _flat(after)
    return [f"{k.partition('.')[2]}: {a.get(k, 'không có')} → {b.get(k, 'không có')}" for k in sorted({*a, *b}) if a.get(k) != b.get(k)]


def summary(known: list[dict], digest: str, day=None, *, stored: bool = True) -> str:
    """`day`: of the record. One configuration can be used in more than one period; what changed depends on the period."""
    used = [i for i, c in enumerate(known) if c["sha256"] == digest]
    at = next((i for i in reversed(used) if day is None or known[i]["since"] <= str(day)), used[0] if used else None)
    if at is None:
        return f"{HEAD}:** không được lưu lại."
    ops, model = known[at]["settings"]["operations"], known[at]["settings"]["operations"].get("model") or {}
    monitoring, gate = ops["monitoring"], (ops.get("retraining") or {}).get("gate")
    policy = ops.get("policy") or {}
    shadow = policy.get("shadow_days") if policy else (ops.get("retraining") or {}).get("shadow_days")
    inner = model.get("model") or model
    acts = lambda k: " (mở thì so các mô hình)" if k == "upper_misses" else " (chỉ báo người)"  # noqa: E731
    said = lambda k, v: f"{RULES.get(k, k)} {MEASURED.get(v) or str(v).replace('.', ',')}" + (acts(k) if policy else "")  # noqa: E731
    lines = {
        "Mô hình khởi đầu" if policy.get("models") else "Mô hình": " · ".join(filter(None, (records.model_name(records.algorithm(inner.get("kind"), inner.get("name"))), f"khoảng dự báo lấy từ sai số của {model['lookback_days']} ngày học gần nhất" if model.get("lookback_days") else ""))),
        "Đầu vào": ", ".join(model["columns"]) if model.get("columns") else "mọi biến của pipeline",
        **({"Mô hình được so khi có cảnh báo": ", ".join(policy["models"])} if policy.get("models") else {}),
        "Đổi mô hình": records.changes_when(ops),
        "Kiểm tra ứng viên": f"{gate['days']} ngày gần nhất, được kém tối đa {100 * gate['tolerance']:g} %" if gate and not policy else "theo chính sách ở dòng trên",
        "Chạy thử song song": f"{shadow} ngày" if shadow else "không dùng",
        "Khoảng dự báo": f"mức {100 * ops['quantiles'][0]:g} % đến {100 * ops['quantiles'][-1]:g} %" + (f", chỉnh theo {ops['calibration']['window_days']} ngày gần nhất" if ops.get("calibration") else ", không chỉnh"),
        "Cảnh báo": f"xét {monitoring['window_days']} ngày gần nhất: " + ("; ".join(said(k, v) for k, v in (monitoring.get("rules") or {}).items() if v is not None) or "không có"),
    }
    if at:
        diff = changes(known[at - 1]["settings"], known[at]["settings"])
        lines["Khác cấu hình trước"] = f"từ {known[at]['since']}: " + ("; ".join(diff[:12]) or "chỉ khác lời chú thích")
    else:
        lines["Khác cấu hình trước"] = "không, đây là cấu hình đầu tiên của hệ thống"
    where = ", đầy đủ trong tệp `config.yaml` ở tab Artifacts" if stored else ""
    return f"{HEAD}** `{known[at]['name']}`{where}:\n\n" + "\n".join(f"- {k}: {v}" for k, v in lines.items())


def noted(ctx, text: str, digest: str | None = None, day=None) -> str:
    """A description with the summary of the configuration below it."""
    known = ctx.store.get_state().get("configurations", [])
    target = digest or (ctx.identity or {}).get("config_sha256")
    return f"{text}\n\n{summary(known, target, day, stored=bool(ctx.save_bundles and any(c['sha256'] == target for c in known)))}"


def complete_runs(ctx) -> int:
    """Write the file and the summary of every run that still waits for them."""
    client, known = ctx.registry.client, ctx.store.get_state().get("configurations", [])
    used = {c["sha256"]: ", ".join(k["since"] for k in known if k["sha256"] == c["sha256"]) for c in known}
    texts = {c["sha256"]: f"# {c['name']} · SHA-256 {c['sha256']}\n# used from {used[c['sha256']]}\n" + yaml.safe_dump(c["settings"], allow_unicode=True, sort_keys=False) for c in known}
    names = {records.experiment_name(ctx.ops, part) for part in records.ABOUT}
    ids = [e.experiment_id for e in (client.get_experiment_by_name(n) for n in names) if e is not None and e.lifecycle_stage == "active"]
    done, token = 0, None
    while True:
        page = client.search_runs(ids, f"tags.{FILE} = '{WAITING}'", max_results=500, page_token=token) if ids else []
        for run in page:
            digest, tags = run.data.params.get("config_sha256") or run.data.tags.get("config_sha256"), run.data.tags
            stored = bool(ctx.save_bundles and digest in texts)
            if stored:  # private values never enter a server whose files are not private
                client.log_text(run.info.run_id, texts[digest], DONE)
            if HEAD not in (note := tags.get(records.NOTE, "")):
                about = summary(known, digest, run.data.params.get("day") or tags.get("decision_date"), stored=stored)
                client.set_tag(run.info.run_id, records.NOTE, f"{note}\n\n{about}".strip())
            tag = DONE if stored else ("not stored for private data" if not ctx.save_bundles else run_tags.UNKNOWN)
            client.set_tag(run.info.run_id, FILE, tag)
            done += 1
        token = getattr(page, "token", None)
        if not token:
            return done
