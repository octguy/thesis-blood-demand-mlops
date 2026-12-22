"""Train lại bao lâu một lần? So các khoảng train lại trên MỘT năm, dữ liệu thật Zenodo (tổng tiểu cầu).

Dùng cùng model, feature, phân vị và cách chấm (pinball TB 3 phân vị) với vòng lặp vận hành, đọc từ cấu hình
vận hành. Mỗi khoảng train lại là một backtest rolling-origin, cửa sổ mở rộng: mô phỏng việc đi tiếp theo thời
gian, ngày nào cũng chỉ dùng dữ liệu trước ngày đó. "never" = train một lần trước ngày đầu năm, giữ cả năm.

Chọn khoảng train lại trên năm DEV (2018, cấu hình ops_zenodo_dev2018.yaml). Năm 2019 chỉ để kiểm tra cuối.
Chạy:  .venv/bin/python notebooks/06_retrain_schedule.py --config configs/public/ops_zenodo_dev2018.yaml
Kết quả: <output_dir của cấu hình>/retrain_schedule.csv

RECOVERED PROTOCOL (restored 2026-12-22 from commit 8f983a4, removed by d329509). Protocol, grids and criteria are
unchanged. Adaptations required by the present code and by D20, nothing else:
- every interval is also logged as an MLflow run; the script is started with a derived configuration whose output_dir and MLflow URI point at the workbench scratch area (tools/run_development_studies.py).
Read at most 1096 rows of the Zenodo file (to 2018-12-31) through the pipeline configuration. Every trial is logged to
the workbench MLflow (experiment zenodo-2018-retrain-schedule). Results may differ from the ones that justified the frozen settings: the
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

INTERVALS = {"never": 100_000, "180": 180, "90": 90, "30": 30}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    ops, exp = _recovered.start(args.config, "retrain-schedule")
    pcfg = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8")))
    out = Path(ops["output_dir"])
    check_output_dir(out, pcfg["source"], args.config, ops["pipeline_config"])
    out.mkdir(parents=True, exist_ok=True)

    data = sources.load(pcfg["source"])
    total, imputed = _series_frame(data, ops["target_series"])
    imputed = set(imputed) | set(data.unscored)
    frame = build_features(total, data.exog, pcfg["features"])
    q = [float(x) for x in ops["quantiles"]]
    scorer = QuantileScore(total, q)
    start, end = ops["simulation"]["start"], ops["simulation"]["end"]

    rows = []
    for label, every in INTERVALS.items():
        cols = [rolling_origin(frame, spec, start, every, end, exclude_train=imputed).set_index("date")["y_pred"]
                for spec in quantile_member_specs(ops["model"], q)]
        preds = pd.DataFrame(np.sort(np.column_stack(cols), axis=1), index=cols[0].index, columns=q)
        preds = preds[~preds.index.isin(list(imputed))]
        y = total.reindex(preds.index)
        rows.append({"refit_every": label, "days": len(preds), "pinball_per_day": scorer.period(preds),
                     "mae_median": float(np.mean(np.abs(y - preds[q[1]]))),
                     "bias_median": float(np.mean(y - preds[q[1]])),      # > 0: dự báo thấp hơn thực tế
                     "coverage": float(np.mean((preds[q[0]] <= y) & (y <= preds[q[-1]]))),
                     "mean_width": float(np.mean(preds[q[-1]] - preds[q[0]]))})
        print(rows[-1], flush=True)
        _recovered.trial(args.config, ops, f"refit every {label}", {"refit_every": label, "model": str(ops["model"])},
                         {k: v for k, v in rows[-1].items() if k not in ("refit_every",)})
    pd.DataFrame(rows).to_csv(out / "retrain_schedule.csv", index=False)


if __name__ == "__main__":
    main()
