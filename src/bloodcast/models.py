"""Các model dự báo, cùng một giao diện: fit(train_frame) rồi predict(frame).

`frame` là bảng feature từ features.build_features (cột 'y' + feature).
Baseline không cần học gì: dự báo chính là một cột feature (hôm qua, cùng thứ tuần trước,
trung bình 7 ngày). Nhờ vậy baseline và model "thật" được so sánh trên đúng cùng các ngày.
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
    """Cây gradient boosting (HistGradientBoostingRegressor của scikit-learn, cùng họ với LightGBM)."""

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


def make_model(spec: dict):
    name = spec["name"]
    if name in BASELINE_COLUMNS:
        return BaselineModel(name)
    if name == "gradient_boosting":
        return GradientBoostingModel(name, spec.get("params"))
    raise ValueError(f"Model không hỗ trợ: {name}")
