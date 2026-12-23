"""Ngưỡng cảnh báo error_too_high và coverage_too_low: đặt theo dao động đo được thay vì đặt tay.

Mức tham chiếu của hai quy tắc là điểm và độ phủ của năm validation (backtest ngay trước khi vận hành). Trong năm
đó model được coi là "bình thường", nhưng trung bình cửa sổ 28 ngày vẫn dao động quanh mức tham chiếu (Tết, mùa
vụ, nhiễu). Ngưỡng hợp lý phải nằm ngoài dao động bình thường đó, giống giới hạn kiểm soát trong kiểm soát quá
trình bằng thống kê (statistical process control, Montgomery: Introduction to Statistical Quality Control).

Script này đo, trên năm validation của cấu hình:
- tỷ số (điểm TB 28 ngày) / (điểm TB cả năm): lớn nhất và phân vị 0,95
- (độ phủ cả năm) − (độ phủ 28 ngày): lớn nhất và phân vị 0,95
rồi đếm trên năm replay (monitoring.csv) số lần mỗi ngưỡng ứng viên báo động (một lần cho mỗi đợt vượt ngưỡng,
như vòng lặp), cùng với ngưỡng đặt tay hiện tại.

Chạy (sau replay):  .venv/bin/python notebooks/08_alert_thresholds.py --config configs/public/ops_zenodo_dev2018.yaml
Kết quả: <output_dir>/alert_thresholds.csv

RECOVERED PROTOCOL (restored 2026-12-22 from commit 8f983a4, removed by d329509). Protocol, grids and criteria are
unchanged. Adaptations required by the present code and by D20, nothing else:
- reads monitoring.csv and initial_validation.csv of a replay made by ops.simulate with the CURRENT code; each candidate threshold is logged as a run.
Read at most 1096 rows of the Zenodo file (to 2018-12-31) through the pipeline configuration. Every trial is logged to
the workbench MLflow (experiment zenodo-2018-alert-thresholds). Results may differ from the ones that justified the frozen settings: the
comparison is made by tools/run_development_studies.py and reported, never used to change a setting.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from bloodcast import sources
from bloodcast.backtest import rolling_origin
from bloodcast.features import build_features
from bloodcast.models import quantile_member_specs
from bloodcast.ops.scoring import QuantileScore
from bloodcast.pipeline import _resolve_config, _series_frame
from bloodcast.privacy import check_output_dir

import _recovered


def _episodes(flag: pd.Series) -> int:
    """Số đợt vượt ngưỡng (chuỗi ngày liên tiếp True đếm là một lần báo)."""
    f = flag.fillna(False).astype(bool).to_numpy()
    return int(np.sum(f[1:] & ~f[:-1]) + (1 if len(f) and f[0] else 0))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    ops, exp = _recovered.start(args.config, "alert-thresholds")
    pcfg = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8")))
    out = Path(ops["output_dir"])
    check_output_dir(out, pcfg["source"], args.config, ops["pipeline_config"])
    w = ops["monitoring"]["window_days"]
    rules = ops["monitoring"]["rules"]

    data = sources.load(pcfg["source"])
    total, imputed = _series_frame(data, ops["target_series"])
    imputed = set(imputed) | set(data.unscored)
    frame = build_features(total, data.exog, pcfg["features"])
    q = [float(x) for x in ops["quantiles"]]
    scorer = QuantileScore(total, q)

    iv = ops["initial_validation"]
    hist = frame[frame.index < pd.Timestamp(ops["simulation"]["start"])]
    cols = [rolling_origin(hist, s, iv["start"], iv.get("refit_every_days", 30), iv["end"],
                           exclude_train=imputed).set_index("date")["y_pred"]
            for s in quantile_member_specs(ops["model"], q)]
    val = pd.DataFrame(np.sort(np.column_stack(cols), axis=1), index=cols[0].index, columns=q)
    val = val[~val.index.isin(list(imputed))]
    y = total.reindex(val.index).to_numpy(dtype=float)
    d = y[:, None] - val.to_numpy()
    day_score = pd.Series(np.maximum(np.array(q) * d, (np.array(q) - 1) * d).mean(axis=1), index=val.index)
    day_cov = pd.Series(((val[q[0]] <= y) & (y <= val[q[-1]])).astype(float).to_numpy(), index=val.index)
    ref_score, ref_cov = scorer.period(val), float(day_cov.mean())
    ratio = (day_score.rolling(w).mean() / ref_score).dropna()
    drop = (ref_cov - day_cov.rolling(w).mean()).dropna()

    mon = pd.read_csv(out / "monitoring.csv", parse_dates=["date"]).set_index("date")
    st_ref = pd.read_csv(out / "initial_validation.csv").iloc[0]      # mức tham chiếu mà replay đã dùng
    rep_ratio = mon["rolling_score"] / st_ref["pinball_per_day"]
    rep_drop = st_ref["coverage"] - mon["rolling_coverage"]

    rows = []
    for name, r_thr, c_thr in (("đặt tay (hiện tại)", rules["score_ratio_warning"], rules["coverage_drop"]),
                               ("lớn nhất năm validation", ratio.max(), drop.max()),
                               ("phân vị 0,95 năm validation", ratio.quantile(0.95), drop.quantile(0.95))):
        rows.append({"candidate": name, "score_ratio": round(float(r_thr), 3), "coverage_drop": round(float(c_thr), 3),
                     "validation_days_over_ratio": int((ratio > r_thr).sum()),
                     "validation_days_over_drop": int((drop > c_thr).sum()),
                     "replay_error_alerts": _episodes(rep_ratio > r_thr),
                     "replay_error_days": int((rep_ratio > r_thr).sum()),
                     "replay_coverage_alerts": _episodes(rep_drop > c_thr),
                     "replay_coverage_days": int((rep_drop > c_thr).sum())})
    res = pd.DataFrame(rows)
    for r in rows:
        _recovered.trial(args.config, ops, r["candidate"], {"candidate": r["candidate"]},
                         {k: v for k, v in r.items() if k != "candidate"})
    res.to_csv(out / "alert_thresholds.csv", index=False)
    print(f"validation: ref_score={ref_score:.3f} ref_cov={ref_cov:.3f} windows={len(ratio)}")
    print(res.to_string(index=False))


if __name__ == "__main__":
    main()
