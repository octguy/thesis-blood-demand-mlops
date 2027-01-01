"""Các model dự báo, cùng một giao diện: fit(train_frame) rồi predict(frame).

`frame` là bảng feature từ features.build_features (cột 'y' + feature).

Hai loại đầu ra:
- Dự báo điểm (point): ước lượng giá trị trung tâm của nhu cầu ngày mai.
- Dự báo phân vị (quantile q): mức mà nhu cầu ngày mai thấp hơn với xác suất q. Cặp phân vị 0,1 và 0,9
  cho khoảng dự báo 80%: người dùng thấy được mức không chắc chắn của dự báo, không chỉ một con số.

Model được chọn trong cấu hình bằng `kind` (mặc định = `name`):
- naive / seasonal_naive / moving_average_7: baseline, dự báo chính là một cột feature
- gradient_boosting: cây gradient boosting; đặt params.loss = "quantile" để dự báo phân vị
- lightgbm / xgboost: cây tăng cường với hàm mất mát phân vị gốc của từng thư viện
- quantile_regression: hồi quy tuyến tính trực tiếp cho từng phân vị
- lasso_resq / ridge_resq / elasticnet_resq: hồi quy tuyến tính + phân vị sai số
- residual_quantile: lấy một baseline rồi cộng phân vị của sai số trên tập train
- ets / arima: model thống kê cổ điển (statsforecast), chỉ dùng chính chuỗi y, không dùng feature
"""

from __future__ import annotations

import copy

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import ElasticNet, Lasso, QuantileRegressor, Ridge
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


class WeekdayAverage:
    """Mean by weekday, using the training mean for weekdays not seen yet."""

    required_columns = ()

    def fit(self, train: pd.DataFrame):
        self.mean = train["y"].mean()
        self.means = train["y"].groupby(train.index.day_of_week).mean()
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return (
            self.means.reindex(frame.index.day_of_week)
            .fillna(self.mean)
            .to_numpy(dtype=float)
        )


class _FeatureRegressor:
    """One output per row, with a fixed feature contract and a screening baseline."""

    def __init__(self, name, model, columns, quantile, *, clip_zero: bool = True):
        self.name = name
        self.model = model
        self.requested_columns = list(columns) if columns is not None else None
        self.columns: list[str] = []
        self.quantile = quantile
        self.clip_zero = clip_zero

    @property
    def required_columns(self) -> list[str]:
        return list(self.columns)

    def fit(self, train: pd.DataFrame) -> "_FeatureRegressor":
        self.columns = _resolve_columns(train, self.requested_columns)
        # The no-predictor comparison in feature screening uses empirical quantiles.
        if self.requested_columns == [] and self.quantile is not None:
            self.constant_ = np.quantile(train["y"], self.quantile)
        else:
            self.model.fit(train[self.columns], train["y"])
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        _resolve_columns(frame, self.columns)
        if hasattr(self, "constant_"):
            val = max(0.0, self.constant_) if self.clip_zero else float(self.constant_)
            return np.full(len(frame), val)
        preds = np.asarray(self.model.predict(frame[self.columns]), dtype=float)
        # Nhu cầu không thể âm (khi dự báo trực tiếp mức nhu cầu)
        return np.clip(preds, 0, None) if self.clip_zero else preds


class GradientBoostingModel(_FeatureRegressor):
    """Histogram gradient boosting with point or quantile loss."""

    def __init__(
        self,
        name: str,
        params: dict | None = None,
        columns: list[str] | None = None,
        *,
        clip_zero: bool = True,
    ):
        self.params = params or {}
        q = (
            self.params.get("quantile")
            if self.params.get("loss") == "quantile"
            else None
        )
        super().__init__(
            name,
            HistGradientBoostingRegressor(**self.params),
            columns,
            q,
            clip_zero=clip_zero,
        )


class LinearQuantileModel(_FeatureRegressor):
    """Fit one linear quantile directly, scaling only on this fold's training rows."""

    def __init__(self, name, quantile, params=None, columns=None, *, clip_zero: bool = True):
        regressor = QuantileRegressor(
            **{"alpha": 0.0, **(params or {})}, quantile=quantile
        )
        model = Pipeline([("scaler", StandardScaler()), ("quantile", regressor)])
        super().__init__(name, model, columns, quantile, clip_zero=clip_zero)


