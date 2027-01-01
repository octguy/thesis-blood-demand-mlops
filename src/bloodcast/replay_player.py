"""Optional presenter overlay and read-only recorded timeline."""

from __future__ import annotations

import os
from datetime import date
from time import monotonic
from typing import Any

import httpx
import streamlit as st

from bloodcast import reliability as rel

RULE = {
    "error_too_high": "Pinball loss cao",
    "coverage_too_low": "Độ phủ gốc thấp",
    "upper_misses": "Vượt cận trên đã hiệu chỉnh",
    "lower_misses": "Nhu cầu thấp hơn khoảng dự báo",
    "demand_drift": "PSI drift nhu cầu",
}

EVENT = {
    "train": "Train",
    "gate_pass": "Quality gate: PASS",
    "gate_fail": "Quality gate: FAIL",
    "promote": "Promote → Champion",
    "reject": "Reject (giữ Champion)",
    "rollback": "Rollback → Champion trước",
    "shadow_abort": "Dừng shadow",
    "pause": "Tạm dừng tự động",
    "resume": "Bật lại tự động",
}


def post(
    client, path: str, payload: dict[str, Any] | None = None, timeout: float = 60.0
):
    token = st.session_state.get("presenter")
    if not token:
        raise RuntimeError("Cần quyền điều khiển Dev.")
    r = client().post(
        path,
        json=payload or {},
        timeout=timeout,
        headers={"Authorization": f"Bearer {token}"},
    )
    if r.status_code == 403:
        st.session_state.pop("presenter", None)
        raise RuntimeError("Phiên điều khiển hết hiệu lực.")
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise RuntimeError(str(detail))
    return r.json()


@st.cache_data(ttl=30, show_spinner=False)
def _fetch_envs(_get) -> dict[str, Any]:
    return _get("/envs", timeout=3.0)


def _fetch_presets(client, token: str) -> list[dict[str, Any]]:
    # Authorization belongs to this session, never the shared HTTP client or cache.
    response = client().get(
        "/demo/presets", headers={"Authorization": f"Bearer {token}"}, timeout=30
    )
    response.raise_for_status()
    return response.json()


def _summarize_step_feedback(res: dict[str, Any], rules) -> str:
    n = res.get("days_stepped", 0)
    if n == 0:
        return "Đã tới ngày cuối cùng của lịch sử."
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
            f"{a['level']} {rules.get(a['rule'], a['rule'])}" for a in als
        )
        parts.append(f"**Cảnh báo mới:** {al_str}.")
    return " ".join(parts)


def _render_lab_controls(get, client, rules, demo_controls: bool) -> None:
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
                        _fetch_presets(client, token)
                    except httpx.HTTPStatusError as exc:
                        st.error(
                            "Khóa không hợp lệ."
                            if exc.response.status_code == 403
                            else "Dev chưa sẵn sàng."
                        )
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
            presets = _fetch_presets(client, st.session_state["presenter"])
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
                    res = post(client, "/demo/step", {"days": 1})
                    st.session_state["demo_notice"] = _summarize_step_feedback(
                        res, rules
                    )
                except (httpx.HTTPError, KeyError, RuntimeError, ValueError) as exc:
                    st.session_state["demo_error"] = str(exc)
                st.rerun()
        with c_w:
            if st.button("+7 ngày", width="stretch"):
                try:
                    res = post(client, "/demo/step", {"days": 7})
                    st.session_state["demo_notice"] = _summarize_step_feedback(
                        res, rules
                    )
                except (httpx.HTTPError, KeyError, RuntimeError, ValueError) as exc:
                    st.session_state["demo_error"] = str(exc)
                st.rerun()

        if st.button("⏭ Nhảy tới sự kiện kế tiếp", width="stretch"):
            try:
                res = post(client, "/demo/next-event", {"max_days": 120})
                st.session_state["demo_notice"] = _summarize_step_feedback(res, rules)
            except (httpx.HTTPError, KeyError, RuntimeError, ValueError) as exc:
                st.session_state["demo_error"] = str(exc)
            st.rerun()

        with st.expander("↺ Reset / Mốc kịch bản"):
            milestone_label = st.selectbox(
                "Mốc khởi đầu",
                options=list(_MILESTONES),
                key="demo_milestone",
            )
            if st.button("Reset về mốc này", width="stretch"):
                try:
                    with st.spinner("Đang đưa Dev sandbox về mốc đã chọn..."):
                        res = post(
                            client,
                            "/demo/reset",
                            {"fast_forward_to": _MILESTONES[milestone_label]},
                            timeout=120.0,
                        )
                    st.session_state["demo_notice"] = (
                        f"Đã reset Dev sandbox về `{res.get('last_run_day')}` "
                        f"(Champion `v{res.get('champion')}`)."
                    )
                    st.session_state.pop("demo_error", None)
                except (httpx.HTTPError, KeyError, RuntimeError, ValueError) as exc:
                    st.session_state["demo_error"] = str(exc)
                st.rerun()

        paused = state.get("automation_paused")
        replaced = state.get("champion") != state.get("initial_version")
        if paused or replaced:
            st.divider()
            if paused:
                st.caption("Đang tạm dừng train lại và promote. Dự báo vẫn chạy mỗi ngày.")
            path, label = (
                ("/demo/resume", "Bật lại tự động") if paused else ("/demo/rollback", "Quay về Champion trước")
            )
            if st.button(label, width="stretch"):
                try:
                    res = post(client, path)
                    st.session_state["demo_notice"] = (
                        "Đã bật lại train và promote tự động." if paused else
                        f"Đã quay về Champion `v{res['restored']}` từ dự báo ngày {res['effective_from']}. "
                        "Train lại và promote đang tạm dừng."
                    )
                except (httpx.HTTPError, KeyError, RuntimeError, ValueError) as exc:
                    st.session_state["demo_error"] = str(exc)
                st.rerun()

        st.divider()
        st.markdown("**Thử nghiệm Challenger**")
        if state.get("challenger"):
            remaining = max(
                0, state["shadow_days"] - len(state.get("shadow_scores") or [])
            )
            st.caption(
                f"v{state['challenger']} đang chạy shadow · Chờ thêm {remaining} ngày có thực tế"
            )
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
                f"{chosen['description']}  \n{len(chosen['columns'])} biến đầu vào"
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
                            client,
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
                except (httpx.HTTPError, KeyError, RuntimeError, ValueError) as exc:
                    st.session_state["demo_error"] = str(exc)
                st.rerun()


