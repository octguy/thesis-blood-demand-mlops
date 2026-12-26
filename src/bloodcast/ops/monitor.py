"""Monitoring: đo hiệu suất thật mỗi ngày, phát hiện drift, sinh cảnh báo.

Ba tầng theo tài liệu 04 (bước B8):
1. Hiệu suất thật (có ngay vì nhãn về sau 1 ngày): điểm (pinball TB các phân vị, xem scoring.py) và tỷ lệ
   ngày số thực tế nằm trong khoảng dự báo, trung bình trên cửa sổ giám sát (window_days).
2. Phân phối nhu cầu: PSI giữa psi_window_days ngày gần nhất và psi_reference_days ngày trước lần train của
   champion.
3. Quy tắc cảnh báo có ngưỡng trong file cấu hình (lý do của từng ngưỡng ghi ở file cấu hình).
"""

from __future__ import annotations

import numpy as np


# How PSI is measured where a configuration does not say it: the settings of configs/public/ops_zenodo_prod2019.yaml, which
# give the reasons. They change no forecast and no decision.
PSI = {"psi_every_days": 7, "psi_window_days": 56, "psi_reference_days": 365, "psi_bins": 5}


def psi(reference: np.ndarray, current: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index. < 0,1 ổn định; 0,1–0,25 thay đổi vừa; > 0,25 thay đổi lớn
    (ngưỡng quy ước, không xét cỡ mẫu: Potgieter và cộng sự 2023, arXiv 2307.11878; không riêng cho nhu cầu máu).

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
    """stats: rolling_score, rolling_coverage, psi_demand (có thể None nếu chưa đủ ngày).

    rules (từ cấu hình): score_ratio_warning, coverage_drop, psi_warning, psi_critical,
    và từ trạng thái vận hành: reference_score, reference_coverage (đo trên năm validation), score_label.

    Hai mức cho sai số và độ phủ (tùy chọn): nếu cấu hình có score_ratio_critical / coverage_drop_critical thì
    vượt ngưỡng thường là WARNING (đủ để kích hoạt train lại), vượt ngưỡng critical mới là CRITICAL (báo người).
    Không có ngưỡng critical thì vượt ngưỡng thường là CRITICAL như trước.
    """
    alerts = []

    def add(rule, level, value, threshold, detail):
        alerts.append(
            {
                "date": str(date),
                "rule": rule,
                "level": level,
                "value": float(value),
                "threshold": float(threshold),
                "detail": detail,
            }
        )

    if "rolling_score" in stats:  # absent for a policy, which has no rule about the error or the coverage
        ref = rules["reference_score"]
        score = stats.get("rolling_score")
        crit = rules.get("score_ratio_critical")
        for ratio, level in (
            (crit, "CRITICAL"),
            (rules["score_ratio_warning"], "WARNING" if crit is not None else "CRITICAL"),
        ):
            if ratio is not None and score is not None and score > ratio * ref:
                label = rules.get("score_label", "điểm")
                add(
                    "error_too_high",
                    level,
                    score,
                    ratio * ref,
                    f"{label} TB {score:.4g} > {ratio:.3g}× mức tham chiếu {ref:.4g}",
                )
                break

        cov = stats.get("rolling_coverage")
        crit = rules.get("coverage_drop_critical")
        for drop, level in (
            (crit, "CRITICAL"),
            (rules["coverage_drop"], "WARNING" if crit is not None else "CRITICAL"),
        ):
            low = None if drop is None else rules["reference_coverage"] - drop
            if low is not None and cov is not None and cov < low:
                add(
                    "coverage_too_low",
                    level,
                    cov,
                    low,
                    f"khoảng dự báo chỉ chứa số thực tế ở {cov:.1%} số ngày < {low:.1%}",
                )
                break

    misses = stats.get("upper_misses")
    if misses is not None and misses >= rules["upper_misses"]:
        add(
            "upper_misses",
            "WARNING",
            misses,
            rules["upper_misses"],
            f"{misses} ngày có nhu cầu vượt cận trên đã phục vụ",
        )

    lows = stats.get("lower_misses")
    if lows is not None and rules.get("lower_misses") is not None and lows >= rules["lower_misses"]:
        add(
            "lower_misses",
            "WARNING",
            lows,
            rules["lower_misses"],
            f"{lows} ngày có nhu cầu thấp hơn cận dưới đã phục vụ",
        )

    p = stats.get("psi_demand")
    if p is not None:
        if p > rules["psi_critical"]:
            add(
                "demand_drift",
                "CRITICAL",
                p,
                rules["psi_critical"],
                f"PSI nhu cầu {p:.2f}: phân phối thay đổi lớn",
            )
        elif p > rules["psi_warning"]:
            add(
                "demand_drift",
                "WARNING",
                p,
                rules["psi_warning"],
                f"PSI nhu cầu {p:.2f}: phân phối thay đổi vừa",
            )
    return alerts
