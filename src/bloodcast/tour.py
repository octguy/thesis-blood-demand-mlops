"""The guided tour of the forecast page: four plain sentences, each pointing at the real place on the page.

It is a Streamlit component (st.components.v2), which lives in the page itself and not in an iframe, so it can see and
scroll to the card. It is made of local files only, and needs nothing from outside the hospital network.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from bloodcast import reliability as rel

BUTTON = "Hướng dẫn nhanh"
IN_RANGE = "khoảng 8 trong 10 ngày nằm trong mức này"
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
.text button{display:inline;min-height:0;padding:0;border:0;border-radius:3px;text-align:left;text-decoration:underline}
.next{margin-left:auto;background:var(--st-text-color);color:var(--st-background-color)}
"""


def steps(seen: rel.Reliability, day: str) -> list[dict]:
    """The sentences, with the numbers now on the page. A string in spots is a place on the page; {say, spot} in a text names one."""
    n = len(seen.days)
    error = f"{seen.error:.1f}".replace(".", ",") if n else ""
    return [
        {"spots": [[".bc .when", ".bc .f"]],
         "text": [f"Đây là số túi dự kiến sẽ dùng trong ngày ghi ở đầu thẻ: {seen.forecast:.0f} túi cho {day}."]},
        {"spots": [[".bc .range"]],
         "text": [f"Khoảng 8 trong 10 ngày, số túi thật sự dùng nằm trong mức {seen.lower:.0f}\u00a0–\u00a0{seen.upper:.0f}; những ngày còn lại có thể thấp hơn hoặc cao hơn."]},
        {"spots": [[".bc .error"]],
         "text": [f"Dự báo thường lệch khoảng {error} túi, cao hơn hoặc thấp hơn; đây là trung bình của {n} ngày gần nhất đã có số thật."
                  if n else "Ô này cho biết dự báo thường lệch bao nhiêu túi; hiện chưa có ngày nào có số thật để tính."]},
        {"spots": [[".st-key-bc_month"], [".st-key-bc_entry"]],
         "text": ["Muốn xem một ngày đã qua, mở ", {"say": "Xem theo tháng", "spot": 0},
                  "; số túi đã dùng thì nhập ở trang riêng, xem ", {"say": "dòng ở phía trên thẻ", "spot": 1}, "."]},
    ]


_component = st.components.v2.component("bloodcast_tour", html=HTML, css=CSS, js=Path(__file__).with_name("tour.js").read_text(encoding="utf-8"))


def show(seen: rel.Reliability, day: str) -> None:
    _component(key="bc_tour", data={"steps": steps(seen, day)})