_SPEEDS = (1, 5, 15, 30, 60)
_MILESTONES = {
    "01/01/2018 · Đầu năm (ngày 1)": None,
    "15/02/2018 · Trước đợt cảnh báo tháng 2": "2018-02-15",
    "25/04/2018 · Trước đợt tăng tháng 5": "2018-04-25",
    "25/11/2018 · Trước đợt tăng tháng 12": "2018-11-25",
}
_FORECAST_FIELDS = {
    "v": "model_version",
    "f": "forecast",
    "lo": "lower",
    "hi": "upper",
    "slo": "served_lower",
    "shi": "served_upper",
}
_SCORE_FIELDS = {
    **_FORECAST_FIELDS,
    "d": "date",
    "a": "actual",
    "ae": "abs_error",
    "s": "score",
    "c": "covered",
    "sc": "served_covered",
    "rs": "rolling_score",
    "rc": "rolling_coverage",
    "src": "served_rolling_coverage",
}


def recorded_snapshot(bundle, frame):
    """Adapt the recorded day to the same operations snapshot used by Latest."""
    meta = bundle["meta"]
    forecast = bundle["forecasts"][frame]
    day = forecast["d"]
    # Observations and alerts from the target day were unknown when it was issued.
    monitoring = [
        # Without rolling values in the recording the page counts the days itself, so their absence must stay visible.
        {key: row.get(field) for field, key in _SCORE_FIELDS.items() if field != "rs" or field in row}
        for row in bundle["monitoring"]
        if row["d"] < day
    ]
    scored = {row["date"] for row in monitoring}
    unscored = [
        {"date": row["d"], **{key: row.get(field) for field, key in _FORECAST_FIELDS.items()}}
        for row in bundle["forecasts"][:frame] if row["d"] not in scored
    ]
    alerts = [
        {
            "date": row["d"],
            "rule": row["r"],
            "level": row["lvl"],
            "value": row["val"],
            "threshold": row["th"],
        }
        for row in reversed(bundle["alerts"])
        if row["d"] < day
    ][:200]
    at_latest = frame == len(bundle["forecasts"]) - 1
    incidents = bundle.get("incidents", {}).get(day) or []
    active_alerts = [[item["rule"], item["level"]] for item in incidents]
    if at_latest:
        incidents = meta.get("latest_incidents", incidents)
        active_alerts = meta.get("latest_active_alerts", active_alerts)
    state = {
        "target_series": meta.get("target_series"),
        "display": {
            field: meta.get(field) for field in ("series_label", "data_source", "unit")
        },
        "reference_mae": meta.get("reference_mae"),
        "ops_start": meta.get("ops_start"),
        "nominal_coverage": meta.get("nominal_coverage"),
        "last_run_day": day,
        "run_mode": meta.get("run_mode"),
        "ops_end": meta.get("ops_end"),
        "replay_completed": at_latest and meta.get("replay_completed"),
        "rule_thresholds": meta.get("rule_thresholds") or {},
        "policy": meta.get("policy") or {},
        "incidents": incidents,
        "active_alerts": active_alerts,
    }
    latest = {
        "target_date": day,
        "created_for": forecast.get("issued", day),
        **{key: forecast.get(field) for field, key in _FORECAST_FIELDS.items()},
    }
    return {
        "state": state,
        "latest": latest,
        "outlook": forecast.get("outlook"),
        "monitoring": monitoring,
        "unscored": unscored,
        "alerts": alerts,
        "last_scored_date": monitoring[-1]["date"] if monitoring else None,
    }


