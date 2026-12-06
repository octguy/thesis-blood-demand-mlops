"""Dashboard cho ngân hàng máu (Streamlit, v4). CHỈ đọc API, không đọc kho vận hành hay chạy model.

Chạy:  BLOODCAST_API_URL=http://127.0.0.1:8000 streamlit run src/bloodcast/dashboard.py
Trong Docker Compose: http://127.0.0.1:8501 (tự làm mới để thấy từng "đêm" của chế độ demo).
"""
from __future__ import annotations

import json
import os

import altair as alt
import httpx
import pandas as pd
import streamlit as st

API = os.environ.get("BLOODCAST_API_URL", "http://127.0.0.1:8000")
REFRESH = os.environ.get("DASHBOARD_REFRESH", "10s")

# Bảng màu tham chiếu (đã kiểm tra mù màu, 2 chuỗi): xanh = dự báo (dải nhạt = khoảng 80%), cam = thực tế.
PALETTE = {"light": {"forecast": "#257de0", "actual": "#f47230", "rule": "#666666", "grid": "#e7e7e7"},
           "dark": {"forecast": "#338ced", "actual": "#e76624", "rule": "#9c9c9c", "grid": "#303030"}}
LEVEL = {"CRITICAL": "🔴 Nghiêm trọng", "WARNING": "🟠 Cảnh báo"}
RULE = {"error_too_high": "Sai số cao", "coverage_too_low": "Khoảng dự báo phủ ít",
        "demand_drift": "Nhu cầu thay đổi (PSI)"}
EVENT = {"train": "Train", "gate_pass": "Qua quality gate", "gate_fail": "Trượt quality gate",
         "promote": "Promote (thành champion)", "reject": "Reject (giữ champion cũ)"}

st.set_page_config(page_title="Dự báo nhu cầu máu", page_icon="🩸", layout="wide")


def get(path: str, **params):
    r = httpx.get(f"{API}{path}", params=params, timeout=5)
    r.raise_for_status()
    return r.json()


def _mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:
        return "light"


def forecast_vs_actual(mon: pd.DataFrame, c: dict, unit: str) -> alt.Chart:
    """Dải = khoảng hiển thị cho người dùng: khoảng đã hiệu chỉnh nếu có, không thì khoảng của model."""
    if "served_lower" in mon and mon["served_lower"].notna().all():
        mon = mon.assign(lower=mon["served_lower"], upper=mon["served_upper"])
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m", tickCount="day" if len(mon) < 21 else "week"))
    band = alt.Chart(mon).mark_area(opacity=0.18, color=c["forecast"]).encode(
        x=x, y=alt.Y("lower:Q", title=f"Số {unit}"), y2="upper:Q")
    long = mon.melt(id_vars="date", value_vars=["forecast", "actual"], var_name="series", value_name="units")
    long["Chuỗi"] = long["series"].map({"forecast": "Dự báo (trung vị)", "actual": "Thực tế"})
    color = alt.Color("Chuỗi:N", scale=alt.Scale(domain=["Dự báo (trung vị)", "Thực tế"],
                                                  range=[c["forecast"], c["actual"]]),
                      legend=alt.Legend(orient="top", title=None))
    lines = alt.Chart(long).mark_line(strokeWidth=2).encode(x=x, y="units:Q", color=color)
    hover = alt.selection_point(fields=["date"], nearest=True, on="pointerover", empty=False)
    points = alt.Chart(mon).mark_point(size=70, filled=True, opacity=0, color=c["actual"]).add_params(hover).encode(
        x=x, y="actual:Q", opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip("date:T", title="Ngày"), alt.Tooltip("actual:Q", title="Thực tế", format=".0f"),
                 alt.Tooltip("forecast:Q", title="Dự báo", format=".1f"),
                 alt.Tooltip("lower:Q", title="Cận dưới", format=".1f"), alt.Tooltip("upper:Q", title="Cận trên", format=".1f")])
    return (band + lines + points).properties(height=280)


def rolling_score(mon: pd.DataFrame, ref: float | None, ratio: float, c: dict, label: str, fmt: str) -> alt.Chart:
    d = mon.dropna(subset=["rolling_score"])
    chart = alt.Chart(d).mark_line(strokeWidth=2, color=c["forecast"]).encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m")), y=alt.Y("rolling_score:Q", title=label),
        tooltip=[alt.Tooltip("date:T", title="Ngày"), alt.Tooltip("rolling_score:Q", title=label, format=fmt)])
    if ref:
        rules = pd.DataFrame({"y": [ref, ref * ratio], "label": ["Mức tham chiếu", f"Ngưỡng cảnh báo ({ratio}×)"]})
        chart += alt.Chart(rules).mark_rule(strokeWidth=1, color=c["rule"]).encode(y="y:Q")
        chart += alt.Chart(rules).mark_text(align="left", dx=4, dy=-6, color=c["rule"], fontSize=11).encode(
            y="y:Q", x=alt.value(0), text="label:N")
    return chart.properties(height=220)


