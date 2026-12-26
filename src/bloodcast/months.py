"""The list of all months on the forecast page. A row opens that month below the list.

A Streamlit component like the tour (tour.py): made of local files only, in the page itself, all of it in Vietnamese.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

HTML = """
<table><thead><tr><th scope="col">Tháng</th><th scope="col">Đã dùng (túi)</th><th scope="col">Sai số trung bình (túi)</th><th scope="col">Ngày ngoài mức</th></tr></thead><tbody></tbody></table>
"""
CSS = """
*{box-sizing:border-box}
:host{color:var(--st-text-color);font-size:14px;line-height:1.35}
table{width:100%;border-collapse:collapse;margin-bottom:12px}
th,td{padding:0 4px;height:40px;border-bottom:1px solid var(--st-border-color);text-align:right;font-weight:400}
thead th{font-size:13px;vertical-align:bottom;padding-bottom:6px;opacity:.75}
th:first-child{text-align:left}
tbody td{white-space:nowrap}
tbody tr{cursor:pointer}
@media(hover:hover){tbody tr:hover{background:var(--st-secondary-background-color)}}
tr[aria-current] td,tr[aria-current] button{font-weight:700}
small{display:inline-block;width:100%;font-size:12px;opacity:.75;text-decoration:none}
button{font:inherit;color:inherit;background:none;border:0;padding:0;min-height:40px;width:100%;text-align:left;text-decoration:underline;cursor:pointer}
button:focus-visible{outline:3px solid #2f80ed;outline-offset:2px}
"""
CHOSEN = "bc_month_chosen"

_component = st.components.v2.component("bloodcast_months", html=HTML, css=CSS, js=Path(__file__).with_name("months.js").read_text(encoding="utf-8"))


def _picked() -> None:
    st.session_state[CHOSEN] = st.session_state["bc_months"].get("month")


def choose(months: list[dict]) -> str:
    """Draw the list, newest first, and return the month to open."""
    names = [month["month"] for month in months]
    chosen = st.session_state.get(CHOSEN)
    chosen = chosen if chosen in names else names[0]
    _component(key="bc_months", data={"months": months, "chosen": chosen}, on_month_change=_picked)
    return chosen
