"""Dashboard cho ngân hàng máu (Streamlit). CHỈ đọc API, không đọc kho vận hành hay chạy model.

Thiết kế tách hai góc nhìn rõ rệt theo `thesis-decisions.md` §2:
- 🏥 Kế hoạch hằng ngày (Nhân viên ngân hàng máu): dự báo nhu cầu (Q10/Q50/Q90),
  độ tin cậy quan sát trong 28 ngày gần nhất bằng đơn vị thật, đối chiếu 14 ngày.
  (Đây là dự báo nhu cầu, không phải số lượng cần đặt hàng.)
- ⚙️ Giám sát & Vòng đời MLOps (Kỹ sư MLOps / giảng viên): Champion vs Shadow Challenger,
  Shadow Duel chart, Raw Pinball loss, Calibrated CQR vs Raw Coverage, Upper-Miss trigger
  và bảng quyết định Model Lifecycle / cảnh báo đầy đủ.

Mặc định theo dõi ảnh chụp mới nhất của API. Khi có Dev, tách bản ghi chỉ đọc
trong trình duyệt khỏi MLflow Lab có quyền thay đổi trạng thái Dev.
"""

from __future__ import annotations

import json
import os
from typing import Any

import altair as alt
import httpx
import pandas as pd
import streamlit as st

API = os.environ.get("BLOODCAST_API_URL", "http://127.0.0.1:8000")
REFRESH = os.environ.get("DASHBOARD_REFRESH", "10s")

TAB_DAILY = "🏥 Kế hoạch hằng ngày (Daily Usage)"
TAB_OPS = "⚙️ Giám sát & Vòng đời MLOps (Operator Monitoring)"

# Bảng màu tham chiếu (thân thiện người mù màu) + màu nhấn tiết chế cho cảnh báo & Challenger.
PALETTE = {
    "light": {
        "forecast": "#257de0",
        "actual": "#f47230",
        "rule": "#666666",
        "promote": "#0f766e",
        "grid": "#e7e7e7",
        "stockout": "#dc2626",
        "overstock": "#64748b",
        "challenger": "#7c3aed",
        "raw": "#94a3b8",
    },
    "dark": {
        "forecast": "#338ced",
        "actual": "#e76624",
        "rule": "#9c9c9c",
        "promote": "#14b8a6",
        "grid": "#303030",
        "stockout": "#f87171",
        "overstock": "#94a3b8",
        "challenger": "#a78bfa",
        "raw": "#64748b",
    },
}

LEVEL = {"CRITICAL": "🔴 CRITICAL", "WARNING": "🟠 WARNING"}
RULE = {
    "error_too_high": "Pinball loss cao",
    "coverage_too_low": "Coverage thấp",
    "upper_misses": "Nhu cầu vượt cận trên",
    "demand_drift": "PSI drift nhu cầu",
}
EVENT = {
    "train": "Train",
    "gate_pass": "Quality gate: PASS",
    "gate_fail": "Quality gate: FAIL",
    "promote": "Promote → Champion",
    "reject": "Reject (giữ Champion)",
}

_VN_WEEKDAYS = [
    "Thứ Hai",
    "Thứ Ba",
    "Thứ Tư",
    "Thứ Năm",
    "Thứ Sáu",
    "Thứ Bảy",
    "Chủ Nhật",
]
_VN_WEEKDAYS_SHORT = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

_REASON_LABELS = {
    "initial": "Khởi tạo",
    "initial champion": "Khởi tạo Champion",
    "schedule": "Lịch định kỳ",
    "alert:upper_misses": "Cảnh báo vượt cận trên",
    "alert:error_too_high": "Cảnh báo Pinball cao",
    "alert:coverage_too_low": "Cảnh báo Coverage thấp",
    "alert:demand_drift": "Cảnh báo drift nhu cầu",
}

MILESTONES: dict[str, str | None] = {
    "01/01/2018 · Đầu năm (ngày 1)": None,
    "15/02/2018 · Trước đợt cảnh báo tháng 2": "2018-02-15",
    "25/04/2018 · Trước đợt tăng tháng 5": "2018-04-25",
    "25/11/2018 · Trước đợt tăng tháng 12": "2018-11-25",
}


# ---------------------------------------------------------------------------
# Pure helper functions (unit-testable without Streamlit runtime)
# ---------------------------------------------------------------------------


def _vn_weekday(ts: pd.Timestamp) -> str:
    return _VN_WEEKDAYS[int(ts.day_of_week)]


def _humanize_reason(data: dict[str, Any]) -> str:
    reason = data.get("reason")
    if reason:
        s = str(reason)
        if s in _REASON_LABELS:
            return _REASON_LABELS[s]
        if s.startswith("demo:"):
            return f"Đề xuất thử nghiệm ({s.split(':', 1)[1]})"
        if s.startswith("alert:"):
            code = s.split(":", 1)[1]
            return f"Cảnh báo: {RULE.get(code, code)}"
        return s
    if data.get("shadow_days") is not None:
        return f"Hoàn tất Shadow ({int(data['shadow_days'])} ngày)"
    return "—"