def _next_event(bundle, frame, rules):
    """The next day on which something begins that a reader sees: the page gives a reason to check it did not give the day
    before, or another model takes over. Returns the day and what it is, or None."""
    from bloodcast.dashboard import reasons  # that page imports this module

    def warnings(index):
        seen = rel.assess_snapshot(recorded_snapshot(bundle, index), rules)
        return dict(zip(seen.warnings, reasons(seen)))

    days, before = bundle["forecasts"], warnings(frame)
    for index in range(frame + 1, len(days)):
        now, said = warnings(index), []
        if new := [text[0].lower() + text[1:] for why, text in now.items() if why not in before]:
            said.append(f"trang {'có thêm một lý do cảnh báo' if before else 'bắt đầu cảnh báo'}: {' và '.join(new)}")
        if str(days[index].get("v")) != str(days[index - 1].get("v")):
            said.append(f"mô hình v{days[index]['v']} thay v{days[index - 1]['v']}")
        if said:
            return index, " và ".join(said)
        before = now
    return None


def _clear_timeline():
    for key in (
        "bc_bundle",
        "bc_frame",
        "bc_transport",
        "bc_seek_origin",
        "bc_seek_changed",
        "bc_stopped",
        "presenter",
        "demo_notice",
        "demo_error",
    ):
        st.session_state.pop(key, None)


# Streamlit takes a typed date only when the field is left with its calendar closed, so Enter does both for the reader.
_enter = st.components.v2.component("bloodcast_enter", js="""
export default function () {
  const take = event => {
    const field = event.key === "Enter" && event.target.closest?.("[data-testid=stDateInputField]");
    if (!field) return;
    event.target.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    setTimeout(() => {
      if (!field.contains(document.activeElement)) field.querySelector("[role=spinbutton]").focus();
      document.activeElement.blur();
    }, 150);
  };
  document.addEventListener("keydown", take, true);
  return () => document.removeEventListener("keydown", take, true);
}
""")


def _transport_controls(bundle, frame, direction):
    """The calendar and the player. Until a day is picked or played, the page itself stays on the current forecast."""
    state = st.session_state
    last = len(bundle["forecasts"]) - 1
    days = [row["d"] for row in bundle["forecasts"]]

    def seek(index):
        state["bc_bundle"] = bundle
        state["bc_frame"] = min(last, max(0, index))
        state.pop("bc_transport", None)
        state.pop("bc_stopped", None)

    # Keep the seek widget stable while the date advances. Updating its value
    # on timer ticks can echo a stale browser widget state as a scrub action.
    if not direction:
        state["bc_seek_origin"] = frame
    origin = state.get("bc_seek_origin", frame)
    seek_key = f"bc_seek_{origin}"

    def scrub():
        chosen = state[seek_key]
        if not chosen or chosen.isoformat() not in days:
            return
        target = days.index(chosen.isoformat())
        if state.get("bc_seek_origin") == origin and target != origin:
            seek(target)
            state["bc_seek_changed"] = True

    if direction:
        st.progress(frame / last, text=f"{date.fromisoformat(days[frame]):%d/%m/%Y}")
    if last:
        chosen = st.date_input(
            "Ngày muốn xem",
            value=date.fromisoformat(days[origin]),
            min_value=date.fromisoformat(days[0]),
            max_value=date.fromisoformat(days[-1]),
            format="DD/MM/YYYY",
            key=seek_key,
            on_change=scrub,
        )
        _enter(key="bc_enter", height=1)
        if chosen and chosen.isoformat() not in days:
            st.warning("Không có dự báo cho ngày đã chọn. Trang vẫn hiện ngày trước khi chọn.")
    if st.button("Tạm dừng" if direction else "Phát", disabled=not last):
        if direction:
            seek(frame)
        else:
            state["bc_bundle"] = bundle
            state["bc_transport"] = (0 if frame == last else frame, monotonic(), state.get("bc_speed", 1))
        st.rerun()

    with st.expander("Thêm điều khiển"):
        def change_speed():
            if direction:
                state["bc_transport"] = (frame, monotonic(), state["bc_speed"])

        st.selectbox(
            "Tốc độ", _SPEEDS, key="bc_speed", on_change=change_speed,
            format_func=lambda n: f"{n} ngày/s",
        )
        if frame == last:
            st.caption("Đang ở ngày cuối, không còn ngày nào sau đó. Chọn một ngày sớm hơn để dùng nút dưới.")
        if st.button("Đến ngày có cảnh báo mới hoặc đổi mô hình", disabled=frame == last):
            found = _next_event(bundle, frame, rel.load_rules())
            if found:
                seek(found[0])
                state["bc_stopped"] = (found[0], f"Dừng ở ngày này vì {found[1]}.")
                st.rerun()
            st.info("Từ đây đến ngày cuối không có cảnh báo mới và không đổi mô hình.")


