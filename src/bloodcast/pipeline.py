"""Pipeline huấn luyện + đánh giá, chạy từ đầu đến cuối bằng một lệnh:

    .venv/bin/python -m bloodcast.pipeline --config configs/zenodo.yaml

Các bước: ingest → validate → features → backtest từng (chuỗi × model) → metric + chi phí
→ ghi MLflow → xuất báo cáo vào output_dir. Mọi thông số nằm trong file cấu hình.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import yaml

from . import sources
from .backtest import rolling_origin
from .evaluate import accuracy_metrics, critical_ratio, interval_metrics, order_cost, quantile_metrics
from .features import build_features
from .models import model_quantile
from .privacy import check_output_dir
from .validate import checks_to_frame, validate


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_commit() -> str:
    """Commit gần nhất có thay đổi code hoặc cấu hình (không phải HEAD), để các commit chỉ sửa
    tài liệu hay báo cáo không làm đổi dấu vết. Thêm '-dirty' nếu code đang có thay đổi chưa commit."""
    try:
        sha = subprocess.run(["git", "log", "-1", "--format=%h", "--", "src", "configs", "pyproject.toml"],
                             capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", "src", "configs"], capture_output=True, text=True).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except Exception:
        return "unknown"


def _series_frame(data: sources.SourceData, name: str) -> tuple[pd.Series, pd.DatetimeIndex]:
    """Trả về chuỗi theo ngày liên tục và danh sách ngày đã được điền (do thiếu trong dữ liệu gốc).

    Ngày thiếu được điền bằng giá trị cùng thứ tuần trước (seasonal naive) để lag/rolling của
    các ngày sau không bị đứt. Ngày được điền KHÔNG được tính vào metric đánh giá.
    """
    d = data.demand[data.demand["series"] == name]
    y = d.set_index("date")["y"].sort_index().asfreq("D")
    imputed = y.index[y.isna()]
    if len(imputed):
        y = y.fillna(y.shift(7)).ffill()
    return y, imputed


def _resolve_config(cfg: dict) -> dict:
    """Điền các giá trị suy ra được: lịch lễ từ file, phân vị 'auto' = critical ratio từ chi phí."""
    feats = cfg["features"]
    if feats.get("holidays_file"):
        feats["holidays"] = yaml.safe_load(Path(feats["holidays_file"]).read_text(encoding="utf-8"))["holidays"]
    c = cfg.get("cost")
    q_star = critical_ratio(c["shortage_regular"], c["excess"]) if c else None
    cfg["_critical_ratio"] = q_star
    for spec in cfg["models"]:
        if spec.get("quantile") == "auto":
            spec["quantile"] = q_star
        if (spec.get("params") or {}).get("quantile") == "auto":
            spec["params"]["quantile"] = q_star
    return cfg


def _sensitivity(frames, cfg, truth, imputed_days) -> pd.DataFrame:
    """Chi phí trên năm VALIDATION khi đặt hàng ở các phân vị khác nhau.

    Chỉ dùng dữ liệu trước test_start, nên không làm "bẩn" tập test. Dùng để kiểm tra phân vị
    lý thuyết (critical ratio) có gần với phân vị tốt nhất trên thực tế không.
    """
    s_cfg, c = cfg["ordering_sensitivity"], cfg["cost"]
    frame = frames[c["order_series"]]
    rows = []
    for q in s_cfg["quantiles"]:
        spec = {**s_cfg["model"], "name": f"q{q}"}
        spec["params"] = {**spec.get("params", {}), "loss": "quantile", "quantile": q}
        pred = rolling_origin(frame, spec, s_cfg["start"], cfg["backtest"]["refit_every_days"], s_cfg["end"])
        pred = pred[~pred["date"].isin(imputed_days)].set_index("date")
        em = truth[c["emergency_series"]].reindex(pred.index).to_numpy()
        rg = truth[c["regular_series"]].reindex(pred.index).to_numpy()
        cost = order_cost(np.round(pred["y_pred"].to_numpy()), em, rg,
                          c["shortage_emergency"], c["shortage_regular"], c["excess"])
        rows.append({"quantile": q, **quantile_metrics(pred["y_true"].to_numpy(), pred["y_pred"].to_numpy(), q), **cost})
    return pd.DataFrame(rows)


def run(config_path: str) -> pd.DataFrame:
    cfg = _resolve_config(yaml.safe_load(Path(config_path).read_text(encoding="utf-8")))
    out = Path(cfg["output_dir"])
    check_output_dir(out, cfg["source"], config_path)
    out.mkdir(parents=True, exist_ok=True)

    # 1. Ingest
    data = sources.load(cfg["source"])
    for note in data.notes:
        print("[ingest]", note)

    # 2. Validate (dừng nếu có lỗi mức ERROR)
    checks = validate(data, cfg["series"], cfg.get("validation", {}).get("max_missing_days", 0))
    checks_df = checks_to_frame(checks)
    checks_df.to_csv(out / "validation.csv", index=False)
    print(f"[validate] {int(checks_df['passed'].sum())}/{len(checks_df)} kiểm tra đạt")

    mlflow.set_tracking_uri(cfg.get("mlflow_tracking_uri", "sqlite:///mlflow.db"))
    mlflow.set_experiment(cfg["experiment"])
    bt = cfg["backtest"]
    lineage = {"data_sha256": _file_sha256(cfg["source"]["path"]), "git_commit": _git_commit(),
               "config": config_path}

    rows, all_preds = [], []
    with mlflow.start_run(run_name="pipeline") as parent:
        mlflow.log_params({**lineage, "source": cfg["source"]["name"], "test_start": bt["test_start"],
                           "refit_every_days": bt["refit_every_days"]})
        mlflow.log_artifact(config_path)
        mlflow.log_artifact(str(out / "validation.csv"))

        # 3. Features (một lần cho mỗi chuỗi, không phụ thuộc model)
        frames, imputed_days = {}, set(data.unscored)
        for s in cfg["series"]:
            y, imputed = _series_frame(data, s)
            imputed_days |= set(imputed)
            frames[s] = build_features(y, data.exog, cfg["features"])
        if imputed_days:
            print(f"[features] đã điền {len(imputed_days)} ngày thiếu (loại khỏi đánh giá): "
                  f"{sorted(d.date().isoformat() for d in imputed_days)}")
            mlflow.log_param("imputed_days", ",".join(sorted(d.date().isoformat() for d in imputed_days)))

        # 3b. Chọn phân vị đặt hàng trên năm validation (trước test_start) nếu cấu hình yêu cầu
        c = cfg.get("cost")
        truth = {name: _series_frame(data, name)[0] for name in (c["emergency_series"], c["regular_series"])} if c else {}
        if cfg.get("ordering_sensitivity"):
            sens = _sensitivity(frames, cfg, truth, imputed_days)
            sens.to_csv(out / "ordering_sensitivity.csv", index=False)
            best = float(sens.loc[sens["cost_total"].idxmin(), "quantile"])
            cfg["_validation_quantile"] = best
            print(f"[sensitivity] phân vị rẻ nhất trên năm validation: {best} (critical ratio {cfg['_critical_ratio']:.3f})")
            mlflow.log_metric("validation_best_quantile", best)
            for spec in cfg["models"]:
                if spec.get("quantile") == "validation":
                    spec["quantile"] = best
                if (spec.get("params") or {}).get("quantile") == "validation":
                    spec["params"]["quantile"] = best

        # 4–5. Backtest từng (chuỗi × model) và đánh giá
        preds_by_key = {}
        for s, frame in frames.items():
            train_part = frame[(frame.index < pd.Timestamp(bt["test_start"])) & ~frame.index.isin(imputed_days)]
            mase_scale = float(np.mean(np.abs(train_part["y"] - train_part["lag_7"])))
            for spec in cfg["models"]:
                with mlflow.start_run(run_name=f"{s}/{spec['name']}", nested=True):
                    pred = rolling_origin(frame, spec, bt["test_start"], bt["refit_every_days"])
                    pred = pred[~pred["date"].isin(imputed_days)].reset_index(drop=True)
                    metrics = accuracy_metrics(pred["y_true"].to_numpy(), pred["y_pred"].to_numpy(), mase_scale)
                    q = model_quantile(spec)
                    if q is not None:
                        metrics.update(quantile_metrics(pred["y_true"].to_numpy(), pred["y_pred"].to_numpy(), q))
                    mlflow.log_params({"series": s, "model": spec["name"], **lineage, "quantile": q,
                                       "n_features": frame.shape[1] - 1, "n_test_days": len(pred),
                                       **{f"hp_{k}": v for k, v in (spec.get("params") or {}).items()}})
                    mlflow.log_metrics(metrics)
                    rows.append({"series": s, "model": spec["name"], "output": "point" if q is None else f"q{q:.2f}",
                                 "n_test_days": len(pred), **metrics})
                    pred = pred.assign(series=s, model=spec["name"])
                    preds_by_key[(s, spec["name"])] = pred
                    all_preds.append(pred)

        # Khoảng dự báo: ghép một model phân vị dưới và một model phân vị trên (cùng chuỗi, cùng ngày)
        range_rows = []
        for r in cfg.get("ranges", []):
            for s in frames:
                lo = preds_by_key[(s, r["lower"])].set_index("date")
                hi = preds_by_key[(s, r["upper"])].set_index("date").reindex(lo.index)
                nominal = round(model_quantile(_spec(cfg, r["upper"])) - model_quantile(_spec(cfg, r["lower"])), 4)
                m = interval_metrics(lo["y_true"].to_numpy(), lo["y_pred"].to_numpy(), hi["y_pred"].to_numpy(), nominal)
                with mlflow.start_run(run_name=f"range/{s}/{r['name']}", nested=True):
                    mlflow.log_params({"series": s, "range": r["name"], "lower": r["lower"], "upper": r["upper"], **lineage})
                    mlflow.log_metrics({k: v for k, v in m.items()})
                range_rows.append({"series": s, "range": r["name"], "lower": r["lower"], "upper": r["upper"], **m})
        if range_rows:
            pd.DataFrame(range_rows).to_csv(out / "ranges.csv", index=False)

        # Metric nghiệp vụ: chi phí khi đặt hàng theo dự báo của chuỗi tổng
        if c:
            for spec in cfg["models"]:
                pred = preds_by_key[(c["order_series"], spec["name"])].set_index("date")
                em = truth[c["emergency_series"]].reindex(pred.index).to_numpy()
                rg = truth[c["regular_series"]].reindex(pred.index).to_numpy()
                cost = order_cost(np.round(pred["y_pred"].to_numpy()), em, rg,
                                  c["shortage_emergency"], c["shortage_regular"], c["excess"])
                for r in rows:
                    if r["series"] == c["order_series"] and r["model"] == spec["name"]:
                        r.update(cost)
                with mlflow.start_run(run_name=f"cost/{spec['name']}", nested=True):
                    mlflow.log_params({"model": spec["name"], "order_series": c["order_series"], **lineage})
                    mlflow.log_metrics(cost)


        # 6. Xuất báo cáo
        metrics_df = pd.DataFrame(rows)
        metrics_df.to_csv(out / "metrics.csv", index=False)
        pd.concat(all_preds).to_csv(out / "predictions.csv", index=False)
        (out / "run_info.json").write_text(json.dumps(
            {**lineage, "mlflow_run_id": parent.info.run_id, "experiment": cfg["experiment"]}, indent=2), encoding="utf-8")
        _write_markdown(metrics_df, checks_df, data.notes, lineage, parent.info.run_id, cfg, out / "metrics.md")
        mlflow.log_artifacts(str(out))
    print(f"[done] kết quả ở {out}/ — MLflow run {parent.info.run_id}")
    return metrics_df


def _spec(cfg: dict, name: str) -> dict:
    return next(m for m in cfg["models"] if m["name"] == name)


def _write_markdown(metrics_df, checks_df, notes, lineage, run_id, cfg, path: Path) -> None:
    def fmt(df, cols):
        df = df.copy()
        for col in cols:
            if col in df:
                df[col] = df[col].map(lambda v: "" if pd.isna(v) else f"{v:.3f}")
        return df

    has_q = "pinball" in metrics_df
    acc_cols = ["series", "model", "output", "n_test_days", "mae", "rmse", "bias", "mase", "wape"] + (["pinball", "coverage"] if has_q else [])
    acc = fmt(metrics_df[[c for c in acc_cols if c in metrics_df]], ["mae", "rmse", "bias", "mase", "wape", "pinball", "coverage"])
    lines = [f"# Kết quả backtest — {cfg['experiment']}", "",
             "> File này được pipeline sinh tự động, không sửa tay.", "",
             f"- Nguồn dữ liệu: `{cfg['source']['name']}` (sha256 `{lineage['data_sha256'][:12]}…`)",
             f"- Code: commit `{lineage['git_commit']}` · cấu hình `{lineage['config']}`",
             f"- MLflow run: `{run_id}`",
             f"- Test từ {cfg['backtest']['test_start']}, train lại mỗi {cfg['backtest']['refit_every_days']} ngày"]
    if cfg["features"].get("holidays"):
        lines.append(f"- Feature ngày lễ: {len(cfg['features']['holidays'])} đợt nghỉ từ `{cfg['features'].get('holidays_file')}`")
    if cfg.get("_critical_ratio") is not None:
        c = cfg["cost"]
        lines.append(f"- Critical ratio = {c['shortage_regular']} / ({c['shortage_regular']} + {c['excess']}) "
                     f"= **{cfg['_critical_ratio']:.3f}** (phân vị dùng cho model đặt hàng)")
    if cfg.get("_validation_quantile") is not None:
        lines.append(f"- Phân vị rẻ nhất trên năm validation: **{cfg['_validation_quantile']}** (dùng cho model có `quantile: validation`)")
    lines += [""] + [f"- {n}" for n in notes] + ["", "## Độ chính xác (dự báo 1 ngày tới)", "",
              "`output`: `point` = dự báo điểm; `qX` = dự báo phân vị X (lượng đặt hàng). "
              "Với dự báo phân vị, MAE/bias không phải thước đo chính: xem pinball và coverage.", "",
              acc.to_markdown(index=False), ""]
    if "cost_total" in metrics_df:
        cost = metrics_df.dropna(subset=["cost_total"])[["model", "output", "cost_total", "cost_per_day",
                                                          "days_short_emergency", "days_short_any", "units_short", "units_excess"]]
        cost = cost.sort_values("cost_total")
        lines += ["## Chi phí đặt hàng theo dự báo tổng (công thức của bài báo gốc)", "",
                  "Xếp từ rẻ nhất đến đắt nhất.", "", cost.to_markdown(index=False), ""]
    ranges_path = path.parent / "ranges.csv"
    if cfg.get("ranges") and ranges_path.exists():
        rg = fmt(pd.read_csv(ranges_path), ["nominal", "coverage", "width", "interval_score"])
        lines += ["## Khoảng dự báo", "",
                  "Khoảng [phân vị dưới, phân vị trên]. Tốt khi `coverage` gần `nominal` và `width` hẹp; "
                  "`interval_score` (điểm Winkler) gộp cả hai, nhỏ hơn là tốt hơn. `crossed`: số ngày hai đầu bị ngược.", "",
                  rg.to_markdown(index=False), ""]
    sens_path = path.parent / "ordering_sensitivity.csv"
    if cfg.get("ordering_sensitivity") and sens_path.exists():
        sens = fmt(pd.read_csv(sens_path), ["pinball", "coverage"])
        s = cfg["ordering_sensitivity"]
        lines += [f"## Độ nhạy theo phân vị đặt hàng — năm validation {s['start']} → {s['end']}", "",
                  "Chỉ dùng dữ liệu trước tập test. Mục đích: kiểm tra critical ratio có gần phân vị rẻ nhất không.", "",
                  sens.to_markdown(index=False), ""]
    lines += ["## Kiểm tra dữ liệu", "", checks_df.to_markdown(index=False), ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy pipeline dự báo nhu cầu máu")
    parser.add_argument("--config", required=True)
    run(parser.parse_args().config)


if __name__ == "__main__":
    main()