def _effective_bounds(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Trả về (lower, upper) đã phục vụ cho người dùng: ưu tiên calibrated (`served_*`), fallback raw."""
    lo = df["lower"].astype(float)
    hi = df["upper"].astype(float)
    if "served_lower" in df.columns:
        lo = df["served_lower"].where(df["served_lower"].notna(), lo).astype(float)
    if "served_upper" in df.columns:
        hi = df["served_upper"].where(df["served_upper"].notna(), hi).astype(float)
    return lo, hi


def _parse_details(details_json: Any) -> dict[str, Any]:
    if isinstance(details_json, dict):
        return details_json
    try:
        data = json.loads(details_json) if isinstance(details_json, str) else {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def describe_model_spec(
    spec: dict | None, available_features: list[str] | None = None
) -> dict:
    """Diễn giải trung thực model spec và danh sách features từ state đã lưu."""
    if not isinstance(spec, dict):
        return {
            "kind": "chưa ghi nhận",
            "columns": [],
            "n_features": 0,
            "explicit": False,
        }

    kind = str(spec.get("kind") or "chưa ghi nhận")
    cols = spec.get("columns")
    if isinstance(cols, list):
        return {
            "kind": kind,
            "columns": [str(c) for c in cols],
            "n_features": len(cols),
            "explicit": True,
        }

    if isinstance(available_features, list):
        return {
            "kind": kind,
            "columns": [str(c) for c in available_features],
            "n_features": len(available_features),
            "explicit": False,
        }
    return {"kind": kind, "columns": [], "n_features": 0, "explicit": False}


def describe_run_status(state: dict) -> tuple[str, str]:
    """Trả về (trạng thái, mô tả) phản ánh trung thực demo replay đang chạy / đã xong hay live mode."""
    last_run = state.get("last_run_day")
    ops_start = state.get("ops_start")
    ops_end = state.get("ops_end")
    run_mode = state.get("run_mode")
    completed = bool(
        state.get("replay_completed")
        or (
            run_mode != "live"
            and ops_end
            and last_run
            and str(last_run) >= str(ops_end)
        )
    )

    if completed:
        return (
            "completed",
            f"Chế độ demo replay — đã hoàn tất ({ops_start} → {ops_end}).",
        )
    # A live run can retain the simulation cutoff from its bootstrap config.
    if run_mode == "demo" or (run_mode != "live" and ops_end):
        tail = f" / kết thúc: {ops_end}" if ops_end else ""
        return (
            "running_demo",
            f"Chế độ demo replay — đang chạy (đêm gần nhất: {last_run or 'chưa chạy'}{tail}).",
        )
    return ("live", f"Chế độ live — đêm gần nhất: {last_run or 'chưa chạy'}.")


def format_event_details(details_json: str) -> str:
    """Định dạng cột chi tiết sự kiện gọn gàng từ JSON thật trong SQLite."""
    try:
        data = (
            json.loads(details_json)
            if isinstance(details_json, str)
            else dict(details_json)
        )
    except Exception:
        return str(details_json)
    if not isinstance(data, dict):
        return str(data)
    return ", ".join(f"{k}={v}" for k, v in data.items() if v is not None)


def infer_upper_miss_threshold(
    state: dict, alerts: pd.DataFrame | None = None
) -> int | None:
    """Suy ra ngưỡng cảnh báo `upper_misses` từ state hoặc lịch sử alert; trả về None nếu không có."""
    th = (state.get("rule_thresholds") or {}).get("upper_misses")
    if th is not None:
        return int(round(float(th)))
    if alerts is not None and len(alerts) and "rule" in alerts.columns:
        sub = alerts[alerts["rule"] == "upper_misses"].copy()
        if len(sub) and "threshold" in sub.columns:
            if "date" in sub.columns:
                sub = sub.sort_values("date")
            val = sub["threshold"].dropna()
            if len(val):
                return int(round(float(val.iloc[-1])))
    return None


def compute_operational_summary(
    mon: pd.DataFrame,
    latest: dict,
    state: dict,
    window_days: int = 28,
) -> dict[str, Any]:
    """Tính toán toàn bộ chỉ số vận hành bằng đơn vị máu thực tế cho View 1 (ngân hàng máu)."""
    forecast = float(latest["forecast"])
    raw_lo = float(latest["lower"])
    raw_hi = float(latest["upper"])
    calibrated = (
        latest.get("served_lower") is not None
        and latest.get("served_upper") is not None
    )
    served_lo = float(latest["served_lower"]) if calibrated else raw_lo
    served_hi = float(latest["served_upper"]) if calibrated else raw_hi
    cqr_shift = (served_hi - raw_hi) if calibrated else 0.0

    target_dt = pd.to_datetime(latest["target_date"])
    target_weekday = _vn_weekday(target_dt)

    summary: dict[str, Any] = {
        "target_date": str(latest["target_date"]),
        "target_dt": target_dt,
        "target_weekday": target_weekday,
        "issued_date": str(latest.get("created_for") or state.get("last_run_day") or ""),
        "calibrated": calibrated,
        "forecast": forecast,
        "raw_lower": raw_lo,
        "raw_upper": raw_hi,
        "served_lower": served_lo,
        "served_upper": served_hi,
        "buffer_units": served_hi - forecast,
        "band_width": served_hi - served_lo,
        "cqr_shift": cqr_shift,
        "nominal_coverage": float(state.get("nominal_coverage", 0.8)),
        "mean_7d": None,
        "same_dow_mean": None,
        "same_dow_count": 0,
        "n_days": 0,
        "mae": None,
        "median_ae": None,
        "upper_misses": 0,
        "raw_upper_misses": 0,
        "lower_misses": 0,
        "max_shortfall": 0.0,
        "total_shortfall": 0.0,
        "served_coverage": None,
        "raw_coverage": None,
        "avg_served_width": None,
        "avg_raw_width": None,
        "actual_mean": None,
    }

    if mon is None or len(mon) == 0:
        return summary

    df = mon.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date")

    if "actual" not in df.columns:
        return summary

    valid_actual = df.dropna(subset=["actual"])
    if len(valid_actual):
        summary["mean_7d"] = float(valid_actual["actual"].tail(7).mean())
        dow_rows = valid_actual[
            valid_actual["date"].dt.day_of_week == target_dt.day_of_week
        ].tail(4)
        if len(dow_rows):
            summary["same_dow_mean"] = float(dow_rows["actual"].mean())
            summary["same_dow_count"] = int(len(dow_rows))

    tail = valid_actual.tail(window_days).copy()
    if len(tail) == 0:
        return summary

    eff_lo, eff_hi = _effective_bounds(tail)
    raw_lo_s = tail["lower"].astype(float)
    raw_hi_s = tail["upper"].astype(float)
    actual = tail["actual"].astype(float)

    abs_err = (
        tail["abs_error"].astype(float)
        if "abs_error" in tail.columns and tail["abs_error"].notna().all()
        else (actual - tail["forecast"].astype(float)).abs()
    )
    shortfall = (actual - eff_hi).clip(lower=0.0)
    in_served = (actual >= eff_lo) & (actual <= eff_hi)
    in_raw = (actual >= raw_lo_s) & (actual <= raw_hi_s)

    summary.update(
        {
            "n_days": int(len(tail)),
            "mae": float(abs_err.mean()),
            "median_ae": float(abs_err.median()),
            "upper_misses": int((actual > eff_hi).sum()),
            "raw_upper_misses": int((actual > raw_hi_s).sum()),
            "lower_misses": int((actual < eff_lo).sum()),
            "max_shortfall": float(shortfall.max()),
            "total_shortfall": float(shortfall.sum()),
            "served_coverage": float(in_served.mean()),
            "raw_coverage": float(in_raw.mean()),
            "avg_served_width": float((eff_hi - eff_lo).mean()),
            "avg_raw_width": float((raw_hi_s - raw_lo_s).mean()),
            "actual_mean": float(actual.mean()),
        }
    )
    return summary


def assess_operational_trust(
    summary: dict[str, Any],
    state: dict,
    upper_miss_threshold: int | None = None,
) -> dict[str, str]:
    """Đánh giá mức độ tin cậy vận hành (đèn giao thông) kèm khuyến nghị hành động rõ ràng."""
    n = int(summary.get("n_days") or 0)
    if n < 7:
        return {
            "level": "info",
            "title": "ℹ️ Chưa đủ lịch sử đối chiếu (dưới 7 ngày)",
            "message": (
                f"Hệ thống mới đối chiếu được {n} ngày thực tế. "
                "Nên theo dõi thận trọng và ưu tiên chuẩn bị gần cận trên (Q90) trong giai đoạn khởi động."
            ),
        }

    active_alerts = {
        (str(item[0]), str(item[1]))
        for item in (state.get("active_alerts") or [])
        if isinstance(item, (list, tuple)) and len(item) >= 2
    }
    misses = int(summary.get("upper_misses") or 0)
    cov = summary.get("served_coverage")
    max_sf = float(summary.get("max_shortfall") or 0.0)
    k_crit = upper_miss_threshold if upper_miss_threshold is not None else 6
    k_warn = max(4, k_crit - 2)

    is_critical = (
        misses >= k_crit
        or (cov is not None and cov < 0.65)
        or ("error_too_high", "CRITICAL") in active_alerts
    )
    if is_critical:
        cov_txt = f"{cov:.0%}" if cov is not None else "—"
        return {
            "level": "critical",
            "title": "🔴 Độ tin cậy dự báo gần đây thấp",
            "message": (
                f"Trong {n} ngày gần nhất, nhu cầu thực tế vượt cận trên Q90 **{misses}/{n} ngày** "
                f"(vượt cao nhất **+{max_sf:.0f} đơn vị**); khoảng dự báo danh nghĩa chỉ phủ **{cov_txt}** số ngày. "
                "Đây là dự báo nhu cầu, không phải số lượng cần đặt hàng — lưu ý đọc kỹ mức sai số gần đây "
                "và dùng quy trình đánh giá của nhân viên khi quyết định tồn kho. "
                "*(Đèn độ tin cậy hiển thị tách biệt với luật kích hoạt huấn luyện lại tự động.)*"
            ),
        }

    is_warning = (
        misses >= k_warn
        or (cov is not None and cov < 0.72)
        or bool(active_alerts)
    )
    if is_warning:
        cov_txt = f"{cov:.0%}" if cov is not None else "—"
        return {
            "level": "warning",
            "title": "🟠 Biến động nhu cầu gần đây đang tăng",
            "message": (
                f"Trong {n} ngày gần nhất, nhu cầu thực tế vượt cận trên Q90 **{misses}/{n} ngày** "
                f"(vượt cao nhất **+{max_sf:.0f} đơn vị**); khoảng dự báo phủ **{cov_txt}** số ngày. "
                "Đây là dự báo nhu cầu, không phải số lượng cần đặt hàng — cần cân nhắc độ bất định cao hơn bình thường. "
                "*(Đèn độ tin cậy hiển thị tách biệt với luật kích hoạt huấn luyện lại tự động.)*"
            ),
        }

    cov_txt = f"{cov:.0%}" if cov is not None else "—"
    return {
        "level": "ok",
        "title": "🟢 Độ tin cậy dự báo gần đây ổn định",
        "message": (
            f"Trong {n} ngày gần nhất, khoảng dự báo phủ **{cov_txt}** số ngày "
            f"(**{misses}/{n} ngày** vượt cận trên Q90). "
            "Đây là dự báo nhu cầu tham khảo, không phải số lượng cần đặt hàng."
        ),
    }


def build_operational_ledger(mon: pd.DataFrame, days: int = 14) -> pd.DataFrame:
    """Bảng đối chiếu 14 ngày gần nhất bằng ngôn ngữ vận hành (không dùng thuật ngữ ML)."""
    cols = [
        "Ngày",
        "Thực tế",
        "Kế hoạch (Q50)",
        "Khoảng kế hoạch [Q10–Q90]",
        "Chênh lệch (TT − Q50)",
        "Đánh giá",
    ]
    if mon is None or len(mon) == 0:
        return pd.DataFrame(columns=cols)

    df = mon.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.dropna(subset=["actual"]).sort_values("date").tail(days).iloc[::-1]
    if len(df) == 0:
        return pd.DataFrame(columns=cols)

    eff_lo, eff_hi = _effective_bounds(df)
    rows: list[dict[str, Any]] = []
    for idx, r in df.iterrows():
        dt = r["date"]
        actual = float(r["actual"])
        fc = float(r["forecast"])
        lo = float(eff_lo.loc[idx])
        hi = float(eff_hi.loc[idx])
        diff = actual - fc
        if actual > hi:
            status = f"🔴 Vượt cận trên (+{actual - hi:.1f} đv)"
        elif actual < lo:
            status = f"🔵 Dưới cận dưới (−{lo - actual:.1f} đv)"
        else:
            status = "✅ Trong khoảng"
        rows.append(
            {
                "Ngày": f"{_VN_WEEKDAYS_SHORT[int(dt.day_of_week)]} · {dt.strftime('%d/%m/%Y')}",
                "Thực tế": round(actual, 0),
                "Kế hoạch (Q50)": round(fc, 1),
                "Khoảng kế hoạch [Q10–Q90]": f"{lo:.0f}–{hi:.0f}",
                "Chênh lệch (TT − Q50)": f"{diff:+.1f}",
                "Đánh giá": status,
            }
        )
    return pd.DataFrame(rows, columns=cols)


def build_lifecycle_table(events: pd.DataFrame) -> pd.DataFrame:
    """Chuyển JSON `model_events` thành bảng lịch sử quyết định gọn gàng, dễ đọc toàn chiều ngang."""
    cols = [
        "Ngày",
        "Quyết định",
        "Version",
        "Họ model",
        "Nguồn kích hoạt",
        "So sánh Pinball",
    ]
    if events is None or len(events) == 0:
        return pd.DataFrame(columns=cols)

    rows: list[dict[str, Any]] = []
    for _, r in events.iloc[::-1].iterrows():
        ev_code = str(r.get("event") or "")
        data = _parse_details(r.get("details"))
        model_kind = str(data.get("model_kind") or "—")
        reason_txt = _humanize_reason(data)

        comp = "—"
        champ_p = data.get("champion_pinball")
        if ev_code in {"gate_pass", "gate_fail"} and champ_p is not None:
            cand_p = data.get("candidate_pinball")
            gdays = data.get("gate_days")
            if cand_p is not None and float(champ_p) > 0:
                pct = (float(cand_p) - float(champ_p)) / float(champ_p) * 100
                tail = f" ({int(gdays)}n)" if gdays is not None else ""
                comp = f"Cand {float(cand_p):.2f} vs Champ {float(champ_p):.2f} ({pct:+.1f}%){tail}"
        elif ev_code in {"promote", "reject"} and champ_p is not None:
            chall_p = data.get("challenger_pinball")
            sdays = data.get("shadow_days")
            if chall_p is not None and float(champ_p) > 0:
                pct = (float(chall_p) - float(champ_p)) / float(champ_p) * 100
                tail = f" ({int(sdays)}n)" if sdays is not None else ""
                comp = f"Chall {float(chall_p):.2f} vs Champ {float(champ_p):.2f} ({pct:+.1f}%){tail}"

        ver = str(r.get("model_version") or "—")
        ver_fmt = f"v{ver}" if ver.isdigit() else ver
        if ev_code == "promote" and data.get("replaced"):
            ver_fmt = f"{ver_fmt} (thay v{data['replaced']})"

        rows.append(
            {
                "Ngày": str(r.get("date") or ""),
                "Quyết định": EVENT.get(ev_code, ev_code),
                "Version": ver_fmt,
                "Họ model": model_kind,
                "Nguồn kích hoạt": reason_txt,
                "So sánh Pinball": comp,
            }
        )
    return pd.DataFrame(rows, columns=cols)


def build_shadow_duel_df(
    champ_fc: list[dict],
    chall_fc: list[dict],
    mon: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Ghép dự báo Champion, Challenger và Thực tế trên cửa sổ shadow để vẽ biểu đồ đối đầu."""
    cols = [
        "date",
        "champ_forecast",
        "champ_lower",
        "champ_upper",
        "chall_forecast",
        "chall_lower",
        "chall_upper",
        "actual",
    ]
    if not chall_fc:
        return pd.DataFrame(columns=cols)

    def _normalize(rows: list[dict], prefix: str) -> pd.DataFrame:
        if not rows:
            return pd.DataFrame(
                columns=["date", f"{prefix}_forecast", f"{prefix}_lower", f"{prefix}_upper"]
            )
        d = pd.DataFrame(rows).copy()
        d["date"] = pd.to_datetime(d["target_date"])
        lo, hi = _effective_bounds(d)
        return pd.DataFrame(
            {
                "date": d["date"],
                f"{prefix}_forecast": d["forecast"].astype(float),
                f"{prefix}_lower": lo.to_numpy(),
                f"{prefix}_upper": hi.to_numpy(),
            }
        )

    cp = _normalize(champ_fc, "champ")
    ch = _normalize(chall_fc, "chall")
    duel = pd.merge(ch, cp, on="date", how="left")

    if mon is not None and len(mon) and "actual" in mon.columns:
        act = mon[["date", "actual"]].copy()
        act["date"] = pd.to_datetime(act["date"])
        duel = pd.merge(duel, act, on="date", how="left")
    else:
        duel["actual"] = pd.NA

    return duel.sort_values("date").reset_index(drop=True)


# ---------------------------------------------------------------------------
# API client helpers
# ---------------------------------------------------------------------------


@st.cache_resource
def _http_client() -> httpx.Client:
    return httpx.Client(base_url=API, timeout=10.0)


def get(path: str, timeout: float = 5.0, **params):
    clean = {k: v for k, v in params.items() if v is not None}
    r = _http_client().get(path, params=clean, timeout=timeout)
    r.raise_for_status()
    return r.json()


def post(path: str, payload: dict[str, Any] | None = None, timeout: float = 60.0):
    r = _http_client().post(path, json=payload or {}, timeout=timeout)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except Exception:
            detail = r.text
        raise RuntimeError(str(detail))
    return r.json()


@st.cache_data(ttl=30, show_spinner=False)
def _fetch_envs() -> dict[str, Any]:
    return get("/envs", timeout=3.0)


@st.cache_data(ttl=30, show_spinner=False)
def _fetch_presets() -> list[dict[str, Any]]:
    return get("/demo/presets", timeout=5.0)


def _mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:
        return "light"


# ---------------------------------------------------------------------------
# Altair charts
# ---------------------------------------------------------------------------


def forecast_vs_actual(
    mon: pd.DataFrame,
    c: dict,
    unit: str,
    next_forecast: dict | None = None,
) -> alt.Chart:
    """Dải = khoảng hiển thị cho người dùng (calibrated nếu có, không thì raw).
    Đánh dấu rõ ngày vượt cận trên (đỏ) và dự báo ngày kế tiếp ở mép phải (nếu truyền `next_forecast`).
    """
    df = mon.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date")
    eff_lo, eff_hi = _effective_bounds(df)
    df["lower"] = eff_lo
    df["upper"] = eff_hi
    df["actual_f"] = df["actual"].astype(float)

    def _status_txt(row: pd.Series) -> str:
        a, lo, hi = row["actual_f"], row["lower"], row["upper"]
        if pd.isna(a):
            return "Chưa có thực tế"
        if a > hi:
            return f"Vượt cận trên (+{a - hi:.1f} {unit})"
        if a < lo:
            return f"Dưới cận dưới (−{lo - a:.1f} {unit})"
        return "Trong khoảng kế hoạch"

    df["status_txt"] = df.apply(_status_txt, axis=1)

    tick_count = "day" if len(df) < 21 else "week"
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m", tickCount=tick_count))
    band = (
        alt.Chart(df)
        .mark_area(opacity=0.18, color=c["forecast"])
        .encode(x=x, y=alt.Y("lower:Q", title=f"Số {unit}"), y2="upper:Q")
    )

    long = df.melt(
        id_vars="date",
        value_vars=["forecast", "actual"],
        var_name="series",
        value_name="units",
    )
    long["Chuỗi"] = long["series"].map(
        {"forecast": "Dự báo (Q50)", "actual": "Thực tế"}
    )
    color = alt.Color(
        "Chuỗi:N",
        scale=alt.Scale(
            domain=["Dự báo (Q50)", "Thực tế"], range=[c["forecast"], c["actual"]]
        ),
        legend=alt.Legend(orient="top", title=None),
    )
    lines = (
        alt.Chart(long).mark_line(strokeWidth=2).encode(x=x, y="units:Q", color=color)
    )

    layers: list[alt.Chart] = [band, lines]

    over_df = df[df["actual_f"] > df["upper"]]
    if len(over_df):
        layers.append(
            alt.Chart(over_df)
            .mark_point(size=65, filled=True, color=c["stockout"])
            .encode(
                x=x,
                y="actual_f:Q",
                tooltip=[
                    alt.Tooltip("date:T", title="Ngày", format="%d/%m/%Y"),
                    alt.Tooltip("actual_f:Q", title="Thực tế", format=".0f"),
                    alt.Tooltip("upper:Q", title="Cận trên (Q90)", format=".1f"),
                    alt.Tooltip("status_txt:N", title="Cảnh báo"),
                ],
            )
        )

    under_df = df[df["actual_f"] < df["lower"]]
    if len(under_df):
        layers.append(
            alt.Chart(under_df)
            .mark_point(size=42, filled=True, color=c["overstock"], opacity=0.85)
            .encode(
                x=x,
                y="actual_f:Q",
                tooltip=[
                    alt.Tooltip("date:T", title="Ngày", format="%d/%m/%Y"),
                    alt.Tooltip("actual_f:Q", title="Thực tế", format=".0f"),
                    alt.Tooltip("lower:Q", title="Cận dưới (Q10)", format=".1f"),
                    alt.Tooltip("status_txt:N", title="Ghi chú"),
                ],
            )
        )

    hover = alt.selection_point(
        fields=["date"], nearest=True, on="pointerover", empty=False
    )
    hover_pts = (
        alt.Chart(df)
        .mark_point(size=70, filled=True, opacity=0, color=c["actual"])
        .add_params(hover)
        .encode(
            x=x,
            y="actual_f:Q",
            opacity=alt.condition(hover, alt.value(1), alt.value(0)),
            tooltip=[
                alt.Tooltip("date:T", title="Ngày", format="%d/%m/%Y"),
                alt.Tooltip("actual_f:Q", title="Thực tế", format=".0f"),
                alt.Tooltip("forecast:Q", title="Dự báo (Q50)", format=".1f"),
                alt.Tooltip("lower:Q", title="Cận dưới (Q10)", format=".1f"),
                alt.Tooltip("upper:Q", title="Cận trên (Q90)", format=".1f"),
                alt.Tooltip("status_txt:N", title="Đánh giá"),
            ],
        )
    )
    layers.append(hover_pts)

    if next_forecast:
        nf_lo = (
            float(next_forecast["served_lower"])
            if next_forecast.get("served_lower") is not None
            else float(next_forecast["lower"])
        )
        nf_hi = (
            float(next_forecast["served_upper"])
            if next_forecast.get("served_upper") is not None
            else float(next_forecast["upper"])
        )
        nf_df = pd.DataFrame(
            [
                {
                    "date": pd.to_datetime(next_forecast["target_date"]),
                    "forecast": float(next_forecast["forecast"]),
                    "lower": nf_lo,
                    "upper": nf_hi,
                    "label": "Dự báo mục tiêu",
                }
            ]
        )
        layers.append(
            alt.Chart(nf_df)
            .mark_rule(strokeWidth=4, color=c["forecast"], opacity=0.45)
            .encode(x="date:T", y="lower:Q", y2="upper:Q")
        )
        layers.append(
            alt.Chart(nf_df)
            .mark_point(
                size=110, filled=True, color=c["forecast"], stroke="white", strokeWidth=1.5
            )
            .encode(
                x="date:T",
                y="forecast:Q",
                tooltip=[
                    alt.Tooltip("label:N", title="Mốc"),
                    alt.Tooltip("date:T", title="Ngày", format="%d/%m/%Y"),
                    alt.Tooltip("forecast:Q", title="Kế hoạch (Q50)", format=".1f"),
                    alt.Tooltip("lower:Q", title="Tối thiểu (Q10)", format=".1f"),
                    alt.Tooltip("upper:Q", title="An toàn (Q90)", format=".1f"),
                ],
            )
        )

    return alt.layer(*layers).properties(height=300)


def rolling_score(
    mon: pd.DataFrame,
    ref: float | None,
    ratio: float,
    c: dict,
    label: str,
    fmt: str,
    promotions: pd.DataFrame | None = None,
) -> alt.Chart:
    d = mon.copy()
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["rolling_score"]).sort_values("date")
    chart = (
        alt.Chart(d)
        .mark_line(strokeWidth=2, color=c["forecast"])
        .encode(
            x=alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m")),
            y=alt.Y("rolling_score:Q", title=label),
            tooltip=[
                alt.Tooltip("date:T", title="Ngày", format="%d/%m/%Y"),
                alt.Tooltip("rolling_score:Q", title=label, format=fmt),
            ],
        )
    )

    if ref and len(d):
        max_date = d["date"].max()
        ref_line = pd.DataFrame(
            [{"y": float(ref), "date": max_date, "label": "Validation reference"}]
        )
        warn_line = pd.DataFrame(
            [
                {
                    "y": float(ref) * ratio,
                    "date": max_date,
                    "label": f"Warning threshold ({ratio}×)",
                }
            ]
        )
        chart += (
            alt.Chart(ref_line)
            .mark_rule(strokeWidth=1, color=c["rule"])
            .encode(y="y:Q")
        )
        chart += (
            alt.Chart(warn_line)
            .mark_rule(strokeWidth=1.2, strokeDash=[4, 3], color=c["stockout"])
            .encode(y="y:Q")
        )
        chart += (
            alt.Chart(ref_line)
            .mark_text(align="right", dx=-4, dy=12, color=c["rule"], fontSize=11)
            .encode(x="date:T", y="y:Q", text="label:N")
        )
        chart += (
            alt.Chart(warn_line)
            .mark_text(align="right", dx=-4, dy=-6, color=c["stockout"], fontSize=11)
            .encode(x="date:T", y="y:Q", text="label:N")
        )

    if promotions is not None and len(promotions) and len(d):
        prom = promotions.copy()
        prom["date"] = pd.to_datetime(prom["date"])
        dmin, dmax = d["date"].min(), d["date"].max()
        vis = prom[(prom["date"] >= dmin) & (prom["date"] <= dmax)]
        if len(vis):
            chart += (
                alt.Chart(vis)
                .mark_rule(strokeDash=[4, 3], strokeWidth=1.4, color=c["promote"])
                .encode(
                    x="date:T",
                    tooltip=[
                        alt.Tooltip("date:T", title="Ngày promote", format="%d/%m/%Y"),
                        alt.Tooltip("tag:N", title="Phiên bản"),
                    ],
                )
            )
            chart += (
                alt.Chart(vis)
                .mark_text(
                    align="left",
                    dx=3,
                    dy=10,
                    fontSize=10,
                    fontWeight="bold",
                    color=c["promote"],
                )
                .encode(x="date:T", y=alt.value(4), text="tag:N")
            )

    return chart.properties(height=230)


