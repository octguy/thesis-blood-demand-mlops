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
from sklearn.linear_model import Lasso
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from statsforecast.models import AutoARIMA, AutoETS

from .features import BASELINE_COLUMNS, feature_columns


def _resolve_columns(frame: pd.DataFrame, requested: list[str] | None) -> list[str]:
    """Trả về danh sách cột feature theo hợp đồng của model (None = mọi cột trừ 'y')."""
    if requested is None:
        return feature_columns(frame)
    cols = list(requested)
    if "y" in cols:
        raise ValueError("Hợp đồng cột feature không được chứa cột mục tiêu 'y'")
    missing = [c for c in cols if c not in frame.columns]
    if missing:
        raise ValueError(f"Thiếu cột feature bắt buộc: {missing}")
    return cols


class BaselineModel:
    def __init__(self, name: str):
        self.name = name
        self.column = BASELINE_COLUMNS[name]

    @property
    def required_columns(self) -> list[str]:
        return [self.column]

    def fit(self, train: pd.DataFrame) -> "BaselineModel":
        _resolve_columns(train, [self.column])
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        _resolve_columns(frame, [self.column])
        return frame[self.column].to_numpy(dtype=float)


class GradientBoostingModel:
    """Cây gradient boosting (HistGradientBoostingRegressor của scikit-learn, cùng họ với LightGBM).

    params.loss = "quantile" và params.quantile = q → học trực tiếp phân vị q (quantile regression).
    `columns`: danh sách cột feature riêng của model (None = dùng tất cả cột feature của bảng).
    """

    def __init__(self, name: str, params: dict | None = None, columns: list[str] | None = None):
        self.name = name
        self.params = params or {}
        self.requested_columns = list(columns) if columns is not None else None
        self.model = HistGradientBoostingRegressor(**self.params)
        self.columns: list[str] = []

    @property
    def required_columns(self) -> list[str]:
        return list(self.columns)

    def fit(self, train: pd.DataFrame) -> "GradientBoostingModel":
        self.columns = _resolve_columns(train, self.requested_columns)
        self.model.fit(train[self.columns], train["y"])
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        _resolve_columns(frame, self.columns)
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

    @property
    def required_columns(self) -> list[str]:
        return self.base.required_columns

    def fit(self, train: pd.DataFrame) -> "ResidualQuantileModel":
        self.base.fit(train)
        recent = train.iloc[-self.lookback_days:]
        residuals = recent["y"].to_numpy() - self.base.predict(recent)
        self.offset = float(np.quantile(residuals, self.quantile))
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return np.clip(self.base.predict(frame) + self.offset, 0, None)


