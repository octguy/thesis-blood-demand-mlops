"""Các model dự báo, cùng một giao diện: fit(train_frame) rồi predict(frame).

`frame` là bảng feature từ features.build_features (cột 'y' + feature).

Hai loại đầu ra:
- Dự báo điểm (point): ước lượng giá trị trung tâm của nhu cầu ngày mai.
- Dự báo phân vị (quantile q): mức mà nhu cầu ngày mai thấp hơn với xác suất q. Cặp phân vị 0,1 và 0,9
  cho khoảng dự báo 80%: người dùng thấy được mức không chắc chắn của dự báo, không chỉ một con số.

Model được chọn trong cấu hình bằng `kind` (mặc định = `name`):
- naive / seasonal_naive / moving_average_7: baseline, dự báo chính là một cột feature
- gradient_boosting: cây gradient boosting; đặt params.loss = "quantile" để dự báo phân vị
- residual_quantile: lấy một baseline rồi cộng phân vị của sai số trên tập train
- ets / arima: model thống kê cổ điển (statsforecast), chỉ dùng chính chuỗi y, không dùng feature
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from statsforecast.models import AutoARIMA, AutoETS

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

    Cách đơn giản nhất để có khoảng dự báo từ một baseline: "trung bình 7 ngày, cộng phân vị q của sai số
    trong quá khứ". Dùng làm mốc so sánh cho khoảng dự báo của gradient boosting.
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


class StatsModel:
    """ETS hoặc (S)ARIMA của statsforecast, dự báo 1 ngày tới giống các model khác.

    - fit: ước lượng tham số (và tự chọn dạng model: AutoETS / AutoARIMA) trên tập train.
    - predict: với mỗi ngày t trong `frame`, GIỮ NGUYÊN tham số đã ước lượng, chỉ cập nhật trạng thái
      bằng giá trị thật đến ngày t-1 (hàm `forward` của statsforecast), rồi dự báo ngày t.
      Giống lag_1 của các model khác: tối nay biết số hôm nay, dự báo ngày mai. Không dùng y(t) trở đi.

    Nếu chỉ dự báo một lần cho cả đoạn 30 ngày (h = 1..30) thì ETS/ARIMA bị thiệt so với các model
    khác vốn được dùng số liệu mới mỗi ngày, nên so sánh sẽ không công bằng.

    Giả định: các dòng trong frame là các ngày liên tiếp (ngày thiếu đã được điền ở bước ingest).

    Dòng có y rỗng (ngày chưa biết y, build_features giữ lại để dự báo):
    - fit: bỏ các dòng rỗng ở CUỐI tập train; rỗng ở giữa thì báo lỗi (vì sẽ làm lệch chu kỳ tuần).
    - predict: ngày sau một ngày chưa biết y dùng chính dự báo của ngày đó thay cho y (dự báo nhiều bước).
    params: truyền thẳng cho AutoETS / AutoARIMA, ví dụ season_length: 7 cho mùa vụ theo tuần.
    """

    CLASSES = {"ets": AutoETS, "arima": AutoARIMA}

    def __init__(self, name: str, kind: str, params: dict | None = None):
        self.name = name
        self.model = self.CLASSES[kind](**(params or {}))
        self.history = np.empty(0)
        self.train_end: pd.Timestamp | None = None

    def fit(self, train: pd.DataFrame) -> "StatsModel":
        train = train.loc[:train["y"].last_valid_index()]     # bỏ các dòng y rỗng ở cuối
        if train["y"].isna().any():
            raise ValueError("StatsModel không nhận y rỗng ở giữa tập train")
        self.history = train["y"].to_numpy(dtype=float)
        self.train_end = train.index[-1]
        self.model.fit(self.history)
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        if self.train_end is None or frame.index[0] <= self.train_end:
            raise ValueError("StatsModel chỉ dự báo các ngày nằm sau tập train")
        if frame.index[0] - self.train_end != pd.Timedelta(days=1):
            raise ValueError("StatsModel phải dự báo từ ngày ngay sau tập train (không hở ngày)")
        y = frame["y"].to_numpy(dtype=float, copy=True)
        preds = np.empty(len(y))
        for i in range(len(y)):
            past = np.concatenate([self.history, y[:i]])   # chỉ đến ngày t-1
            preds[i] = self.model.forward(y=past, h=1)["mean"][0]
            if np.isnan(y[i]):
                y[i] = preds[i]
        return np.clip(preds, 0, None)


class QuantileSetModel:
    """Nhiều model phân vị (ví dụ 0,1 / 0,5 / 0,9) trong MỘT phiên bản model của vòng lặp vận hành.

    predict trả về ma trận (số ngày × số phân vị): cột giữa là dự báo chính (trung vị), hai cột ngoài là
    khoảng dự báo. Mỗi model được train riêng nên có ngày dự báo bị "ngược" (phân vị 0,1 > 0,5). Sắp xếp lại
    từng dòng (rearrangement, Chernozhukov, Fernández-Val & Galichon 2010) cho các phân vị đúng thứ tự và không
    làm sai số của dự báo phân vị tăng lên, nên được dùng thay vì để khoảng dự báo ngược.
    """

    def __init__(self, name: str, quantiles: list[float], members: list):
        if list(quantiles) != sorted(quantiles):
            raise ValueError("quantiles phải tăng dần")
        self.name, self.quantiles, self.members = name, list(quantiles), members

    def fit(self, train: pd.DataFrame) -> "QuantileSetModel":
        for m in self.members:
            m.fit(train)
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return np.sort(np.column_stack([m.predict(frame) for m in self.members]), axis=1)


def quantile_member_specs(base: dict, quantiles: list[float]) -> list[dict]:
    """Một spec cho mỗi phân vị, từ spec gốc của vòng lặp vận hành (gradient_boosting hoặc residual_quantile)."""
    out = []
    for q in quantiles:
        spec = {**base, "name": f"{base.get('name', 'model')}_q{q}"}
        if base.get("kind") == "residual_quantile":
            spec["quantile"] = q
        elif base.get("kind") == "gradient_boosting":
            spec["params"] = {**(base.get("params") or {}), "loss": "quantile", "quantile": q}
        else:
            raise ValueError(f"Vòng lặp vận hành cần model dự báo phân vị (gradient_boosting, residual_quantile), "
                             f"không phải {base.get('kind')!r}")
        out.append(spec)
    return out


def make_model(spec: dict):
    kind = spec.get("kind", spec["name"])
    if kind == "quantile_set":
        return QuantileSetModel(spec["name"], spec["quantiles"],
                                [make_model(s) for s in quantile_member_specs(spec["model"], spec["quantiles"])])
    if kind in BASELINE_COLUMNS:
        return BaselineModel(kind)
    if kind in StatsModel.CLASSES:
        return StatsModel(spec["name"], kind, spec.get("params"))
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