def shadow_duel_chart(duel: pd.DataFrame, c: dict, unit: str) -> alt.Chart:
    """Biểu đồ đối đầu Champion vs Shadow Challenger vs Thực tế trên cửa sổ shadow."""
    df = duel.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date")
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m", tickCount="day"))

    layers: list[alt.Chart] = []

    if df["champ_lower"].notna().any():
        layers.append(
            alt.Chart(df.dropna(subset=["champ_lower", "champ_upper"]))
            .mark_area(opacity=0.14, color=c["forecast"])
            .encode(x=x, y=alt.Y("champ_lower:Q", title=f"Số {unit}"), y2="champ_upper:Q")
        )
    if df["chall_lower"].notna().any():
        layers.append(
            alt.Chart(df.dropna(subset=["chall_lower", "chall_upper"]))
            .mark_area(opacity=0.14, color=c["challenger"])
            .encode(x=x, y="chall_lower:Q", y2="chall_upper:Q")
        )

    long_parts = []
    if df["champ_forecast"].notna().any():
        long_parts.append(
            df[["date", "champ_forecast"]].dropna().rename(columns={"champ_forecast": "val"}).assign(Chuỗi="Champion")
        )
    if df["chall_forecast"].notna().any():
        long_parts.append(
            df[["date", "chall_forecast"]].dropna().rename(columns={"chall_forecast": "val"}).assign(Chuỗi="Shadow Challenger")
        )
    if "actual" in df.columns and df["actual"].notna().any():
        long_parts.append(
            df[["date", "actual"]].dropna().rename(columns={"actual": "val"}).assign(Chuỗi="Thực tế")
        )

    if long_parts:
        long = pd.concat(long_parts, ignore_index=True)
        color = alt.Color(
            "Chuỗi:N",
            scale=alt.Scale(
                domain=["Champion", "Shadow Challenger", "Thực tế"],
                range=[c["forecast"], c["challenger"], c["actual"]],
            ),
            legend=alt.Legend(orient="top", title=None),
        )
        dash = alt.StrokeDash(
            "Chuỗi:N",
            scale=alt.Scale(
                domain=["Champion", "Shadow Challenger", "Thực tế"],
                range=[[1, 0], [5, 3], [1, 0]],
            ),
            legend=None,
        )
        layers.append(
            alt.Chart(long)
            .mark_line(strokeWidth=2.2)
            .encode(x=x, y="val:Q", color=color, strokeDash=dash)
        )

    if "actual" in df.columns and df["actual"].notna().any():
        layers.append(
            alt.Chart(df.dropna(subset=["actual"]))
            .mark_point(size=55, filled=True, color=c["actual"])
            .encode(x=x, y="actual:Q")
        )

    layers.append(
        alt.Chart(df)
        .mark_rule(opacity=0)
        .encode(
            x=x,
            tooltip=[
                alt.Tooltip("date:T", title="Ngày", format="%d/%m/%Y"),
                alt.Tooltip("actual:Q", title="Thực tế", format=".0f"),
                alt.Tooltip("champ_forecast:Q", title="Champion Q50", format=".1f"),
                alt.Tooltip("champ_lower:Q", title="Champion Q10", format=".1f"),
                alt.Tooltip("champ_upper:Q", title="Champion Q90", format=".1f"),
                alt.Tooltip("chall_forecast:Q", title="Challenger Q50", format=".1f"),
                alt.Tooltip("chall_lower:Q", title="Challenger Q10", format=".1f"),
                alt.Tooltip("chall_upper:Q", title="Challenger Q90", format=".1f"),
            ],
        )
    )
    return alt.layer(*layers).properties(height=270)