class ResidualQuantileModel:
    """Baseline + phân vị q của sai số (y − baseline) trên `lookback_days` ngày train gần nhất (None = toàn bộ).

    Cách đơn giản nhất để có khoảng dự báo từ một baseline: "trung bình 7 ngày, cộng phân vị q của sai số
    trong quá khứ". Dùng làm mốc so sánh cho khoảng dự báo của gradient boosting.
    """

    def __init__(
        self,
        name: str,
        base: str,
        quantile: float,
        lookback_days: int | None = 365,
        *,
        clip_zero: bool = True,
    ):
        self.name = name
        self.base = WeekdayAverage() if base == "weekday_avg" else BaselineModel(base)
        self.quantile = quantile
        self.lookback_days = None if lookback_days is None else int(lookback_days)
        self.clip_zero = clip_zero
        self.offset = 0.0

    @property
    def required_columns(self) -> list[str]:
        return self.base.required_columns

    def fit(self, train: pd.DataFrame) -> "ResidualQuantileModel":
        self.base.fit(train)
        recent = train if self.lookback_days is None else train.iloc[-self.lookback_days :]
        residuals = recent["y"].to_numpy() - self.base.predict(recent)
        self.offset = float(np.quantile(residuals, self.quantile))
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        raw = self.base.predict(frame) + self.offset
        return np.clip(raw, 0, None) if self.clip_zero else raw


LINEAR_RESQ_KINDS = {"lasso_resq", "ridge_resq", "elasticnet_resq"}
LINEAR_CV_DEFAULTS = {
    "cv_splits": 5,
    "n_alphas": 31,
    "alpha_min": 0.001,
    "alpha_max": 100.0,
}


