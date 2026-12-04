"""Mô phỏng vận hành hệ thống từng ngày trên dữ liệu lịch sử (replay), bao gồm bước B6–B9.

Mỗi ngày T trong khoảng mô phỏng, hệ thống làm đúng những việc nó sẽ làm khi chạy thật:
  1. Nhận số thực tế của ngày hôm qua (T−1) → ghi bảng `actuals`.
  2. Monitoring: so lượng đặt của champion cho ngày T−1 với thực tế → chi phí, đủ hàng hay không;
     tính chi phí và tỷ lệ đủ hàng trung bình 28 ngày; mỗi 7 ngày tính PSI nhu cầu; áp quy tắc cảnh báo.
  3. Nếu đang có challenger chạy shadow đủ số ngày: so chi phí thật của challenger với champion
     trong thời gian shadow → promote (đổi alias) hoặc reject.
  4. Quyết định train lại: đến lịch định kỳ, hoặc có cảnh báo CRITICAL (và đủ thời gian giãn cách).
     Ứng viên phải qua quality gate (backtest 28 ngày gần nhất, không đắt hơn champion quá 5%)
     rồi mới được đăng ký làm challenger và chạy shadow.
  5. Dự báo cho ngày T bằng champion (dùng thật) và challenger (shadow, chỉ ghi lại).

Không có thông tin tương lai nào được dùng: feature của ngày T chỉ chứa dữ liệu đến T−1 (đã có test),
model chỉ train trên dữ liệu trước ngày quyết định.

Từ v4, logic của mỗi đêm nằm ở `daily.py` (`run_day`), dùng chung cho mô phỏng và cho scheduler.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import yaml

from ..pipeline import _file_sha256, _git_commit, _resolve_config
from ..privacy import check_output_dir
from .daily import bootstrap, load_context, period_cost, run_day

_period_cost = period_cost   # tên cũ, giữ cho _summarize


def run(config_path: str, scenario: str) -> dict:
    """Replay cả khoảng mô phỏng: bootstrap rồi gọi `run_day` cho từng ngày, như scheduler gọi mỗi đêm."""
    ops = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    pcfg = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8")))
    sim = ops["simulation"]
    sim_start, sim_end = pd.Timestamp(sim["start"]), pd.Timestamp(sim["end"])
    out = Path(ops["output_dir"]) / scenario
    check_output_dir(out, pcfg["source"], config_path, ops["pipeline_config"])
    out.mkdir(parents=True, exist_ok=True)

    ctx = load_context(config_path, scenario, reset=True)   # mỗi lần mô phỏng bắt đầu từ kho và registry trống
    with mlflow.start_run(run_name=f"simulation/{scenario}"):
        mlflow.log_params({"scenario": scenario, "scenario_detail": json.dumps(ops["scenarios"][scenario]),
                           "sim_start": sim["start"], "sim_end": sim["end"], "registered_model": ctx.registry.name})

        # --- 0. Trước khi vận hành: chọn phân vị trên năm validation, train champion đầu tiên ---
        val = bootstrap(ctx, sim_start)
        val.to_csv(out / "initial_validation.csv", index=False)
        st = ctx.store.get_state()
        print(f"[init] phân vị {st['quantile']} · chi phí tham chiếu {st['reference_cost_per_day']:.0f}/ngày · "
              f"tỷ lệ đủ hàng tham chiếu {st['target_coverage']:.2f}")

        # --- 1–5. Mỗi đêm ---
        days = pd.date_range(sim_start, sim_end, freq="D")
        for T in days:
            run_day(ctx, T)

        # --- Tổng kết ---
        summary = _summarize(ctx.store, ctx.registry, st["initial_version"], ctx.frame, days, ctx.imputed,
                             ctx.em, ctx.rg, ctx.cost, out)
        summary.update({"scenario": scenario, "quantile": st["quantile"],
                        "reference_cost_per_day": st["reference_cost_per_day"],
                        "git_commit": _git_commit(), "data_sha256": _file_sha256(pcfg["source"]["path"])})
        mlflow.log_metrics({k: v for k, v in summary.items() if isinstance(v, (int, float))})
        (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        mlflow.log_artifacts(str(out))
    ctx.store.close()
    print(f"[done] {scenario}: {json.dumps(summary, ensure_ascii=False)}")
    return summary


def _summarize(store, registry, initial_version, frame, days, imputed, em, rg, cost_cfg, out) -> dict:
    mon = pd.DataFrame(store.query("SELECT * FROM monitoring ORDER BY date"))
    events = pd.DataFrame(store.query("SELECT * FROM model_events ORDER BY date, rowid"))
    alerts = pd.DataFrame(store.query("SELECT * FROM alerts ORDER BY date"))
    mon.to_csv(out / "monitoring.csv", index=False)
    events.to_csv(out / "model_events.csv", index=False)
    alerts.to_csv(out / "alerts.csv", index=False)

    # So sánh: nếu không bao giờ train lại (giữ nguyên champion đầu tiên)
    eval_days = [d for d in days if d not in imputed and d in frame.index]
    static = registry.predict(initial_version, frame.loc[eval_days])
    static_cost = _period_cost(static, em.reindex(eval_days), rg.reindex(eval_days), cost_cfg)
    actual = frame.loc[eval_days, "y"].to_numpy()
    mon_eval = mon[pd.to_datetime(mon["date"]).isin(eval_days)]
    # Tách nửa đầu / nửa sau năm (kịch bản demand_shift thay đổi nhu cầu từ 01/07)
    mid = pd.Timestamp(f"{days[0].year}-07-01")
    static_s = pd.Series(np.round(static), index=eval_days)
    halves = {}
    for tag, sel in (("h1", [d for d in eval_days if d < mid]), ("h2", [d for d in eval_days if d >= mid])):
        live_h = mon_eval[pd.to_datetime(mon_eval["date"]).isin(sel)]
        halves[f"cost_per_day_live_{tag}"] = float(live_h["cost"].mean())
        halves[f"cost_per_day_static_{tag}"] = _period_cost(static_s[sel], em.reindex(sel), rg.reindex(sel), cost_cfg)["cost_per_day"]
    return {**halves,
        "days": len(mon_eval),
        "cost_per_day_live": float(mon_eval["cost"].mean()),
        "coverage_live": float(mon_eval["covered"].mean()),
        "cost_per_day_static": static_cost["cost_per_day"],
        "coverage_static": float(np.mean(actual <= np.round(static))),
        "n_alerts_critical": int((alerts["level"] == "CRITICAL").sum()) if len(alerts) else 0,
        "n_alerts_warning": int((alerts["level"] == "WARNING").sum()) if len(alerts) else 0,
        "n_gate_pass": int((events["event"] == "gate_pass").sum()),
        "n_gate_fail": int((events["event"] == "gate_fail").sum()),
        "n_promote": int((events["event"] == "promote").sum()) - 1,
        "n_reject": int((events["event"] == "reject").sum()),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Mô phỏng vận hành hệ thống dự báo trên dữ liệu lịch sử")
    p.add_argument("--config", required=True)
    p.add_argument("--scenario", default="normal")
    a = p.parse_args()
    run(a.config, a.scenario)


if __name__ == "__main__":
    main()
