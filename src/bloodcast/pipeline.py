"""Pipeline huấn luyện + đánh giá, chạy từ đầu đến cuối bằng một lệnh:

    .venv/bin/python -m bloodcast.pipeline --config configs/zenodo.yaml

Các bước: ingest → validate → features → backtest từng (chuỗi × model) → metric
→ ghi MLflow → xuất báo cáo vào output_dir. Mọi thông số nằm trong file cấu hình.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import mlflow
import numpy as np
import pandas as pd
import yaml

from . import development, sources
from .artifacts import FoldArchive, configuration, csv_bytes, json_bytes, publish
from .backtest import rolling_origin
from .evaluate import accuracy_metrics, interval_metrics, quantile_metrics
from .features import BASELINE_COLUMNS, build_features
from .models import model_quantile
from .privacy import check_output_dir, check_tracking_uri, is_private
from .tracking import runtime, trace_work
from .validate import checks_to_frame, validate


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# Một quy tắc "dirty" duy nhất cho mọi lần chạy ghi vào MLflow: thay đổi trong các tệp ĐÃ theo dõi của các thư mục này.
DIRTY_PATHS = (
    "src",
    "configs",
    "tools",
    "notebooks",
    "docker",
    "pyproject.toml",
    "requirements.lock.txt",
)


def _repo_root() -> Path | None:
    """Thư mục gốc của checkout đang chạy (không phải thư mục làm việc), hoặc None khi chạy từ image không có .git."""
    root = Path(__file__).resolve().parents[2]
    return root if (root / ".git").exists() else None


def _git(*args: str) -> str | None:
    root = _repo_root()
    if root is None:
        return None
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _git_dirty() -> bool | None:
    """True nếu có thay đổi chưa commit ở tệp đã theo dõi trong DIRTY_PATHS; None nếu không biết."""
    out = _git("status", "--porcelain", "--untracked-files=no", "--", *DIRTY_PATHS)
    if out is not None:
        return bool(out)
    revision = os.environ.get("BLOODCAST_SOURCE_REVISION", "")
    if re.fullmatch(r"[0-9a-f]{40}(-dirty)?", revision):
        return revision.endswith("-dirty")
    return None


def _git_head() -> str:
    """Mã commit HEAD đầy đủ (40 ký tự), hoặc 'unknown'. Trong image: lấy từ BLOODCAST_SOURCE_REVISION."""
    head = _git("rev-parse", "HEAD")
    if head and re.fullmatch(r"[0-9a-f]{40}", head):
        return head
    revision = os.environ.get("BLOODCAST_SOURCE_REVISION", "")
    return revision[:40] if re.fullmatch(r"[0-9a-f]{40}(-dirty)?", revision) else "unknown"


def _git_commit() -> str:
    """Commit HEAD đầy đủ (40 ký tự), thêm '-dirty' theo quy tắc DIRTY_PATHS. 'unknown' khi không biết.
    Trước 22/12/2026 trường này là commit gần nhất có đổi code hoặc cấu hình (7 ký tự), không phải HEAD;
    các lần chạy cũ giữ nguyên giá trị đó. Bản phát hành của một lần chạy là HEAD này."""
    head = _git_head()
    if head == "unknown":
        return "unknown"
    return head + ("-dirty" if _git_dirty() else "")


def source_identity(*configs: str, data: str | None = None) -> dict[str, str]:
    """Định danh của một lần chạy: HEAD đầy đủ, cờ dirty, SHA-256 của code đã cài, của tệp cấu hình và của dữ liệu.

    `configs`: đường dẫn tệp cấu hình theo thứ tự quan trọng (cấu hình vận hành trước, cấu hình pipeline sau).
    Chỉ băm byte của tệp; không đọc nội dung dữ liệu.
    """
    from .artifacts import code_sha256

    dirty = _git_dirty()
    out = {
        "git_head": _git_head(),
        "git_dirty": "unknown" if dirty is None else str(dirty).lower(),
        "code_sha256": code_sha256(),
    }
    if configs:
        out["config_sha256"] = _file_sha256(configs[0])
        if len(configs) > 1:
            out["pipeline_config_sha256"] = _file_sha256(configs[1])
    if data:
        out["data_sha256"] = _file_sha256(data)
    return out


FILL_FROM_DAYS_BEFORE = 7


def fill_missing(y: pd.Series) -> pd.Series:
    """A missing day gets the number of the same weekday a week before; if that is missing too, of the last day before it."""
    return y.fillna(y.shift(FILL_FROM_DAYS_BEFORE)).ffill()


def _series_frame(
    data: sources.SourceData, name: str, through=None
) -> tuple[pd.Series, pd.DatetimeIndex]:
    """Trả về chuỗi theo ngày liên tục và danh sách ngày đã được điền (do thiếu trong dữ liệu gốc).

    Ngày thiếu được điền bằng giá trị cùng thứ tuần trước (seasonal naive) để lag/rolling của
    các ngày sau không bị đứt. Ngày được điền KHÔNG được tính vào metric đánh giá.
    `through`: ngày cuối cần có; các ngày sau dòng cuối của nguồn (chưa nhận được) cũng là ngày thiếu.
    """
    d = data.demand[data.demand["series"] == name]
    y = d.set_index("date")["y"].sort_index().asfreq("D")
    if through is not None and pd.Timestamp(through) > y.index[-1]:
        y = y.reindex(pd.date_range(y.index[0], through, freq="D", name=y.index.name))
    imputed = y.index[y.isna()]
    if len(imputed):
        y = fill_missing(y)
    return y, imputed


def _resolve_config(cfg: dict) -> dict:
    """Điền các giá trị suy ra được: lịch lễ đọc từ file."""
    feats = cfg["features"]
    if feats.get("holidays_file"):
        feats["holidays"] = yaml.safe_load(
            Path(feats["holidays_file"]).read_text(encoding="utf-8")
        )["holidays"]
    return cfg


def run(config_path: str, *, tracking_uri: str | None = None) -> pd.DataFrame:
    cfg = _resolve_config(yaml.safe_load(Path(config_path).read_text(encoding="utf-8")))
    out = Path(cfg["output_dir"])
    check_output_dir(out, cfg["source"], config_path)
    uri = tracking_uri or cfg.get("mlflow_tracking_uri", "sqlite:///mlflow.db")
    check_tracking_uri(uri, cfg["source"], config_path)
    out.mkdir(parents=True, exist_ok=True)

    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(cfg["experiment"])
    bt = cfg["backtest"]
    tracing = os.getenv("BLOODCAST_TRACE_PUBLIC") == "1" and not is_private(
        cfg["source"], config_path
    )

    rows, all_preds, run_ids = [], [], {}
    client = mlflow.MlflowClient()
    tags = {**development.tags(), "origin": "backtest", "mlflow.note.content":
            "Rolling one-day forecasts. The parent contains the input configuration, checks, predictions and scores."}
    with TemporaryDirectory() as tmp, mlflow.start_run(run_name="pipeline", tags=tags) as parent:
        with trace_work("backtest inputs", enabled=tracing, run_id=parent.info.run_id):
            data = sources.load(cfg["source"])
            for note in data.notes:
                print("[ingest]", note)
            checks = validate(
                data, cfg["series"], cfg.get("validation", {}).get("max_missing_days", 0),
                exog_used=bool(cfg["features"].get("exogenous")),
            )
            checks_df = checks_to_frame(checks)
            checks_df.to_csv(out / "validation.csv", index=False)
            print(f"[validate] {int(checks_df['passed'].sum())}/{len(checks_df)} kiểm tra đạt")
        lineage = {
            "data_sha256": _file_sha256(cfg["source"]["path"]),
            "git_commit": _git_commit(),
            "runtime": runtime(),
            "config": config_path,
            **{
                k: v
                for k, v in source_identity(config_path).items()
                if k != "data_sha256"
            },
        }
        archive = Path(tmp) / "fold-models.zip"
        mlflow.log_params(
            {
                **lineage,
                "source": cfg["source"]["name"],
                "test_start": bt["test_start"],
                "refit_every_days": bt["refit_every_days"],
            }
        )


        # 3. Features (một lần cho mỗi chuỗi, không phụ thuộc model)
        frames, imputed_days = {}, set(data.unscored)
        for s in cfg["series"]:
            y, imputed = _series_frame(data, s)
            imputed_days |= set(imputed)
            frames[s] = build_features(y, data.exog, cfg["features"])
        if imputed_days:
            print(
                f"[features] đã điền {len(imputed_days)} ngày thiếu (loại khỏi đánh giá): "
                f"{sorted(d.date().isoformat() for d in imputed_days)}"
            )
            mlflow.log_param(
                "imputed_days",
                ",".join(sorted(d.date().isoformat() for d in imputed_days)),
            )

        # 4–5. Backtest từng (chuỗi × model) và đánh giá
        preds_by_key = {}
        for s, frame in frames.items():
            train_part = frame[
                (frame.index < pd.Timestamp(bt["test_start"]))
                & ~frame.index.isin(imputed_days)
            ]
            mase_scale = float(np.mean(np.abs(train_part["y"] - train_part["lag_7"])))

            for spec in cfg["models"]:
                name = f"{s}/{spec['name']}"
                with mlflow.start_run(run_name=name, nested=True, tags=tags) as child:
                    run_ids[name] = child.info.run_id
                    with (
                        trace_work("rolling backtest", enabled=tracing, run_id=child.info.run_id),
                        FoldArchive(archive) as capture,
                    ):
                        pred = rolling_origin(
                            frame,
                            spec,
                            bt["test_start"],
                            bt["refit_every_days"],
                            exclude_train=imputed_days,
                            capture=capture,
                        )
                    pred = pred[~pred["date"].isin(imputed_days)].reset_index(drop=True)

                    metrics = accuracy_metrics(
                        pred["y_true"].to_numpy(), pred["y_pred"].to_numpy(), mase_scale
                    )
                    q = model_quantile(spec)
                    if q is not None:
                        metrics.update(
                            quantile_metrics(
                                pred["y_true"].to_numpy(), pred["y_pred"].to_numpy(), q
                            )
                        )

                    mlflow.log_params(
                        {
                            "series": s,
                            "model": spec["name"],
                            "model_spec": json.dumps(spec, sort_keys=True),
                            "refit_every_days": bt["refit_every_days"],
                            "feature_scope": "available in input frame",
                            "predictor_inputs": BASELINE_COLUMNS.get(
                                spec.get("base", spec["name"]),
                                "demand history" if spec.get("kind") in ("ets", "arima")
                                else spec.get("columns", "all predictors in configured feature frame"),
                            ),
                            **lineage,
                            "quantile": q,
                            "n_features": frame.shape[1] - 1,
                            "n_test_days": len(pred),
                            "evaluation_start": str(pred["date"].min().date()),
                            "evaluation_end": str(pred["date"].max().date()),
                            **{
                                f"hp_{k}": v
                                for k, v in (spec.get("params") or {}).items()
                            },
                        }
                    )
                    mlflow.log_metrics(metrics)

                    rows.append(
                        {
                            "series": s,
                            "model": spec["name"],
                            "output": "point" if q is None else f"q{q:.2f}",
                            "n_test_days": len(pred),
                            **metrics,
                        }
                    )
                    pred = pred.assign(series=s, model=spec["name"])
                    preds_by_key[(s, spec["name"])] = pred
                    all_preds.append(pred)
                    publish(client, child.info.run_id,
                            model_artifacts(cfg, spec, frame, pred, archive))

        # Khoảng dự báo: ghép một model phân vị dưới và một model phân vị trên (cùng chuỗi, cùng ngày)
        range_rows = []
        for r in cfg.get("ranges", []):
            for s in frames:
                lo = preds_by_key[(s, r["lower"])].set_index("date")
                hi = preds_by_key[(s, r["upper"])].set_index("date").reindex(lo.index)
                nominal = round(
                    model_quantile(_spec(cfg, r["upper"]))
                    - model_quantile(_spec(cfg, r["lower"])),
                    4,
                )
                m = interval_metrics(
                    lo["y_true"].to_numpy(),
                    lo["y_pred"].to_numpy(),
                    hi["y_pred"].to_numpy(),
                    nominal,
                )

                name = f"range/{s}/{r['name']}"
                with mlflow.start_run(run_name=name, nested=True, tags=tags) as child:
                    run_ids[name] = child.info.run_id
                    mlflow.log_params(
                        {
                            "series": s,
                            "range": r["name"],
                            "evaluation_start": str(lo.index.min().date()),
                            "evaluation_end": str(lo.index.max().date()),
                            "lower": r["lower"],
                            "upper": r["upper"],
                            "nominal_coverage": nominal,
                            "refit_every_days": bt["refit_every_days"],
                            **lineage,
                        }
                    )
                    mlflow.log_metrics(m)
                    publish(client, child.info.run_id, interval_artifacts(cfg, s, r, lo, hi, run_ids))

                range_rows.append(
                    {
                        "series": s,
                        "range": r["name"],
                        "lower": r["lower"],
                        "upper": r["upper"],
                        **m,
                    }
                )

        if range_rows:
            pd.DataFrame(range_rows).to_csv(out / "ranges.csv", index=False)

        # 6. Xuất báo cáo
        metrics_df = pd.DataFrame(rows)
        metrics_df.to_csv(out / "metrics.csv", index=False)
        pd.concat(all_preds).to_csv(out / "predictions.csv", index=False)
        (out / "run_info.json").write_text(
            json.dumps(
                {
                    **lineage,
                    "mlflow_run_id": parent.info.run_id,
                    "experiment": cfg["experiment"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        _write_markdown(
            metrics_df,
            checks_df,
            data.notes,
            lineage,
            parent.info.run_id,
            cfg,
            out / "metrics.md",
        )
        mlflow.log_metrics({"model_evaluations": len(rows), "interval_evaluations": len(range_rows)})
        files = {name: out / name for name in ("metrics.csv", "validation.csv", "predictions.csv", "metrics.md", "run_info.json")}
        if range_rows:
            files["ranges.csv"] = out / "ranges.csv"
        publish(client, parent.info.run_id, {**files, **summary_artifacts(cfg, run_ids)})
    print(f"[done] kết quả ở {out}/ — MLflow run {parent.info.run_id}")
    return metrics_df


def summary_artifacts(cfg, run_ids):
    return {"configuration.json": json_bytes(configuration(cfg)),
            "child-runs.json": json_bytes(run_ids)}


def model_artifacts(cfg, spec, frame, pred, archive):
    return {
        "configuration.json": json_bytes({**configuration(cfg), "fit": spec}),
        "inputs.csv": csv_bytes(frame.rename_axis("date"), index=True),
        "predictions.csv": csv_bytes(pred),
        "fold-models.zip": archive,
    }


def interval_artifacts(cfg, series, spec, lo, hi, run_ids):
    table = pd.DataFrame({"actual":lo["y_true"], "lower":lo["y_pred"], "upper":hi["y_pred"],
                          "lower_fold":lo["fold"], "upper_fold":hi["fold"],
                          "lower_train_end": lo["train_end"], "upper_train_end": hi["train_end"]})
    table["crossed"] = table.lower > table.upper
    table[["lower", "upper"]] = np.sort(table[["lower", "upper"]].to_numpy(), axis=1)
    table["covered"] = table.actual.between(table.lower, table.upper)
    return {
        "configuration.json": json_bytes({**configuration(cfg), "series":series, "interval":spec}),
        "predictions.csv": csv_bytes(table, index=True),
        "component-runs.json": json_bytes({k: run_ids[f"{series}/{spec[k]}"] for k in ("lower","upper")}),
    }


def _spec(cfg: dict, name: str) -> dict:
    return next(m for m in cfg["models"] if m["name"] == name)


def _write_markdown(
    metrics_df, checks_df, notes, lineage, run_id, cfg, path: Path
) -> None:
    def fmt(df, cols):
        df = df.copy()
        for col in cols:
            if col in df:
                df[col] = df[col].map(lambda v: "" if pd.isna(v) else f"{v:.3f}")
        return df

    has_q = "pinball" in metrics_df
    acc_cols = [
        "series",
        "model",
        "output",
        "n_test_days",
        "mae",
        "rmse",
        "bias",
        "mase",
        "wape",
    ] + (["pinball", "coverage"] if has_q else [])
    acc = fmt(
        metrics_df[[c for c in acc_cols if c in metrics_df]],
        ["mae", "rmse", "bias", "mase", "wape", "pinball", "coverage"],
    )

    lines = [
        f"# Kết quả backtest — {cfg['experiment']}",
        "",
        "> File này được pipeline sinh tự động, không sửa tay.",
        "",
        f"- Nguồn dữ liệu: `{cfg['source']['name']}` (sha256 `{lineage['data_sha256'][:12]}…`)",
        f"- Code: commit `{lineage['git_commit']}` · cấu hình `{lineage['config']}`",
        f"- MLflow run: `{run_id}`",
        f"- Test từ {cfg['backtest']['test_start']}, train lại mỗi {cfg['backtest']['refit_every_days']} ngày",
    ]
    if cfg["features"].get("holidays"):
        lines.append(
            f"- Feature ngày lễ: {len(cfg['features']['holidays'])} đợt nghỉ từ `{cfg['features'].get('holidays_file')}`"
        )

    lines += (
        [""]
        + [f"- {n}" for n in notes]
        + [
            "",
            "## Độ chính xác (dự báo 1 ngày tới)",
            "",
            "`output`: `point` = dự báo điểm; `qX` = dự báo phân vị X (cận của khoảng dự báo). "
            "Với dự báo phân vị, MAE/bias không phải thước đo chính: xem pinball và coverage.",
            "",
            acc.to_markdown(index=False),
            "",
        ]
    )

    ranges_path = path.parent / "ranges.csv"
    if cfg.get("ranges") and ranges_path.exists():
        rg = fmt(
            pd.read_csv(ranges_path), ["nominal", "coverage", "width", "interval_score"]
        )
        lines += [
            "## Khoảng dự báo",
            "",
            "Khoảng [phân vị dưới, phân vị trên]. Tốt khi `coverage` gần `nominal` và `width` hẹp; "
            "`interval_score` (điểm Winkler) gộp cả hai, nhỏ hơn là tốt hơn. `crossed`: số ngày hai đầu bị ngược.",
            "",
            rg.to_markdown(index=False),
            "",
        ]

    lines += ["## Kiểm tra dữ liệu", "", checks_df.to_markdown(index=False), ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy pipeline dự báo nhu cầu máu")
    parser.add_argument("--config", required=True)
    run(parser.parse_args().config)


if __name__ == "__main__":
    main()
