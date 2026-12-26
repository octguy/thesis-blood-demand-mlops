"""The forecast page (Streamlit). Reads the forecasts through the API; what it says about them is worked out in reliability.py.

Content, wording and layout: docs/giao-thuc-do-tin-cay.md, part I.
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Any

import httpx
import pandas as pd
import streamlit as st

from bloodcast import months, tour
from bloodcast import reliability as rel
from bloodcast.ops.store import SNAPSHOT_DAYS

API = os.environ.get("BLOODCAST_API_URL", "http://127.0.0.1:8000")
REFRESH = os.environ.get("DASHBOARD_REFRESH", "10s")

UNIT = "túi"
WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
CONCLUSION = {
    rel.NONE: "Chưa có kết luận",
    rel.CHECK: "Cần kiểm tra thêm",
    rel.FEW: "Chưa đủ ngày để nhận xét",
    rel.CALM: "Chưa có cảnh báo",
}
WHERE = {rel.INSIDE: "trong mức", rel.ABOVE: "cao hơn", rel.BELOW: "thấp hơn"}
MARK = {rel.INSIDE: "✓", rel.ABOVE: "▲", rel.BELOW: "▼"}

COLOURS = {
    "light": {"text": "#262b36", "muted": "#5b6472", "border": "#d9dde3", "card": "#ffffff", "inside": "#4a9d70", "above": "#c62828",
              "below": "#6b7482", "warning": "#b45309", "warning-text": "#7a4200", "warning-surface": "#fdf0d5"},
    "dark": {"text": "#f4f3f1", "muted": "#b3b1ac", "border": "#3b3a37", "card": "#201f1d", "inside": "#3f8f64", "above": "#ff6b6b",
             "below": "#b3b1ac", "warning": "#fbbf24", "warning-text": "#ffd98a", "warning-surface": "#3b2c0b"},
}
# st.html keeps no <svg>, so the sign is a mask filled with the colour of the warning.
SIGN = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cmask id='m'%3E%3Crect width='24' height='24' fill='white'/%3E"
        "%3Cpath d='M12 9.5v5' stroke='black' stroke-width='2.2' stroke-linecap='round'/%3E%3Ccircle cx='12' cy='17.6' r='1.25'/%3E%3C/mask%3E"
        "%3Cpath mask='url(%23m)' d='M12 3 1.8 20.5h20.4Z' stroke='black' stroke-width='1.6' stroke-linejoin='round'/%3E%3C/svg%3E")
STYLE = """
[data-testid="stMainBlockContainer"]{padding-top:3.75rem}
.bc{border:1px solid var(--border);border-radius:10px;background:var(--card);color:var(--text);padding:20px 20px 16px;font-size:14px;line-height:1.4}
.bc *{box-sizing:border-box}
.bc .d{font-weight:600;font-size:17px;margin-bottom:12px}
.bc .g{display:grid;grid-template-columns:1.4fr 1fr 1fr;gap:16px;align-items:start;margin-bottom:18px}
.bc .g>div{padding-top:10px}.bc .g .f{padding:10px 12px;margin-left:-12px;border-radius:8px}
.bc .l,.bc .x{font-size:13px;color:var(--muted)}.bc .x b{display:block}
.bc .n{font-weight:650;line-height:1.25;white-space:nowrap;font-size:25px}.bc .n span{font-size:14px;font-weight:400}.bc .f .n{font-size:34px}
.bc .f.warning{background:var(--warning-surface)}
.bc .f.warning .n,.bc .f.warning .l,.bc .f.warning .x{color:var(--warning-text)}
.bc .n .sign{display:inline-block;width:30px;height:30px;vertical-align:-4px;margin-right:6px;background:var(--warning);-webkit-mask:url("SIGN") center/contain no-repeat;mask:url("SIGN") center/contain no-repeat}
.bc .h{font-size:13px;font-weight:600;margin-bottom:6px}
.bc .m{display:grid;grid-template-columns:1.4fr 1fr 1fr;gap:16px;margin-bottom:18px;font-size:13px;color:var(--muted)}
.bc .w{white-space:nowrap}
.bc .m b{display:block;font-size:18px;line-height:1.3;color:var(--text)}
.bc .p{display:flex;gap:3px;height:42px;align-items:center}.bc .p u{flex:1}.bc .p i{flex:1;height:12px;border-radius:2px;background:var(--inside)}
.bc .p i.above{background:var(--above);transform:translateY(-13px)}.bc .p i.below{background:var(--below);transform:translateY(13px)}
.bc .a{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin:3px 0 8px}
.bc .p i.empty{background:none;border:1px dashed var(--below)}
.bc .k{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:13px}
.bc .k s{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;background:var(--inside)}
.bc .k s.above{background:var(--above)}.bc .k s.below{background:var(--below)}
.bc .skip{font-size:13px;color:var(--muted);margin-top:6px}
.bm{color:var(--text);font-size:14px;line-height:1.35}
.bm .d{font-weight:600;font-size:17px;margin-bottom:8px}
.bm dl{display:grid;grid-template-columns:auto 1fr;gap:3px 14px;margin:0 0 12px;padding:0}.bm dt,.bm dd{margin:0;padding:0;font-size:14px;line-height:1.4}.bm dt{color:var(--muted);font-weight:400}.bm dd{font-weight:600}
.bm table{width:100%;border-collapse:collapse}
.bm th,.bm td{padding:6px 4px;border:0;border-bottom:1px solid var(--border);text-align:right;vertical-align:top}
.bm th{font-size:13px;font-weight:400;color:var(--muted);vertical-align:bottom}.bm tbody th{font-size:14px;color:var(--text)}
.bm th:first-child,.bm td.r,.bm th.r{text-align:left}.bm td.w{white-space:nowrap}.bm td.r{padding-left:14px}
.bm .out td,.bm .out th{background:var(--warning-surface);color:var(--warning-text);font-weight:600}
.bm .r i{display:inline-block;width:1.2em;font-style:normal}
@media(max-width:560px){.bc .g{grid-template-columns:1fr 1fr;gap:8px 16px}.bc .f{grid-column:1/-1}.bc .m{grid-template-columns:1fr 1fr 1fr;gap:10px}.bc .n{font-size:22px}.bc{padding:16px 14px 14px}.bm{font-size:13px}.bm tbody th{font-size:13px}.bm th,.bm td{padding:6px 2px}.bm td.r{padding-left:8px}}
""".replace("SIGN", SIGN)


@lru_cache(maxsize=1)
def _rules() -> rel.Rules:
    return rel.load_rules()


def follows_calendar(state: dict) -> bool:
    """Whether forecast dates can be compared with today's date."""
    # A live run can retain the simulation cutoff from its bootstrap config.
    mode = state.get("run_mode")
    return mode == "live" or (mode is None and not state.get("ops_end"))


