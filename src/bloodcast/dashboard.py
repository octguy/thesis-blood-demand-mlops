"""Dashboard cho ngân hàng máu (Streamlit). CHỈ đọc API, không đọc kho vận hành hay chạy model.

Giao diện dùng tiếng Việt cho nhân viên vận hành, giữ nguyên thuật ngữ ML bằng tiếng Anh
(Champion, Challenger, Shadow, Pinball loss, Coverage, Calibration, Quality gate, PSI drift, Features).

Chạy:  BLOODCAST_API_URL=http://127.0.0.1:8000 streamlit run src/bloodcast/dashboard.py
Trong Docker Compose: http://127.0.0.1:8501 (tự làm mới để phản ánh trạng thái vận hành hiện tại).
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
PALETTE = {
    "light": {
        "forecast": "#257de0",
        "actual": "#f47230",
        "rule": "#666666",
        "grid": "#e7e7e7",
    },
    "dark": {
        "forecast": "#338ced",
        "actual": "#e76624",
        "rule": "#9c9c9c",
        "grid": "#303030",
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
    "reject": "Reject (giữ Champion cũ)",
}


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
    if run_mode == "demo" or ops_end:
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
    """Dải = khoảng hiển thị cho người dùng: calibrated interval nếu có, không thì raw interval của model."""
    if "served_lower" in mon and mon["served_lower"].notna().all():
        mon = mon.assign(lower=mon["served_lower"], upper=mon["served_upper"])

    x = alt.X(
        "date:T",
        title=None,
        axis=alt.Axis(format="%d/%m", tickCount="day" if len(mon) < 21 else "week"),
    )
    band = (
        alt.Chart(mon)
        .mark_area(opacity=0.18, color=c["forecast"])
        .encode(x=x, y=alt.Y("lower:Q", title=f"Số {unit}"), y2="upper:Q")
    )

    long = mon.melt(
        id_vars="date",
        value_vars=["forecast", "actual"],
        var_name="series",
        value_name="units",
    )
    long["Chuỗi"] = long["series"].map(
        {"forecast": "Dự báo (median)", "actual": "Thực tế"}
    )

    color = alt.Color(
        "Chuỗi:N",
        scale=alt.Scale(
            domain=["Dự báo (median)", "Thực tế"], range=[c["forecast"], c["actual"]]
        ),
        legend=alt.Legend(orient="top", title=None),
    )
    lines = (
        alt.Chart(long).mark_line(strokeWidth=2).encode(x=x, y="units:Q", color=color)
    )

    hover = alt.selection_point(
        fields=["date"], nearest=True, on="pointerover", empty=False
    )
    points = (
        alt.Chart(mon)
        .mark_point(size=70, filled=True, opacity=0, color=c["actual"])
        .add_params(hover)
        .encode(
            x=x,
            y="actual:Q",
            opacity=alt.condition(hover, alt.value(1), alt.value(0)),
            tooltip=[
                alt.Tooltip("date:T", title="Ngày"),
                alt.Tooltip("actual:Q", title="Thực tế", format=".0f"),
                alt.Tooltip("forecast:Q", title="Dự báo (median)", format=".1f"),
                alt.Tooltip("lower:Q", title="Cận dưới", format=".1f"),
                alt.Tooltip("upper:Q", title="Cận trên", format=".1f"),
            ],
        )
    )

    return (band + lines + points).properties(height=280)


def rolling_score(
    mon: pd.DataFrame, ref: float | None, ratio: float, c: dict, label: str, fmt: str
) -> alt.Chart:
    d = mon.dropna(subset=["rolling_score"])
    chart = (
        alt.Chart(d)
        .mark_line(strokeWidth=2, color=c["forecast"])
        .encode(
            x=alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m")),
            y=alt.Y("rolling_score:Q", title=label),
            tooltip=[
                alt.Tooltip("date:T", title="Ngày"),
                alt.Tooltip("rolling_score:Q", title=label, format=fmt),
            ],
        )
    )

    if ref:
        rules = pd.DataFrame(
            {
                "y": [ref, ref * ratio],
                "label": ["Validation reference", f"Warning threshold ({ratio}×)"],
            }
        )
        chart += (
            alt.Chart(rules).mark_rule(strokeWidth=1, color=c["rule"]).encode(y="y:Q")
        )
        chart += (
            alt.Chart(rules)
            .mark_text(align="left", dx=4, dy=-6, color=c["rule"], fontSize=11)
            .encode(y="y:Q", x=alt.value(0), text="label:N")
        )

    return chart.properties(height=220)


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


def _render_model_cards(state: dict, latest: dict, unit: str) -> None:
    avail = state.get("available_features")
    champ_info = describe_model_spec(state.get("champion_spec"), avail)
    col_champ, col_chall = st.columns(2)
    with col_champ:
        with st.container(border=True):
            st.markdown(f"#### Champion đang phục vụ — `v{state.get('champion')}`")
            st.markdown(
                f"**Model kind:** `{champ_info['kind']}` · "
                f"**Trained until:** `{state.get('champion_trained_until') or '–'}`"
            )
            _render_features(champ_info)

    with col_chall:
        with st.container(border=True):
            chall = state.get("challenger")
            if not chall:
                st.markdown("#### Shadow Challenger")
                st.caption("Hiện không có Challenger nào đang chạy shadow.")
                return
            chall_info = describe_model_spec(state.get("challenger_spec"), avail)
            scores = state.get("shadow_scores") or []
            req_days = state.get("shadow_days")
            progress = (
                f"{len(scores)} / {req_days} ngày"
                if req_days
                else f"{len(scores)} ngày"
            )

            st.markdown(f"#### Shadow Challenger — `v{chall}`")
            st.markdown(
                f"**Model kind:** `{chall_info['kind']}` · "
                f"**Shadow progress:** {progress} (từ `{state.get('shadow_start') or '–'}`)"
            )
            if scores:
                mean_champ = sum(float(x[0]) for x in scores) / len(scores)
                mean_chall = sum(float(x[1]) for x in scores) / len(scores)
                st.markdown(
                    f"**Shadow Pinball loss:** Challenger `{mean_chall:.2f}` vs Champion `{mean_champ:.2f}`"
                )

            try:
                ch_fc = get(
                    "/forecasts",
                    start=state.get("shadow_start") or latest["target_date"],
                    end=latest["target_date"],
                    role="challenger",
                )
                if ch_fc:
                    last_ch = ch_fc[-1]
                    st.caption(
                        f"Shadow forecast gần nhất ({last_ch['target_date']}): "
                        f"{last_ch['forecast']:.1f} [{last_ch['lower']:.1f}–{last_ch['upper']:.1f}] {unit}"
                    )
            except httpx.HTTPError:
                pass
            _render_features(chall_info)


@st.fragment(run_every=REFRESH)
def page() -> None:
    try:
        state = get("/state")
        latest = get("/forecasts/latest")
        mon = pd.DataFrame(get("/monitoring", days=120))
        alerts = pd.DataFrame(get("/alerts", limit=50))
        events = pd.DataFrame(get("/models/events"))
    except httpx.HTTPError as e:
        st.warning(
            f"Chưa lấy được dữ liệu từ API ({API}): {e}. Hệ thống có thể đang bootstrap."
        )
        return
    c = PALETTE[_mode()]

    target, fmt = state.get("target_series"), ".2f"
    nominal = state.get("nominal_coverage", 0.8)
    show = state.get("display") or {}
    unit = show.get("unit") or state.get("score_unit", "đơn vị")
    champ_info = describe_model_spec(
        state.get("champion_spec"), state.get("available_features")
    )

    st.title(f"Dự báo nhu cầu {show.get('series_label') or target or 'máu'} mỗi đêm")
    if show.get("data_source"):
        st.info(show["data_source"])

    status_kind, status_msg = describe_run_status(state)
    if status_kind == "live":
        st.success(status_msg)
    else:
        st.caption(status_msg)

    shadow = (
        f" · Challenger v{state['challenger']} đang chạy shadow"
        if state.get("challenger")
        else ""
    )
    st.caption(
        f"Chuỗi `{target}` · Metric: Pinball loss ({unit}, nhỏ hơn là tốt hơn) · "
        f"Champion v{state.get('champion')} (`{champ_info['kind']}`){shadow}"
    )

    lo, hi = latest["lower"], latest["upper"]
    calibrated = latest.get("served_lower") is not None
    if calibrated:
        lo, hi = latest["served_lower"], latest["served_upper"]
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        f"Dự báo cho {latest['target_date']}",
        f"{latest['forecast']:.0f} {unit}",
        help=(
            f"Median forecast. Khoảng {nominal:.0%} ({'calibrated' if calibrated else 'raw'}): "
            f"{lo:.0f}–{hi:.0f} {unit} (Champion v{latest['model_version']})"
        ),
    )

    if len(mon):
        mon["date"] = pd.to_datetime(mon["date"])
        mon = mon.sort_values("date")
        cur = mon.dropna(subset=["rolling_score"]).tail(1)
        ref = state.get("reference_score")
        if len(cur):
            v = float(cur["rolling_score"].iloc[0])
            k2.metric(
                "Pinball loss (cửa sổ giám sát)",
                f"{v:{fmt}}",
                f"{v - ref:+{fmt}} so với validation" if ref else None,
                delta_color="inverse",
            )

            served = cur.get("served_rolling_coverage")
            if calibrated and served is not None and pd.notna(served.iloc[0]):
                cov = float(served.iloc[0])
                k3.metric(
                    "Coverage thực tế (calibrated)",
                    f"{cov:.0%} số ngày",
                    f"{cov - nominal:+.0%} so với mục tiêu {nominal:.0%}",
                    help=(
                        f"Calibrated interval coverage (mục tiêu {nominal:.0%}). "
                        f"Raw model coverage: {float(cur['rolling_coverage'].iloc[0]):.0%}"
                    ),
                )
            else:
                cov = float(cur["rolling_coverage"].iloc[0])
                ref_cov = state.get("reference_coverage")
                k3.metric(
                    "Coverage thực tế (raw)",
                    f"{cov:.0%} số ngày",
                    f"{cov - ref_cov:+.0%} so với validation"
                    if ref_cov is not None
                    else None,
                    help=(
                        f"Nominal target {nominal:.0%}; validation đạt {ref_cov:.0%}"
                        if ref_cov is not None
                        else None
                    ),
                )

    active_n = len(state.get("active_alerts") or [])
    k4.metric(
        "Cảnh báo (tổng)",
        len(alerts),
        f"{active_n} đang kích hoạt" if active_n else None,
        delta_color="off",
    )

    _render_model_cards(state, latest, unit)

    if len(mon):
        mode_tag = "calibrated" if calibrated else "raw"
        st.subheader(f"Dự báo, khoảng {nominal:.0%} ({mode_tag}) và thực tế")
        st.altair_chart(forecast_vs_actual(mon, c, unit), use_container_width=True)
        st.subheader("Pinball loss trung bình cửa sổ giám sát")
        ratio = (state.get("rule_thresholds") or {}).get("score_ratio_warning", 1.5)
        st.altair_chart(
            rolling_score(
                mon,
                state.get("reference_score"),
                round(ratio, 2),
                c,
                f"Pinball loss ({unit})",
                fmt,
            ),
            use_container_width=True,
        )
        with st.expander("Bảng số liệu giám sát"):
            st.dataframe(
                mon.sort_values("date", ascending=False),
                hide_index=True,
                use_container_width=True,
            )

    left, right = st.columns(2)
    with left:
        st.subheader("Cảnh báo")
        if len(alerts):
            a = alerts.assign(
                Mức=alerts["level"].map(LEVEL), Quy_tắc=alerts["rule"].map(RULE)
            )
            st.dataframe(
                a[["date", "Mức", "Quy_tắc", "value", "threshold"]].rename(
                    columns={
                        "date": "Ngày",
                        "Quy_tắc": "Quy tắc",
                        "value": "Giá trị",
                        "threshold": "Ngưỡng",
                    }
                ),
                hide_index=True,
                use_container_width=True,
            )
        else:
            st.write("Chưa có cảnh báo.")

    with right:
        st.subheader("Lịch sử Model Lifecycle")
        if len(events):
            e = events.assign(
                Sự_kiện=events["event"].map(EVENT).fillna(events["event"]),
                Chi_tiết=events["details"].map(format_event_details),
            )
            st.dataframe(
                e.iloc[::-1][["date", "Sự_kiện", "model_version", "Chi_tiết"]].rename(
                    columns={
                        "date": "Ngày",
                        "Sự_kiện": "Sự kiện",
                        "model_version": "Version",
                        "Chi_tiết": "Chi tiết",
                    }
                ),
                hide_index=True,
                use_container_width=True,
            )


if __name__ == "__main__":
    st.set_page_config(page_title="Dự báo nhu cầu máu", page_icon="🩸", layout="wide")
    page()
