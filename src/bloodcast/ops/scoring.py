"""Cách chấm điểm một lượng đặt / dự báo của vòng lặp vận hành (tài liệu 17). Điểm càng NHỎ càng tốt.

Mọi chỗ cần so sánh trong vòng lặp (giám sát hằng ngày, quality gate, shadow, chọn mức tham chiếu) đều gọi
cùng một scorer, nên đổi cách chấm chỉ là đổi một dòng cấu hình (`scorer:` trong cấu hình vận hành).

- `pinball` (mặc định cho dữ liệu dạng sổ): pinball loss ở phân vị q, đơn vị là TÚI. Dự báo phân vị q tốt khi
  ít ngày bị vượt (coverage ≈ q) mà không đặt dư quá nhiều. Không cần giả định chi phí thiếu / dư.
- `liang_cost`: công thức chi phí của bài báo gốc trên Zenodo (thiếu cấp cứu 1000, thiếu thường 500, dư 200
  mỗi túi). Chỉ dùng cho cấu hình cũ v3 (configs/ops_zenodo.yaml) để kết quả cũ chạy lại vẫn y hệt.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..evaluate import order_cost


def day_cost(order, em, rg, c) -> float:
    return order_cost(np.array([order]), np.array([em]), np.array([rg]),
                      c["shortage_emergency"], c["shortage_regular"], c["excess"])["cost_total"]


def period_cost(orders, em, rg, c) -> dict:
    return order_cost(np.round(np.asarray(orders, dtype=float)), np.asarray(em), np.asarray(rg),
                      c["shortage_emergency"], c["shortage_regular"], c["excess"])


class Scorer:
    name: str      # tên trong cấu hình
    key: str       # tiền tố tên metric trong báo cáo (cost_per_day, pinball_per_day)
    label: str     # tên hiển thị trên dashboard
    unit: str
    rule: str      # tên quy tắc cảnh báo khi điểm trung bình vượt ngưỡng

    def __init__(self, actual: pd.Series):
        self.actual = actual           # số thực tế theo ngày (chuỗi đặt hàng)

    def day(self, order: float, date) -> float:
        raise NotImplementedError

    def period(self, orders: pd.Series) -> float:
        """Điểm trung bình mỗi ngày khi đặt `orders` (index = ngày). Lượng đặt được làm tròn như khi chạy thật."""
        raise NotImplementedError

    def covered(self, order: float, date) -> int:
        return int(self.actual[date] <= order)

    def fmt(self, value: float):
        """Làm tròn để ghi vào lịch sử model (chi phí: số nguyên như v3; pinball: 3 chữ số)."""
        return round(value, 3)


class LiangCost(Scorer):
    name, key, label, unit, rule = "liang_cost", "cost", "Chi phí (công thức bài báo)", "điểm chi phí", "cost_too_high"

    def __init__(self, em: pd.Series, rg: pd.Series, cost: dict):
        super().__init__(em + rg)
        self.em, self.rg, self.cost = em, rg, cost

    def day(self, order, date):
        return day_cost(order, self.em[date], self.rg[date], self.cost)

    def fmt(self, value):
        return round(value)

    def period(self, orders):
        return period_cost(orders, self.em.reindex(orders.index), self.rg.reindex(orders.index), self.cost)["cost_per_day"]


class Pinball(Scorer):
    name, key, label, unit, rule = "pinball", "pinball", "Sai số phân vị (pinball)", "túi", "error_too_high"

    def __init__(self, actual: pd.Series, quantile: float):
        super().__init__(actual)
        self.q = float(quantile)

    def _loss(self, y, order):
        d = y - order
        return np.maximum(self.q * d, (self.q - 1) * d)

    def day(self, order, date):
        return float(self._loss(float(self.actual[date]), float(order)))

    def period(self, orders):
        o = np.round(np.asarray(orders, dtype=float))
        return float(np.mean(self._loss(self.actual.reindex(orders.index).to_numpy(dtype=float), o)))
