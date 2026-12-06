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

# Bảng màu tham chiếu (đã kiểm tra mù màu, 2 chuỗi): xanh = lượng đặt, cam = nhu cầu thực tế.
PALETTE = {"light": {"order": "#257de0", "actual": "#f47230", "rule": "#666666", "grid": "#e7e7e7"},
           "dark": {"order": "#338ced", "actual": "#e76624", "rule": "#9c9c9c", "grid": "#303030"}}
LEVEL = {"CRITICAL": "🔴 Nghiêm trọng", "WARNING": "🟠 Cảnh báo"}
RULE = {"cost_too_high": "Chi phí cao", "error_too_high": "Sai số cao", "coverage_too_low": "Thiếu hàng nhiều",
        "demand_drift": "Nhu cầu thay đổi (PSI)"}
PRODUCT = {"RBC": "hồng cầu", "FFP": "huyết tương tươi đông lạnh", "PLT_APH": "tiểu cầu gạn tách",
           "PLT_POOL": "tiểu cầu pool", "CRYO": "tủa lạnh", "WB": "máu toàn phần", "total": "tiểu cầu (Zenodo)"}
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


def order_vs_actual(mon: pd.DataFrame, c: dict) -> alt.Chart:
    long = mon.melt(id_vars="date", value_vars=["order_qty", "actual"], var_name="series", value_name="units")
    long["Chuỗi"] = long["series"].map({"order_qty": "Lượng đặt", "actual": "Nhu cầu thực tế"})
    color = alt.Color("Chuỗi:N", scale=alt.Scale(domain=["Lượng đặt", "Nhu cầu thực tế"],
                                                  range=[c["order"], c["actual"]]),
                      legend=alt.Legend(orient="top", title=None))
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m", tickCount="day" if len(mon) < 21 else "week"))
    base = alt.Chart(long).encode(x=x, y=alt.Y("units:Q", title="Số túi"), color=color)
    lines = base.mark_line(strokeWidth=2, interpolate="step-after").transform_filter("datum.series == 'order_qty'") + \
        base.mark_line(strokeWidth=2).transform_filter("datum.series == 'actual'")
    hover = alt.selection_point(fields=["date"], nearest=True, on="pointerover", empty=False)
    points = base.mark_point(size=70, filled=True, opacity=0).add_params(hover).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip("date:T", title="Ngày"), alt.Tooltip("Chuỗi:N"), alt.Tooltip("units:Q", title="Đơn vị")])
    # Nhãn trực tiếp ở cuối mỗi đường; đường nào cao hơn thì nhãn lệch lên, thấp hơn lệch xuống (không chồng nhau).
    last = long[long["date"] == long["date"].max()].sort_values("units")
    labels = None
    for i, (_, r) in enumerate(last.iterrows()):
        t = alt.Chart(pd.DataFrame([r])).mark_text(align="left", dx=6, dy=8 if i == 0 else -8, fontSize=12).encode(
            x="date:T", y="units:Q", text="Chuỗi:N", color=alt.value(c["rule"]))
        labels = t if labels is None else labels + t
    return (lines + points + labels).properties(height=280)


def _product(series: str | None) -> str:
    if not series:
        return "máu"
    code = series[:-4] if series.endswith("_ALL") else series
    return PRODUCT.get(code, series)


def _fmt(state: dict) -> str:
    return ",.0f" if state.get("scorer", "liang_cost") == "liang_cost" else ".2f"


def rolling_score(mon: pd.DataFrame, ref: float | None, ratio: float, c: dict, label: str, fmt: str) -> alt.Chart:
    d = mon.dropna(subset=["rolling_score"])
    chart = alt.Chart(d).mark_line(strokeWidth=2, color=c["order"]).encode(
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

    target, label, fmt = state.get("target_series"), state.get("score_label", "Chi phí"), _fmt(state)
    st.title(f"Dự báo nhu cầu {_product(target)} mỗi đêm")
    shadow = f" · challenger v{state['challenger']} đang chạy shadow" if state.get("challenger") else ""
    st.caption(f"Chuỗi {target or 'total'} · chấm điểm: {label} (nhỏ hơn là tốt hơn) · đêm gần nhất: "
               f"{state.get('last_run_day')} · champion v{state.get('champion')}{shadow}")

    k1, k2, k3, k4 = st.columns(4)
    k1.metric(f"Lượng đặt cho {latest['target_date']}", f"{latest['order_qty']:.0f} túi",
              help=f"Phân vị {latest['quantile']} của nhu cầu dự báo (model v{latest['model_version']})")
    if len(mon):
        mon["date"] = pd.to_datetime(mon["date"])
        mon = mon.sort_values("date")
        cur = mon.dropna(subset=["rolling_score"]).tail(1)
        ref = state.get("reference_score")
        if len(cur):
            v = float(cur["rolling_score"].iloc[0])
            k2.metric(f"{label}, TB cửa sổ giám sát", f"{v:{fmt}}", f"{v - ref:+{fmt}} so với tham chiếu" if ref else None,
                      delta_color="inverse")
            cov = float(cur["rolling_coverage"].iloc[0])
            k3.metric("Tỷ lệ ngày đủ hàng (28 ngày)", f"{cov:.0%}",
                      f"{cov - state['target_coverage']:+.0%} so với mục tiêu" if state.get("target_coverage") else None)
    k4.metric("Cảnh báo (tổng)", len(alerts))

    if len(mon):
        st.subheader("Lượng đặt và nhu cầu thực tế")
        st.altair_chart(order_vs_actual(mon, c), use_container_width=True)
        st.subheader(f"{label}: trung bình cửa sổ giám sát")
        st.altair_chart(rolling_score(mon, state.get("reference_score"), 1.5, c, label, fmt), use_container_width=True)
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
