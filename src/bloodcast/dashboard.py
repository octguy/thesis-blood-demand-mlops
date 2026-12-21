"""Dashboard cho ngân hàng máu (Streamlit). CHỈ đọc API, không đọc kho vận hành hay chạy model.

Thiết kế tách hai góc nhìn rõ rệt theo `thesis-decisions.md` §2:
- 🏥 Kế hoạch hằng ngày (Nhân viên ngân hàng máu): dự báo nhu cầu (Q10/Q50/Q90),
  độ tin cậy quan sát trong 28 ngày gần nhất bằng đơn vị thật, đối chiếu 14 ngày.
  (Đây là dự báo nhu cầu, không phải số lượng cần đặt hàng.)
- ⚙️ Giám sát & Vòng đời MLOps (Kỹ sư MLOps / giảng viên): Champion vs Shadow Challenger,
  Shadow Duel chart, Raw Pinball loss, Calibrated CQR vs Raw Coverage, Upper-Miss trigger
  và bảng quyết định Model Lifecycle / cảnh báo đầy đủ.

Mặc định theo dõi ảnh chụp mới nhất của API. Khi có Dev, tách bản ghi chỉ đọc
trong trình duyệt khỏi các thao tác có quyền thay đổi trạng thái Dev.
"""

from __future__ import annotations

import json
import os
from typing import Any

import altair as alt
import httpx
import pandas as pd
import streamlit as st

from bloodcast.operator_view import (
    comparison, feature_label, incident_rows, model_links, next_gate, policy_label, reading,
)

API = os.environ.get("BLOODCAST_API_URL", "http://127.0.0.1:8000")
REFRESH = os.environ.get("DASHBOARD_REFRESH", "10s")

TAB_DAILY = "Dự báo ngày"
TAB_OPS = "Giám sát mô hình"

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
    "coverage_too_low": "Độ phủ gốc thấp",
    "upper_misses": "Vượt cận trên đã hiệu chỉnh",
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
            "Bản ghi lịch sử đã kết thúc",
        )
    # A live run can retain the simulation cutoff from its bootstrap config.
    if run_mode == "demo" or (run_mode != "live" and ops_end):
        return ("running_demo", "Bản ghi lịch sử")
    return ("live", f"Cập nhật {last_run or '–'}")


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
    th = (state.get("policy") or {}).get("upper_misses") or (state.get("rule_thresholds") or {}).get("upper_misses")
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
            "title": "Chưa đủ dữ liệu",
            "message": f"Đã đối chiếu {n}/7 ngày",
        }

    active_alerts = {
        (str(item[0]), str(item[1]))
        for item in (state.get("active_alerts") or [])
        if isinstance(item, (list, tuple)) and len(item) >= 2
    }
    misses = int(summary.get("upper_misses") or 0)
    cov = summary.get("served_coverage")
    k_crit = upper_miss_threshold if upper_miss_threshold is not None else 6
    k_warn = max(4, k_crit - 2)

    is_critical = (
        misses >= k_crit
        or (cov is not None and cov < 0.65)
        or ("error_too_high", "CRITICAL") in active_alerts
    )
    if is_critical:
        level, title = "critical", "Độ tin cậy thấp"
    elif misses >= k_warn or (cov is not None and cov < 0.72) or active_alerts:
        level, title = "warning", "Cần theo dõi"
    else:
        level, title = "ok", "Độ tin cậy ổn định"

    coverage = f"{cov:.0%} ({round(cov * n)}/{n} ngày)" if cov is not None else "—"
    target = summary.get("nominal_coverage", 0.8)
    return {
        "level": level,
        "title": title,
        "message": f"Mục tiêu {target:.0%} · Thực tế {coverage} · Vượt cận trên {misses}/{n} ngày",
    }


def _display_interval(actual: float, lo: float, hi: float, unit: str) -> tuple[str, str, str]:
    """Keep the full-precision verdict visible even for a miss smaller than 0.05."""
    digits = 1
    if pd.isna(actual):
        status = "Chưa có thực tế"
    elif actual > hi or actual < lo:
        upper = actual > hi
        bound = hi if upper else lo
        while digits < 16 and round(actual, digits) == round(bound, digits):
            digits += 1
        gap = abs(round(actual, digits) - round(bound, digits))
        label = "🔴 Vượt cận trên (+" if upper else "🔵 Dưới cận dưới (−"
        status = f"{label}{gap:.{digits}f} {unit})"
    else:
        status = "✅ Trong khoảng"
    return f"{lo:.{digits}f}", f"{hi:.{digits}f}", status


