"""Model registry trên MLflow: đăng ký phiên bản model và gắn alias.

- Mỗi lần train tạo một phiên bản mới của registered model (ví dụ `platelet-demand`).
  Một phiên bản gồm cả bộ model phân vị (trung vị + hai cận của khoảng dự báo), xem models.QuantileSetModel.
- Alias `champion`: phiên bản đang dùng thật.
- Alias `challenger`: phiên bản mới đang chạy shadow, chưa được dùng thật.
Vòng lặp đọc phiên bản từ SQLite. Alias phản ánh quyết định đã commit và được đồng bộ lại khi cần.

Mọi model dùng bảng feature (baseline, residual_quantile, gradient boosting) được bọc chung một lớp MLflow pyfunc,
nên registry không phụ thuộc thư viện của model (tài liệu 17). ETS / ARIMA chưa dùng được ở đây: chúng cần cả
chuỗi y từ lúc train tới ngày dự báo, không chỉ một dòng feature.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
from mlflow import MlflowClient
from mlflow.models import infer_signature
from mlflow.utils.mlflow_tags import MLFLOW_MODEL_VERSIONS

from .. import development
from ..artifacts import csv_bytes, json_bytes, publish
from ..features import feature_columns
from ..models import GradientBoostingModel, LinearQuantileModel, StatsModel, make_model
from ..run_tags import DAY, VERSION, run_name, version as shown_version, why
from ..tracking import algorithm, model_name


def _split_usage(model) -> dict:
    """Count distinct inputs used in fitted trees, separate from the serving schema."""
    inner = getattr(model, "inner", model)
    used = set()
    counts = {}
    for q, member in zip(
        getattr(inner, "quantiles", []), getattr(inner, "members", [])
    ):
        if not isinstance(member, GradientBoostingModel):
            return {}
        # sklearn exposes split indices only through its internal tree representation.
        trees = getattr(member.model, "_predictors", None)
        if not trees:
            return {}
        columns = set()
        for stage in trees:
            for tree in stage:
                nodes = getattr(tree, "nodes", None)
                if nodes is None or not {"is_leaf", "feature_idx"} <= set(
                    nodes.dtype.names or ()
                ):
                    return {}
                columns.update(
                    member.columns[i]
                    for i in nodes["feature_idx"][nodes["is_leaf"] == 0]
                )
        counts[f"n_split_features_q{q:g}"] = len(columns)
        used.update(columns)
    if not counts:
        return {}
    return {
        **counts,
        "n_split_features": len(used),
        "unused_in_splits": ",".join(sorted(set(inner.required_columns) - used))
        or "(none)",
    }


def learned(model) -> dict | None:
    """What a linear model learned, in the units of its inputs: forecast = [anchor +] intercept + sum of coefficient times input, then the
    added quantiles of its past errors. A quantile regression has such a line for each quantile (`lines`) and adds nothing; its
    `intercept` and `coefficients` are those of the middle one. None for a model that has no such numbers, one of trees for example."""
    anchor = getattr(model, "anchor", None)
    inner = getattr(model, "inner", model)
    if (members := getattr(inner, "members", None)) and all(isinstance(m, LinearQuantileModel) and hasattr(m.model[-1], "coef_") for m in members):
        lines = {}
        for q, member in zip(inner.quantiles, members, strict=True):
            scaler, fitted = member.model.named_steps["scaler"], member.model[-1]
            plain = np.asarray(fitted.coef_, dtype=float) / scaler.scale_
            lines[f"{100 * q:g} %"] = {"intercept": float(fitted.intercept_ - (plain * scaler.mean_).sum()), "coefficients": {str(c): float(v) for c, v in zip(member.columns, plain, strict=True)}}
        return {"kind": "quantile_regression", "alpha": float(members[0].model[-1].alpha), **lines[f"{100 * inner.quantiles[len(members) // 2]:g} %"], "added": {}, "lines": lines,
                **({"anchor": str(anchor)} if anchor else {})}
    pipe, coefficients = getattr(inner, "pipe_", None), getattr(inner, "coef_", None)
    if pipe is None or coefficients is None or not len(coefficients) or not hasattr(inner, "offsets_"):
        return None
    scaler, fitted = pipe.named_steps["scaler"], pipe[-1]
    plain = np.asarray(fitted.coef_, dtype=float) / scaler.scale_
    out = {"kind": str(inner.kind), "alpha": float(inner.alpha_), "intercept": float(fitted.intercept_ - (plain * scaler.mean_).sum()),
           "coefficients": {str(c): float(v) for c, v in zip(inner.columns, plain, strict=True)},
           "added": {f"{100 * q:g} %": float(v) for q, v in zip(inner.quantiles, inner.offsets_, strict=True)}}
    if anchor:
        out["anchor"] = str(anchor)
    return out


def days_learned(train: pd.DataFrame) -> str:
    """A fingerprint of the days a model learned from and their numbers: it changes when one of them is corrected later."""
    return hashlib.sha256("".join(f"{day:%Y%m%d}={float(y)!r};" for day, y in train["y"].items()).encode()).hexdigest()


def flat(known: dict) -> dict[str, float]:
    return {"learned_alpha": known["alpha"], "learned_intercept": known["intercept"], **{f"learned_coef_{k}": v for k, v in known["coefficients"].items()},
            **{f"learned_added_q{k.removesuffix(' %')}": v for k, v in known["added"].items()},
            **{f"learned_q{q.removesuffix(' %')}_{name}": v for q, line in known.get("lines", {}).items()
               for name, v in {"intercept": line["intercept"], **{f"coef_{k}": v for k, v in line["coefficients"].items()}}.items()}}


def numbers(known: dict | None) -> dict[str, str]:
    """{name: number as text}, four digits, in the order of the sum. Empty for a model that has no such numbers."""
    if not known:
        return {}
    found = {"alpha": known["alpha"], "intercept": known["intercept"], **known["coefficients"], **{f"added at {k}": v for k, v in known["added"].items()}}
    return ({"starts from": known["anchor"]} if known.get("anchor") else {}) | {k: f"{v:.4g}".replace("-", "−") for k, v in found.items()}


def in_words(known: dict | None, before: dict | None = None, vietnamese: bool = False, before_is: str = "") -> str:
    """`before_is`: which version the numbers in brackets are of. `alpha 10 · roll_sum_7 0.132 · added at 10 % −16.8 ...`, four digits: the full numbers are in learned.json."""
    if not known:
        return ""
    added, was = ("cộng thêm ở mức", before_is or "bản trước") if vietnamese else ("added at", before_is or "was")

    def shown(value):
        text = f"{value:.4g}".replace("-", "−")
        return text.replace(".", ",") if vietnamese else text

    def parts(d):
        return {"alpha": d["alpha"], "intercept": d["intercept"], **d["coefficients"], **{f"{added} {k}": v for k, v in d["added"].items()}}

    # Numbers of two kinds of model are no change of one another. An older store does not name the kind.
    old = {k: shown(v) for k, v in parts(before).items()} if before and before.get("kind", known.get("kind")) == known.get("kind", before.get("kind")) else {}
    prefix = f"anchor {known['anchor']} · " if known.get("anchor") else ""
    now, middle = parts(known), ""
    if lines := known.get("lines"):  # most inputs have no weight in a line; all numbers of all lines are in learned.json
        idle = [k for k in known["coefficients"] if abs(known["coefficients"][k]) < 1e-9]
        now, at = {k: v for k, v in now.items() if k not in idle}, next(k for k, line in lines.items() if line["coefficients"] == known["coefficients"])
        middle = (f" · {len(idle)} đầu vào có hệ số 0 · đây là đường của mức {at}; mỗi mức khác có đường riêng, trong learned.json" if vietnamese
                  else f" · {len(idle)} inputs with weight 0 · this is the line of the {at} level; each other level has its own, in learned.json")
    return prefix + " · ".join(f"{k} {shown(v)}" + (f" ({was} {old[k]})" if k in old and old[k] != shown(v) else "") for k, v in now.items()) + middle


class FeatureModel(mlflow.pyfunc.PythonModel):
    """Bọc một model đã fit của bloodcast kèm hợp đồng cột feature bắt buộc.

    Đầu vào: bảng feature (có thể chứa thêm cột thừa); đầu ra: dự báo (không âm), một cột mỗi phân vị.
    """

    def __init__(self, model, columns: list[str] | None = None, date_column: str | None = None):
        self.model = model
        self.columns = (
            list(columns)
            if columns is not None
            else list(getattr(model, "required_columns", []))
        )
        self.date_column = date_column

    def _prepare(self, model_input: pd.DataFrame) -> pd.DataFrame:
        if not self.columns:
            return model_input
        missing = [c for c in self.columns if c not in model_input.columns]
        if missing:
            raise ValueError(
                f"Thiếu cột feature bắt buộc theo hợp đồng model: {missing}"
            )
        return model_input[self.columns]

    def predict(self, context, model_input, params=None):
        if date_column := getattr(self, "date_column", None):
            dates = pd.to_datetime(model_input[date_column], format="%Y-%m-%d", errors="raise")
            model_input = model_input.set_index(pd.DatetimeIndex(dates)).drop(columns=date_column)
        return self.model.predict(self._prepare(model_input)).clip(min=0)


def publish_run_links(client, staged: str, published: str, versions) -> None:
    """MLflow renames registry rows but leaves the logged model's UI links unchanged."""
    for version in versions:
        model_id = version.source.removeprefix("models:/")
        if not model_id.startswith("m-") or "/" in model_id:
            continue
        model = client.get_logged_model(model_id)
        if model.source_run_id != version.run_id:
            continue
        links = json.loads(model.tags.get(MLFLOW_MODEL_VERSIONS, "[]"))
        updated = []
        for link in links:
            if link["name"] in (staged, published) and str(link["version"]) == str(version.version):
                link = {"name": published, "version": str(version.version)}
            if link not in updated:
                updated.append(link)
        if updated != links:
            client.set_logged_model_tags(model_id, {MLFLOW_MODEL_VERSIONS: json.dumps(updated)})


