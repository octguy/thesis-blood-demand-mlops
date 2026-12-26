"""Replay vận hành từng ngày trên dữ liệu lịch sử THẬT, bao gồm bước B6–B9.

Mỗi ngày T trong khoảng replay, hệ thống làm đúng những việc nó sẽ làm khi chạy thật (`daily.run_day`):
  1. Nhận số thực tế của ngày hôm qua (T−1) → ghi bảng `actuals`.
  2. Monitoring: so dự báo của champion cho ngày T−1 với thực tế → điểm (pinball TB các phân vị), số thực tế
     có nằm trong khoảng dự báo không; trung bình trên cửa sổ giám sát; định kỳ tính PSI nhu cầu; áp quy tắc
     cảnh báo.
  3. Nếu đang có challenger chạy shadow đủ số ngày: so điểm thật của challenger với champion trong thời gian
     shadow → promote (đổi alias) hoặc reject.
  4. Quyết định train lại: đến lịch định kỳ, hoặc có cảnh báo CRITICAL (và đủ thời gian giãn cách).
     Ứng viên phải qua quality gate rồi mới được đăng ký làm challenger và chạy shadow.
  5. Dự báo cho ngày T bằng champion (dùng thật) và challenger (shadow, chỉ ghi lại).

Không có kịch bản giả lập: replay chỉ dùng số thực tế của nguồn dữ liệu. So sánh duy nhất là với chính hệ
thống khi KHÔNG BAO GIỜ train lại (giữ champion đầu tiên cả năm), trên cùng các ngày.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import mlflow
import numpy as np
import pandas as pd
import yaml

from .. import development
from ..artifacts import configuration, csv_bytes, json_bytes, publish
from ..pipeline import _file_sha256, _git_commit, _resolve_config
from ..privacy import PrivacyError, check_output_dir, is_private
from .daily import bootstrap, load_context, run_day


def run(config_path: str) -> dict:
    """Replay cả khoảng `simulation`: bootstrap rồi gọi `run_day` cho từng ngày, như scheduler gọi mỗi đêm."""
    ops = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    pcfg = _resolve_config(
        yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8"))
    )
    sim = ops["simulation"]
    sim_start, sim_end = pd.Timestamp(sim["start"]), pd.Timestamp(sim["end"])
    out = Path(ops["output_dir"])
    check_output_dir(out, pcfg["source"], config_path, ops["pipeline_config"])
    uri = os.getenv("MLFLOW_TRACKING_URI") or ops.get(
        "mlflow_tracking_uri", "sqlite:///mlflow.db"
    )
    if is_private(pcfg["source"], config_path, ops["pipeline_config"]) and urlsplit(
        uri
    ).scheme not in ("", "file", "sqlite"):
        raise PrivacyError("Private inputs require a local MLflow store")
    out.mkdir(parents=True, exist_ok=True)

    ctx = load_context(
        config_path, reset=True
    )  # mỗi lần replay bắt đầu từ kho và registry trống
    with mlflow.start_run(run_name="replay", tags=development.tags()) as replay:
        mlflow.log_params(
            {
                "sim_start": sim["start"],
                "sim_end": sim["end"],
                "registered_model": ctx.registry.name,
                "target_series": ctx.target,
                "quantiles": ",".join(map(str, ctx.quantiles)),
            }
        )

        # --- 0. Trước khi vận hành: đo mức tham chiếu trên năm validation, train champion đầu tiên ---
        val = bootstrap(ctx, sim_start)
        val.to_csv(out / "initial_validation.csv", index=False)
        st = ctx.store.get_state()
        print(
            f"[init] {st['score_label']} tham chiếu {st['reference_score']:.4g} {st['score_unit']}/ngày · "
            f"độ phủ khoảng dự báo tham chiếu {st['reference_coverage']:.2f} (danh nghĩa {st['nominal_coverage']:.2f})"
        )

        # --- 1–5. Mỗi đêm ---
        days = pd.date_range(sim_start, sim_end, freq="D")
        for T in days:
            run_day(ctx, T)

        # --- Tổng kết ---
        summary = _summarize(ctx, st["initial_version"], days, out)
        summary.update(
            {
                "target_series": ctx.target,
                "quantiles": ctx.quantiles,
                f"reference_{ctx.scorer.key}_per_day": st["reference_score"],
                "reference_coverage": st["reference_coverage"],
                "nominal_coverage": st["nominal_coverage"],
                "git_commit": _git_commit(),
                "data_sha256": _file_sha256(pcfg["source"]["path"]),
            }
        )
        mlflow.log_metrics(
            {k: v for k, v in summary.items() if isinstance(v, (int, float))}
        )
        (out / "summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        publish(
            ctx.registry.client,
            replay.info.run_id,
            {
                "configuration.json": json_bytes(
                    {
                        "operations": configuration(ctx.ops),
                        "pipeline": configuration(ctx.pcfg),
                    }
                ),
                "forecasts.csv": csv_bytes(
                    pd.DataFrame(
                        ctx.store.query(
                            "SELECT * FROM forecasts ORDER BY target_date, role"
                        )
                    )
                ),
                "version-runs.json": json_bytes(ctx.store.get_state()["runs"]),
                **{
                    name: out / name
                    for name in (
                        "initial_validation.csv",
                        "summary.json",
                        "predictions.csv",
                        "model_events.csv",
                        "alerts.csv",
                    )
                },
            },
        )
    ctx.store.close()
    print(f"[done] {json.dumps(summary, ensure_ascii=False)}")
    return summary


def _summarize(ctx, initial_version, days, out) -> dict:
    """Kết quả của vòng lặp (live) so với giữ champion đầu tiên cả năm (static), trên cùng các ngày được chấm."""
    store, k, q = ctx.store, ctx.scorer.key, ctx.quantiles
    mon = pd.DataFrame(store.query("SELECT * FROM monitoring ORDER BY date"))
    events = pd.DataFrame(
        store.query("SELECT * FROM model_events ORDER BY date, rowid")
    )
    alerts = pd.DataFrame(store.query("SELECT * FROM alerts ORDER BY date"))
    mon.to_csv(out / "monitoring.csv", index=False)
    events.to_csv(out / "model_events.csv", index=False)
    alerts.to_csv(out / "alerts.csv", index=False)

    eval_days = pd.DatetimeIndex(pd.to_datetime(mon["date"]))
    static = pd.DataFrame(
        ctx.registry.predict(initial_version, ctx.frame.loc[eval_days]),
        index=eval_days,
        columns=q,
    )
    actual = ctx.total.reindex(eval_days).to_numpy()
    covered = (static[q[0]].to_numpy() <= actual) & (actual <= static[q[-1]].to_numpy())
    mon.assign(
        static_lower=static[q[0]].to_numpy(),
        static_median=static[q[1]].to_numpy(),
        static_upper=static[q[-1]].to_numpy(),
        static_covered=covered,
    ).to_csv(out / "predictions.csv", index=False)

    served = {}
    if mon["served_covered"].notna().any():  # hiệu chỉnh khoảng phục vụ đang bật
        served = {
            "served_coverage_live": float(mon["served_covered"].mean()),
            "served_mean_width": float(
                (mon["served_upper"] - mon["served_lower"]).mean()
            ),
            # điểm của khoảng phục vụ, cùng công thức pinball 3 phân vị (trung vị không đổi)
            f"served_{k}_per_day": ctx.scorer.period(
                pd.DataFrame(
                    {
                        q[0]: mon["served_lower"].to_numpy(),
                        q[1]: mon["forecast"].to_numpy(),
                        q[2]: mon["served_upper"].to_numpy(),
                    },
                    index=eval_days,
                )
            ),
        }

    return {
        "days": len(mon),
        f"{k}_per_day_live": float(mon["score"].mean()),
        f"{k}_per_day_static": ctx.scorer.period(static),
        "mae_live": float(mon["abs_error"].mean()),
        "mae_static": float(np.mean(np.abs(static[q[1]].to_numpy() - actual))),
        "coverage_live": float(mon["covered"].mean()),
        "coverage_static": float(np.mean(covered)),
        "mean_width_live": float((mon["upper"] - mon["lower"]).mean()),
        **served,
        "n_alerts_critical": int((alerts["level"] == "CRITICAL").sum())
        if len(alerts)
        else 0,
        "n_alerts_warning": int((alerts["level"] == "WARNING").sum())
        if len(alerts)
        else 0,
        "n_gate_pass": int((events["event"] == "gate_pass").sum()),
        "n_gate_fail": int((events["event"] == "gate_fail").sum()),
        "n_promote": int((events["event"] == "promote").sum()) - 1,
        "n_reject": int((events["event"] == "reject").sum()),
    }


def main() -> None:
    p = argparse.ArgumentParser(
        description="Replay vận hành hệ thống dự báo trên dữ liệu lịch sử thật"
    )
    p.add_argument("--config", required=True)
    run(p.parse_args().config)


if __name__ == "__main__":
    main()