def build_operational_ledger(
    mon: pd.DataFrame, days: int = 14, *, upper_only: bool = False
) -> pd.DataFrame:
    """Filter after selecting the most recent scored days, as in the warning."""
    cols = [
        "Ngày",
        "Thực tế",
        "Dự báo",
        "Khoảng dự báo",
        "Thực tế − dự báo",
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
        if upper_only and actual <= hi:
            continue
        lo_text, hi_text, status = _display_interval(actual, lo, hi, "đv")
        diff = actual - round(fc, 1)
        rows.append(
            {
                "Ngày": f"{_VN_WEEKDAYS_SHORT[int(dt.day_of_week)]} · {dt.strftime('%d/%m/%Y')}",
                "Thực tế": actual,
                "Dự báo": round(fc, 1),
                "Khoảng dự báo": f"{lo_text}–{hi_text}",
                "Thực tế − dự báo": f"{diff:+.1f}",
                "Đánh giá": status,
            }
        )
    return pd.DataFrame(rows, columns=cols)


def build_lifecycle_table(events: pd.DataFrame, state: dict | None = None) -> pd.DataFrame:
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

        ver = str(r.get("model_version") or "—")
        ver_fmt = f"v{ver}" if ver.isdigit() else ver
        if ev_code == "gate_fail":
            ver_fmt = "Chưa đăng ký"
        elif ev_code == "gate_pass":
            ver_fmt = "Ứng viên"
        if ev_code == "promote" and data.get("replaced"):
            ver_fmt = f"{ver_fmt} (thay v{data['replaced']})"

        rows.append(
            {
                "Ngày": str(r.get("date") or ""),
                "Quyết định": EVENT.get(ev_code, ev_code),
                "Version": ver_fmt,
                "Họ model": model_kind,
                "Nguồn kích hoạt": reason_txt,
                "So sánh Pinball": comparison(data),
            }
        )
        if state and ver.isdigit():
            rows[-1]["MLflow"] = model_links(state, ver).get("run")
    return pd.DataFrame(rows, columns=cols + (["MLflow"] if state else []))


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
    token = st.session_state.get("presenter")
    if not token:
        raise RuntimeError("Cần quyền điều khiển Dev.")
    r = _http_client().post(
        path, json=payload or {}, timeout=timeout,
        headers={"Authorization": f"Bearer {token}"},
    )
    if r.status_code == 403:
        st.session_state.pop("presenter", None)
        raise RuntimeError("Phiên điều khiển hết hiệu lực.")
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


def _fetch_presets(token: str) -> list[dict[str, Any]]:
    # Authorization belongs to this session, never the shared HTTP client or cache.
    response = _http_client().get(
        "/demo/presets", headers={"Authorization": f"Bearer {token}"}, timeout=30
    )
    response.raise_for_status()
    return response.json()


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

    df[["lo_text", "hi_text", "status_txt"]] = [
        _display_interval(a, lo, hi, unit)
        for a, lo, hi in zip(df["actual_f"], eff_lo, eff_hi)
    ]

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
        {"forecast": "Dự báo", "actual": "Thực tế"}
    )
    color = alt.Color(
        "Chuỗi:N",
        scale=alt.Scale(
            domain=["Dự báo", "Thực tế"], range=[c["forecast"], c["actual"]]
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
                    alt.Tooltip("actual_f:Q", title="Thực tế"),
                    alt.Tooltip("hi_text:N", title="Cận trên"),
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
                    alt.Tooltip("actual_f:Q", title="Thực tế"),
                    alt.Tooltip("lo_text:N", title="Cận dưới"),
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
                alt.Tooltip("actual_f:Q", title="Thực tế"),
                alt.Tooltip("forecast:Q", title="Dự báo", format=".1f"),
                alt.Tooltip("lo_text:N", title="Cận dưới"),
                alt.Tooltip("hi_text:N", title="Cận trên"),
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
                    alt.Tooltip("forecast:Q", title="Dự báo", format=".1f"),
                    alt.Tooltip("lower:Q", title="Cận dưới", format=".1f"),
                    alt.Tooltip("upper:Q", title="Cận trên", format=".1f"),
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


def _render_features(state: dict, version, spec: dict | None) -> None:
    run = (state.get("runs") or {}).get(str(version), {})
    info = describe_model_spec(spec, state.get("available_features"))
    links = model_links(state, version)
    if links:
        names = {"model": f"MLflow · v{version}", "run": "Lần huấn luyện", "runs": "So sánh"}
        st.markdown(" · ".join(f"[{names[key]}]({url})" for key, url in links.items()))
    label = feature_label(run, info["n_features"] if info["columns"] else None)
    if label and info["columns"]:
        with st.expander(label):
            st.caption("Các cột đầu vào · số biến chia nhánh tính chung cho các cây.")
            st.markdown(", ".join(f"`{col}`" for col in info["columns"]))
    elif label:
        st.caption(label)


def _render_model_cards(
    state: dict,
    latest: dict,
    unit: str,
    env: str = "prod",
    events: pd.DataFrame | None = None,
    chall_forecasts: list[dict] | None = None,
) -> None:
    champion, challenger = state.get("champion"), state.get("challenger")
    spec = state.get("champion_spec") or {}
    policy = state.get("policy") or {}
    left, right = st.columns(2)
    with left, st.container(border=True, height="stretch"):
        st.markdown(f"#### Đang phục vụ · Champion v{champion}")
        st.caption(
            f"{spec.get('kind') or '—'} · Huấn luyện với dữ liệu trước "
            f"{state.get('champion_trained_until') or '—'}"
        )
        if latest.get("served_upper") is not None:
            shift = float(latest["served_upper"]) - float(latest["upper"])
            st.caption(f"Hiệu chỉnh cận trên CQR {shift:+.1f} {unit}")
        _render_features(state, champion, spec)

    with right, st.container(border=True, height="stretch"):
        if challenger:
            scores = state.get("shadow_scores") or []
            req = int(state.get("shadow_days") or 14)
            remaining = max(0, req - len(scores))
            st.markdown(f"#### Shadow v{challenger} · {len(scores)}/{req} ngày")
            st.caption(
                f"{(state.get('challenger_spec') or {}).get('kind', '—')} · "
                f"Từ {state.get('shadow_start') or '—'} · Chờ thêm {remaining} ngày có thực tế"
            )
            st.progress(min(1.0, len(scores) / max(1, req)))
            if scores:
                old, new = (sum(col) / len(scores) for col in zip(*scores))
                st.markdown(f"Pinball · v{challenger} **{new:.3f}** vs v{champion} **{old:.3f}**")
            if chall_forecasts:
                last = chall_forecasts[-1]
                st.caption(
                    f"Dự báo gốc {last['target_date']} · {last['forecast']:.1f} "
                    f"[{last['lower']:.1f}–{last['upper']:.1f}] {unit}"
                )
            _render_features(state, challenger, state.get("challenger_spec"))
        else:
            decisions = events[events["event"] != "train"] if events is not None and len(events) else None
            if decisions is None or decisions.empty:
                st.markdown("#### Chưa có quyết định")
            else:
                last = decisions.iloc[-1]
                detail = _parse_details(last["details"])
                ev, version = last["event"], last["model_version"]
                label = {
                    "gate_fail": f"Giữ v{champion} · Gate không đạt",
                    "reject": f"Giữ v{champion} · Loại v{version} sau shadow",
                    "promote": f"Đưa v{version} vào phục vụ",
                }.get(ev, EVENT.get(ev, ev))
                st.markdown(f"#### {label}")
                st.caption(f"{last['date']} · {_humanize_reason(detail)}")
                if comparison(detail) != "—":
                    st.write(f"Ứng viên vs champion · {comparison(detail)}")
                if ev == "gate_fail":
                    threshold = policy.get("gate", {}).get("tolerance")
                    limit = f"Giới hạn +{threshold:.1%} · " if threshold is not None else ""
                    st.caption(f"{limit}Dừng trước đăng ký · Không có lần huấn luyện mới")
                st.markdown("[Lịch sử quyết định](#quyet-dinh)")
            st.caption("Không có shadow đang chạy.")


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
    with st.container(gap="small"):
        if not demo_controls:
            st.caption("Dev · Chỉ đọc")
            return

        if not st.session_state.get("presenter"):
            st.caption("Dev · Chỉ đọc")
            with st.form("presenter_login", clear_on_submit=True):
                token = st.text_input("Khóa điều khiển", type="password")
                if st.form_submit_button("Mở điều khiển"):
                    if not token or not token.isascii() or not token.isprintable():
                        st.error("Khóa không hợp lệ.")
                        return
                    try:
                        _fetch_presets(token)
                    except httpx.HTTPStatusError as exc:
                        st.error("Khóa không hợp lệ." if exc.response.status_code == 403 else "Dev chưa sẵn sàng.")
                    except httpx.HTTPError:
                        st.error("Mất kết nối API.")
                    else:
                        st.session_state["presenter"] = token
                        st.rerun()
            return

        if st.button("Khóa điều khiển"):
            st.session_state.pop("presenter", None)
            st.rerun()
        try:
            presets = _fetch_presets(st.session_state["presenter"])
            state = get("/state", env="dev")
        except httpx.HTTPError:
            st.session_state.pop("presenter", None)
            st.error("Không xác nhận được quyền điều khiển.")
            return
        st.caption("Thao tác thay đổi dữ liệu Dev")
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
        st.markdown("**Thử nghiệm Challenger**")
        if state.get("challenger"):
            remaining = max(0, state["shadow_days"] - len(state.get("shadow_scores") or []))
            st.caption(f"v{state['challenger']} đang chạy shadow · Chờ thêm {remaining} ngày có thực tế")
            st.button("Đề xuất ứng viên", disabled=True, width="stretch")
            return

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
                f"{len(chosen['columns'])} biến đầu vào"
            )
            if chosen["columns"]:
                with st.expander("Xem biến đầu vào"):
                    st.write(", ".join(chosen["columns"]))
            if st.button(
                "Chạy gate và mở shadow",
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
    c: dict,
    unit: str,
    last_scored_date: str | None = None,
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

    # Target-date demand forecast.
    cutoff = pd.Timestamp(data_cutoff).strftime("%d/%m/%Y") if data_cutoff else "—"
    with st.container(border=True):
        st.subheader(
            f"{summary['target_weekday']}, {dt_txt}",
            help="Dự báo nhu cầu, không phải số lượng cần đặt hàng.",
        )
        st.caption(f"Thực tế đến {cutoff} · Độ phủ mục tiêu {summary['nominal_coverage']:.0%}")
        lo, mid, hi = (round(summary[key], 1) for key in ("served_lower", "forecast", "served_upper"))
        estimate, interval = st.columns(2)
        delta_q50 = None
        if summary["mean_7d"] is not None:
            mean = round(summary["mean_7d"], 1)
            delta_q50 = f"{mid - mean:+.1f} so với TB {min(7, summary['n_days'])} ngày ({mean:.1f} {unit})"
        estimate.metric("Dự báo trung vị", f"{mid:.1f} {unit}", delta_q50, delta_color="off")
        interval.metric("Khoảng dự báo", f"{lo:.1f}–{hi:.1f} {unit}")

        cap_parts = []
        if summary["same_dow_mean"] is not None and summary["same_dow_count"] > 0:
            cap_parts.append(
                f"TB {summary['same_dow_count']} {summary['target_weekday']} gần nhất: "
                f"**{summary['same_dow_mean']:.0f} {unit}**"
            )
        cap_parts.append(f"Độ rộng **{hi - lo:.1f} {unit}**")
        st.caption(" · ".join(cap_parts))

        with st.expander("Đối chiếu số liệu với tồn kho hiện có (tham khảo)"):
            stock = st.number_input(
                f"Tồn kho khả dụng ({unit})",
                min_value=0.0,
                value=None,
                placeholder="Nhập tồn kho thực tế",
                step=1.0,
                format="%.1f",
                key=f"stock_input_{env}_{dt_txt}",
            )
            if stock is not None:
                for label, value in (("cận dưới", lo), ("trung vị", mid), ("cận trên", hi)):
                    st.write(f"Tồn kho − {label}  **{round(stock, 1) - value:+.1f} {unit}**")
            st.caption("Chênh lệch tham khảo · Chưa tính hạn dùng và lịch cung ứng.")

    # Check the last scored dates after showing the forecast.
    msg = f"**{trust['title']}** · {trust['message']}"
    if trust["level"] == "critical":
        st.error(msg)
    elif trust["level"] == "warning":
        st.warning(msg)
    elif trust["level"] == "ok":
        st.success(msg)
    else:
        st.info(msg)

    if trust["level"] in {"warning", "critical"}:
        st.caption("Đối chiếu sổ xuất và trao đổi với phụ trách ca.")
        if summary["upper_misses"]:
            with st.expander("Xem các ngày vượt cận trên"):
                if is_replay:
                    st.caption("Đối chiếu cùng phụ trách ca · Chỉ tham khảo nhu cầu")
                misses = build_operational_ledger(mon_full, days=28, upper_only=True)
                st.dataframe(misses, hide_index=True, width="stretch")

    # 3. 28-day Observed Forecast Reliability (plain real units)
    st.markdown("#### Đối chiếu gần đây")
    if summary["n_days"] > 0:
        r1, r2, r3, r4 = st.columns(4)
        n = summary["n_days"]
        r1.metric(
            f"Sai số tuyệt đối TB ({n} ngày)",
            f"{summary['mae']:.1f} {unit}",
            f"Trung vị sai số: {summary['median_ae']:.1f} {unit}",
            delta_color="off",
        )
        r2.metric(
            "Vượt cận trên",
            f"{summary['upper_misses']} / {n} ngày",
            f"Vượt cao nhất +{summary['max_shortfall']:.1f} {unit}"
            if summary["upper_misses"] > 0
            else "Không có ngày vượt",
            delta_color="inverse" if summary["upper_misses"] > 3 else "off",
        )
        r3.metric(
            "Dưới cận dưới",
            f"{summary['lower_misses']} / {n} ngày",
            f"Mức dự kiến {(1 - summary['nominal_coverage']) / 2:.0%}",
            delta_color="off",
        )
        cov = summary["served_coverage"]
        nom = summary["nominal_coverage"]
        r4.metric(
            "Trong khoảng dự báo",
            f"{cov:.0%}",
            f"{(cov - nom) * 100:+.0f} điểm % so với mục tiêu {nom:.0%}",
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
            "Chấm **đỏ** = ngày thực tế vượt cận trên · "
            "Chấm **xám** = dưới cận dưới · Thanh dọc xanh ở mép phải = "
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
    policy = state.get("policy") or {}
    incidents = state.get("incidents") or []
    active = state.get("active_alerts") or []
    total = len(incidents) if "incidents" in state else len(active)
    critical = (sum(i["level"] == "CRITICAL" for i in incidents)
                if "incidents" in state else sum(i[1] == "CRITICAL" for i in active))
    status = describe_run_status(state)[0]
    # 2. Equal-height Champion vs Shadow Challenger cards
    _render_model_cards(
        state,
        latest,
        unit,
        env=env,
        events=events,
        chall_forecasts=shadow_challenger,
    )

    if policy:
        st.caption(policy_label(policy, state.get("shadow_days")))
        if status != "completed":
            if state.get("challenger"):
                st.caption("Chờ chốt shadow trước khi xét ứng viên mới.")
            elif due := next_gate(policy, state.get("last_train"), state.get("last_run_day")):
                st.caption(due)

    if total:
        st.markdown(f"**Đang mở · {critical} nghiêm trọng · {total - critical} cảnh báo**")
        if incidents:
            st.dataframe(incident_rows(incidents, policy), hide_index=True, width="stretch")
        else:
            st.caption(" · ".join(f"{level} {RULE.get(rule, rule)}" for rule, level in active))
    else:
        st.caption("Không có cảnh báo đang mở.")
    next_check = "Đã kết thúc · Không còn bước tự động"
    if status != "completed":
        cadence = policy.get("psi_every_days")
        next_check = "Kiểm tra lại khi có số thực tế tiếp theo"
        if cadence:
            next_check += f" · PSI mỗi {cadence} ngày"
    count = f"{n_scored}/{n_forecasts} dự báo · " if n_scored is not None and n_forecasts is not None else ""
    st.caption(f"{count}Đã chấm đến {cutoff_txt} · {next_check}")
    if state.get("outcomes_pending") or state.get("retired_runs_pending"):
        st.warning("MLflow chưa cập nhật đủ chỉ số.")
    if state.get("aliases_pending"):
        st.warning("Chưa xác nhận đồng bộ alias MLflow. Phiên bản phục vụ lấy từ kho vận hành.")

    # Use the last scored window and the actual serving dates of the active version.
    recent = mon_full.tail(28)
    if len(recent):
        st.caption(
            f"{recent.iloc[0]['date']:%d/%m/%Y} – {recent.iloc[-1]['date']:%d/%m/%Y} "
            f"· {len(recent)} ngày · Pinball gốc càng thấp càng tốt"
        )
    k1, k2, k3, k4 = st.columns(4)
    ref = state.get("reference_score")
    score = recent["rolling_score"].iloc[-1] if len(recent) and "rolling_score" in recent else None
    if pd.notna(score):
        k1.metric(
            "Pinball gốc", f"{score:.2f}",
            f"{score - ref:+.2f} so với ban đầu ({ref:.2f})" if ref is not None else None,
            delta_color="inverse",
        )
    else:
        k1.metric("Pinball gốc", "—", "Chờ đủ 28 ngày", delta_color="off")
    raw, served = summary["raw_coverage"], summary["served_coverage"]
    if calibrated and raw is not None and served is not None:
        k2.metric("Độ phủ CQR", f"{served:.1%}", f"Gốc {raw:.1%} · {(served - raw) * 100:+.1f} điểm %", delta_color="off")
    else:
        k2.metric("Độ phủ gốc", f"{raw:.1%}" if raw is not None else "—", f"Mục tiêu {nominal:.0%}", delta_color="off")
    n = summary["n_days"]
    k3.metric(
        "Vượt cận trên", f"{summary['upper_misses']}/{n} ngày" if n else "—",
        f"Ngưỡng {upper_th} · Gốc {summary['raw_upper_misses']}" if upper_th is not None and n else None,
        delta_color="off",
    )
    served_rows = (mon_full[mon_full["model_version"].astype(str) == str(state.get("champion"))]
                   if len(mon_full) and "model_version" in mon_full else pd.DataFrame())
    if len(served_rows):
        coverage = served_rows["covered"]
        if "served_covered" in served_rows:
            coverage = served_rows["served_covered"].fillna(coverage)
        k4.metric(
            f"Độ phủ v{state['champion']} · {len(served_rows)} ngày",
            f"{coverage.mean():.1%}",
            f"{served_rows.iloc[0]['date']:%d/%m/%Y} – {served_rows.iloc[-1]['date']:%d/%m/%Y}",
            delta_color="off",
        )
    else:
        k4.metric("Độ phủ khi phục vụ", "—")

    # 3. Shadow Duel Section (only when a challenger is running shadow)
    if state.get("challenger"):
        st.subheader(
            f"So sánh song song · Champion v{state.get('champion')} và Challenger v{state.get('challenger')}"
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

    st.subheader("Lịch sử quyết định", anchor="quyet-dinh")
    if len(events):
        st.dataframe(
            build_lifecycle_table(events, state),
            column_config={"MLflow": st.column_config.LinkColumn(display_text="Mở run")},
            hide_index=True,
            width="stretch",
        )
    else:
        st.caption("Chưa có sự kiện vòng đời mô hình.")

    with st.expander("Biểu đồ hiệu năng"):
        selected_days = st.select_slider(
            "Cửa sổ phân tích",
            options=[30, 60, 120, 180, 365],
            value=120 if env == "dev" else 365,
            format_func=lambda days: f"{days} ngày",
            key=f"bc_history_{env}",
        )
        mon_win = mon_full.tail(selected_days)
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

    st.subheader("Lịch sử cảnh báo")
    if len(alerts):
        st.dataframe(
            [{"Ngày": a["date"], "Mức độ": LEVEL.get(a["level"], a["level"]),
              "Quy tắc": RULE.get(a["rule"], a["rule"]),
              "Khi phát cảnh báo": reading(a["rule"], a.get("value"), a.get("threshold"))}
             for a in alerts.to_dict("records")],
            hide_index=True, width="stretch",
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


def _render_dashboard_body(env: str, snap: dict[str, Any]) -> None:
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

    c = PALETTE[_mode()]
    target = state.get("target_series")
    show = state.get("display") or {}
    unit = show.get("unit") or state.get("score_unit", "đơn vị")
    _, status_msg = describe_run_status(state)
    st.session_state["mlflow_runs_url"] = model_links(state, state.get("champion")).get("runs", "")
    access = "Prod" if env == "prod" else "Dev"
    if env == "prod" or not st.session_state.get("presenter"):
        access += " · Chỉ đọc"
    title = "tiểu cầu" if target == "platelet_total" else show.get("series_label") or target or "máu"
    st.header(f"Dự báo nhu cầu {title}")
    data_source = show.get("data_source", "")
    source_label = "Zenodo 14651033" if "Zenodo" in data_source else data_source
    if target == "platelet_total":
        source_label = f"{source_label} · Tổng cấp cứu và thường" if source_label else "Tổng cấp cứu và thường"
    st.caption(" · ".join(part for part in (access, status_msg, source_label) if part))

    # True native 2-tab layout (0 ms client-side switch, zero rerun)
    tab_daily, tab_ops = st.tabs([TAB_DAILY, TAB_OPS])
    with tab_daily:
        _render_planning_view(
            env,
            state,
            latest,
            mon_full,
            alerts,
            c,
            unit,
            last_scored_date=last_scored_date,
        )
    with tab_ops:
        _render_mlops_view(
            env,
            state,
            latest,
            mon_full,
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


def _render_live(env: str) -> None:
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
        _render_dashboard_body(env, displayed[1])


def _time_panel(info: dict) -> tuple[str, str]:
    """Keep playback and Dev actions out of the production dashboard."""
    from bloodcast.replay_player import TIME_PANEL

    with st.container(key="bc_time", gap="small"):
        source = st.radio(
            "Môi trường", ["prod", "dev"], format_func=str.title, horizontal=True,
            label_visibility="collapsed", key="bc_env",
        )
        labels = {"live": "Mới nhất", "replay": "Phát lại"}
        mode = st.radio(
            "Thời gian", list(labels), format_func=labels.get, horizontal=True,
            label_visibility="collapsed", key="bc_view",
        )
        if mode == "replay":
            st.button("Tải lại", icon=":material/refresh:")
            st.html(f'<div id="bc-transport" data-source="{source}"></div>')
        elif source == "dev":
            if st.session_state.get("demo_error"):
                st.error(st.session_state.pop("demo_error"))
            elif st.session_state.get("demo_notice"):
                st.success(st.session_state.pop("demo_notice"))
            _render_lab_controls(bool(info.get("demo_controls")))
        else:
            st.caption("Bản ghi mới nhất · Chỉ đọc")
    st.html(
        f'<span id="bc-view-state" data-mode="{mode}" hidden></span>' + TIME_PANEL,
        unsafe_allow_javascript=True,
    )
    return source, mode


@st.cache_data(ttl=60, show_spinner=False)
def _experiment_overview() -> list[dict]:
    from bloodcast.tracking import experiment_overview

    uri = os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000").rstrip("/")
    root = os.getenv("BLOODCAST_MLFLOW_URL", "http://127.0.0.1:5000").rstrip("/")
    if not root.startswith(("https://", "http://")):
        return []
    with httpx.Client(timeout=5.0) as client:
        def post(path, payload):
            response = client.post(f"{uri}/api/2.0/mlflow/{path}", json=payload)
            response.raise_for_status()
            return response.json()

        return experiment_overview(post, root)


def _render_research_page():
    from pathlib import Path

    st.button("Về bảng vận hành", icon=":material/arrow_back:",
              on_click=lambda: st.query_params.pop("view", None))
    st.header("Kết quả nghiên cứu 2018")
    st.caption("Zenodo 14651033 · Nhu cầu tiểu cầu · 01/01–31/12/2018")
    reports = Path(__file__).resolve().parents[2] / "reports"
    # The image contains only the two public aggregate tables.
    if not reports.is_dir():
        reports = Path("reports")
    try:
        policy = pd.read_csv(reports / "zenodo_policy_comparison.csv")
        selection = pd.read_csv(reports / "zenodo_selection.csv")
    except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError):
        st.info("Chưa có bảng kết quả nghiên cứu trong bản cài đặt này.")
        return
    policy["policy"] = policy["policy"].replace({
        "fixed": "Fixed", "scheduled": "Schedule-only",
        "adaptive_4": "Adaptive 4", "adaptive_6": "Adaptive 6",
    })
    selection["Model"] = selection["Model"].replace({"GBDT reg V2": "HistGBDT"})
    pop, models, runs = st.tabs(["Chính sách", "Lựa chọn mô hình", "Thí nghiệm MLflow"])
    with pop:
        st.caption("365 ngày đã chấm · Pinball càng thấp càng tốt · Độ phủ khoảng phục vụ")
        st.dataframe(
            policy.assign(coverage=policy.coverage * 100)[
                ["policy", "served_pinball", "raw_pinball", "coverage", "upper_misses"]
            ],
            column_config={
                "policy": "Chính sách",
                "served_pinball": st.column_config.NumberColumn("Pinball đã hiệu chỉnh", format="%.3f"),
                "raw_pinball": st.column_config.NumberColumn("Pinball gốc", format="%.3f"),
                "coverage": st.column_config.NumberColumn("Độ phủ", format="%.1f%%"),
                "upper_misses": "Ngày vượt cận trên",
            },
            hide_index=True, width="stretch",
        )
        st.caption("16 bản ghi phiên bản · 13 mô hình khác nhau · 11 mô hình có sẵn ngày 01/12")
    with models:
        st.caption("7 họ mô hình và 2 baseline · Huấn luyện lại mỗi 30 ngày · Điểm trước hiệu chỉnh")
        st.caption("HistGBDT xuất hiện dưới tên GBDT reg V2 trong MLflow.")
        st.dataframe(
            selection[["Model", "Pinball", "MAE", "Coverage %"]],
            column_config={
                "Model": "Mô hình",
                "Pinball": st.column_config.NumberColumn("Pinball gốc", format="%.3f"),
                "MAE": st.column_config.NumberColumn("Sai số tuyệt đối TB", format="%.2f"),
                "Coverage %": st.column_config.NumberColumn("Độ phủ", format="%.1f%%"),
            },
            hide_index=True, width="stretch",
        )
    with runs:
        try:
            rows = _experiment_overview()
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            st.warning("Không tải được danh sách thí nghiệm MLflow.")
            return
        if not rows:
            st.info("Chưa có thí nghiệm Zenodo 2018.")
            return
        st.caption(f"{len(rows)} thí nghiệm · {sum(r['runs'] for r in rows):,} lần chạy hoàn tất")
        lines = ["| Thí nghiệm | Lần chạy | Có gói tái lập |", "|:---|---:|---:|"]
        for r in rows:
            lines.append(f"| [{r['label']}]({r['url']}) | {r['runs']:,} | {r['bundles']:,} |")
        st.markdown("\n".join(lines))
        st.caption("Trong Backtest, mở dòng pipeline để xem điểm theo chuỗi và mô hình.")


def page() -> None:
    if st.query_params.get("view") == "research":
        _render_research_page()
        return
    try:
        info = _fetch_envs()
    except httpx.HTTPError:
        info = {}
    source, mode = "prod", "live"
    if any(e["id"] == "dev" for e in info.get("environments", [])):
        source, mode = _time_panel(info)
        st.link_button("Kết quả nghiên cứu", "?view=research", icon=":material/science:")

    if source != "dev" or mode != "live" or not info.get("demo_controls"):
        for key in ("presenter", "demo_notice", "demo_error"):
            st.session_state.pop(key, None)
    # A failed or empty fetch must never leave links to the previous environment.
    st.session_state.pop("mlflow_runs_url", None)

    if mode == "replay":
        from bloodcast.replay_player import show_replay

        show_replay(get, source=source, dark=_mode() == "dark")
    else:
        _render_live(source)

    st.sidebar.divider()
    services = {
        "MLflow": st.session_state.get("mlflow_runs_url", os.getenv("BLOODCAST_MLFLOW_URL", "http://127.0.0.1:5000")),
        "Prefect": os.getenv("BLOODCAST_PREFECT_URL", "http://127.0.0.1:4200"),
        "Grafana": os.getenv("BLOODCAST_GRAFANA_URL", "http://127.0.0.1:3300"),
        "API Docs": os.getenv("BLOODCAST_DOCS_URL", "http://127.0.0.1:8000/docs"),
    }
    st.sidebar.caption(" · ".join(f"[{name}]({url})" for name, url in services.items() if url))


if __name__ == "__main__":
    st.set_page_config(
        page_title="Dự báo nhu cầu máu", page_icon="🩸",
        layout="wide", initial_sidebar_state="collapsed",
    )
    page()
