"""Shared display rules for the ML dashboard and the read-only replay."""

from __future__ import annotations

import os
from datetime import date, timedelta
from urllib.parse import quote


# Workflow responsibilities, not acknowledgements or assigned tickets.
_CHECKS = {
    "error_too_high": ("Pinball gốc", "Trực ML · Đối chiếu nhãn và sai số"),
    "demand_drift": ("Dịch chuyển PSI", "Dữ liệu · Kiểm tra đầu vào và nhu cầu bất thường"),
    "coverage_too_low": ("Độ phủ gốc", "Trực ML · So sánh khoảng gốc và CQR"),
    "upper_misses": ("Vượt cận trên", "Trực ML · Rà soát ngày vượt và kết quả gate"),
}


def reading(rule, value, threshold):
    """Keep strict threshold crossings visible even when rounding would erase one."""
    if value is None or threshold is None:
        return "—"
    symbol = {"coverage_too_low": "<", "upper_misses": "≥"}.get(rule, ">")
    precision = {"coverage_too_low": 1, "upper_misses": 0, "demand_drift": 3}.get(rule, 2)
    kind = "%" if rule == "coverage_too_low" else "f"
    for places in range(precision, 9):
        a, b = (format(x, f".{places}{kind}") for x in (value, threshold))
        if a != b or value == threshold:
            break
    return f"{a} {symbol} {b}"


def incident_rows(incidents, policy):
    rows = []
    for item in sorted(incidents, key=lambda row: row["level"] != "CRITICAL"):
        rule = item["rule"]
        label, check = _CHECKS.get(rule, (rule, "Trực ML · Kiểm tra dữ liệu"))
        trigger = rule in policy.get("trigger_rules", [])
        rows.append({
            "Mức": "🔴 Nghiêm trọng" if item["level"] == "CRITICAL" else "🟠 Cảnh báo",
            "Sự cố": label,
            "Đo / ngưỡng": reading(rule, item.get("value"), item.get("threshold")),
            "Mở từ": item.get("first_seen") or "—",
            "Đo gần nhất": item.get("last_checked") or "—",
            "Tự động": ("Xét gate khi mới mở" if trigger else "Theo dõi") if policy else "—",
            "Phụ trách · kiểm tra": check,
        })
    return rows


def policy_label(policy, shadow_days):
    if not policy:
        return ""
    parts = []
    triggers = [_CHECKS.get(r, (r,))[0] for r in policy.get("trigger_rules", [])]
    if triggers:
        parts.append("Xét gate khi có sự cố mới về " + " hoặc ".join(triggers).lower())
        if policy.get("min_days_between"):
            parts.append(f"Cách lần xét trước ≥ {policy['min_days_between']} ngày")
    if policy.get("schedule_days"):
        parts.append(f"Lịch {policy['schedule_days']} ngày")
    tolerance = policy.get("gate", {}).get("tolerance")
    if tolerance is not None:
        parts.append(f"Gate cho phép kém hơn ≤ {tolerance:.1%}")
    if shadow_days:
        parts.append(f"Shadow {shadow_days} ngày · thay khi điểm ≤ champion")
    return " · ".join(parts)


def next_gate(policy, last_train, day):
    if not last_train or not day or not policy:
        return ""
    start = date.fromisoformat(last_train)
    tomorrow = date.fromisoformat(day) + timedelta(days=1)
    parts = []
    if policy.get("trigger_rules"):
        eligible = max(tomorrow, start + timedelta(days=policy.get("min_days_between", 0)))
        parts.append(f"Sự cố mới đủ điều kiện từ {eligible:%d/%m/%Y}")
    if policy.get("schedule_days"):
        scheduled = max(tomorrow, start + timedelta(days=policy["schedule_days"]))
        parts.append(f"Lịch kế tiếp {scheduled:%d/%m/%Y}")
    return " · ".join(parts)


def comparison(detail):
    """Only the observed decision window belongs in a model comparison."""
    champion = detail.get("champion_pinball")
    candidate = detail.get("candidate_pinball", detail.get("challenger_pinball"))
    if candidate is None or champion is None:
        return "—"
    delta = f" ({(candidate - champion) / champion:+.1%})" if champion > 0 else ""
    days = detail.get("gate_days", detail.get("shadow_days"))
    start, end = detail.get("gate_start") or detail.get("shadow_start"), detail.get("gate_end") or detail.get("shadow_end")
    period = f" · {start} – {end}" if start and end else ""
    count = f" ({days} ngày)" if days is not None else ""
    return f"{candidate:.3f} vs {champion:.3f}{delta}{period}{count}"


def model_links(state, version):
    root = os.getenv("BLOODCAST_MLFLOW_URL", "http://127.0.0.1:5000").rstrip("/")
    if not root.startswith(("https://", "http://")) or not version:
        return {}
    run = (state.get("runs") or {}).get(str(version)) or {}
    links = {}
    if state.get("registered_model"):
        name = quote(str(state["registered_model"]), safe="")
        links["model"] = f"{root}/#/models/{name}/versions/{quote(str(version), safe='')}?workflowType=machine_learning"
    if run.get("experiment_id") is not None and run.get("run_id"):
        exp = quote(str(run["experiment_id"]), safe="")
        links["runs"] = f"{root}/#/experiments/{exp}/runs?viewStateShareKey=bloodcast&workflowType=machine_learning"
        links["run"] = f"{root}/#/experiments/{exp}/runs/{quote(str(run['run_id']), safe='')}?workflowType=machine_learning"
    return links


def feature_label(run, fallback=None):
    n = run.get("n_features", fallback)
    used = run.get("n_split_features")
    if n is None:
        return ""
    return f"{n} biến đầu vào" + (f" · {used} dùng để chia nhánh" if used is not None else "")