def coverage_comparison_chart(
    mon: pd.DataFrame,
    nominal: float,
    c: dict,
    promotions: pd.DataFrame | None = None,
) -> alt.Chart:
    """So sánh Coverage cuộn 28 ngày: Calibrated (CQR) vs Raw model vs mục tiêu 80%."""
    d = mon.copy()
    d["date"] = pd.to_datetime(d["date"])
    d = d.sort_values("date")

    series_parts = []
    if "rolling_coverage" in d.columns and d["rolling_coverage"].notna().any():
        series_parts.append(
            d[["date", "rolling_coverage"]]
            .dropna()
            .rename(columns={"rolling_coverage": "cov"})
            .assign(Chuỗi="Raw model")
        )
    if (
        "served_rolling_coverage" in d.columns
        and d["served_rolling_coverage"].notna().any()
    ):
        series_parts.append(
            d[["date", "served_rolling_coverage"]]
            .dropna()
            .rename(columns={"served_rolling_coverage": "cov"})
            .assign(Chuỗi="Calibrated (CQR)")
        )

    long = pd.concat(series_parts, ignore_index=True)
    color = alt.Color(
        "Chuỗi:N",
        scale=alt.Scale(
            domain=["Calibrated (CQR)", "Raw model"],
            range=[c["forecast"], c["raw"]],
        ),
        legend=alt.Legend(orient="top", title=None),
    )
    dash = alt.StrokeDash(
        "Chuỗi:N",
        scale=alt.Scale(
            domain=["Calibrated (CQR)", "Raw model"],
            range=[[1, 0], [4, 3]],
        ),
        legend=None,
    )
    layers: list[alt.Chart] = [
        alt.Chart(long)
        .mark_line(strokeWidth=2)
        .encode(
            x=alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m")),
            y=alt.Y(
                "cov:Q",
                title="Coverage (28 ngày)",
                scale=alt.Scale(domain=[0.3, 1.0]),
                axis=alt.Axis(format=".0%"),
            ),
            color=color,
            strokeDash=dash,
            tooltip=[
                alt.Tooltip("date:T", title="Ngày", format="%d/%m/%Y"),
                alt.Tooltip("Chuỗi:N", title="Đường"),
                alt.Tooltip("cov:Q", title="Coverage", format=".1%"),
            ],
        )
    ]

    max_date = long["date"].max()
    target_df = pd.DataFrame(
        [{"y": float(nominal), "date": max_date, "label": f"Mục tiêu {nominal:.0%}"}]
    )
    layers.append(
        alt.Chart(target_df)
        .mark_rule(strokeWidth=1.1, strokeDash=[3, 3], color=c["promote"])
        .encode(y="y:Q")
    )
    layers.append(
        alt.Chart(target_df)
        .mark_text(align="right", dx=-4, dy=-6, fontSize=11, color=c["promote"])
        .encode(x="date:T", y="y:Q", text="label:N")
    )

    if promotions is not None and len(promotions):
        prom = promotions.copy()
        prom["date"] = pd.to_datetime(prom["date"])
        dmin, dmax = long["date"].min(), long["date"].max()
        vis = prom[(prom["date"] >= dmin) & (prom["date"] <= dmax)]
        if len(vis):
            layers.append(
                alt.Chart(vis)
                .mark_rule(strokeDash=[4, 3], strokeWidth=1.2, color=c["promote"], opacity=0.7)
                .encode(x="date:T")
            )

    return alt.layer(*layers).properties(height=230)


