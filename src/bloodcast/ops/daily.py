"""Vòng lặp vận hành MỖI ĐÊM, tách thành từng ngày để scheduler (Prefect) gọi được.

- `load_context`: đọc cấu hình, dữ liệu, feature; mở kho vận hành và registry.
- `bootstrap`:    chạy một lần trước khi vận hành: chọn phân vị trên năm validation, train champion đầu tiên.
- `run_day(T)`:   tối ngày T−1: nhận số thực tế T−1, giám sát, quyết định shadow, train lại, dự báo ngày T.
- `catch_up`:     chạy lần lượt mọi ngày còn thiếu đến một ngày cho trước (khi scheduler bị lỡ vài đêm).

Trạng thái giữa các đêm (champion, challenger, shadow, lần train cuối, cảnh báo đang mở...) nằm trong bảng
`state` của kho vận hành, không nằm trong bộ nhớ. Vì vậy mỗi đêm là một lần chạy độc lập: tiến trình có thể
dừng, khởi động lại hay chạy trong container khác mà kết quả không đổi.

Logic giống hệt bản mô phỏng v3 (`simulate.py`), đã kiểm chứng: chạy lại năm 2019 cho kết quả trùng khớp.

Từ tài liệu 17: chuỗi được dự báo (`target_series`) và cách chấm điểm (`scorer`, xem scoring.py) đọc từ cấu hình,
nên cùng vòng lặp chạy được trên nhật ký dạng sổ (mô phỏng hay thật). Cấu hình cũ (không có `scorer`) vẫn là
v3: chuỗi tổng Zenodo, chấm bằng công thức chi phí của bài báo.
Không có thông tin tương lai nào được dùng: feature của ngày T chỉ chứa dữ liệu đến T−1, model chỉ train trên
dữ liệu trước ngày quyết định.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import yaml
from mlflow import MlflowClient

from .. import sources
from ..backtest import rolling_origin
from ..features import build_features
from ..pipeline import _resolve_config, _series_frame
from .monitor import evaluate_rules, psi
from .registry import Registry
from .scoring import LiangCost, Pinball, Scorer, day_cost, period_cost  # noqa: F401 (day_cost, period_cost: dùng lại)
from .store import Store


@dataclass
class Context:
    ops: dict
    pcfg: dict
    scorer: Scorer
    target: str                  # tên chuỗi được dự báo và đặt hàng
    total: pd.Series             # số thực tế của chuỗi đó theo ngày
    imputed: set
    frame: pd.DataFrame
    store: Store
    registry: Registry
    scenario: str


def load_context(config_path: str, scenario: str = "normal", reset: bool = False,
                 store_path: str | Path | None = None) -> Context:
    """Đọc cấu hình và dữ liệu. `reset=True` xóa kho vận hành và registered model để bắt đầu từ đầu."""
    ops = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    pcfg = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8")))
    shift = ops["scenarios"][scenario]

    def shifted(y: pd.Series) -> pd.Series:   # kịch bản giả lập: nhân nhu cầu từ một ngày trở đi
        if not shift:
            return y
        y = y.copy()
        y[y.index >= pd.Timestamp(shift["start"])] *= shift["multiplier"]
        return y

    data = sources.load(pcfg["source"])
    if ops.get("scorer", "liang_cost") == "liang_cost":
        cost = pcfg["cost"]
        em = shifted(_series_frame(data, cost["emergency_series"])[0])
        rg, imputed = _series_frame(data, cost["regular_series"])
        rg = shifted(rg)
        target, total = "total", em + rg          # tên chuỗi như v3
        scorer = LiangCost(em, rg, cost)
    elif ops["scorer"] == "pinball":
        target = ops["target_series"]
        total, imputed = _series_frame(data, target)
        total = shifted(total)
        scorer = Pinball(total, ops["quantile"])
    else:
        raise ValueError(f"scorer {ops['scorer']!r} không có (liang_cost | pinball)")
    imputed = set(imputed) | set(data.unscored)
    # Feature của ngày T chỉ dùng dữ liệu trước T, nên tính một lần cho cả chuỗi là tương đương
    # với tính lại mỗi đêm (đã kiểm chứng bằng tests/test_features.py).
    frame = build_features(total, data.exog, pcfg["features"])

    # Trong Docker Compose, biến môi trường trỏ tới MLflow server và volume của kho vận hành.
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", ops["mlflow_tracking_uri"]))
    mlflow.set_experiment(f"{ops.get('experiment', 'ops-zenodo')}-{scenario}")
    model_name = f"{ops['registered_model']}_{scenario}"
    if reset:
        try:
            MlflowClient().delete_registered_model(model_name)   # bắt đầu từ registry trống
        except Exception:
            pass
    store_dir = Path(os.environ.get("BLOODCAST_STORE_DIR", ops["store_dir"]))
    store = Store(store_path or store_dir / f"{ops.get('store_name', 'zenodo')}_{scenario}.db", reset=reset)
    return Context(ops, pcfg, scorer, target, total, imputed, frame, store, Registry(model_name), scenario)


def _spec(ctx: Context, quantile: float, name: str = "order_model") -> dict:
    """Model đặt hàng trong cấu hình, với phân vị đã chọn (gradient boosting phân vị hoặc residual_quantile)."""
    spec = {"name": name, **json.loads(json.dumps(ctx.ops["model"]))}
    if spec.get("kind") == "residual_quantile":
        spec["quantile"] = quantile
    else:
        spec["params"]["quantile"] = quantile
    return spec


def bootstrap(ctx: Context, start) -> pd.DataFrame:
    """Trước khi vận hành: chọn phân vị trên năm validation, đo mức tham chiếu, train champion đầu tiên."""
    if ctx.store.get_state():
        raise RuntimeError("Kho vận hành đã có trạng thái; dùng reset=True để bắt đầu lại.")
    start = pd.Timestamp(start)
    iv = ctx.ops["initial_validation"]
    # Chấm bằng chi phí thì chọn phân vị rẻ nhất trên năm validation. Pinball ở các phân vị khác nhau không so được
    # với nhau, nên phân vị cố định trong cấu hình; năm validation chỉ để đo mức tham chiếu.
    quantiles = iv["quantiles"] if isinstance(ctx.scorer, LiangCost) else [ctx.ops["quantile"]]
    key = f"{ctx.scorer.key}_per_day"
    rows = []
    for q in quantiles:
        pred = rolling_origin(ctx.frame[ctx.frame.index < start], _spec(ctx, q, f"q{q}"), iv["start"], 30, iv["end"])
        pred = pred[~pred["date"].isin(ctx.imputed)].set_index("date")
        rows.append({"quantile": q, key: ctx.scorer.period(pred["y_pred"]),
                     "coverage": float(np.mean(pred["y_true"] <= np.round(pred["y_pred"])))})
    val = pd.DataFrame(rows)
    best = val.loc[val[key].idxmin()]
    q = float(best["quantile"])

    train0 = ctx.frame[ctx.frame.index < start].dropna(subset=["y"])
    champion = ctx.registry.train_and_register(train0, _spec(ctx, q), start.date(), {"reason": "initial"})
    ctx.registry.set_alias("champion", champion)
    ctx.store.event(start.date(), "train", champion, reason="initial", quantile=q)
    ctx.store.event(start.date(), "promote", champion, reason="initial champion")
    ctx.store.set_state({
        "ops_start": str(start.date()), "last_run_day": None, "quantile": q,
        "reference_score": float(best[key]), "target_coverage": float(best["coverage"]),
        "scorer": ctx.scorer.name, "score_label": ctx.scorer.label, "score_unit": ctx.scorer.unit,
        "score_rule": ctx.scorer.rule, "target_series": ctx.target,
        "initial_version": champion, "champion": champion, "champion_trained_until": str(start.date()),
        "last_train": str(start.date()), "challenger": None, "shadow_start": None, "shadow_costs": [],
        "active_alerts": []})
    ctx.store.commit()
    return val


def run_day(ctx: Context, T) -> dict:
    """Một đêm vận hành, chuẩn bị cho ngày T. Trả về tóm tắt: cảnh báo mới, sự kiện model, lượng đặt."""
    st = ctx.store.get_state()
    if not st:
        raise RuntimeError("Chưa bootstrap: chạy bootstrap() trước đêm đầu tiên.")
    T = pd.Timestamp(T)
    start = pd.Timestamp(st["ops_start"])
    expected = start if st["last_run_day"] is None else pd.Timestamp(st["last_run_day"]) + pd.Timedelta(days=1)
    if T != expected:
        raise ValueError(f"Đêm tiếp theo phải là {expected.date()}, không phải {T.date()} "
                         "(mỗi ngày chạy đúng một lần, không bỏ ngày; dùng catch_up để chạy bù).")

    total, scorer, store, registry = ctx.total, ctx.scorer, ctx.store, ctx.registry
    mon, rt = ctx.ops["monitoring"], ctx.ops["retraining"]
    rules_cfg = {**ctx.ops["monitoring"]["rules"], "reference_score": st["reference_score"],
                 "target_coverage": st["target_coverage"], "score_rule": scorer.rule, "score_label": scorer.label}
    spec = _spec(ctx, st["quantile"])
    champion, challenger = st["champion"], st["challenger"]
    shadow_start = pd.Timestamp(st["shadow_start"]) if st["shadow_start"] else None
    shadow_costs = [tuple(x) for x in st["shadow_costs"]]
    champion_trained_until = pd.Timestamp(st["champion_trained_until"])
    last_train = pd.Timestamp(st["last_train"])
    active_alerts = {tuple(x) for x in st["active_alerts"]}
    events_before = store.query("SELECT COUNT(*) AS n FROM model_events")[0]["n"]

    y_day = T - pd.Timedelta(days=1)
    todays_alerts = []

    # 1–2. Nhận số thực tế hôm qua và giám sát
    if y_day >= start:
        parts = (("total", total), ("emergency", scorer.em), ("regular", scorer.rg)) if isinstance(scorer, LiangCost) \
            else ((ctx.target, total),)
        for name, s in parts:
            store.insert("actuals", {"date": str(y_day.date()), "series": name, "y": float(s[y_day])}, replace=True)
        fc = store.query("SELECT role, model_version, order_qty FROM forecasts WHERE target_date=?", (str(y_day.date()),))
        by_role = {r["role"]: r for r in fc}
        if "champion" in by_role and y_day not in ctx.imputed:
            o = by_role["champion"]["order_qty"]
            c = scorer.day(o, y_day)
            recent = store.query("SELECT score, covered FROM monitoring ORDER BY date DESC LIMIT ?", (mon["window_days"] - 1,))
            costs = [r["score"] for r in recent] + [c]
            covs = [r["covered"] for r in recent] + [scorer.covered(o, y_day)]
            full = len(costs) >= mon["window_days"]
            store.insert("monitoring", {
                "date": str(y_day.date()), "model_version": by_role["champion"]["model_version"],
                "order_qty": o, "actual": float(total[y_day]), "abs_error": float(abs(o - total[y_day])),
                "score": c, "covered": scorer.covered(o, y_day),
                "rolling_score": float(np.mean(costs)) if full else None,
                "rolling_coverage": float(np.mean(covs)) if full else None}, replace=True)
            if challenger and "challenger" in by_role:
                shadow_costs.append((c, scorer.day(by_role["challenger"]["order_qty"], y_day)))

            stats = {"rolling_score": float(np.mean(costs)) if full else None,
                     "rolling_coverage": float(np.mean(covs)) if full else None, "psi_demand": None}
            if (T - start).days % mon["psi_every_days"] == 0 and full:
                ref = total[(total.index < champion_trained_until)].iloc[-mon["psi_reference_days"]:]
                cur = total[(total.index <= y_day)].iloc[-mon["psi_window_days"]:]
                stats["psi_demand"] = psi(ref.to_numpy(), cur.to_numpy(), mon["psi_bins"])
            fired = evaluate_rules(y_day.date(), stats, rules_cfg)
            # Mỗi sự cố chỉ báo MỘT lần, lúc bắt đầu vượt ngưỡng (tránh báo động lặp mỗi ngày).
            # Quy tắc PSI chỉ được đánh giá mỗi 7 ngày nên giữ nguyên trạng thái giữa các lần đo.
            checked = {scorer.rule, "coverage_too_low"} | ({"demand_drift"} if stats["psi_demand"] is not None else set())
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
                        **{f"champion_{scorer.key}": scorer.fmt(champ_c), f"challenger_{scorer.key}": scorer.fmt(chall_c)}, replaced=champion)
            champion, champion_trained_until = challenger, shadow_start
        else:
            store.event(T.date(), "reject", challenger, shadow_days=len(shadow_costs),
                        **{f"champion_{scorer.key}": scorer.fmt(champ_c), f"challenger_{scorer.key}": scorer.fmt(chall_c)})
        registry.delete_alias("challenger")
        challenger, shadow_start, shadow_costs = None, None, []

    # 4. Quyết định train lại
    since = (T - last_train).days
    triggered = [a for a in todays_alerts if a["level"] == "CRITICAL" and a["rule"] in rt["trigger_rules"]]
    reason = "schedule" if since >= rt["schedule_days"] else (
        "alert:" + ",".join(sorted({a["rule"] for a in triggered})) if triggered and since >= rt["min_days_between"] else None)
    if reason and challenger is None:
        g = rt["gate"]
        hist = ctx.frame[ctx.frame.index < T].dropna(subset=["y"])
        gate_start = T - pd.Timedelta(days=g["days"])
        cand = rolling_origin(hist, spec, str(gate_start.date()), g["refit_days"])
        cand = cand[~cand["date"].isin(ctx.imputed)].set_index("date")
        champ_pred = registry.predict(champion, hist.loc[cand.index])
        cand_cost = scorer.period(cand["y_pred"])
        champ_cost = scorer.period(pd.Series(champ_pred, index=cand.index))
        passed = cand_cost <= champ_cost * (1 + g["tolerance"])
        store.event(T.date(), "gate_pass" if passed else "gate_fail", "candidate", reason=reason,
                    **{f"candidate_{scorer.key}": scorer.fmt(cand_cost), f"champion_{scorer.key}": scorer.fmt(champ_cost)}, gate_days=g["days"])
        if passed:
            challenger = registry.train_and_register(hist, spec, T.date(), {"reason": reason})
            registry.set_alias("challenger", challenger)
            store.event(T.date(), "train", challenger, reason=reason, role="challenger (shadow)")
            shadow_start, shadow_costs = T, []
        last_train = T

    # 5. Dự báo cho ngày T
    row = ctx.frame.loc[[T]]
    orders = {}
    for role, version in (("champion", champion), ("challenger", challenger)):
        if version:
            orders[role] = float(np.round(registry.predict(version, row)[0]))
            store.insert("forecasts", {"target_date": str(T.date()), "series": ctx.target, "role": role,
                                       "model_version": version, "order_qty": orders[role],
                                       "quantile": st["quantile"], "created_for": str(T.date())}, replace=True)

    store.set_state({
        "last_run_day": str(T.date()), "champion": champion, "challenger": challenger,
        "champion_trained_until": str(champion_trained_until.date()), "last_train": str(last_train.date()),
        "shadow_start": str(shadow_start.date()) if shadow_start is not None else None,
        "shadow_costs": [list(x) for x in shadow_costs], "active_alerts": sorted(list(k) for k in active_alerts)})
    store.commit()   # một đêm = một giao dịch: lỗi giữa chừng thì đêm đó chưa được tính là đã chạy
    new_events = store.query("SELECT * FROM model_events WHERE rowid > ?", (events_before,))
    return {"date": str(T.date()), "orders": orders, "alerts": todays_alerts, "events": new_events}


def catch_up(ctx: Context, until) -> list[dict]:
    """Chạy lần lượt các đêm còn thiếu đến hết ngày `until` (ví dụ sau khi máy chủ tắt vài ngày)."""
    st = ctx.store.get_state()
    nxt = pd.Timestamp(st["ops_start"]) if st["last_run_day"] is None else pd.Timestamp(st["last_run_day"]) + pd.Timedelta(days=1)
    return [run_day(ctx, T) for T in pd.date_range(nxt, pd.Timestamp(until), freq="D")]