def _describe_clock(state) -> str:
    if state.get("replay_completed"):
        return ""  # the calendar shows the last day by itself
    year = str(state.get("last_run_day") or state.get("ops_start") or "")[:4]
    seconds = int(os.getenv("DEMO_SECONDS_PER_DAY", "20"))
    pace = f"{seconds // 60} phút" if seconds % 60 == 0 else f"{seconds} giây"
    return f"Hệ thống tự chạy trên dữ liệu thật năm {year}. Mỗi {pace} tương ứng một ngày."


def show_overlay(get, render_live, render_snapshot, client):
    try:
        info = _fetch_envs(get)
    except httpx.HTTPError:
        info = {}
    options = ["prod"]
    if any(
        e["id"] == "dev" and e.get("available", True)
        for e in info.get("environments", [])
    ):
        options.append("dev")
    state = st.session_state
    if state.get("bc_env", "prod") not in options:
        _clear_timeline()
        state.pop("bc_env", None)
        state.pop("bc_view_env", None)

    transport = state.get("bc_transport")
    interval = 1 / min(4, abs(transport[2])) if transport else None

    @st.fragment(run_every=interval)
    def overlay():
        if state.pop("bc_seek_changed", False):  # before anything is drawn: never two pages at once
            st.rerun()
        control = st.container()
        bundle = state.get("bc_bundle")
        if bundle:
            transport = state.get("bc_transport")
            frame = state.get("bc_frame", 0)
            direction = 0
            if transport:
                index, started, direction = transport
                last = len(bundle["forecasts"]) - 1
                frame = min(
                    last, max(0, index + int((monotonic() - started) * direction))
                )
                state["bc_frame"] = frame
                # End at the recorded boundary without entering latest polling.
                if (direction < 0 and frame == 0) or (direction > 0 and frame == last):
                    state.pop("bc_transport", None)
                    st.rerun()
            snapshot = recorded_snapshot(bundle, frame)
            where = f"{state.get('bc_env', 'prod').title()} tại " if len(options) > 1 else ""
            st.info(
                f"Đang xem lại {where}dự báo ngày "
                f"{date.fromisoformat(str(snapshot['latest']['target_date'])[:10]):%d/%m/%Y}."
            )
            stopped = state.get("bc_stopped")
            if stopped and stopped[0] == frame:
                st.info(stopped[1])
            # Keep the outcome outside the snapshot used to assess the forecast.
            day = snapshot["latest"]["target_date"]
            actual = next((r["a"] for r in bundle["monitoring"] if r["d"] == day), None)
            render_snapshot(state.get("bc_env", "prod"), {**snapshot, "review_actual": actual})

        with (
            control,
            st.expander(
                "Xem ngày khác",
                icon=":material/schedule:",
                key="bc_clock",
                on_change="rerun",
            ) as panel,
        ):
            env = st.radio(
                "Môi trường",
                options,
                format_func=str.title,
                horizontal=True,
                key="bc_env",
                on_change=_clear_timeline,
            ) if len(options) > 1 else options[0]  # nothing to choose: no choice is shown
            if state.get("bc_view_env", "prod") != env:
                state["bc_view_env"] = env
                st.rerun()
            if bundle:
                if st.button("Mới nhất"):
                    _clear_timeline()
                    st.rerun()
                _transport_controls(bundle, frame, direction)
            elif panel.open:
                try:
                    about = get("/state", env=env)
                    recording = get("/replay/bundle", env=env, timeout=15.0)
                except httpx.HTTPError:
                    st.caption("Chưa tải được các ngày đã qua.")
                else:
                    if env == "prod" and _describe_clock(about):
                        st.caption(_describe_clock(about))
                    if recording.get("forecasts"):
                        _transport_controls(recording, len(recording["forecasts"]) - 1, 0)
                    else:
                        st.info("Chưa có dự báo nào.")
                if env == "dev":
                    if state.get("demo_error"):
                        st.error(state.pop("demo_error"))
                    elif state.get("demo_notice"):
                        st.success(state.pop("demo_notice"))
                    _render_lab_controls(
                        get, client, RULE, bool(info.get("demo_controls"))
                    )

    overlay()
    if not state.get("bc_bundle"):
        if state.get("bc_env") == "dev":
            st.info("Đang xem môi trường Dev. Thao tác tại đây không ảnh hưởng Prod.")
        render_live(state.get("bc_env", "prod"))