class LassoResidualQuantileModel:
    """Lasso với cross-validation theo thời gian (chuẩn hóa nằm trong từng fold) + phân vị sai số gần nhất.

    Trả về ma trận (số ngày × số phân vị) đã sắp xếp không giao nhau và không âm, cùng giao diện với
    `QuantileSetModel` nên vòng lặp vận hành và registry dùng được trực tiếp mà không phân biệt loại model.
    """

    def __init__(
        self,
        name: str,
        quantiles: list[float],
        params: dict | None = None,
        columns: list[str] | None = None,
        lookback_days: int = 365,
    ):
        if list(quantiles) != sorted(quantiles):
            raise ValueError("quantiles phải tăng dần")
        self.name = name
        self.quantiles = [float(q) for q in quantiles]
        self.params = dict(params or {})
        self.requested_columns = list(columns) if columns is not None else None
        self.lookback_days = int(lookback_days)
        self.columns: list[str] = []
        self.pipe_: Pipeline | None = None
        self.mean_: float = 0.0
        self.offsets_: np.ndarray = np.zeros(len(self.quantiles), dtype=float)
        self.alpha_: float = float("nan")
        self.coef_: pd.Series = pd.Series(dtype=float)

    @property
    def required_columns(self) -> list[str]:
        return list(self.columns)

    def fit(self, train: pd.DataFrame) -> "LassoResidualQuantileModel":
        self.columns = _resolve_columns(train, self.requested_columns)
        y_arr = train["y"].to_numpy(dtype=float)
        self.mean_ = float(np.mean(y_arr))
        if len(self.columns) == 0:
            self.pipe_ = None
            self.alpha_ = float("nan")
            self.coef_ = pd.Series(dtype=float)
            yhat = np.full(len(y_arr), self.mean_, dtype=float)
        else:
            cv_splits = int(self.params.get("cv_splits", 5))
            max_iter = int(self.params.get("max_iter", 100_000))
            n_alphas = int(self.params.get("n_alphas", 31))
            alpha_min = float(self.params.get("alpha_min", 0.001))
            alpha_max = float(self.params.get("alpha_max", 100.0))
            n_splits = min(cv_splits, max(2, len(y_arr) // 20))
            X_arr = train[self.columns].to_numpy(dtype=float)
            # Chuẩn hóa đặt trong Pipeline để mỗi fold CV chỉ fit scaler trên phần quá khứ của chính fold đó.
            search = GridSearchCV(
                Pipeline([("scaler", StandardScaler()), ("lasso", Lasso(max_iter=max_iter))]),
                {"lasso__alpha": np.geomspace(alpha_max, alpha_min, n_alphas)},
                cv=TimeSeriesSplit(n_splits=n_splits),
                scoring="neg_mean_squared_error",
                error_score="raise",
            ).fit(X_arr, y_arr)
            self.pipe_ = search.best_estimator_
            lasso = self.pipe_.named_steps["lasso"]
            self.alpha_ = float(lasso.alpha)
            self.coef_ = pd.Series(lasso.coef_, index=self.columns, dtype=float)
            yhat = self.pipe_.predict(X_arr)
        residuals = (y_arr - yhat)[-self.lookback_days:]
        self.offsets_ = np.quantile(residuals, self.quantiles).astype(float)
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        if len(self.columns) == 0 or self.pipe_ is None:
            base = np.full(len(frame), self.mean_, dtype=float)
        else:
            _resolve_columns(frame, self.columns)
            base = self.pipe_.predict(frame[self.columns].to_numpy(dtype=float))
        raw = base[:, None] + self.offsets_[None, :]
        return np.sort(np.clip(raw, 0.0, None), axis=1)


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

    @property
    def required_columns(self) -> list[str]:
        cols: list[str] = []
        for m in self.members:
            for c in getattr(m, "required_columns", []):
                if c not in cols:
                    cols.append(c)
        return cols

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


def quantile_model_spec(base: dict, quantiles: list[float]) -> dict:
    """Chuẩn hóa mọi cấu hình model phân vị về một spec thống nhất cho backtest và vòng lặp vận hành."""
    kind = base.get("kind")
    if kind == "lasso_resq":
        return {
            "name": base.get("name", "forecast_model"),
            "kind": "lasso_resq",
            "quantiles": list(quantiles),
            "params": base.get("params"),
            "columns": base.get("columns"),
            "lookback_days": base.get("lookback_days", 365),
        }
    return {
        "name": base.get("name", "forecast_model"),
        "kind": "quantile_set",
        "quantiles": list(quantiles),
        "model": base,
    }


def make_model(spec: dict):
    kind = spec.get("kind", spec["name"])
    if kind == "quantile_set":
        return QuantileSetModel(spec["name"], spec["quantiles"],
                                [make_model(s) for s in quantile_member_specs(spec["model"], spec["quantiles"])])
    if kind == "lasso_resq":
        return LassoResidualQuantileModel(
            spec.get("name", "lasso_resq"),
            spec["quantiles"],
            params=spec.get("params"),
            columns=spec.get("columns"),
            lookback_days=spec.get("lookback_days", 365),
        )
    if kind in BASELINE_COLUMNS:
        return BaselineModel(kind)
    if kind in StatsModel.CLASSES:
        return StatsModel(spec["name"], kind, spec.get("params"))
    if kind == "gradient_boosting":
        return GradientBoostingModel(spec["name"], spec.get("params"), columns=spec.get("columns"))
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
