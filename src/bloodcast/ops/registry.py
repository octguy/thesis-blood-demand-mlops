"""Model registry trên MLflow: đăng ký phiên bản model và gắn alias.

- Mỗi lần train tạo một phiên bản mới của registered model (ví dụ `platelet_total_order`).
- Alias `champion`: phiên bản đang dùng thật để đặt hàng.
- Alias `challenger`: phiên bản mới đang chạy shadow, chưa được dùng thật.
Đổi model đang dùng = chuyển alias, không phải sửa code. Rollback = chuyển alias về phiên bản cũ.
"""
from __future__ import annotations

import mlflow
import pandas as pd
from mlflow import MlflowClient
from mlflow.models import infer_signature

from ..features import feature_columns
from ..models import make_model


class Registry:
    def __init__(self, model_name: str):
        self.name = model_name
        self.client = MlflowClient()
        self._cache: dict[str, object] = {}

    def train_and_register(self, train: pd.DataFrame, spec: dict, as_of, tags: dict) -> str:
        """Train model trên `train` (đã bỏ dòng thiếu y), log lên MLflow, đăng ký phiên bản mới."""
        model = make_model(spec).fit(train)
        X = train[feature_columns(train)]
        with mlflow.start_run(run_name=f"train/{self.name}/{as_of}", nested=mlflow.active_run() is not None):
            mlflow.log_params({"as_of": str(as_of), "train_start": str(train.index[0].date()),
                               "train_end": str(train.index[-1].date()), "n_train": len(train), **tags,
                               **{f"hp_{k}": v for k, v in (spec.get("params") or {}).items()}})
            # cloudpickle: định dạng skops mặc định của MLflow 3 không chấp nhận các kiểu bên trong
            # HistGradientBoostingRegressor. Chỉ load model do chính hệ thống này tạo ra.
            info = mlflow.sklearn.log_model(model.model, name="model", serialization_format="cloudpickle",
                                            signature=infer_signature(X, model.model.predict(X)),
                                            registered_model_name=self.name)
        version = str(info.registered_model_version)
        self.client.set_model_version_tag(self.name, version, "as_of", str(as_of))
        self._cache[version] = model.model
        return version

    def set_alias(self, alias: str, version: str) -> None:
        self.client.set_registered_model_alias(self.name, alias, version)

    def delete_alias(self, alias: str) -> None:
        try:
            self.client.delete_registered_model_alias(self.name, alias)
        except Exception:
            pass

    def version_of(self, alias: str) -> str | None:
        try:
            return str(self.client.get_model_version_by_alias(self.name, alias).version)
        except Exception:
            return None

    def predict(self, version: str, frame: pd.DataFrame):
        """Dự báo bằng một phiên bản cụ thể (load từ registry, có cache)."""
        if version not in self._cache:
            self._cache[version] = mlflow.sklearn.load_model(f"models:/{self.name}/{version}")
        est = self._cache[version]
        return est.predict(frame[list(est.feature_names_in_)]).clip(min=0)