class Registry:
    def __init__(self, model_name: str):
        self.name = model_name
        self.client = MlflowClient()
        self._cache: dict[str, FeatureModel] = {}
        self._ids: dict[str, str | None] = {}
        self.run_metadata: dict[str, dict] = {}
        self.fit_seconds: dict[str, float] = {}  # versions fitted by this process
        self.trace_enabled = False

    def train_and_register(
        self,
        train: pd.DataFrame,
        spec: dict,
        as_of,
        tags: dict,
        metrics: dict[str, float] | None = None,
        evidence=None,
        datasets=(),
        labels: dict | None = None,
        fitted: tuple | None = None,
        experiment_id: str | None = None,
        about: str = "Dự báo nhu cầu của ngày mai. `@champion` là bản đang dùng, `@challenger` là bản đang chạy thử.",
    ) -> str:
        """Train model trên `train` (đã bỏ dòng thiếu y), log lên MLflow, đăng ký phiên bản mới.
        `labels`: bộ thẻ chung của run_tags.py; số phiên bản được điền sau khi đăng ký.
        `fitted`: (model đã tinh chỉnh từ bản trước, số giây đã mất), xem ops/policies.py; không có thì học lại từ đầu trên `train`.
        `experiment_id`: thí nghiệm khác thí nghiệm đang mở; `about`: mô tả của registered model."""
        if not FeatureModel.__module__.startswith("bloodcast."):
            # The model is pickled under this name; outside this process nobody could load it.
            raise RuntimeError(f"bloodcast was imported as {FeatureModel.__module__}; refusing to register a model")
        inner = spec.get("model", spec)  # quantile_set: tham số nằm ở model bên trong
        model_kind = str(inner.get("kind", inner.get("name", spec.get("kind"))))
        note = "Bản này học từ những ngày trước ngày được dùng. Điểm chạy thử so hai bản trên cùng những ngày."
        if tags.get("evaluation"):
            note += (" Ngày kiểm tra có thể trùng với ngày học: mỗi đợt kiểm tra dùng một mô hình riêng, chỉ học từ dữ liệu "
                     "trước đợt đó, còn bản này được huấn luyện sau khi kiểm tra.")
        given = dict(tags)
        day = given.pop(DAY, str(as_of))
        if day != str(as_of):
            given["fit_as_of"] = str(as_of)
        reason, against, evaluation = given.pop("reason", ""), given.pop("champion_version", None), given.pop("gate_id", None)
        given = {DAY: day, **({"compared_with": shown_version(against)} if against else {}),
                 **({"evaluation_run": evaluation} if evaluation else {}), **given}
        with mlflow.start_run(
            experiment_id=experiment_id, run_name=run_name(day, "", "not registered"),
            nested=mlflow.active_run() is not None,
            tags={**development.tags(), "mlflow.note.content": note, **(labels or {})},
        ) as run:
            mlflow.log_params(
                {
                    "train_start": str(train.index[0].date()),
                    "train_end": str(train.index[-1].date()),
                    "n_train": len(train),
                    **given,
                    "model_kind": model_name(algorithm(model_kind, spec.get("name"))),
                    "quantiles": ",".join(str(q) for q in spec.get("quantiles", [])),
                    **{f"hp_{k}": v for k, v in (inner.get("params") or {}).items()},
                    **({"quantile_window_days": spec["lookback_days"]} if "lookback_days" in spec else {}),
                    **({"target_anchor": spec["target_anchor"]} if spec.get("target_anchor") else {}),
                }
            )
            model = make_model(spec)
            if isinstance(model, StatsModel):
                raise ValueError(
                    f"Model {spec.get('kind')} (ETS/ARIMA) chưa dùng được trong vòng lặp vận hành"
                )
            began = time.perf_counter()
            if fitted:
                model, seconds = fitted
            else:
                model.fit(train)
                seconds = time.perf_counter() - began
            used_cols = list(getattr(model, "required_columns", feature_columns(train)))
            wrapper = FeatureModel(model, columns=used_cols)
            sig_X = train[used_cols] if used_cols else train[feature_columns(train)]
            cols_tag = ",".join(used_cols) or "(none)"
            usage = _split_usage(model)
            mlflow.log_params({
                "n_features": len(used_cols), "selected_columns": cols_tag, **usage,
            })

            # Lớp bọc được lưu bằng cloudpickle (mặc định của pyfunc). Chỉ load model do chính hệ thống này tạo ra.
            signature = infer_signature(sig_X, wrapper.predict(None, sig_X))
            info = mlflow.pyfunc.log_model(
                name="model",
                python_model=wrapper,
                signature=signature,
                input_example=sig_X.head(1) if evidence else None,
                code_paths=[str(Path(__file__).resolve().parents[1])],
            )
            known = learned(model)
            if known:
                mlflow.log_metrics(flat(known))
                mlflow.log_dict(known, "learned.json")
            if metrics:
                mlflow.log_metrics(metrics, model_id=info.model_id)
            if datasets:  # Zenodo only: the dataset record names that source
                self.client.log_inputs(run.info.run_id, list(datasets))
            if evidence:
                publish(self.client, run.info.run_id, {
                    **evidence, "training.csv": csv_bytes(train.rename_axis("date"), index=True),
                    "model.json": json_bytes({"model_id": info.model_id, "uri":f"models:/{info.model_id}",
                                               "signature":signature.to_dict(), "specification":spec}),
                })
            # Last: a run that stops before this line leaves no version, so no version lacks its files.
            version = str(mlflow.register_model(f"models:/{info.model_id}", self.name).version)
            mlflow.log_metric(VERSION, int(version))
            mlflow.set_tag("mlflow.runName", run_name(day, version, why(reason)))

        if not self.client.get_registered_model(self.name).description:
            self.client.update_registered_model(
                self.name,
                description=about,
            )
        # What it was trained on is in the parameters of its run. For public data, ops/records.py says more after the night.
        self.client.update_model_version(self.name, version, description=note)
        self.fit_seconds[version] = seconds
        self.run_metadata[version] = {
            "experiment_id": run.info.experiment_id,
            "run_id": run.info.run_id,
            "n_features": len(used_cols),
            "n_split_features": usage.get("n_split_features"),
            "as_of": str(as_of), "learned_days": days_learned(train),
            # What the comparison of two versions shows beside each other (ops/shadow.py).
            "model_kind": model_kind, "columns": ", ".join(used_cols) if len(used_cols) <= 12 else f"{len(used_cols)} columns",
            "settings": ", ".join(f"{k}={v}" for k, v in {**(inner.get("params") or {}), **({"quantile_window_days": spec["lookback_days"]} if "lookback_days" in spec else {})}.items()) or "none",
            "learned": known, "train_start": str(train.index[0].date()), "train_end": str(train.index[-1].date()),
            "data_version": ((labels or {}).get("data_id") or "").rpartition(" · ")[2] or None,
        }
        self._cache[version] = wrapper
        return version

    def model_id(self, version: str) -> str | None:
        """MLflow's own id of the logged model behind a version, for links between records."""
        if version not in self._ids:
            source = self.client.get_model_version(self.name, version).source or ""
            self._ids[version] = source.removeprefix("models:/") if source.startswith("models:/m-") else None
        return self._ids[version]

    def columns(self, version: str) -> list[str]:
        return list(self._cache[version].columns) if version in self._cache else []

    def set_alias(self, alias: str, version: str) -> None:
        self.client.set_registered_model_alias(self.name, alias, version)

    def delete_alias(self, alias: str) -> None:
        self.client.delete_registered_model_alias(self.name, alias)

    def version_of(self, alias: str) -> str | None:
        try:
            return str(self.client.get_model_version_by_alias(self.name, alias).version)
        except Exception:
            return None

    def _loaded(self, version: str) -> FeatureModel:
        if version not in self._cache:
            loaded = mlflow.pyfunc.load_model(f"models:/{self.name}/{version}")
            self._cache[version] = loaded.unwrap_python_model()
        return self._cache[version]

    def model(self, version: str):
        """The fitted model of a version, to go on learning from. The version itself never changes."""
        return self._loaded(version).model

    def predict(self, version: str, frame: pd.DataFrame):
        """Dự báo bằng một phiên bản cụ thể (load từ registry, có cache), kiểm tra hợp đồng cột."""
        return self._loaded(version).predict(None, frame)
