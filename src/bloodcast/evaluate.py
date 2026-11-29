"""Bước 5 — Đánh giá: metric độ chính xác và chi phí tồn kho (metric nghiệp vụ)."""
from __future__ import annotations

import numpy as np


def accuracy_metrics(y_true: np.ndarray, y_pred: np.ndarray, mase_scale: float) -> dict:
    """MAE, RMSE, bias, MASE.

    mase_scale: MAE của seasonal naive (lag 7) tính trên tập TRAIN. MASE < 1 nghĩa là tốt hơn
    "dự báo bằng cùng thứ tuần trước".
    """
    err = y_pred - y_true
    mae = float(np.mean(np.abs(err)))
    return {
        "mae": mae,
        "rmse": float(np.sqrt(np.mean(err ** 2))),
        "bias": float(np.mean(err)),             # > 0: dự báo dư, < 0: dự báo thiếu
        "mase": mae / mase_scale if mase_scale > 0 else float("nan"),
    }


def quantile_metrics(y_true: np.ndarray, y_pred: np.ndarray, q: float) -> dict:
    """Pinball loss (sai số dành cho dự báo phân vị) và coverage (tỷ lệ ngày thực tế ≤ dự báo).

    Dự báo phân vị q tốt khi coverage ≈ q và pinball loss nhỏ.
    """
    diff = y_true - y_pred
    pinball = np.maximum(q * diff, (q - 1) * diff)
    return {"pinball": float(pinball.mean()), "coverage": float(np.mean(y_true <= y_pred))}


def critical_ratio(shortage_cost: float, excess_cost: float) -> float:
    """Phân vị tối ưu của bài toán newsvendor: thiếu tốn cu, dư tốn co → đặt ở phân vị cu / (cu + co)."""
    return shortage_cost / (shortage_cost + excess_cost)


def order_cost(order: np.ndarray, emergency: np.ndarray, regular: np.ndarray,
               shortage_emergency: float, shortage_regular: float, excess: float) -> dict:
    """Chi phí khi đặt `order` đơn vị mỗi ngày, theo đúng công thức trong code của bài báo gốc.

    Lượng đặt được dùng cho nhu cầu cấp cứu trước, phần còn lại cho nhu cầu thường:
    - order < cấp cứu                     → phạt shortage_emergency × (cấp cứu − order)
    - cấp cứu ≤ order ≤ cấp cứu + thường  → phạt shortage_regular   × (cấp cứu + thường − order)
    - order > cấp cứu + thường            → phạt excess             × (order − cấp cứu − thường)
    Giả định như bài báo: mỗi ngày tính riêng, không có tồn kho chuyển sang hôm sau
    (tiểu cầu chỉ dùng được vài ngày).
    """
    order = np.asarray(order, dtype=float)
    total = emergency + regular
    cost = np.where(
        order < emergency, shortage_emergency * (emergency - order),
        np.where(order <= total, shortage_regular * (total - order), excess * (order - total)),
    )
    return {
        "cost_total": float(cost.sum()),
        "cost_per_day": float(cost.mean()),
        "days_short_emergency": int((order < emergency).sum()),
        "days_short_any": int((order < total).sum()),
        "units_short": float(np.clip(total - order, 0, None).sum()),
        "units_excess": float(np.clip(order - total, 0, None).sum()),
    }
