"""Illustrative platelet outreach discussion for the one-day forecast page."""

import math
import re

import streamlit as st

from bloodcast import reliability as rel

RISE_PERCENT = 20


def decision(low: int, median: int, high: int, supply: int) -> tuple[str, str]:
    """Only after a rise and explicit confirmation of hypothetical supply."""
    if supply >= high:
        return "Chưa cần vận động theo kịch bản này", f"{supply} túi đủ cả ở mức cao ({high} túi)."
    if supply >= median:
        return "Theo dõi thêm, chưa đề xuất vận động", (
            f"{supply} túi đủ ở mức dự kiến nhưng sẽ thiếu {high - supply} túi nếu nhu cầu đạt mức cao."
        )
    uncertainty = (
        f"Ngay ở mức thấp cũng thiếu {low - supply} túi." if supply < low
        else f"Nếu chỉ dùng {low} túi như mức thấp thì nguồn cung vẫn đủ."
    )
    return "Cân nhắc vận động hiến tiểu cầu", (
        f"Với {supply} túi, còn thiếu {median - supply} túi so với dự kiến. {uncertainty} "
        "Điều phối viên cần xác minh tồn kho, lịch nhận và thời gian xử lý trước khi quyết định."
    )


def show(seen: rel.Reliability, snap: dict, env: str) -> None:
    state = snap.get("state") or {}
    if state.get("target_series") != "platelet_total":
        return

    with st.expander("Mô phỏng vận động hiến tiểu cầu", key="bc_donation"):
        day, previous = seen.target, seen.same_weekday
        if (seen.missing or day is None or state.get("last_run_day") != str(day.date())
                or state.get("run_mode") not in ("demo", "replay", None) or snap.get("pending_totals")):
            st.info("Chưa thể đánh giá. Kiểm tra ngày dự báo và số liệu mới nhất.")
            return
        if previous is None or not math.isfinite(previous) or previous <= 0 or not previous.is_integer():
            st.info(f"Chưa có số túi hợp lệ để so sánh với cùng thứ tuần trước ({day - 7 * rel.DAY:%d/%m/%Y}).")
            return
        if seen.conclusion != rel.CALM or not 0 <= seen.lower <= seen.bags <= seen.upper:
            st.info("Chưa đề xuất vận động. Cần kiểm tra độ tin cậy của dự báo trên thẻ.")
            return

        low, median, high = int(seen.lower), int(seen.bags), int(seen.upper)
        baseline = int(previous)
        change = median - baseline
        percent = f"{100 * change / baseline:+.1f}".replace(".", ",")
        st.markdown(
            f"**{day:%d/%m/%Y} · Dự kiến {median} túi**  \n"
            f"Cùng thứ tuần trước ({day - 7 * rel.DAY:%d/%m}) đã dùng {baseline} túi. "
            f"Chênh lệch **{change:+d} túi ({percent}%)**."
        )
        st.caption(
            f"Ngưỡng minh họa, chưa kiểm định lâm sàng. Chỉ cân nhắc khi dự báo tăng ít nhất {RISE_PERCENT}% "
            "và nguồn cung giả định thấp hơn mức dự kiến."
        )
        if 100 * change < RISE_PERCENT * baseline:
            st.info("Chưa đề xuất vận động. Mức dự kiến chưa đạt ngưỡng tăng. Tiếp tục theo dõi nguồn cung.")
            return

        # A changed forecast or comparison must never inherit a confirmed supply.
        key = f"donation_{env}_{'review_actual' in snap}_{day.date()}_{baseline}_{low}_{median}_{high}"
        confirmed = f"{key}_confirmed"
        value = st.text_input(
            "Giả định có bao nhiêu túi dùng được trước khi phát sinh nhu cầu?",
            placeholder="Chỉ nhập số giả định, không nhập dữ liệu thật",
            autocomplete="off", key=key, disabled=st.session_state.get(confirmed, False),
        )
        if not value:
            st.info("Nhu cầu dự kiến tăng cao. Kiểm tra tồn kho và các đợt nhận kịp thời trước khi cân nhắc vận động.")
        elif not re.fullmatch(r"[0-9]{1,6}", value):
            st.warning("Nhập số túi nguyên từ 0 đến 999999, không dùng dấu phân cách.")
        elif st.checkbox(f"Xác nhận giả định có {int(value)} túi", key=confirmed):
            title, why = decision(low, median, high, int(value))
            st.info(f"**{title}**  \n{why}")
        else:
            st.caption("Xác nhận số túi giả định để xem kết quả. Bỏ chọn để sửa.")
        st.caption(
            "Mô phỏng điều phối, không phải tư vấn y tế hay chỉ tiêu thu nhận. "
            "Không gửi lời mời. Túi mới hiến có thể chưa kịp sử dụng."
        )