@st.fragment(run_every=REFRESH)
def page() -> None:
    try:
        state = get("/state")
        latest = get("/forecasts/latest")
        mon = pd.DataFrame(get("/monitoring", days=120))
        alerts = pd.DataFrame(get("/alerts", limit=50))
        events = pd.DataFrame(get("/models/events"))
    except httpx.HTTPError as e:
        st.warning(f"Chưa lấy được dữ liệu từ API ({API}): {e}. Hệ thống có thể đang bootstrap.")
        return
    c = PALETTE[_mode()]

    target, label, fmt = state.get("target_series"), state.get("score_label", "Điểm"), ".2f"
    nominal = state.get("nominal_coverage", 0.8)
    show = state.get("display") or {}
    unit = show.get("unit") or state.get("score_unit", "đơn vị")
    st.title(f"Dự báo nhu cầu {show.get('series_label') or target or 'máu'} mỗi đêm")
    if show.get("data_source"):
        st.info(show["data_source"])
    shadow = f" · challenger v{state['challenger']} đang chạy shadow" if state.get("challenger") else ""
    st.caption(f"Chuỗi {target} · chấm điểm: {label}, tính bằng {unit} (nhỏ hơn là tốt hơn) · đêm gần nhất: "
               f"{state.get('last_run_day')} · champion v{state.get('champion')}{shadow}")

    lo, hi = latest["lower"], latest["upper"]
    calibrated = latest.get("served_lower") is not None
    if calibrated:
        lo, hi = latest["served_lower"], latest["served_upper"]
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(f"Dự báo cho {latest['target_date']}", f"{latest['forecast']:.0f} {unit}",
              help=f"Trung vị. Khoảng dự báo {nominal:.0%}{' (đã hiệu chỉnh)' if calibrated else ''}: "
                   f"{lo:.0f}–{hi:.0f} {unit} "
                   f"(model v{latest['model_version']})")
    if len(mon):
        mon["date"] = pd.to_datetime(mon["date"])
        mon = mon.sort_values("date")
        cur = mon.dropna(subset=["rolling_score"]).tail(1)
        ref = state.get("reference_score")
        if len(cur):
            v = float(cur["rolling_score"].iloc[0])
            k2.metric(f"{label}, TB cửa sổ giám sát", f"{v:{fmt}}", f"{v - ref:+{fmt}} so với tham chiếu" if ref else None,
                      delta_color="inverse")
            served = cur.get("served_rolling_coverage")
            if calibrated and served is not None and pd.notna(served.iloc[0]):
                cov = float(served.iloc[0])
                k3.metric("Thực tế nằm trong khoảng dự báo", f"{cov:.0%} số ngày", f"{cov - nominal:+.0%} so với mục tiêu",
                          help=f"Khoảng đã hiệu chỉnh, mục tiêu {nominal:.0%}. Khoảng gốc của model: "
                               f"{float(cur['rolling_coverage'].iloc[0]):.0%}")
            else:
                cov = float(cur["rolling_coverage"].iloc[0])
                ref_cov = state.get("reference_coverage")
                k3.metric("Thực tế nằm trong khoảng dự báo", f"{cov:.0%} số ngày",
                          f"{cov - ref_cov:+.0%} so với năm validation" if ref_cov is not None else None,
                          help=f"Danh nghĩa {nominal:.0%}; năm validation đạt {ref_cov:.0%}" if ref_cov is not None else None)
    k4.metric("Cảnh báo (tổng)", len(alerts))

    if len(mon):
        st.subheader(f"Dự báo, khoảng dự báo {nominal:.0%} và thực tế")
        st.altair_chart(forecast_vs_actual(mon, c, unit), use_container_width=True)
        st.subheader(f"{label}: trung bình cửa sổ giám sát")
        ratio = (state.get("rule_thresholds") or {}).get("score_ratio_warning", 1.5)
        st.altair_chart(rolling_score(mon, state.get("reference_score"), round(ratio, 2), c, label, fmt),
                        use_container_width=True)
        with st.expander("Bảng số liệu giám sát"):
            st.dataframe(mon.sort_values("date", ascending=False), hide_index=True, use_container_width=True)

    left, right = st.columns(2)
    with left:
        st.subheader("Cảnh báo")
        if len(alerts):
            a = alerts.assign(Mức=alerts["level"].map(LEVEL), Quy_tắc=alerts["rule"].map(RULE))
            st.dataframe(a[["date", "Mức", "Quy_tắc", "value", "threshold"]].rename(
                columns={"date": "Ngày", "Quy_tắc": "Quy tắc", "value": "Giá trị", "threshold": "Ngưỡng"}),
                hide_index=True, use_container_width=True)
        else:
            st.write("Chưa có cảnh báo.")
    with right:
        st.subheader("Lịch sử model")
        if len(events):
            e = events.assign(Sự_kiện=events["event"].map(EVENT).fillna(events["event"]),
                              Chi_tiết=events["details"].map(lambda s: ", ".join(f"{k}={v}" for k, v in json.loads(s).items())))
            st.dataframe(e.iloc[::-1][["date", "Sự_kiện", "model_version", "Chi_tiết"]].rename(
                columns={"date": "Ngày", "Sự_kiện": "Sự kiện", "model_version": "Phiên bản", "Chi_tiết": "Chi tiết"}),
                hide_index=True, use_container_width=True)


page()
