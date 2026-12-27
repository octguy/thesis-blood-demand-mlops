"""The guided tour of the forecast page: four plain sentences, each pointing at the real place on the page.

It is a Streamlit component (st.components.v2), which lives in the page itself and not in an iframe, so it can see and
scroll to the card. It is made of local files only, and needs nothing from outside the hospital network.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from bloodcast import reliability as rel

BUTTON = "Hướng dẫn nhanh"
HTML = f"""
<div class="bar"><button type="button" class="start" aria-haspopup="dialog" aria-expanded="false">{BUTTON}</button>
<span class="offer" hidden>Lần đầu xem trang này? Có 4 bước ngắn.<button type="button" class="skip">Bỏ qua</button></span></div>
<div class="layer" popover="manual" hidden><div class="ring" hidden></div>
<div class="panel" role="dialog" aria-label="{BUTTON}">
<div class="head"><span class="count"></span><button type="button" class="close" aria-label="Đóng hướng dẫn">Đóng</button></div>
<p class="text" aria-live="polite"></p>
<div class="move"><button type="button" class="back">Quay lại</button><button type="button" class="next">Tiếp</button></div></div></div>
"""
CSS = """
[hidden]{display:none!important}
*{box-sizing:border-box}
button{font:inherit;color:inherit;background:none;border:1px solid var(--st-border-color);border-radius:8px;min-height:44px;padding:6px 16px;cursor:pointer}
button:focus-visible{outline:3px solid #2f80ed;outline-offset:2px}
.bar{display:flex;flex-wrap:wrap;align-items:center;gap:4px 14px;font-size:14px;color:var(--st-text-color)}
.offer button{border:0;text-decoration:underline;padding:6px 10px}
.layer{position:fixed;inset:0;width:auto;height:auto;margin:0;padding:0;border:0;background:none;overflow:hidden;pointer-events:none;z-index:1000000}
.ring{position:fixed;border-radius:10px;outline:3px solid #2f80ed;box-shadow:0 0 0 200vmax rgba(0,0,0,.4)}
.panel{position:fixed;left:50%;bottom:10px;transform:translateX(-50%);width:min(480px,calc(100vw - 20px));padding:10px 16px 14px;pointer-events:auto;
border:1px solid var(--st-border-color);border-radius:12px;background:var(--st-background-color);color:var(--st-text-color);box-shadow:0 4px 24px rgba(0,0,0,.35);font-size:16px;line-height:1.45}
.panel.top{bottom:auto;top:10px}
.head,.move{display:flex;justify-content:space-between;align-items:center}
.head .close{border:0;margin-right:-10px;padding:6px 10px}
.text{margin:2px 0 12px}
.next{margin-left:auto;background:var(--st-text-color);color:var(--st-background-color)}
"""


def steps(seen: rel.Reliability, day: str, reference_mae: float | None = None) -> list[dict]:
    """The sentences, with the numbers now on the page, and the places they talk about."""
    n, bags = len(seen.days), "\u00a0túi"
    error = f"{seen.error:.1f}".replace(".", ",") if n else ""
    usual = "" if reference_mae is None else f" Bình thường khoảng {reference_mae:.1f}".replace(".", ",") + f"{bags}."
    limits = f"{seen.lower:.0f}\u00a0–\u00a0{seen.upper:.0f}{bags}"
    history = f"{seen.inside} trong {n} ngày gần nhất nằm trong mức đã báo cho từng ngày. " if n else ""
    return [
        {"places": [".bc .when", ".bc .f"],
         "text": f"Đây là số túi dự kiến sẽ dùng trong ngày ghi ở đầu thẻ: {seen.bags:.0f}{bags} cho {day}."
         + (" Ô màu vàng: lý do ghi ngay dưới con số." if seen.warnings else "")},
        {"places": [".bc .error"],
         "text": f"Trong {n} ngày gần nhất, dự báo lệch trung bình {error}{bags}, cao hơn hoặc thấp hơn.{usual}"
         if n else "Ô này cho biết dự báo lệch trung bình bao nhiêu túi; hiện chưa có ngày nào để tính."},
        {"places": [".bc .range"],
         "text": f"Ngày {seen.target:%d/%m} có thể dùng {limits}. {history}Mục tiêu là 8 trong 10 ngày."},
        {"places": [".st-key-bc_month summary"], "text": "Muốn xem lịch sử dự đoán, mở Xem theo tháng."},
    ]


_component = st.components.v2.component("bloodcast_tour", html=HTML, css=CSS, js=Path(__file__).with_name("tour.js").read_text(encoding="utf-8"))


def show(seen: rel.Reliability, day: str, reference_mae: float | None = None) -> None:
    _component(key="bc_tour", data={"steps": steps(seen, day, reference_mae)}, width="content")
