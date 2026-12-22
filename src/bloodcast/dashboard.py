"""Streamlit operations dashboard. Forecasts and alerts are read through the API."""

from __future__ import annotations

import os
from typing import Any

import altair as alt
import httpx
import pandas as pd
import streamlit as st

from bloodcast.operator_view import incident_rows, model_links, reading

API = os.environ.get("BLOODCAST_API_URL", "http://127.0.0.1:8000")
REFRESH = os.environ.get("DASHBOARD_REFRESH", "10s")

TAB_DAILY = "Dự báo ngày"
TAB_OPS = "Cảnh báo vận hành"

# Màu dự báo, thực tế và các quan sát nằm ngoài khoảng.
PALETTE = {
    "light": {
        "forecast": "#257de0",
        "actual": "#f47230",
        "stockout": "#dc2626",
        "overstock": "#64748b",
    },
    "dark": {
        "forecast": "#338ced",
        "actual": "#e76624",
        "stockout": "#f87171",
        "overstock": "#94a3b8",
    },
}

LEVEL = {"CRITICAL": "🔴 CRITICAL", "WARNING": "🟠 WARNING"}
RULE = {
    "error_too_high": "Pinball loss cao",
    "coverage_too_low": "Độ phủ gốc thấp",
    "upper_misses": "Vượt cận trên đã hiệu chỉnh",
    "demand_drift": "PSI drift nhu cầu",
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

def _vn_weekday(ts: pd.Timestamp) -> str:
    return _VN_WEEKDAYS[int(ts.day_of_week)]


def _effective_bounds(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Trả về (lower, upper) đã phục vụ cho người dùng: ưu tiên calibrated (`served_*`), fallback raw."""
    lo = df["lower"].astype(float)
    hi = df["upper"].astype(float)
    if "served_lower" in df.columns:
        lo = df["served_lower"].where(df["served_lower"].notna(), lo).astype(float)
    if "served_upper" in df.columns:
        hi = df["served_upper"].where(df["served_upper"].notna(), hi).astype(float)
    return lo, hi


def follows_calendar(state: dict) -> bool:
    """Whether forecast dates can be compared with today's date."""
    # A live run can retain the simulation cutoff from its bootstrap config.
    mode = state.get("run_mode")
    return mode == "live" or (mode is None and not state.get("ops_end"))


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
    message = f"Mục tiêu {target:.0%} · Thực tế {coverage} · Vượt cận trên {misses}/{n} ngày"
    if active_alerts:
        message += " · Cảnh báo đang mở: " + ", ".join(sorted(RULE.get(rule, rule) for rule, _ in active_alerts))
    return {
        "level": level,
        "title": title,
        "message": message,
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


@st.cache_resource
def _http_client() -> httpx.Client:
    return httpx.Client(base_url=API, timeout=10.0)


def get(path: str, timeout: float = 5.0, **params):
    clean = {k: v for k, v in params.items() if v is not None}
    r = _http_client().get(path, params=clean, timeout=timeout)
    r.raise_for_status()
    return r.json()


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
    data_cutoff = (
        last_scored_date
        or (
            mon_full["date"].max().strftime("%Y-%m-%d")
            if len(mon_full)
            else None
        )
    )
    dt_txt = summary["target_dt"].strftime("%d/%m/%Y")

    if follows_calendar(state):
        today = pd.Timestamp.today().normalize()
        if summary["target_dt"].normalize() < today:
            st.warning(
                f"**Dữ liệu dự báo chưa cập nhật đến hôm nay:** ngày mục tiêu gần nhất là "
                f"`{dt_txt}` (hôm nay `{today.strftime('%d/%m/%Y')}`). Kiểm tra lại scheduler trước khi tham khảo."
            )

    # Target-date demand forecast.
    cutoff = pd.Timestamp(data_cutoff).strftime("%d/%m/%Y") if data_cutoff else "—"
    with st.container(border=True):
        st.subheader(f"{summary['target_weekday']}, {dt_txt}")
        st.caption(f"Thực tế đến {cutoff} · Độ phủ mục tiêu {summary['nominal_coverage']:.0%}")
        st.caption("Dự báo nhu cầu, không phải số lượng cần đặt hàng.")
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
            zoom_choice = st.radio(
                "Phạm vi xem:",
                options=[30, 60, 90, "all"],
                format_func=lambda days: (
                    f"Toàn bộ ({len(mon_full)} ngày)" if days == "all" else f"{days} ngày"
                ),
                index=1 if len(mon_full) >= 60 else 3,
                horizontal=True,
                label_visibility="collapsed",
                key=f"plan_zoom_{env}",
            )
        zoom_days = len(mon_full) if zoom_choice == "all" else zoom_choice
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


def _render_system(state: dict) -> None:
    parts = []
    if champion := state.get("champion"):
        link = model_links(state, champion).get("model")
        parts.append(f"Model đang dùng: **[v{champion}]({link})**" if link else f"Model đang dùng: **v{champion}**")
    if challenger := state.get("challenger"):
        done, total = len(state.get("shadow_scores") or []), state.get("shadow_days")
        parts.append(f"Đang thử song song: **v{challenger}** ({done}/{total} ngày)")
    if last_run := state.get("last_run_at"):
        local = pd.Timestamp(last_run).tz_convert("Asia/Ho_Chi_Minh")
        parts.append(f"Lần chạy gần nhất: **{local:%H:%M %d/%m/%Y}**")
    if parts:
        st.markdown(" · ".join(parts))


def _render_alerts(state: dict, alerts: pd.DataFrame) -> None:
    _render_system(state)
    if paused := state.get("automation_paused"):
        st.info(
            f"Việc tự động đổi model đang tạm dừng từ {pd.Timestamp(paused['since']):%d/%m/%Y} "
            f"({paused['operator']}: {paused['reason']}). Dự báo vẫn chạy mỗi ngày."
        )
    st.subheader("Cảnh báo đang mở")
    incidents = state.get("incidents") or []
    active = state.get("active_alerts") or []
    if incidents:
        st.dataframe(incident_rows(incidents, state.get("policy") or {}), hide_index=True, width="stretch")
    elif active:
        st.caption(" · ".join(f"{level} {RULE.get(rule, rule)}" for rule, level in active))
    else:
        st.caption("Không có cảnh báo đang mở.")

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


def _render_tour() -> None:
    with st.popover("Hướng dẫn sử dụng", icon=":material/help:"):
        st.markdown(
            "1. **Dự báo ngày.** Xem ngày mục tiêu, trung vị, khoảng dự báo "
            "và ngày cuối có số thực tế. Đọc cảnh báo độ tin cậy trước khi tham khảo.\n"
            "2. **Đối chiếu tồn kho.** Mở phần đối chiếu và nhập tồn kho khả dụng "
            "để xem chênh lệch với trung vị và hai cận.\n"
            "3. **Xem diễn biến.** Chọn khoảng ngày trên biểu đồ và dùng sổ đối chiếu "
            "để kiểm tra số thực tế từng ngày.\n"
            "4. **Kiểm tra cảnh báo.** Mở tab Cảnh báo vận hành để xem "
            "sự cố đang mở và lịch sử."
        )


def _render_dashboard_body(env: str, snap: dict[str, Any]) -> None:
    state = snap.get("state") or {}
    latest = snap.get("latest")
    if not latest:
        st.info("Chưa có dự báo nào trong cơ sở dữ liệu.")
        return
    mon_full = pd.DataFrame(snap.get("monitoring") or [])
    alerts = pd.DataFrame(snap.get("alerts") or [])
    last_scored_date = snap.get("last_scored_date")

    if len(mon_full):
        mon_full["date"] = pd.to_datetime(mon_full["date"])
        mon_full = mon_full.sort_values("date").reset_index(drop=True)

    c = PALETTE[_mode()]
    target = state.get("target_series")
    show = state.get("display") or {}
    unit = show.get("unit") or state.get("score_unit", "đơn vị")
    title = "tiểu cầu" if target == "platelet_total" else show.get("series_label") or target or "máu"
    st.header(f"Dự báo nhu cầu {title}")
    data_source = show.get("data_source", "")
    source_label = "Zenodo 14651033" if "Zenodo" in data_source else data_source
    if target == "platelet_total":
        source_label = f"{source_label} · Tổng cấp cứu và thường" if source_label else "Tổng cấp cứu và thường"
    if source_label:
        st.caption(source_label)
    _render_tour()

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
        _render_alerts(state, alerts)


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


def page() -> None:
    if os.getenv("BLOODCAST_DEMO_OVERLAY") == "1":
        from bloodcast.replay_player import show_overlay

        show_overlay(get, _render_live, _render_dashboard_body, _http_client, RULE)
    else:
        _render_live("prod")


if __name__ == "__main__":
    st.set_page_config(
        page_title="Dự báo nhu cầu máu", page_icon="🩸",
        layout="wide", initial_sidebar_state="collapsed",
    )
    page()