def upper_misses_chart(
    mon: pd.DataFrame,
    threshold: int | None,
    c: dict,
    window_days: int = 28,
    promotions: pd.DataFrame | None = None,
) -> alt.Chart:
    """Số ngày nhu cầu vượt cận trên (Q90 calibrated) trong cửa sổ cuộn 28 ngày vs ngưỡng Adaptive."""
    d = mon.copy()
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["actual"]).sort_values("date")
    _, eff_hi = _effective_bounds(d)
    d["is_miss"] = (d["actual"].astype(float) > eff_hi).astype(int)
    d["rolling_misses"] = d["is_miss"].rolling(window_days, min_periods=window_days).sum()
    d = d.dropna(subset=["rolling_misses"])

    ymax = max(
        float(d["rolling_misses"].max()) if len(d) else 0.0,
        float(threshold) + 1.0 if threshold is not None else 0.0,
        6.0,
    )
    layers: list[alt.Chart] = [
        alt.Chart(d)
        .mark_area(
            line={"color": c["actual"], "strokeWidth": 2},
            color=c["actual"],
            opacity=0.2,
            interpolate="step-after",
        )
        .encode(
            x=alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m")),
            y=alt.Y(
                "rolling_misses:Q",
                title=f"Số ngày > Q90 / {window_days} ngày",
                scale=alt.Scale(domain=[0, ymax]),
            ),
            tooltip=[
                alt.Tooltip("date:T", title="Ngày", format="%d/%m/%Y"),
                alt.Tooltip("rolling_misses:Q", title=f"Vượt Q90 ({window_days}n)", format=".0f"),
            ],
        )
    ]

    if len(d):
        max_date = d["date"].max()
        exp_val = round(0.1 * window_days, 1)
        exp_df = pd.DataFrame(
            [{"y": exp_val, "date": max_date, "label": f"Kỳ vọng 10% ({exp_val:.1f})"}]
        )
        layers.append(
            alt.Chart(exp_df)
            .mark_rule(strokeWidth=1, strokeDash=[2, 3], color=c["rule"])
            .encode(y="y:Q")
        )
        layers.append(
            alt.Chart(exp_df)
            .mark_text(align="right", dx=-4, dy=11, fontSize=10, color=c["rule"])
            .encode(x="date:T", y="y:Q", text="label:N")
        )
        if threshold is not None:
            th_df = pd.DataFrame(
                [
                    {
                        "y": float(threshold),
                        "date": max_date,
                        "label": f"Ngưỡng kích hoạt Adaptive (k = {threshold})",
                    }
                ]
            )
            layers.append(
                alt.Chart(th_df)
                .mark_rule(strokeWidth=1.4, strokeDash=[4, 3], color=c["stockout"])
                .encode(y="y:Q")
            )
            layers.append(
                alt.Chart(th_df)
                .mark_text(align="right", dx=-4, dy=-6, fontSize=11, color=c["stockout"])
                .encode(x="date:T", y="y:Q", text="label:N")
            )

        if promotions is not None and len(promotions):
            prom = promotions.copy()
            prom["date"] = pd.to_datetime(prom["date"])
            dmin, dmax = d["date"].min(), d["date"].max()
            vis = prom[(prom["date"] >= dmin) & (prom["date"] <= dmax)]
            if len(vis):
                layers.append(
                    alt.Chart(vis)
                    .mark_rule(strokeDash=[4, 3], strokeWidth=1.2, color=c["promote"], opacity=0.7)
                    .encode(x="date:T")
                )

    return alt.layer(*layers).properties(height=230)


# ---------------------------------------------------------------------------
# UI building blocks
# ---------------------------------------------------------------------------


def _render_features(info: dict) -> None:
    cols = info["columns"]
    n = info["n_features"]
    if not cols:
        st.caption(
            "Features: chưa có metadata trong state (kho tạo trước khi ghi danh sách features)."
        )
        return
    scope = (
        "tập chọn lọc theo model contract"
        if info["explicit"]
        else "toàn bộ features từ pipeline"
    )
    st.markdown(f"**Features ({n}):** {scope}")
    formatted = ", ".join(f"`{col}`" for col in cols)
    if len(cols) <= 8:
        st.markdown(formatted)
    else:
        with st.expander(f"Xem danh sách {n} features"):
            st.markdown(formatted)


def _render_model_cards(
    state: dict,
    latest: dict,
    unit: str,
    env: str = "prod",
    events: pd.DataFrame | None = None,
    chall_forecasts: list[dict] | None = None,
) -> None:
    avail = state.get("available_features")
    champ_info = describe_model_spec(state.get("champion_spec"), avail)
    calibrated = (
        latest.get("served_lower") is not None
        and latest.get("served_upper") is not None
    )
    cqr_shift = (
        float(latest["served_upper"]) - float(latest["upper"]) if calibrated else None
    )
    ref_score = state.get("reference_score")
    ref_cov = state.get("reference_coverage")

    col_champ, col_chall = st.columns(2)
    with col_champ:
        with st.container(border=True, height="stretch"):
            st.markdown(f"#### Champion đang phục vụ — `v{state.get('champion')}`")
            st.markdown(
                f"**Model kind:** `{champ_info['kind']}` · "
                f"**Dữ liệu huấn luyện:** trước `{state.get('champion_trained_until') or '–'}` (exclusive)"
            )
            ref_parts = []
            if ref_score is not None:
                ref_parts.append(f"Pinball val `{float(ref_score):.2f}`")
            if ref_cov is not None:
                ref_parts.append(f"Raw cov val `{float(ref_cov):.0%}`")
            if cqr_shift is not None:
                ref_parts.append(f"Độ nới CQR hiện tại `{cqr_shift:+.1f}` {unit}")
            if ref_parts:
                st.caption(" · ".join(ref_parts))
            _render_features(champ_info)

    with col_chall:
        with st.container(border=True, height="stretch"):
            chall = state.get("challenger")
            if not chall:
                st.markdown("#### Shadow Challenger")
                st.caption("Hiện không có Challenger nào đang chạy shadow song song.")
                if events is not None and len(events):
                    lt = build_lifecycle_table(events)
                    dec = lt[
                        lt["Quyết định"].isin(
                            [
                                EVENT["promote"],
                                EVENT["reject"],
                                EVENT["gate_fail"],
                                EVENT["gate_pass"],
                            ]
                        )
                    ]
                    if len(dec):
                        last = dec.iloc[0]
                        st.markdown(
                            f"**Quyết định gần nhất ({last['Ngày']}):** "
                            f"{last['Quyết định']} — `{last['Version']}`"
                        )
                        if last["So sánh Pinball"] != "—":
                            st.caption(
                                f"{last['Nguồn kích hoạt']} · {last['So sánh Pinball']}"
                            )
                        else:
                            st.caption(f"Nguồn: {last['Nguồn kích hoạt']}")
                return

            chall_info = describe_model_spec(state.get("challenger_spec"), avail)
            scores = state.get("shadow_scores") or []
            req_days = state.get("shadow_days") or 14
            progress = f"{len(scores)} / {req_days} ngày"

            st.markdown(f"#### Shadow Challenger — `v{chall}`")
            st.markdown(
                f"**Model kind:** `{chall_info['kind']}` · "
                f"**Shadow progress:** {progress} (từ `{state.get('shadow_start') or '–'}`)"
            )
            st.progress(min(1.0, len(scores) / max(1, int(req_days))))
            if scores:
                mean_champ = sum(float(x[0]) for x in scores) / len(scores)
                mean_chall = sum(float(x[1]) for x in scores) / len(scores)
                diff_pct = (
                    (mean_chall - mean_champ) / mean_champ * 100
                    if mean_champ > 0
                    else 0.0
                )
                verdict = "đang tốt hơn" if mean_chall < mean_champ else "đang kém hơn"
                st.markdown(
                    f"**Shadow Raw Pinball:** Challenger `{mean_chall:.2f}` vs "
                    f"Champion `{mean_champ:.2f}` (`{diff_pct:+.1f}%`, {verdict})"
                )

            if chall_forecasts is not None:
                ch_fc = chall_forecasts
            else:
                try:
                    ch_fc = get(
                        "/forecasts",
                        env=env,
                        start=state.get("shadow_start") or latest["target_date"],
                        end=latest["target_date"],
                        role="challenger",
                    )
                except httpx.HTTPError:
                    ch_fc = []
            if ch_fc:
                last_ch = ch_fc[-1]
                st.caption(
                    f"Shadow forecast gần nhất ({last_ch['target_date']}): "
                    f"{last_ch['forecast']:.1f} [{last_ch['lower']:.1f}–{last_ch['upper']:.1f}] {unit}"
                )
            _render_features(chall_info)


def _summarize_step_feedback(res: dict[str, Any]) -> str:
    n = res.get("days_stepped", 0)
    if n == 0:
        return "Replay đã tới ngày cuối cùng của năm 2018."
    parts = [f"Đã chạy **+{n} ngày** (tới `{res.get('to_date')}`)."]
    evs = res.get("events") or []
    als = res.get("alerts") or []
    if evs:
        ev_str = ", ".join(
            f"{EVENT.get(e['event'], e['event'])} (`v{e['model_version']}`)"
            for e in evs
        )
        parts.append(f"**Sự kiện model:** {ev_str}.")
    if als:
        al_str = ", ".join(
            f"{a['level']} {RULE.get(a['rule'], a['rule'])}" for a in als
        )
        parts.append(f"**Cảnh báo mới:** {al_str}.")
    return " ".join(parts)