def _decimal(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _bags(value: float | None) -> str:
    return "chưa có" if value is None else f"{value:,.0f} {UNIT}".replace(",", ".")


def _dates(days) -> str:
    """01/03, 05/03–09/03: neighbours are one stretch."""
    stretches: list[list[pd.Timestamp]] = []
    for day in days:
        if stretches and day - stretches[-1][-1] == rel.DAY:
            stretches[-1].append(day)
        else:
            stretches.append([day])
    return ", ".join(f"{s[0]:%d/%m}" + (f"–{s[-1]:%d/%m}" if len(s) > 1 else "") for s in stretches)


def _left_out(days) -> str:
    return f"Không tính {_dates(days)} vì chưa có số."


def reason(seen: rel.Reliability) -> str:
    """Why the page says what it says; nothing more to say without a warning."""
    said = {rel.OFTEN_ABOVE: "Gần đây nhu cầu hay cao hơn mức đã báo",
            rel.HIGH_ERROR: f"{len(seen.days)} ngày gần nhất dự báo sai nhiều hơn bình thường",
            rel.WORSE_YEAR: f"Trong {seen.compared_days} ngày so được, dự báo sai nhiều hơn cách lấy trung bình 7 ngày"}
    if seen.warnings:
        return "<br>".join(said[why] for why in seen.warnings)
    if seen.missing == "yesterday":
        return f"Chưa có số của hôm qua ({seen.target - rel.DAY:%d/%m})"
    if seen.missing == "forecast":
        return "Chưa có dự báo cho ngày mai" + (f". Dự báo mới nhất là cho ngày {seen.target:%d/%m/%Y}" if seen.target is not None else "")
    return ""


def against_the_average(seen: rel.Reliability) -> str:
    """The last line, in the direction of the result."""
    ours, simple = seen.error_year, seen.average_error_year
    if not seen.compared_days:
        return "Chưa có ngày nào so được với cách lấy trung bình 7 ngày."
    how = "ít hơn" if ours < simple else "nhiều hơn" if ours > simple else "ngang với"
    digits = 1 if ours == simple or _decimal(ours) != _decimal(simple) else 2
    return (f"Trong {seen.compared_days} ngày so được, dự báo sai {how} cách lấy trung bình 7 ngày: "
            f"{_decimal(ours, digits)} so với {_decimal(simple, digits)} {UNIT}." + _interval(seen))


def _interval(seen: rel.Reliability) -> str:
    if seen.extra is None:
        return ""
    if seen.compared_days < 2 * _rules().bootstrap["block_days"]:
        return " Còn quá ít ngày để nói chênh lệch này có chắc hay không."
    low, high = seen.extra
    sure = "Khoảng này chứa 0 nên chưa chắc có chênh lệch thật." if low <= 0 <= high else "Khoảng này không chứa 0."
    more = f"{seen.error_year - seen.average_error_year:+.2f} {UNIT}, khoảng tin cậy 95% từ {low:+.2f} đến {high:+.2f}".replace(".", ",").replace("-", "−")
    return f" Sai số của dự báo trừ sai số của trung bình 7 ngày: {more}. {sure}"


def _strip(seen: rel.Reliability) -> str:
    n = len(seen.days)
    if not n:
        return '<div class="h" role="heading" aria-level="3">Nhu cầu thật có nằm trong mức đã báo không?</div><div class="x">Chưa có ngày nào để so.</div>'
    first, last, empty = seen.days[0].date, seen.days[-1].date, max(0, _rules().window_days - n)
    cells, before = '<i class="empty"></i>' * empty, first - rel.DAY
    for day in seen.days:
        cells += "<u></u>" if day.date - before > rel.DAY else ""  # a skipped day leaves a gap
        cells += f'<i class="{day.where}" title="{day.date:%d/%m}: {day.demand:.0f} {UNIT}, {WHERE[day.where]}"></i>'
        before = day.date
    left, right = f"{first:%d/%m}", f"{last:%d/%m}"
    if empty:
        left, right = "ô trống: chưa có ngày", left if n == 1 else f"{left} – {right}"
    most = ""
    if seen.above:
        most = f", vượt mức cao đã báo nhiều nhất {seen.largest_above:.0f} {UNIT}"
    skipped = f'<div class="skip">{_left_out(seen.skipped)}</div>' if seen.skipped else ""
    spoken = f"Từ {first:%d/%m} đến {last:%d/%m}: {seen.inside} ngày trong mức, {seen.above} ngày cao hơn, {seen.below} ngày thấp hơn"
    return f"""<div class="h" role="heading" aria-level="3">{n} ngày gần nhất, nhu cầu thật có nằm trong mức đã báo không?</div>
<div class="p" role="img" aria-label="{spoken}">{cells}</div>
<div class="a"><span>{left}</span><span>{right}</span></div>
<div class="k"><span><s class="inside"></s>Trong mức: <b>{seen.inside} ngày</b></span><span><s class="above"></s>Cao hơn: <b>{seen.above} ngày</b>{most}</span><span><s class="below"></s>Thấp hơn: <b>{seen.below} ngày</b></span></div>{skipped}"""


def _colours(mode: str) -> str:
    return ";".join(f"--{name}:{value}" for name, value in COLOURS[mode].items())


def card(seen: rel.Reliability, mode: str = "light") -> str:
    """The page itself. Every value is a number or a date, so nothing from the store can become markup."""
    warned, day, n = bool(seen.warnings), seen.target, len(seen.days)
    weekday, monday = WEEKDAYS[day.day_of_week], rel.last_monday(day)
    sign = '<span class="sign" role="img" aria-label="Cảnh báo"></span>' if warned else ""
    over = "&nbsp;" if not n else f"mới có {n} ngày" if n < rel.ENOUGH_DAYS else f"{n} ngày gần nhất"
    box = "f warning" if warned else "f"
    often = "mục tiêu: 8 trong 10 ngày nằm trong mức này" if warned else "khoảng 8 trong 10 ngày nằm trong mức này"
    error = "chưa có" if seen.error is None else f"{_decimal(seen.error)} <span>{UNIT}</span>"
    return f"""<style>{STYLE}</style><div class="bc" style="{_colours(mode)}">
<div class="d" role="heading" aria-level="2"><span class="when">{weekday}, {day:%d/%m/%Y}</span></div><div class="g">
<div class="{box}"><div class="l">Dự kiến dùng</div><div class="n">{sign}{seen.bags:.0f} <span>{UNIT}</span></div><div class="x"><b>{CONCLUSION[seen.conclusion]}</b>{reason(seen)}</div></div>
<div class="error"><div class="l">Sai số trung bình</div><div class="n">{error}</div><div class="x">{over}</div></div>
<div class="range"><div class="l">Có thể thấp đến – cao đến</div><div class="n">{seen.lower:.0f} – {seen.upper:.0f} <span>{UNIT}</span></div><div class="x">{often}</div></div></div>
<div class="h" role="heading" aria-level="3">Lịch sử nhu cầu gần nhất</div><div class="m"><div><b>{_bags(seen.last_seven)}</b>Trung bình 7 ngày qua</div><div><b>{_bags(seen.last_week)}</b>Trung bình tuần trước <span class="w">({monday:%d/%m}–{monday + 6 * rel.DAY:%d/%m})</span></div><div><b>{_bags(seen.same_weekday)}</b>{weekday} tuần trước ({day - 7 * rel.DAY:%d/%m})</div></div>
{_strip(seen)}
</div>"""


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


def _days_table(days: pd.DataFrame) -> str:
    """Every day of the month. All numbers of a row are whole bags, so the reader can check one against the other."""
    lines = []
    for date, day in days.iterrows():
        known, issued, place = pd.notna(day["actual"]), pd.notna(day[["forecast", "lower", "upper"]]).all(), day["where"]
        used = forecast = said = missed = "chưa có"
        if known:
            used = f"{day['actual']:.0f}"
        if issued:
            bags = rel.whole_forecast(day["forecast"], day["lower"], day["upper"])
            forecast, said = f"{bags:.0f}", f"{day['lower']:.0f} – {day['upper']:.0f}"
        if place and issued:
            missed = str(abs(int(used) - int(forecast)))
        result = f'<i aria-hidden="true">{MARK[place]}</i>{WHERE[place]}' if place else "không tính"
        outside = ' class="out"' if place in (rel.ABOVE, rel.BELOW) else ""
        lines.append(f'<tr{outside}><th scope="row">{date:%d/%m}</th><td>{used}</td><td>{forecast}</td><td class="w">{said}</td>'
                     f'<td class="r">{result}</td><td>{missed if place and issued else "–"}</td></tr>')
    return ('<table><thead><tr><th scope="col">Ngày</th><th scope="col">Đã dùng</th><th scope="col">Dự kiến</th><th scope="col">Mức đã báo</th>'
            f'<th scope="col" class="r">Kết quả</th><th scope="col">Lệch</th></tr></thead><tbody>{"".join(lines)}</tbody></table>')


def _counted(days: pd.DataFrame) -> str:
    return f"{int(days['actual'].notna().sum())}/{len(days)} ngày có số"


def _short_of_a_month(days: pd.DataFrame) -> str:
    """Why this month cannot simply be compared with the others."""
    first, last = days.index[0], days.index[-1]
    notes = [f"từ {first:%d/%m}"] * (not first.is_month_start) + [f"đến {last:%d/%m}"] * (not last.is_month_end)
    return ", ".join(notes + [f"thiếu {days['actual'].isna().sum()} ngày"] * bool(days["actual"].isna().any()))


def month_page(name: str, days: pd.DataFrame, mode: str = "light") -> str:
    total, error, outside = rel.month_totals(days)
    first, last = days.index[0], days.index[-1]
    part = "" if first.is_month_start and last.is_month_end else f" (từ {first:%d/%m} đến {last:%d/%m})"
    missing = days.index[days["actual"].isna()]
    mae = "chưa có" if error is None else f"{_decimal(error)} {UNIT}"
    counted = _counted(days) + (f". {_left_out(missing)}" if len(missing) else "")
    return f"""<style>{STYLE}</style><div class="bm" style="{_colours(mode)}"><div class="d" role="heading" aria-level="3">Tháng {name}{part}</div>
<dl><dt>Đã dùng</dt><dd>{_bags(total)}</dd><dt>Sai số trung bình trong tháng</dt><dd>{mae}</dd>
<dt>Ngoài mức đã báo</dt><dd>{outside} ngày</dd><dt>Số liệu</dt><dd>{counted}</dd></dl>
{_days_table(days)}</div>"""


def _monthly(snap: dict, target: pd.Timestamp) -> None:
    with st.expander("Xem theo tháng", on_change="rerun") as panel:
        if not panel.open:
            return
        rows = pd.DataFrame([*(snap.get("monitoring") or []), *(snap.get("unscored") or [])])
        history = rel.monthly_history(rows, target)
        if history.empty:
            st.caption("Chưa có ngày nào trước ngày dự báo.")
            return
        names = history.index.strftime("%m/%Y")
        by_month = {name: history[names == name] for name in names.unique()[::-1]}
        overview = []
        for name, days in by_month.items():
            total, error, outside = rel.month_totals(days)
            overview.append({"month": name, "note": _short_of_a_month(days), "used": _bags(total).removesuffix(f" {UNIT}"),
                             "error": "chưa có" if error is None else _decimal(error), "outside": outside})
        chosen = months.choose(overview)
        with st.container(key="bc_month_days"):
            st.html(month_page(chosen, by_month[chosen], _mode()))


def overlay_on() -> bool:
    """The presenter's version of the page, for technical readers. Hospital staff never have it."""
    return os.getenv("BLOODCAST_DEMO_OVERLAY") == "1"


def _definitions(seen: rel.Reliability, policy: dict) -> None:
    rules = _rules()
    often = f"ít nhất {rules.alert_level} ngày vượt mức cao trong {rules.window_days} ngày vừa chấm"
    if rel.system_counts(policy):
        often = (f"hệ thống đang mở cảnh báo vượt mức cao (`{rel.ABOVE_ALERT}`) khi ra dự báo này: ít nhất {policy[rel.ABOVE_ALERT]} ngày trong "
                 f"{policy.get('window_days', rules.window_days)} ngày vừa chấm, theo cấu hình của hệ thống")
    with st.expander("Định nghĩa kỹ thuật"):
        st.markdown("""
**Dự kiến dùng** là trung vị nhu cầu ước tính cho ngày ghi trên thẻ, dùng thông tin đến hết hôm trước.

**Mức thấp – cao** đi từ phân vị 10% đến phân vị 90% của nhu cầu, tức là đặt ra để khoảng 8 trong 10 ngày nằm trong mức này.
Nhu cầu được so với mức chưa làm tròn. Trang ghi số nguyên nhỏ nhất và lớn nhất nằm trong mức đó; vì nhu cầu là số túi nguyên nên so với hai số đang hiện cũng cho cùng kết quả.

**Dự báo đầu tiên** đến từ mô hình huấn luyện bằng số liệu có trước ngày bắt đầu vận hành. Sai số và số ngày trong mức chỉ tính từ ngày bắt đầu, nên lúc đầu còn ít ngày.

**Sai số trung bình** là trung bình số túi chênh lệch giữa dự báo và thực tế, dù cao hay thấp, tính trước khi làm tròn.
Trên thẻ là 28 ngày gần nhất có cả số đã dùng và dự báo; ngày thiếu bị bỏ qua, nên 28 ô có thể kéo dài hơn 28 ngày lịch. Trong "Xem theo tháng" là các ngày của tháng đó. Cột "Lệch" lấy từ hai số đã làm tròn trong cùng hàng.

**Cần kiểm tra thêm** hiện khi có ít nhất một lý do:
- {often};
- hệ thống đang mở cảnh báo sai số (`error_too_high`) khi ra dự báo này: pinball trung bình của cửa sổ giám sát vượt ngưỡng trong cấu hình. Cấu hình không có ngưỡng này thì lý do này không bao giờ hiện;
- đã so đủ 365 ngày và dự báo sai nhiều hơn rõ ràng so với cách lấy trung bình 7 ngày: toàn bộ khoảng tin cậy 95% của phần sai số tăng thêm nằm trên 0.

**Chưa có cảnh báo** chỉ có nghĩa là không có lý do nào ở trên, không có nghĩa là dự báo sẽ đúng. **Chưa đủ ngày để nhận xét** là mới có dưới 7 ngày để chấm. **Chưa có kết luận** là thiếu dự báo hoặc thiếu số của hôm qua.

**Ngày thiếu số:** để tính dự báo cho các ngày sau, mô hình dùng tạm số của cùng thứ tuần trước; nếu số đó cũng thiếu thì dùng số của ngày liền trước. Số tạm không dùng để huấn luyện hay chấm điểm, và không hiện trên trang.

**So với trung bình 7 ngày** chỉ tính ngày có đủ số của cả 7 ngày liền trước. {difference}
""".format(often=often, difference=against_the_average(seen)))


def _entry_link(env: str) -> None:
    url = os.getenv("BLOODCAST_ENTRY_URL", "").strip() if env == "prod" else ""
    if url.startswith(("https://", "http://")):
        st.link_button("Nhập số túi đã dùng", url, type="tertiary")


def _render_dashboard_body(env: str, snap: dict[str, Any]) -> None:
    state = snap.get("state") or {}
    today = pd.Timestamp.today() if follows_calendar(state) else None
    seen = rel.assess_snapshot(snap, _rules(), today, interval=overlay_on())
    if seen.target is None:
        st.info(f"{CONCLUSION[seen.conclusion]}: {reason(seen)[0].lower()}{reason(seen)[1:]}.")
        _entry_link(env)
        return

    target, show = state.get("target_series"), state.get("display") or {}
    with st.container(horizontal=True, vertical_alignment="center", gap="small", key="bc_title"):
        st.subheader(f"Dự báo nhu cầu {'tiểu cầu' if target == 'platelet_total' else show.get('series_label') or target or 'máu'}", anchor=False, width="content")
        tour.show(seen, f"{WEEKDAYS[seen.target.day_of_week]}, {seen.target:%d/%m/%Y}")
    st.caption("Không phải số lượng cần đặt hàng.")
    if "review_actual" in snap:
        actual = snap["review_actual"]
        if actual is None:
            st.write(f"Nguồn chưa có số thực tế ngày {seen.target:%d/%m/%Y}.")
        else:
            where = {rel.INSIDE: "trong", rel.ABOVE: "cao hơn", rel.BELOW: "thấp hơn"}[str(rel.where(actual, seen.lower, seen.upper))]
            st.write(f"**Thực tế ngày {seen.target:%d/%m} (biết sau khi dự báo): {_bags(actual)}**, {where} mức đã báo.")
    st.html(card(seen, _mode()))
    _entry_link(env)
    if overlay_on():
        _definitions(seen, state.get("policy") or {})
    with st.container(key="bc_month"):
        _monthly(snap, seen.target)


def _render_live(env: str) -> None:
    # Only this small fragment runs on a timer. Keep the page mounted
    # until the snapshot changes or the date rolls over (freshness warning).
    displayed = None

    @st.fragment(run_every=REFRESH)
    def poll() -> None:
        nonlocal displayed
        try:
            snap = get("/snapshot", env=env, days=SNAPSHOT_DAYS, timeout=10.0)
        except httpx.HTTPError as exc:
            logging.getLogger(__name__).warning("The forecast could not be read: %s", exc)
            st.warning("Chưa tải được dự báo. Đang thử lại.")
            snap = None
        current = (pd.Timestamp.today().date(), snap)
        if displayed is not None and displayed != current:
            st.rerun()
        displayed = current

    poll()
    if displayed is not None and displayed[1] is not None:
        _render_dashboard_body(env, displayed[1])


def page() -> None:
    if overlay_on():
        from bloodcast.replay_player import show_overlay

        show_overlay(get, _render_live, _render_dashboard_body, _http_client)
    else:
        _render_live("prod")


if __name__ == "__main__":
    st.set_page_config(
        page_title="Dự báo nhu cầu máu", page_icon="🩸",
        layout="centered", initial_sidebar_state="collapsed",
    )
    page()
