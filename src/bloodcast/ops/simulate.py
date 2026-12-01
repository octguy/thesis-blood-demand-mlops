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
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import yaml
from mlflow import MlflowClient

from .. import sources
from ..backtest import rolling_origin
from ..evaluate import order_cost
from ..features import build_features
from ..pipeline import _file_sha256, _git_commit, _resolve_config, _series_frame
from ..privacy import check_output_dir
from .monitor import evaluate_rules, psi
from .registry import Registry
from .store import Store


def _day_cost(order, em, rg, c) -> float:
    return order_cost(np.array([order]), np.array([em]), np.array([rg]),
                      c["shortage_emergency"], c["shortage_regular"], c["excess"])["cost_total"]


def _period_cost(orders, em, rg, c) -> dict:
    return order_cost(np.round(np.asarray(orders, dtype=float)), np.asarray(em), np.asarray(rg),
                      c["shortage_emergency"], c["shortage_regular"], c["excess"])


def run(config_path: str, scenario: str) -> dict:
    ops = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    pcfg = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8")))
    cost_cfg = pcfg["cost"]
    shift = ops["scenarios"][scenario]
    sim = ops["simulation"]
    sim_start, sim_end = pd.Timestamp(sim["start"]), pd.Timestamp(sim["end"])
    out = Path(ops["output_dir"]) / scenario
    check_output_dir(out, pcfg["source"], config_path, ops["pipeline_config"])
    out.mkdir(parents=True, exist_ok=True)

    # --- Dữ liệu (áp kịch bản nếu có) ---
    data = sources.load(pcfg["source"])
    em, _ = _series_frame(data, cost_cfg["emergency_series"])
    rg, imputed = _series_frame(data, cost_cfg["regular_series"])
    if shift:
        mask = em.index >= pd.Timestamp(shift["start"])
        em, rg = em.copy(), rg.copy()
        em[mask] *= shift["multiplier"]
        rg[mask] *= shift["multiplier"]
    total = em + rg
    # Feature của ngày T chỉ dùng dữ liệu trước T, nên tính một lần cho cả chuỗi là tương đương
    # với tính lại mỗi đêm (đã kiểm chứng bằng tests/test_features.py).
    frame = build_features(total, data.exog, pcfg["features"])

    # --- MLflow & kho vận hành ---
    mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
    mlflow.set_experiment(f"ops-zenodo-{scenario}")
    model_name = f"{ops['registered_model']}_{scenario}"
    client = MlflowClient()
    try:
        client.delete_registered_model(model_name)      # mỗi lần mô phỏng bắt đầu từ registry trống
    except Exception:
        pass
    registry = Registry(model_name)
    store = Store(Path(ops["store_dir"]) / f"zenodo_{scenario}.db", reset=True)
    mon, rules_cfg, rt = ops["monitoring"], dict(ops["monitoring"]["rules"]), ops["retraining"]

    with mlflow.start_run(run_name=f"simulation/{scenario}") as parent:
        mlflow.log_params({"scenario": scenario, "scenario_detail": json.dumps(shift), "sim_start": sim["start"],
                           "sim_end": sim["end"], "registered_model": model_name})

        # --- 0. Trước khi vận hành: chọn phân vị trên năm validation, train champion đầu tiên ---
        spec = {"name": "order_model", **json.loads(json.dumps(ops["model"]))}
        iv = ops["initial_validation"]
        val_rows = []
        for q in iv["quantiles"]:
            s = {**spec, "name": f"q{q}", "params": {**spec["params"], "quantile": q}}
            pred = rolling_origin(frame[frame.index < sim_start], s, iv["start"], 30, iv["end"])
            pred = pred[~pred["date"].isin(imputed)].set_index("date")
            cst = _period_cost(pred["y_pred"], em.reindex(pred.index), rg.reindex(pred.index), cost_cfg)
            val_rows.append({"quantile": q, "cost_per_day": cst["cost_per_day"],
                             "coverage": float(np.mean(pred["y_true"] <= np.round(pred["y_pred"])))})
        val = pd.DataFrame(val_rows)
        best = val.loc[val["cost_per_day"].idxmin()]
        spec["params"]["quantile"] = float(best["quantile"])
        rules_cfg["reference_cost_per_day"] = float(best["cost_per_day"])
        rules_cfg["target_coverage"] = float(best["coverage"])
        val.to_csv(out / "initial_validation.csv", index=False)
        print(f"[init] phân vị {best['quantile']} · chi phí tham chiếu {best['cost_per_day']:.0f}/ngày · "
              f"tỷ lệ đủ hàng tham chiếu {best['coverage']:.2f}")

        train0 = frame[(frame.index < sim_start)].dropna(subset=["y"])
        champion = registry.train_and_register(train0, spec, sim_start.date(), {"reason": "initial"})
        registry.set_alias("champion", champion)
        initial_version = champion
        store.event(sim_start.date(), "train", champion, reason="initial", quantile=spec["params"]["quantile"])
        store.event(sim_start.date(), "promote", champion, reason="initial champion")
        champion_trained_until = sim_start
        last_train = sim_start
        challenger, shadow_start, shadow_costs = None, None, []
        active_alerts: set = set()

        days = pd.date_range(sim_start, sim_end, freq="D")
        for T in days:
            y_day = T - pd.Timedelta(days=1)
            todays_alerts = []

            # 1–2. Nhận số thực tế hôm qua và giám sát
            if y_day >= sim_start:
                for name, s in (("total", total), ("emergency", em), ("regular", rg)):
                    store.insert("actuals", {"date": str(y_day.date()), "series": name, "y": float(s[y_day])}, replace=True)
                fc = store.query("SELECT role, model_version, order_qty FROM forecasts WHERE target_date=?",
                                 (str(y_day.date()),))
                by_role = {r["role"]: r for r in fc}
                if "champion" in by_role and y_day not in imputed:
                    o = by_role["champion"]["order_qty"]
                    c = _day_cost(o, em[y_day], rg[y_day], cost_cfg)
                    recent = store.query("SELECT cost, covered FROM monitoring ORDER BY date DESC LIMIT ?",
                                         (mon["window_days"] - 1,))
                    costs = [r["cost"] for r in recent] + [c]
                    covs = [r["covered"] for r in recent] + [int(total[y_day] <= o)]
                    full = len(costs) >= mon["window_days"]
                    store.insert("monitoring", {
                        "date": str(y_day.date()), "model_version": by_role["champion"]["model_version"],
                        "order_qty": o, "actual": float(total[y_day]), "abs_error": float(abs(o - total[y_day])),
                        "cost": c, "covered": int(total[y_day] <= o),
                        "rolling_cost_per_day": float(np.mean(costs)) if full else None,
                        "rolling_coverage": float(np.mean(covs)) if full else None}, replace=True)
                    if challenger and "challenger" in by_role:
                        shadow_costs.append((c, _day_cost(by_role["challenger"]["order_qty"], em[y_day], rg[y_day], cost_cfg)))

                    stats = {"rolling_cost_per_day": float(np.mean(costs)) if full else None,
                             "rolling_coverage": float(np.mean(covs)) if full else None, "psi_demand": None}
                    if (T - sim_start).days % mon["psi_every_days"] == 0 and full:
                        ref = total[(total.index < champion_trained_until)].iloc[-mon["psi_reference_days"]:]
                        cur = total[(total.index <= y_day)].iloc[-mon["psi_window_days"]:]
                        stats["psi_demand"] = psi(ref.to_numpy(), cur.to_numpy(), mon["psi_bins"])
                    fired = evaluate_rules(y_day.date(), stats, rules_cfg)
                    # Mỗi sự cố chỉ báo MỘT lần, lúc bắt đầu vượt ngưỡng (tránh báo động lặp mỗi ngày).
                    # Quy tắc PSI chỉ được đánh giá mỗi 7 ngày nên giữ nguyên trạng thái giữa các lần đo.
                    checked = {"cost_too_high", "coverage_too_low"} | ({"demand_drift"} if stats["psi_demand"] is not None else set())
                    now = {(a["rule"], a["level"]) for a in fired}
                    for a in fired:
                        if (a["rule"], a["level"]) not in active_alerts:
                            store.insert("alerts", a)
                            todays_alerts.append(a)
                    active_alerts = {k for k in active_alerts if k[0] not in checked} | now

            # 3. Kết thúc shadow: promote hoặc reject
            if challenger and (T - shadow_start).days >= rt["shadow_days"] and shadow_costs:
                champ_c = float(np.mean([x[0] for x in shadow_costs]))
                chall_c = float(np.mean([x[1] for x in shadow_costs]))
                if chall_c <= champ_c:
                    registry.set_alias("champion", challenger)
                    store.event(T.date(), "promote", challenger, shadow_days=len(shadow_costs),
                                champion_cost=round(champ_c), challenger_cost=round(chall_c), replaced=champion)
                    champion, champion_trained_until = challenger, shadow_start
                else:
                    store.event(T.date(), "reject", challenger, shadow_days=len(shadow_costs),
                                champion_cost=round(champ_c), challenger_cost=round(chall_c))
                registry.delete_alias("challenger")
                challenger, shadow_start, shadow_costs = None, None, []

            # 4. Quyết định train lại
            since = (T - last_train).days
            triggered = [a for a in todays_alerts if a["level"] == "CRITICAL" and a["rule"] in rt["trigger_rules"]]
            reason = "schedule" if since >= rt["schedule_days"] else (
                "alert:" + ",".join(sorted({a["rule"] for a in triggered})) if triggered and since >= rt["min_days_between"] else None)
            if reason and challenger is None:
                g = rt["gate"]
                hist = frame[frame.index < T].dropna(subset=["y"])
                gate_start = T - pd.Timedelta(days=g["days"])
                cand = rolling_origin(hist, spec, str(gate_start.date()), g["refit_days"])
                cand = cand[~cand["date"].isin(imputed)].set_index("date")
                champ_pred = registry.predict(champion, hist.loc[cand.index])
                cand_cost = _period_cost(cand["y_pred"], em.reindex(cand.index), rg.reindex(cand.index), cost_cfg)["cost_per_day"]
                champ_cost = _period_cost(champ_pred, em.reindex(cand.index), rg.reindex(cand.index), cost_cfg)["cost_per_day"]
                passed = cand_cost <= champ_cost * (1 + g["tolerance"])
                store.event(T.date(), "gate_pass" if passed else "gate_fail", "candidate", reason=reason,
                            candidate_cost=round(cand_cost), champion_cost=round(champ_cost), gate_days=g["days"])
                if passed:
                    challenger = registry.train_and_register(hist, spec, T.date(), {"reason": reason})
                    registry.set_alias("challenger", challenger)
                    store.event(T.date(), "train", challenger, reason=reason, role="challenger (shadow)")
                    shadow_start, shadow_costs = T, []
                last_train = T

            # 5. Dự báo cho ngày T
            row = frame.loc[[T]]
            for role, version in (("champion", champion), ("challenger", challenger)):
                if version:
                    store.insert("forecasts", {"target_date": str(T.date()), "series": "total", "role": role,
                                               "model_version": version, "order_qty": float(np.round(registry.predict(version, row)[0])),
                                               "quantile": spec["params"]["quantile"], "created_for": str(T.date())}, replace=True)
            store.commit()

        # --- Tổng kết ---
        summary = _summarize(store, registry, initial_version, frame, days, imputed, em, rg, cost_cfg, out)
        summary.update({"scenario": scenario, "quantile": spec["params"]["quantile"],
                        "reference_cost_per_day": rules_cfg["reference_cost_per_day"],
                        "git_commit": _git_commit(), "data_sha256": _file_sha256(pcfg["source"]["path"])})
        mlflow.log_metrics({k: v for k, v in summary.items() if isinstance(v, (int, float))})
        (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        mlflow.log_artifacts(str(out))
    store.close()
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