def _render_lab_controls(demo_controls: bool) -> None:
    with st.sidebar:
        if not demo_controls:
            st.caption(
                "Dev Sandbox ở chế độ chỉ đọc (chưa bật `BLOODCAST_DEMO_CONTROLS=1`)."
            )
            return

        st.divider()
        st.subheader("Điều khiển Live (SQLite + MLflow)")

        c_step, c_w = st.columns(2)
        with c_step:
            if st.button("+1 ngày", width="stretch", type="primary"):
                try:
                    res = post("/demo/step", {"days": 1})
                    st.session_state["demo_notice"] = _summarize_step_feedback(res)
                except Exception as exc:
                    st.session_state["demo_error"] = str(exc)
                st.rerun()
        with c_w:
            if st.button("+7 ngày", width="stretch"):
                try:
                    res = post("/demo/step", {"days": 7})
                    st.session_state["demo_notice"] = _summarize_step_feedback(res)
                except Exception as exc:
                    st.session_state["demo_error"] = str(exc)
                st.rerun()

        if st.button("⏭ Nhảy tới sự kiện kế tiếp", width="stretch"):
            try:
                res = post("/demo/next-event", {"max_days": 120})
                st.session_state["demo_notice"] = _summarize_step_feedback(res)
            except Exception as exc:
                st.session_state["demo_error"] = str(exc)
            st.rerun()

        with st.expander("↺ Reset / Mốc kịch bản"):
            milestone_label = st.selectbox(
                "Mốc khởi đầu",
                options=list(MILESTONES.keys()),
                key="demo_milestone",
            )
            if st.button("Reset về mốc này", width="stretch"):
                try:
                    with st.spinner("Đang đưa Dev sandbox về mốc đã chọn..."):
                        res = post(
                            "/demo/reset",
                            {"fast_forward_to": MILESTONES[milestone_label]},
                            timeout=120.0,
                        )
                    st.session_state["demo_notice"] = (
                        f"Đã reset Dev sandbox về `{res.get('last_run_day')}` "
                        f"(Champion `v{res.get('champion')}`)."
                    )
                    st.session_state.pop("demo_error", None)
                except Exception as exc:
                    st.session_state["demo_error"] = str(exc)
                st.rerun()

        st.divider()
        st.subheader("Thử nghiệm Challenger")
        try:
            presets = _fetch_presets()
        except Exception:
            presets = []

        if presets:
            preset_map = {p["id"]: p for p in presets}
            pid = st.selectbox(
                "Mô hình ứng viên (approved)",
                options=[p["id"] for p in presets],
                format_func=lambda k: preset_map[k]["label"],
                key="demo_preset",
            )
            chosen = preset_map[pid]
            st.caption(
                f"{chosen['description']}  \n"
                f"Columns: {', '.join(f'`{c}`' for c in chosen['columns'])}"
            )
            if st.button(
                "🚀 Quality Gate & Mở Shadow",
                width="stretch",
            ):
                try:
                    with st.spinner(
                        f"Đang chạy Quality Gate 28 ngày ngoài mẫu cho `{chosen['kind']}`..."
                    ):
                        res = post(
                            "/demo/propose",
                            {"preset_id": pid, "reason": f"demo:{pid}"},
                            timeout=120.0,
                        )
                    if res.get("passed"):
                        st.session_state["demo_notice"] = (
                            f"**Quality Gate PASS** cho `{chosen['kind']}` "
                            f"(candidate `{res['candidate_score']:.2f}` vs champion `{res['champion_score']:.2f}` "
                            f"trên {res['gate_days']} ngày) → đã đăng ký MLflow `v{res['challenger']}` và mở shadow 14 ngày!"
                        )
                    else:
                        st.session_state["demo_notice"] = (
                            f"**Quality Gate FAIL** cho `{chosen['kind']}` "
                            f"(candidate `{res['candidate_score']:.2f}` vs champion `{res['champion_score']:.2f}`)."
                        )
                    st.session_state.pop("demo_error", None)
                except Exception as exc:
                    st.session_state["demo_error"] = str(exc)
                st.rerun()



def _render_planning_view(
    env: str,
    state: dict,
    latest: dict,
    mon_full: pd.DataFrame,
    alerts: pd.DataFrame,
    window_days: int,
    c: dict,
    unit: str,
    last_scored_date: str | None = None,
    n_forecasts: int | None = None,
    n_scored: int | None = None,
) -> None:
    """View 1: Góc nhìn tham khảo nhu cầu hằng ngày (không đưa ra cam kết tồn kho / đặt hàng)."""
    upper_th = infer_upper_miss_threshold(state, alerts)
    summary = compute_operational_summary(mon_full, latest, state, window_days=28)
    trust = assess_operational_trust(summary, state, upper_miss_threshold=upper_th)
    status_kind, _ = describe_run_status(state)
    is_replay = status_kind != "live"
    data_cutoff = (
        last_scored_date
        or (
            mon_full["date"].max().strftime("%Y-%m-%d")
            if len(mon_full)
            else None
        )
    )
    dt_txt = summary["target_dt"].strftime("%d/%m/%Y")

    # Live staleness check (only meaningful in live mode)
    if not is_replay:
        today = pd.Timestamp.today().normalize()
        if summary["target_dt"].normalize() < today:
            st.warning(
                f"**Dữ liệu dự báo chưa cập nhật đến hôm nay:** ngày mục tiêu gần nhất là "
                f"`{dt_txt}` (hôm nay `{today.strftime('%d/%m/%Y')}`). Kiểm tra lại scheduler trước khi tham khảo."
            )

    # 1. Observed Reliability Banner
    msg = f"**{trust['title']}**\n\n{trust['message']}"
    if trust["level"] == "critical":
        st.error(msg)
    elif trust["level"] == "warning":
        st.warning(msg)
    elif trust["level"] == "ok":
        st.success(msg)
    else:
        st.info(msg)

    # 2. Target-date Demand Forecast Card (no replenishment/safety guarantee)
    cal_note = (
        "khoảng dự báo danh nghĩa 80% đã hiệu chỉnh CQR"
        if summary["calibrated"]
        else "khoảng dự báo danh nghĩa 80% gốc từ mô hình"
    )
    heading_prefix = "Mô phỏng ngày" if is_replay else "Dự báo nhu cầu ngày"
    counts_txt = ""
    if n_forecasts is not None and n_scored is not None:
        counts_txt = f" · Đã chấm `{n_scored}/{n_forecasts}` ngày dự báo"
    with st.container(border=True):
        st.subheader(
            f"{heading_prefix} {summary['target_weekday']}, {dt_txt}"
        )
        st.caption(
            f"Dữ liệu thực tế đến: `{data_cutoff or '–'}`{counts_txt} · "
            f"Ngày mục tiêu dự báo: `{summary['target_date']}` · "
            f"Hiển thị {cal_note}. **Đây là dự báo nhu cầu, không phải số lượng cần đặt hàng.**"
        )
        p1, p2, p3 = st.columns(3)
        p1.metric(
            "Cận dưới 10% (Q10)",
            f"{summary['served_lower']:.0f} {unit}",
            f"{summary['served_lower'] - summary['forecast']:+.0f} {unit} so với Q50",
            delta_color="off",
        )
        delta_q50 = None
        if summary["mean_7d"] is not None:
            d7 = summary["forecast"] - summary["mean_7d"]
            delta_q50 = f"{d7:+.1f} so với TB 7 ngày ({summary['mean_7d']:.0f} {unit})"
        p2.metric(
            "Dự báo trung vị (Q50)",
            f"{summary['forecast']:.0f} {unit}",
            delta_q50,
            delta_color="off",
        )
        p3.metric(
            "Cận trên 90% (Q90)",
            f"{summary['served_upper']:.0f} {unit}",
            f"+{summary['buffer_units']:.0f} {unit} trên Q50",
            delta_color="off",
        )

        cap_parts = []
        if summary["same_dow_mean"] is not None and summary["same_dow_count"] > 0:
            cap_parts.append(
                f"TB {summary['same_dow_count']} {summary['target_weekday']} gần nhất: "
                f"**{summary['same_dow_mean']:.0f} {unit}**"
            )
        cap_parts.append(
            f"Độ rộng khoảng dự báo: **{summary['band_width']:.0f} {unit}** "
            f"(phân vị danh nghĩa Q10–Q90, không phản ánh tồn kho hay lịch cung ứng)"
        )
        st.caption(" · ".join(cap_parts))

        with st.expander("Đối chiếu số liệu với tồn kho hiện có (tham khảo)"):
            stock = st.number_input(
                f"Số {unit} tiểu cầu khả dụng hiện tại:",
                min_value=0.0,
                value=float(round(summary["forecast"])),
                step=1.0,
                key=f"stock_input_{env}",
            )
            gap_q10 = stock - summary["served_lower"]
            gap_q50 = stock - summary["forecast"]
            gap_q90 = stock - summary["served_upper"]
            st.markdown(
                f"- So với **Q10** (`{summary['served_lower']:.0f} {unit}`): `{gap_q10:+.0f} {unit}`\n"
                f"- So với **Q50** (`{summary['forecast']:.0f} {unit}`): `{gap_q50:+.0f} {unit}`\n"
                f"- So với **Q90** (`{summary['served_upper']:.0f} {unit}`): `{gap_q90:+.0f} {unit}`"
            )
            st.caption(
                "Phép trừ số học tham khảo. Số lượng cần đặt hàng phụ thuộc tồn kho khả dụng theo hạn dùng, "
                "lịch cung ứng và quyết định của nhân sự ngân hàng máu."
            )

    # 3. 28-day Observed Forecast Reliability (plain real units)
    st.markdown("#### Độ tin cậy quan sát được (28 ngày gần nhất)")
    if summary["n_days"] > 0:
        r1, r2, r3, r4 = st.columns(4)
        n = summary["n_days"]
        r1.metric(
            f"Sai số tuyệt đối TB ({n} ngày)",
            f"±{summary['mae']:.1f} {unit}",
            f"Trung vị sai số: {summary['median_ae']:.1f} {unit}",
            delta_color="off",
        )
        r2.metric(
            "Ngày thực tế > Q90",
            f"{summary['upper_misses']} / {n} ngày",
            f"Vượt cao nhất: +{summary['max_shortfall']:.0f} {unit}"
            if summary["upper_misses"] > 0
            else "Không có ngày vượt",
            delta_color="inverse" if summary["upper_misses"] > 3 else "off",
        )
        r3.metric(
            "Ngày thực tế < Q10",
            f"{summary['lower_misses']} / {n} ngày",
            f"Danh nghĩa ~10% (~{0.1 * n:.0f} ngày)",
            delta_color="off",
        )
        cov = summary["served_coverage"]
        nom = summary["nominal_coverage"]
        r4.metric(
            "Nằm trong khoảng [Q10–Q90]",
            f"{cov:.0%}",
            f"{cov - nom:+.0%} so với danh nghĩa {nom:.0%}",
            help=f"Độ rộng khoảng dự báo trung bình: {summary['avg_served_width']:.1f} {unit}/ngày.",
        )
    else:
        st.caption("Chưa có dữ liệu thực tế đối chiếu để tính độ tin cậy 28 ngày.")

    # 4. Operational Forecast vs Actual Chart (with local zoom)
    if len(mon_full):
        hc1, hc2 = st.columns([3, 2])
        with hc1:
            st.subheader("Diễn biến thực tế & khoảng dự báo")
        with hc2:
            zoom_opts = {
                "30 ngày": 30,
                "60 ngày": 60,
                "90 ngày": 90,
                f"Toàn bộ ({len(mon_full)} ngày)": len(mon_full),
            }
            zoom_choice = st.radio(
                "Phạm vi xem:",
                options=list(zoom_opts.keys()),
                index=1 if len(mon_full) >= 60 else len(zoom_opts) - 1,
                horizontal=True,
                label_visibility="collapsed",
                key=f"plan_zoom_{env}",
            )
        zoom_days = zoom_opts[zoom_choice]
        mon_zoom = mon_full.tail(zoom_days)
        st.caption(
            "Chấm **đỏ** = ngày thực tế vượt cận trên Q90 · "
            "Chấm **xám** = dưới cận dưới Q10 · Thanh dọc xanh ở mép phải = "
            f"dự báo cho ngày mục tiêu `{dt_txt}`."
        )
        st.altair_chart(
            forecast_vs_actual(mon_zoom, c, unit, next_forecast=latest),
            width="stretch",
        )

    # 5. 14-day Operational Reconciliation Ledger
    lh1, lh2 = st.columns([4, 1])
    with lh1:
        st.subheader("Sổ đối chiếu 14 ngày gần nhất")
    ledger = build_operational_ledger(mon_full, days=14)
    if len(ledger):
        with lh2:
            st.download_button(
                "⬇ Xuất CSV",
                data=ledger.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"bloodcast_doi_chieu_{env}_{latest['target_date']}.csv",
                mime="text/csv",
                width="stretch",
            )
        st.dataframe(ledger, hide_index=True, width="stretch")
    else:
        st.caption("Chưa có ngày nào có số thực tế để đối chiếu.")