class LinearResidualQuantileModel:
    """Hồi quy tuyến tính với cross-validation theo thời gian (chuẩn hóa nằm trong từng fold) + phân vị sai số gần nhất.

    Trả về ma trận (số ngày × số phân vị) đã sắp xếp không giao nhau và không âm, cùng giao diện với
    `QuantileSetModel` nên vòng lặp vận hành và registry dùng được trực tiếp mà không phân biệt loại model.
    """

    def __init__(
        self,
        name: str,
        quantiles: list[float],
        params: dict | None = None,
        columns: list[str] | None = None,
        lookback_days: int | None = 365,
        *,
        kind: str = "lasso_resq",
        clip_zero: bool = True,
    ):
        if kind not in LINEAR_RESQ_KINDS:
            raise ValueError(f"Unknown linear residual model: {kind}")
        self.kind = kind
        if list(quantiles) != sorted(quantiles):
            raise ValueError("quantiles phải tăng dần")
        self.name = name
        self.quantiles = [float(q) for q in quantiles]
        self.params = {**LINEAR_CV_DEFAULTS, **(params or {})}
        self.requested_columns = list(columns) if columns is not None else None
        self.lookback_days = None if lookback_days is None else int(lookback_days)
        self.clip_zero = clip_zero
        self.columns: list[str] = []
        self.pipe_: Pipeline | None = None
        self.mean_: float = 0.0
        self.offsets_: np.ndarray = np.zeros(len(self.quantiles), dtype=float)
        self.alpha_: float = float("nan")
        self.coef_: pd.Series = pd.Series(dtype=float)

    @property
    def required_columns(self) -> list[str]:
        return list(self.columns)

    def fit(self, train: pd.DataFrame) -> "LinearResidualQuantileModel":
        self.columns = _resolve_columns(train, self.requested_columns)
        y_arr = train["y"].to_numpy(dtype=float)
        self.mean_ = float(np.mean(y_arr))

        if len(self.columns) == 0:
            self.pipe_ = None
            self.alpha_ = float("nan")
            self.coef_ = pd.Series(dtype=float)
            yhat = np.full(len(y_arr), self.mean_, dtype=float)
        else:
            cv_splits = int(self.params["cv_splits"])
            max_iter = int(self.params.get("max_iter", 100_000))
            n_alphas = int(self.params["n_alphas"])
            alpha_min = float(self.params["alpha_min"])
            alpha_max = float(self.params["alpha_max"])
            n_splits = min(cv_splits, max(2, len(y_arr) // 20))
            X_arr = train[self.columns].to_numpy(dtype=float)

            step = self.kind.removesuffix("_resq")
            if self.kind == "ridge_resq":
                estimator = Ridge()
            elif self.kind == "elasticnet_resq":
                estimator = ElasticNet(
                    max_iter=max_iter, l1_ratio=float(self.params.get("l1_ratio", 0.5))
                )
            else:
                estimator = Lasso(max_iter=max_iter)

            # Chuẩn hóa đặt trong Pipeline để mỗi fold CV chỉ fit scaler trên phần quá khứ của chính fold đó.
            search = GridSearchCV(
                Pipeline([("scaler", StandardScaler()), (step, estimator)]),
                {f"{step}__alpha": np.geomspace(alpha_max, alpha_min, n_alphas)},
                cv=TimeSeriesSplit(n_splits=n_splits),
                scoring="neg_mean_squared_error",
                error_score="raise",
            ).fit(X_arr, y_arr)
            self.pipe_ = search.best_estimator_
            fitted = self.pipe_.named_steps[step]
            self.alpha_ = float(fitted.alpha)
            self.coef_ = pd.Series(fitted.coef_, index=self.columns, dtype=float)
            yhat = self.pipe_.predict(X_arr)

        residuals = y_arr - yhat
        if self.lookback_days is not None:
            residuals = residuals[-self.lookback_days :]
        self.offsets_ = np.quantile(residuals, self.quantiles).astype(float)
        return self

    def predict_base(self, frame: pd.DataFrame) -> np.ndarray:
        if len(self.columns) == 0 or self.pipe_ is None:
            return np.full(len(frame), self.mean_, dtype=float)
        _resolve_columns(frame, self.columns)
        return self.pipe_.predict(frame[self.columns].to_numpy(dtype=float))

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        raw = self.predict_base(frame)[:, None] + self.offsets_[None, :]
        if self.clip_zero:
            raw = np.clip(raw, 0.0, None)
        return np.sort(raw, axis=1)


class LinearResidualSingleQuantileModel(LinearResidualQuantileModel):
    """Một phân vị của model trên, trả về vector: backtest chấm từng phân vị như một model riêng."""

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return super().predict(frame)[:, 0]


# Keep existing imports and serialized Lasso models loadable.
LassoResidualQuantileModel = LinearResidualQuantileModel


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
        train = train.loc[: train["y"].last_valid_index()]  # bỏ các dòng y rỗng ở cuối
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
            raise ValueError(
                "StatsModel phải dự báo từ ngày ngay sau tập train (không hở ngày)"
            )
        y = frame["y"].to_numpy(dtype=float, copy=True)
        preds = np.empty(len(y))
        for i in range(len(y)):
            past = np.concatenate([self.history, y[:i]])  # chỉ đến ngày t-1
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
        return np.sort(
            np.column_stack([m.predict(frame) for m in self.members]), axis=1
        )


class AnchoredQuantileModel:
    """Dự báo độ lệch so với một cột mức nền nhân quả (`anchor`), rồi cộng lại mức nền đó.

    `fit` học trên mục tiêu `y - anchor` (không cắt âm bên trong); `predict` trả về
    `max(0, anchor + inner.predict(frame))` đã sắp xếp không giao nhau. Nhờ tính bất biến dịch chuyển
    của hàm pinball, tối ưu pinball trên `y - anchor` tương đương tối ưu trên `y`, đồng thời giúp cả
    mô hình cây lẫn mô hình tuyến tính ngoại suy được xu hướng tăng/giảm của mức nhu cầu.
    """

    def __init__(self, inner, anchor: str):
        if not anchor or anchor == "y":
            raise ValueError("target_anchor phải là tên cột feature hợp lệ, khác 'y'")
        self.inner = inner
        self.anchor = anchor
        self.name = getattr(inner, "name", "anchored")
        self.quantiles = getattr(inner, "quantiles", None)

    @property
    def required_columns(self) -> list[str]:
        inner_cols = list(getattr(self.inner, "required_columns", []))
        return list(dict.fromkeys([self.anchor, *inner_cols]))

    def fit(self, train: pd.DataFrame) -> "AnchoredQuantileModel":
        _resolve_columns(train, [self.anchor])
        shifted = train.assign(y=train["y"].to_numpy(dtype=float) - train[self.anchor].to_numpy(dtype=float))
        self.inner.fit(shifted)
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        _resolve_columns(frame, [self.anchor])
        level = frame[self.anchor].to_numpy(dtype=float)
        raw = np.asarray(self.inner.predict(frame), dtype=float)
        if raw.ndim == 1:
            return np.clip(level + raw, 0.0, None)
        return np.sort(np.clip(level[:, None] + raw, 0.0, None), axis=1)


# These specs carry their quantile at the top level, outside estimator parameters.
QUANTILE_MEMBER_KINDS = {
    "residual_quantile",
    "quantile_regression",
    "lightgbm",
    "xgboost",
}


def quantile_member_specs(base: dict, quantiles: list[float]) -> list[dict]:
    """Một spec cho mỗi phân vị, từ spec gốc của vòng lặp vận hành."""
    out = []
    for q in quantiles:
        spec = {**base, "name": f"{base.get('name', 'model')}_q{q}"}
        if base.get("kind") in QUANTILE_MEMBER_KINDS | LINEAR_RESQ_KINDS:
            spec["quantile"] = q
        elif base.get("kind") == "gradient_boosting":
            spec["params"] = {
                **(base.get("params") or {}),
                "loss": "quantile",
                "quantile": q,
            }
        else:
            raise ValueError(
                f"Vòng lặp vận hành cần model dự báo phân vị, "
                f"không phải {base.get('kind')!r}"
            )
        out.append(spec)
    return out


def quantile_model_spec(base: dict, quantiles: list[float]) -> dict:
    """Chuẩn hóa mọi cấu hình model phân vị về một spec thống nhất cho backtest và vòng lặp vận hành."""
    kind = base.get("kind")
    anchor = base.get("target_anchor")
    if kind in LINEAR_RESQ_KINDS:
        out = {
            "name": base.get("name", "forecast_model"),
            "kind": kind,
            "quantiles": list(quantiles),
            "params": base.get("params"),
            "columns": base.get("columns"),
            "lookback_days": base["lookback_days"] if "lookback_days" in base else 365,
        }
        if anchor:
            out["target_anchor"] = anchor
        return out
    inner_base = {k: v for k, v in base.items() if k != "target_anchor"}
    out = {
        "name": base.get("name", "forecast_model"),
        "kind": "quantile_set",
        "quantiles": list(quantiles),
        "model": inner_base,
    }
    if anchor:
        out["target_anchor"] = anchor
    return out


def make_model(spec: dict):
    anchor = spec.get("target_anchor")
    if anchor:
        inner_spec = {k: v for k, v in spec.items() if k != "target_anchor"}
        inner_spec["_clip_zero"] = False
        return AnchoredQuantileModel(make_model(inner_spec), anchor)

    clip_zero = bool(spec.get("_clip_zero", True))
    kind = spec.get("kind", spec["name"])
    if kind == "quantile_set":
        members = [
            make_model({**s, "_clip_zero": clip_zero})
            for s in quantile_member_specs(spec["model"], spec["quantiles"])
        ]
        return QuantileSetModel(spec["name"], spec["quantiles"], members)

    if kind in LINEAR_RESQ_KINDS:
        single = "quantile" in spec
        model = LinearResidualSingleQuantileModel if single else LinearResidualQuantileModel
        return model(
            spec.get("name", kind),
            [spec["quantile"]] if single else spec["quantiles"],
            kind=kind,
            params=spec.get("params"),
            columns=spec.get("columns"),
            lookback_days=spec["lookback_days"] if "lookback_days" in spec else 365,
            clip_zero=clip_zero,
        )

    if kind in BASELINE_COLUMNS:
        return BaselineModel(kind)
    if kind in StatsModel.CLASSES:
        return StatsModel(spec["name"], kind, spec.get("params"))

    if kind == "gradient_boosting":
        return GradientBoostingModel(
            spec["name"],
            spec.get("params"),
            columns=spec.get("columns"),
            clip_zero=clip_zero,
        )

    if kind in ("lightgbm", "xgboost"):
        q = float(spec["quantile"])
        params = {"n_jobs": 1, **(spec.get("params") or {})}
        if kind == "lightgbm":
            from lightgbm import LGBMRegressor

            params.setdefault("verbosity", -1)
            estimator = LGBMRegressor(**params, objective="quantile", alpha=q)
        else:
            from xgboost import XGBRegressor

            params.setdefault("tree_method", "hist")
            estimator = XGBRegressor(
                **params, objective="reg:quantileerror", quantile_alpha=q
            )
        return _FeatureRegressor(
            spec["name"], estimator, spec.get("columns"), q, clip_zero=clip_zero
        )

    if kind == "quantile_regression":
        return LinearQuantileModel(
            spec["name"],
            float(spec["quantile"]),
            spec.get("params"),
            spec.get("columns"),
            clip_zero=clip_zero,
        )

    if kind == "residual_quantile":
        return ResidualQuantileModel(
            spec["name"],
            spec["base"],
            float(spec["quantile"]),
            spec["lookback_days"] if "lookback_days" in spec else 365,
            clip_zero=clip_zero,
        )
    raise ValueError(f"Model không hỗ trợ: {kind}")


# How a kind of model is updated. Trees can go on from the model they have; a linear model is solved again each time.
TREE_KINDS = ("lightgbm", "xgboost", "gradient_boosting")


class AddedTrees:
    """A scikit-learn boosting model and later stages on top of it, each learned from what the stages before it left over.
    `warm_start` cannot do this: it puts the inputs into new bins, while the old trees keep the numbers of the old ones."""

    def __init__(self, stages: list):
        self.stages = stages

    @property
    def _predictors(self):
        return [p for stage in self.stages for p in stage._predictors]

    def get_params(self) -> dict:
        return self.stages[0].get_params()

    def predict(self, X) -> np.ndarray:
        return sum(stage.predict(X) for stage in self.stages)


def _more_trees(estimator, X: pd.DataFrame, y: pd.Series, trees: int):
    """The estimator with `trees` more trees for the days X, or None if it did not get all of them."""
    kind, params = type(estimator).__name__, estimator.get_params()
    if kind == "LGBMRegressor":
        new = type(estimator)(**{**params, "n_estimators": trees}).fit(X, y, init_model=estimator)
        return new if new.booster_.num_trees() == estimator.booster_.num_trees() + trees else None
    if kind == "XGBRegressor":
        new = type(estimator)(**{**params, "n_estimators": trees}).fit(X, y, xgb_model=estimator.get_booster())
        return new if new.get_booster().num_boosted_rounds() == estimator.get_booster().num_boosted_rounds() + trees else None
    stages = estimator.stages if isinstance(estimator, AddedTrees) else [estimator]
    stage = type(stages[0])(**{**params, "max_iter": trees}).fit(X, y - estimator.predict(X))
    return AddedTrees([*stages, stage]) if stage.n_iter_ == trees else None


def finetuned(model, new: pd.DataFrame, trees: int):
    """A copy of a fitted quantile model of trees with `trees` more of them for each quantile, learned from the days `new` alone.
    The trees it has stay as they are, and the given model is not changed. None if the days do not give
    all the trees, because they are too few or none of them lies outside a quantile: then the update is no real one."""
    model = copy.deepcopy(model)
    members, anchor = getattr(getattr(model, "inner", model), "members", []), getattr(model, "anchor", None)
    known = ("LGBMRegressor", "XGBRegressor", "HistGradientBoostingRegressor", "AddedTrees")
    if not members or not all(type(getattr(m, "model", None)).__name__ in known for m in members):
        raise ValueError("Only a model of trees can go on from the model it has")
    leaf = lambda p: p.get("min_child_samples") or p.get("min_samples_leaf") or p.get("min_child_weight") or 1  # noqa: E731
    if len(new) < 2 * max(leaf(m.model.get_params()) for m in members):  # no tree can split so few days
        return None
    y = new["y"] - new[anchor] if anchor else new["y"]
    for m in members:
        if (more := _more_trees(m.model, new[m.columns], y, trees)) is None:
            return None
        m.model = more
    return model


def model_quantile(spec: dict) -> float | None:
    """Phân vị mà model dự báo (None nếu là dự báo điểm)."""
    if spec.get("kind") in QUANTILE_MEMBER_KINDS or (spec.get("kind") in LINEAR_RESQ_KINDS and "quantile" in spec):
        return float(spec["quantile"])
    params = spec.get("params") or {}
    if params.get("loss") == "quantile":
        return float(params.get("quantile", 0.5))
    return None
