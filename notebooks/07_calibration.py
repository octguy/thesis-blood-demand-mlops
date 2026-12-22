"""Chọn cách hiệu chỉnh khoảng dự báo (ops/calibration.py) trên năm DEV, bằng chính dự báo của vòng lặp.

Hiệu chỉnh chỉ đổi khoảng hiển thị, không đổi model nào được chọn (gate, shadow, giám sát dùng phân vị gốc),
nên áp các cách hiệu chỉnh lên dự báo gốc mà replay đã ghi trong monitoring.csv cho kết quả ĐÚNG như chạy lại cả
vòng lặp với cách hiệu chỉnh đó. Khởi động giống bootstrap: chạy qua năm validation (backtest train lại mỗi
refit_every_days ngày) rồi mang trạng thái sang năm replay.

Tiêu chí chọn: pinball TB 3 phân vị của khoảng phục vụ (trung vị không đổi). Với hai cận 0,1 và 0,9, điểm này tỷ lệ
với interval score của khoảng 80%, một proper scoring rule (Gneiting & Raftery 2007): khoảng quá hẹp hay quá rộng
đều bị điểm xấu. Độ phủ và độ rộng ghi kèm để đọc.

Chạy (sau replay dev):  .venv/bin/python notebooks/07_calibration.py --config configs/public/ops_zenodo_dev2018.yaml
Kết quả: <output_dir của cấu hình>/calibration_grid.csv

RECOVERED PROTOCOL (restored 2026-12-22 from commit 8f983a4, removed by d329509). Protocol, grids and criteria are
unchanged. Adaptations required by the present code and by D20, nothing else:
- reads monitoring.csv of a replay made by ops.simulate with the CURRENT code (the original replay output is not kept); each (method, window, gamma) trial is logged as a run.
Read at most 1096 rows of the Zenodo file (to 2018-12-31) through the pipeline configuration. Every trial is logged to
the workbench MLflow (experiment zenodo-2018-calibration). Results may differ from the ones that justified the frozen settings: the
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
from bloodcast.ops import calibration
from bloodcast.ops.scoring import QuantileScore
from bloodcast.pipeline import _resolve_config, _series_frame
from bloodcast.privacy import check_output_dir

import _recovered

WINDOWS = [28, 56, 91, 182, 365]
GAMMAS = [0.0, 0.005, 0.01, 0.02, 0.05]      # 0,005: giá trị Gibbs & Candès (2021) dùng trong thí nghiệm của bài


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    ops, exp = _recovered.start(args.config, "calibration")
    pcfg = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8")))
    out = Path(ops["output_dir"])
    check_output_dir(out, pcfg["source"], args.config, ops["pipeline_config"])

    data = sources.load(pcfg["source"])
    total, imputed = _series_frame(data, ops["target_series"])
    imputed = set(imputed) | set(data.unscored)
    frame = build_features(total, data.exog, pcfg["features"])
    q = [float(x) for x in ops["quantiles"]]
    target_alpha = 1 - (q[-1] - q[0])
    scorer = QuantileScore(total, q)

    # Năm validation: giống bootstrap (daily._backtest)
    iv = ops["initial_validation"]
    hist = frame[frame.index < pd.Timestamp(ops["simulation"]["start"])]
    cols = [rolling_origin(hist, s, iv["start"], iv.get("refit_every_days", 30), iv["end"],
                           exclude_train=imputed).set_index("date")["y_pred"]
            for s in quantile_member_specs(ops["model"], q)]
    val = pd.DataFrame(np.sort(np.column_stack(cols), axis=1), index=cols[0].index, columns=q)
    val = val[~val.index.isin(list(imputed))]
    y_val = total.reindex(val.index).to_numpy(dtype=float)

    # Năm replay: dự báo gốc của champion, đúng như vòng lặp đã phục vụ
    mon = pd.read_csv(out / "monitoring.csv", parse_dates=["date"]).set_index("date")
    raw = mon[["lower", "forecast", "upper"]].to_numpy(dtype=float)
    y = mon["actual"].to_numpy(dtype=float)

    def row(name, served, w=None, g=None):
        p = pd.DataFrame({q[0]: served[:, 0], q[1]: raw[:, 1], q[2]: served[:, 1]}, index=mon.index)
        r = {"method": name, "window_days": w, "gamma": g, "days": len(mon),
             "pinball_per_day": scorer.period(p),
             "coverage": float(np.mean((served[:, 0] <= y) & (y <= served[:, 1]))),
             "mean_width": float(np.mean(served[:, 1] - served[:, 0]))}
        _recovered.trial(args.config, ops, f"{name} window={w} gamma={g}", {"method": name, "window_days": w, "gamma": g},
                         {k: r[k] for k in ("days", "pinball_per_day", "coverage", "mean_width")})
        return r

    rows = [row("raw", raw[:, [0, 2]])]
    for w in WINDOWS:
        for g in GAMMAS:
            _, a0, s0 = calibration.run(val.to_numpy(dtype=float), y_val, target_alpha, g, w)
            served, _, _ = calibration.run(raw, y, target_alpha, g, w, alpha_t=a0, scores=s0)
            rows.append(row("cqr" if g == 0 else "aci", served, w, g))
    res = pd.DataFrame(rows)
    res.to_csv(out / "calibration_grid.csv", index=False)
    print(res.sort_values("pinball_per_day").round(3).to_string(index=False))


if __name__ == "__main__":
    main()
