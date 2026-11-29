"""Monitoring: đo hiệu suất thật mỗi ngày, phát hiện drift, sinh cảnh báo.

Ba tầng theo tài liệu 04 (bước B8):
1. Hiệu suất thật (có ngay vì nhãn về sau 1 ngày): chi phí và tỷ lệ đủ hàng trung bình 28 ngày.
2. Phân phối dự báo / nhu cầu: PSI giữa 28 ngày gần nhất và 365 ngày dữ liệu lúc train.
3. Quy tắc cảnh báo có ngưỡng trong file cấu hình.
"""
from __future__ import annotations

import numpy as np


def psi(reference: np.ndarray, current: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index. < 0,1 ổn định; 0,1–0,25 thay đổi vừa; > 0,25 thay đổi lớn.

    Chia thùng theo phân vị của dữ liệu tham chiếu, so tỷ lệ rơi vào từng thùng.
    """
    reference = np.asarray(reference, dtype=float)
    current = np.asarray(current, dtype=float)
    edges = np.unique(np.quantile(reference, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    ref = np.histogram(reference, edges)[0] / len(reference)
    cur = np.histogram(current, edges)[0] / len(current)
    ref, cur = np.clip(ref, 1e-4, None), np.clip(cur, 1e-4, None)
    return float(np.sum((cur - ref) * np.log(cur / ref)))


def evaluate_rules(date, stats: dict, rules: dict) -> list[dict]:
    """stats: rolling_cost_per_day, rolling_coverage, psi_demand (có thể None nếu chưa đủ ngày).

    rules (từ cấu hình): cost_ratio_warning, coverage_drop, psi_warning, psi_critical, reference_cost_per_day,
    target_coverage.
    """
    alerts = []

    def add(rule, level, value, threshold, detail):
        alerts.append({"date": str(date), "rule": rule, "level": level, "value": float(value),
                       "threshold": float(threshold), "detail": detail})

    ref = rules["reference_cost_per_day"]
    cost = stats.get("rolling_cost_per_day")
    if cost is not None and cost > rules["cost_ratio_warning"] * ref:
        add("cost_too_high", "CRITICAL", cost, rules["cost_ratio_warning"] * ref,
            f"chi phí TB 28 ngày {cost:.0f} > {rules['cost_ratio_warning']}× mức tham chiếu {ref:.0f}")

    cov = stats.get("rolling_coverage")
    low = rules["target_coverage"] - rules["coverage_drop"]
    if cov is not None and cov < low:
        add("coverage_too_low", "CRITICAL", cov, low,
            f"tỷ lệ ngày đủ hàng 28 ngày {cov:.2f} < {low:.2f}")

    p = stats.get("psi_demand")
    if p is not None:
        if p > rules["psi_critical"]:
            add("demand_drift", "CRITICAL", p, rules["psi_critical"], f"PSI nhu cầu {p:.2f}: phân phối thay đổi lớn")
        elif p > rules["psi_warning"]:
            add("demand_drift", "WARNING", p, rules["psi_warning"], f"PSI nhu cầu {p:.2f}: phân phối thay đổi vừa")
    return alerts
