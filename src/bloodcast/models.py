"""Các model dự báo, cùng một giao diện: fit(train_frame) rồi predict(frame).

`frame` là bảng feature từ features.build_features (cột 'y' + feature).

Hai loại đầu ra:
- Dự báo điểm (point): ước lượng giá trị trung tâm của nhu cầu ngày mai.
- Dự báo phân vị (quantile q): mức mà nhu cầu ngày mai thấp hơn với xác suất q. Dùng làm
  LƯỢNG ĐẶT HÀNG khi thiếu và dư có chi phí khác nhau (bài toán newsvendor).

Model được chọn trong cấu hình bằng `kind` (mặc định = `name`):
- naive / seasonal_naive / moving_average_7: baseline, dự báo chính là một cột feature
- gradient_boosting: cây gradient boosting; đặt params.loss = "quantile" để dự báo phân vị
- residual_quantile: lấy một baseline rồi cộng phân vị của sai số trên tập train
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .features import BASELINE_COLUMNS, feature_columns


class BaselineModel:
    def __init__(self, name: str):
        self.name = name
        self.column = BASELINE_COLUMNS[name]

    def fit(self, train: pd.DataFrame) -> "BaselineModel":
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return frame[self.column].to_numpy(dtype=float)


class GradientBoostingModel:
    """Cây gradient boosting (HistGradientBoostingRegressor của scikit-learn, cùng họ với LightGBM).

    params.loss = "quantile" và params.quantile = q → học trực tiếp phân vị q (quantile regression).
    """

    def __init__(self, name: str, params: dict | None = None):
        self.name = name
        self.params = params or {}
        self.model = HistGradientBoostingRegressor(**self.params)
        self.columns: list[str] = []

    def fit(self, train: pd.DataFrame) -> "GradientBoostingModel":
        self.columns = feature_columns(train)
        self.model.fit(train[self.columns], train["y"])
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        # Nhu cầu không thể âm
        return np.clip(self.model.predict(frame[self.columns]), 0, None)


class ResidualQuantileModel:
    """Baseline + phân vị q của sai số (y − baseline) trên `lookback_days` ngày train gần nhất.

    Cách đơn giản để biến một dự báo điểm thành lượng đặt hàng: "đặt bằng trung bình 7 ngày,
    cộng thêm một khoản dự phòng sao cho q% số ngày đủ hàng".
    """

    def __init__(self, name: str, base: str, quantile: float, lookback_days: int = 365):
        self.name = name
        self.base = BaselineModel(base)
        self.quantile = quantile
        self.lookback_days = lookback_days
        self.offset = 0.0

    def fit(self, train: pd.DataFrame) -> "ResidualQuantileModel":
        recent = train.iloc[-self.lookback_days:]
        residuals = recent["y"].to_numpy() - self.base.predict(recent)
        self.offset = float(np.quantile(residuals, self.quantile))
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return np.clip(self.base.predict(frame) + self.offset, 0, None)


def make_model(spec: dict):
    kind = spec.get("kind", spec["name"])
    if kind in BASELINE_COLUMNS:
        return BaselineModel(kind)
    if kind == "gradient_boosting":
        return GradientBoostingModel(spec["name"], spec.get("params"))
    if kind == "residual_quantile":
        return ResidualQuantileModel(spec["name"], spec["base"], float(spec["quantile"]),
                                     spec.get("lookback_days", 365))
    raise ValueError(f"Model không hỗ trợ: {kind}")


def model_quantile(spec: dict) -> float | None:
    """Phân vị mà model dự báo (None nếu là dự báo điểm)."""
    if spec.get("kind") == "residual_quantile":
        return float(spec["quantile"])
    params = spec.get("params") or {}
    if params.get("loss") == "quantile":
        return float(params.get("quantile", 0.5))
    return None