def _render_mlops_view(
    env: str,
    state: dict,
    latest: dict,
    mon_full: pd.DataFrame,
    mon_win: pd.DataFrame,
    alerts: pd.DataFrame,
    events: pd.DataFrame,
    c: dict,
    unit: str,
    shadow_champion: list[dict] | None = None,
    shadow_challenger: list[dict] | None = None,
    last_scored_date: str | None = None,
    n_forecasts: int | None = None,
    n_scored: int | None = None,
) -> None:
    """View 2: Góc nhìn kỹ thuật giám sát & quản lý vòng đời mô hình (MLOps / giảng viên)."""
    fmt = ".2f"
    nominal = float(state.get("nominal_coverage", 0.8))
    upper_th = infer_upper_miss_threshold(state, alerts)
    summary = compute_operational_summary(mon_full, latest, state, window_days=28)
    calibrated = summary["calibrated"]

    cutoff_txt = (
        last_scored_date
        or (mon_full["date"].max().strftime("%Y-%m-%d") if len(mon_full) else "–")
    )
    reconcile_txt = (
        f"Dữ liệu đã chấm đến `{cutoff_txt}` ({n_scored} ngày monitoring / {n_forecasts} ngày dự báo)."
        if n_forecasts is not None and n_scored is not None
        else f"Dữ liệu đã chấm đến `{cutoff_txt}`."
    )
    st.caption(
        f"{reconcile_txt} Pinball loss dưới đây là **raw pinball** (trước hiệu chỉnh CQR); "
        "coverage hiển thị cả **calibrated (CQR)** và **raw**."
    )

    # 1. MLOps KPIs
    k1, k2, k3, k4 = st.columns(4)
    cur = (
        mon_full.dropna(subset=["rolling_score"]).tail(1)
        if len(mon_full) and "rolling_score" in mon_full.columns
        else pd.DataFrame()
    )
    ref = state.get("reference_score")
    if len(cur):
        v = float(cur["rolling_score"].iloc[0])
        k1.metric(
            "Raw Pinball loss (28 ngày)",
            f"{v:{fmt}}",
            f"{v - ref:+{fmt}} vs validation ({ref:{fmt}})" if ref else None,
            delta_color="inverse",
        )
    else:
        k1.metric("Raw Pinball loss (28 ngày)", "—", "Đang chờ đủ 28 ngày")

    if len(cur):
        raw_cov = float(cur["rolling_coverage"].iloc[0])
        served = cur.get("served_rolling_coverage")
        if calibrated and served is not None and pd.notna(served.iloc[0]):
            scov = float(served.iloc[0])
            k2.metric(
                "Coverage CQR vs Raw (28n)",
                f"{scov:.0%}",
                f"Raw: {raw_cov:.0%} · Nới: {scov - raw_cov:+.0%}",
                delta_color="off",
                help=f"Mục tiêu danh nghĩa: {nominal:.0%}. CQR điều chỉnh khoảng dựa trên sai số thực tế gần đây.",
            )
        else:
            ref_cov = state.get("reference_coverage")
            k2.metric(
                "Coverage thực tế (raw)",
                f"{raw_cov:.0%}",
                f"{raw_cov - ref_cov:+.0%} vs val" if ref_cov is not None else None,
            )
    else:
        k2.metric("Coverage (28 ngày)", "—", f"Mục tiêu {nominal:.0%}")

    if summary["n_days"] > 0:
        th_txt = f"Ngưỡng kích hoạt k = {upper_th}" if upper_th is not None else "Chưa đặt ngưỡng k"
        k3.metric(
            f"Upper misses ({summary['n_days']} ngày)",
            f"{summary['upper_misses']} ngày",
            f"{th_txt} · Raw: {summary['raw_upper_misses']}",
            delta_color="inverse"
            if upper_th is not None and summary["upper_misses"] >= upper_th
            else "off",
        )
    else:
        k3.metric("Upper misses (28 ngày)", "—", "Chưa có dữ liệu")

    active_n = len(state.get("active_alerts") or [])
    k4.metric(
        "Cảnh báo (tổng lịch sử)",
        len(alerts),
        f"{active_n} đang kích hoạt" if active_n else "Không có alert đang mở",
        delta_color="inverse" if active_n else "off",
    )

    # 2. Equal-height Champion vs Shadow Challenger cards
    _render_model_cards(
        state,
        latest,
        unit,
        env=env,
        events=events,
        chall_forecasts=shadow_challenger,
    )

    # 3. Shadow Duel Section (only when a challenger is running shadow)
    if state.get("challenger"):
        st.subheader(
            f"Shadow Duel — Champion `v{state.get('champion')}` vs Challenger `v{state.get('challenger')}`"
        )
        s_start = state.get("shadow_start") or latest["target_date"]
        try:
            if shadow_champion is not None and shadow_challenger is not None:
                champ_fc, chall_fc = shadow_champion, shadow_challenger
            else:
                champ_fc = get(
                    "/forecasts",
                    env=env,
                    start=s_start,
                    end=latest["target_date"],
                    role="champion",
                )
                chall_fc = get(
                    "/forecasts",
                    env=env,
                    start=s_start,
                    end=latest["target_date"],
                    role="challenger",
                )
            duel = build_shadow_duel_df(champ_fc, chall_fc, mon_full)
            if len(duel):
                st.caption(
                    f"Cửa sổ shadow từ `{s_start}` đến `{latest['target_date']}` "
                    f"({len(state.get('shadow_scores') or [])} / {state.get('shadow_days') or 14} ngày có nhãn thực tế). "
                    "Đường xanh = Champion · nét đứt tím = Shadow Challenger · chấm cam = Thực tế."
                )
                st.altair_chart(shadow_duel_chart(duel, c, unit), width="stretch")
                scores = state.get("shadow_scores") or []
                if scores:
                    with st.expander(f"Chi tiết điểm Pinball từng cặp ngày ({len(scores)} ngày đã chấm)"):
                        s_df = pd.DataFrame(
                            [
                                {
                                    "Ngày shadow": i + 1,
                                    "Champion (raw)": round(float(pair[0]), 3),
                                    "Challenger (raw)": round(float(pair[1]), 3),
                                    "Chênh lệch (Chall − Champ)": round(
                                        float(pair[1]) - float(pair[0]), 3
                                    ),
                                    "Bên thắng": "Challenger"
                                    if float(pair[1]) < float(pair[0])
                                    else ("Champion" if float(pair[0]) < float(pair[1]) else "Hòa"),
                                }
                                for i, pair in enumerate(scores)
                            ]
                        )
                        st.dataframe(s_df, hide_index=True, width="stretch")
            else:
                st.caption("Chưa có dự báo shadow trùng khớp để hiển thị biểu đồ đối đầu.")
        except httpx.HTTPError as exc:
            st.warning(f"Không tải được dữ liệu Shadow Duel: {exc}")

    # Promotions markers for longitudinal diagnostic charts
    promotions_df = None
    if len(events):
        prom = events[events["event"] == "promote"].copy()
        if len(prom):
            prom["date"] = pd.to_datetime(prom["date"])
            prom["tag"] = prom["model_version"].map(lambda v: f"Promote v{v}")
            promotions_df = prom[["date", "tag"]]

    # 4. Rolling Raw Pinball Loss
    if len(mon_win) and mon_win["rolling_score"].notna().any():
        st.subheader("Raw Pinball loss trung bình cuộn 28 ngày (kèm mốc Promote)")
        ratio = (state.get("rule_thresholds") or {}).get("score_ratio_warning", 1.5)
        st.altair_chart(
            rolling_score(
                mon_win,
                state.get("reference_score"),
                round(ratio, 2),
                c,
                f"Raw Pinball loss ({unit})",
                fmt,
                promotions=promotions_df,
            ),
            width="stretch",
        )
    else:
        st.info("Chưa đủ 28 ngày dữ liệu để vẽ biểu đồ Raw Pinball loss cuộn.")

    # 5. Coverage CQR vs Raw + Rolling Upper Misses vs Adaptive k
    diag_l, diag_r = st.columns(2)
    with diag_l:
        st.subheader("Coverage 28 ngày: CQR vs Raw model")
        has_cov = len(mon_win) and (
            mon_win["rolling_coverage"].notna().any()
            or (
                "served_rolling_coverage" in mon_win.columns
                and mon_win["served_rolling_coverage"].notna().any()
            )
        )
        if has_cov:
            st.caption(
                "Đường xanh liền = khoảng phục vụ sau hiệu chỉnh CQR · nét đứt xám = khoảng gốc của model."
            )
            st.altair_chart(
                coverage_comparison_chart(mon_win, nominal, c, promotions=promotions_df),
                width="stretch",
            )
        else:
            st.caption("Chưa đủ 28 ngày dữ liệu để vẽ Coverage.")

    with diag_r:
        st.subheader("Số ngày vượt Q90 (cuộn 28 ngày)")
        if len(mon_full.dropna(subset=["actual"])) >= 28:
            th_desc = (
                f"Ngưỡng kích hoạt Adaptive = {upper_th} ngày / 28 ngày"
                if upper_th is not None
                else "Chưa cấu hình ngưỡng kích hoạt k"
            )
            st.caption(f"{th_desc} · Kỳ vọng chuẩn ở phân vị 90% là ~2,8 ngày.")
            # Compute rolling on full history first so left edge of window stays accurate
            miss_df = upper_misses_chart(
                mon_full, upper_th, c, window_days=28, promotions=promotions_df
            )
            if len(mon_win) and len(mon_win) < len(mon_full):
                dmin = pd.to_datetime(mon_win["date"].min())
                mon_ctx = mon_full[
                    pd.to_datetime(mon_full["date"]) >= dmin - pd.Timedelta(days=27)
                ]
                miss_df = upper_misses_chart(
                    mon_ctx, upper_th, c, window_days=28, promotions=promotions_df
                )
            st.altair_chart(miss_df, width="stretch")
        else:
            st.caption("Chưa đủ 28 ngày dữ liệu để tính bộ đếm vượt Q90.")

    # 6. Full-width stacked Audit Tables (no cramped 50/50 split)
    st.subheader("Lịch sử quyết định Model Lifecycle")
    if len(events):
        st.dataframe(
            build_lifecycle_table(events),
            hide_index=True,
            width="stretch",
        )
    else:
        st.caption("Chưa có sự kiện vòng đời mô hình.")

    st.subheader("Lịch sử cảnh báo giám sát")
    if len(alerts):
        a = alerts.assign(
            Mức=alerts["level"].map(LEVEL).fillna(alerts["level"]),
            Quy_tắc=alerts["rule"].map(RULE).fillna(alerts["rule"]),
            Giá_trị=alerts["value"].map(lambda x: f"{float(x):.3g}" if pd.notna(x) else "—"),
            Ngưỡng=alerts["threshold"].map(lambda x: f"{float(x):.3g}" if pd.notna(x) else "—"),
            Diễn_giải=alerts["detail"] if "detail" in alerts.columns else "",
        )
        st.dataframe(
            a[["date", "Mức", "Quy_tắc", "Giá_trị", "Ngưỡng", "Diễn_giải"]].rename(
                columns={
                    "date": "Ngày",
                    "Mức": "Mức độ",
                    "Quy_tắc": "Quy tắc",
                    "Giá_trị": "Giá trị",
                    "Diễn_giải": "Diễn giải",
                }
            ),
            hide_index=True,
            width="stretch",
        )
    else:
        st.caption("Chưa có cảnh báo nào được ghi nhận.")

    if len(mon_full):
        with st.expander("Dữ liệu giám sát chi tiết (Raw SQLite)"):
            raw_desc = mon_full.sort_values("date", ascending=False)
            st.download_button(
                "⬇ Tải toàn bộ monitoring CSV",
                data=raw_desc.to_csv(index=False).encode("utf-8"),
                file_name=f"bloodcast_monitoring_{env}.csv",
                mime="text/csv",
            )
            st.dataframe(raw_desc, hide_index=True, width="stretch")


def _render_dashboard_body(env: str, window_days: int, snap: dict[str, Any]) -> None:
    state = snap.get("state") or {}
    latest = snap.get("latest")
    if not latest:
        st.info("Chưa có dự báo nào trong cơ sở dữ liệu.")
        return
    mon_full = pd.DataFrame(snap.get("monitoring") or [])
    alerts = pd.DataFrame(snap.get("alerts") or [])
    events = pd.DataFrame(snap.get("events") or [])
    shadow_champ = snap.get("shadow_champion") or []
    shadow_chall = snap.get("shadow_challenger") or []
    last_scored_date = snap.get("last_scored_date")
    n_forecasts = snap.get("n_forecasts")
    n_scored = snap.get("n_scored")

    if len(mon_full):
        mon_full["date"] = pd.to_datetime(mon_full["date"])
        mon_full = mon_full.sort_values("date").reset_index(drop=True)
        mon_win = mon_full.tail(window_days).reset_index(drop=True)
    else:
        mon_win = mon_full

    c = PALETTE[_mode()]
    target = state.get("target_series")
    show = state.get("display") or {}
    unit = show.get("unit") or state.get("score_unit", "đơn vị")
    champ_info = describe_model_spec(
        state.get("champion_spec"), state.get("available_features")
    )
    status_kind, status_msg = describe_run_status(state)

    env_badge = (
        "🟢 HISTORICAL REPLAY SNAPSHOT · CHỈ ĐỌC"
        if env == "prod" and status_kind != "live"
        else ("🟢 PRODUCTION · CHỈ ĐỌC" if env == "prod" else "🧪 DEV · LIVE MLFLOW LAB")
    )
    shadow_tag = (
        f" · Challenger `v{state['challenger']}` đang shadow"
        if state.get("challenger")
        else ""
    )
    st.caption(
        f"{env_badge}  |  {status_msg}  |  Champion `v{state.get('champion')}` (`{champ_info['kind']}`){shadow_tag}"
    )
    st.title(f"Dự báo nhu cầu {show.get('series_label') or target or 'máu'}")
    if show.get("data_source"):
        st.caption(show["data_source"])

    if env == "dev":
        if st.session_state.get("demo_error"):
            st.error(st.session_state.pop("demo_error"))
        if st.session_state.get("demo_notice"):
            st.success(st.session_state["demo_notice"])

    # True native 2-tab layout (0 ms client-side switch, zero rerun)
    tab_daily, tab_ops = st.tabs([TAB_DAILY, TAB_OPS])
    with tab_daily:
        _render_planning_view(
            env,
            state,
            latest,
            mon_full,
            alerts,
            window_days,
            c,
            unit,
            last_scored_date=last_scored_date,
            n_forecasts=n_forecasts,
            n_scored=n_scored,
        )
    with tab_ops:
        _render_mlops_view(
            env,
            state,
            latest,
            mon_full,
            mon_win,
            alerts,
            events,
            c,
            unit,
            shadow_champion=shadow_champ,
            shadow_challenger=shadow_chall,
            last_scored_date=last_scored_date,
            n_forecasts=n_forecasts,
            n_scored=n_scored,
        )


def _render_live(env: str, window_days: int) -> None:
    # Only this small fragment runs on a timer. Keep charts and widgets mounted
    # until the snapshot changes or the date rolls over (freshness warning).
    displayed = None

    @st.fragment(run_every=REFRESH)
    def poll() -> None:
        nonlocal displayed
        try:
            snap = get("/snapshot", env=env, days=366, timeout=10.0)
        except httpx.HTTPError as exc:
            st.warning(f"Mất kết nối API. Dữ liệu có thể đã cũ. Đang thử lại. ({exc})")
            snap = None
        current = (pd.Timestamp.today().date(), snap)
        if displayed is not None and displayed != current:
            st.rerun()
        displayed = current

    poll()
    if displayed is not None and displayed[1] is not None:
        _render_dashboard_body(env, window_days, displayed[1])


def page() -> None:
    try:
        info = _fetch_envs()
    except httpx.HTTPError:
        info = {}
    has_dev = any(e["id"] == "dev" for e in info.get("environments", []))
    mode = "live"
    with st.sidebar:
        st.header("Theo dõi vận hành")
        if has_dev:
            labels = {
                "live": "Theo dõi trực tiếp",
                "replay": "Demo · Phát lại theo ngày",
                "lab": "Dev · MLflow Lab",
            }
            mode = st.radio("Chế độ", list(labels), format_func=labels.get)
        if mode != "replay":
            st.caption(f"Tự kiểm tra dữ liệu mỗi {REFRESH}.")
            window_days = st.select_slider(
                "Cửa sổ biểu đồ MLOps",
                options=[30, 60, 120, 180, 365],
                value=120 if mode == "lab" else 365,
                format_func=lambda d: f"{d} ngày gần nhất",
            )

    if mode == "replay":
        from bloodcast.replay_player import show_replay

        show_replay(get, dark=_mode() == "dark")
    else:
        if mode == "lab":
            _render_lab_controls(bool(info.get("demo_controls")))
        _render_live("dev" if mode == "lab" else "prod", window_days)

    st.sidebar.divider()
    st.sidebar.caption(
        "[MLflow](http://127.0.0.1:5000) · [Prefect](http://127.0.0.1:4200) · "
        "[Grafana](http://127.0.0.1:3300) · [API Docs](http://127.0.0.1:8000/docs)"
    )


if __name__ == "__main__":
    st.set_page_config(page_title="Dự báo nhu cầu máu", page_icon="🩸", layout="wide")
    page()
