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

from bloodcast import donation, hospital, months, tour
from bloodcast import reliability as rel
from bloodcast.ops.outlook import HORIZONS, WEEKS
from bloodcast.ops.store import SNAPSHOT_DAYS
from bloodcast.run_tags import rule_words

API = os.environ.get("BLOODCAST_API_URL", "http://127.0.0.1:8000")
REFRESH = os.environ.get("DASHBOARD_REFRESH", "10s")

UNIT = "túi"
MISSING = "–"
WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
CONCLUSION = {
    rel.NONE: "Chưa có kết luận",
    rel.CHECK: "Cần kiểm tra thêm",
    rel.FEW: "Chưa đủ ngày để nhận xét",
    rel.CALM: "Chưa có cảnh báo sai số",
    rel.SILENT: "",  # this system does not watch its error, so the page says nothing about it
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
.bc .s{position:relative}.bc .p{display:flex;height:42px}.bc .p label,.bc .p u{flex:1;display:flex;align-items:center;padding:0 1.5px;margin:0}.bc .p label{cursor:pointer}
.bc .p input{position:absolute;appearance:none;width:0;height:0;margin:0;border:0;outline:0}
.bc .p label *{pointer-events:none}
.bc .p i{flex:1;height:12px;border-radius:2px;background:var(--inside)}
.bc .p :focus-visible+i,.bc .p :checked+i{outline:2px solid var(--text);outline-offset:1px}
@media(hover:hover){.bc .p label:hover i{outline:2px solid var(--text);outline-offset:1px}.bc .p label:hover .t{display:block;z-index:1}}
.bc .t,.bc .q{font-size:13px;min-height:1.4em}.bc .q{color:var(--muted)}
.bc .t{display:none;position:absolute;left:0;right:0;bottom:0;background:var(--card)}
.bc .p :focus-visible~.t,.bc .p :checked~.t{display:block}
.bc .p i.above{background:var(--above);transform:translateY(-13px)}.bc .p i.below{background:var(--below);transform:translateY(13px)}
.bc .a{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin:3px 0 4px}
.bc .empty{background:none!important;border:1px dashed var(--below)}
.bc .k{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:13px;margin-top:8px}
.bc .k s,.bc .skip s{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;background:var(--inside)}.bc s.empty{border-radius:2px}
.bc .k s.above{background:var(--above)}.bc .k s.below{background:var(--below)}
.bc .skip{font-size:13px;color:var(--muted);margin-top:6px}
.bo{display:grid;grid-template-columns:1fr 1fr;gap:12px;color:var(--text);font-size:14px}
.bo section{border:1px solid var(--border);border-radius:10px;padding:14px 18px}
.bo small{display:block;color:var(--muted);font-size:13px}
.bo strong{display:block;font-size:22px;margin:6px 0;font-weight:600}
.bm .bar{width:44%}.bm .bar i{display:block;height:8px;background:var(--muted);border-radius:2px}
.bm .week th,.bm .week td{border-bottom:2px solid var(--muted)}
@media(max-width:480px){.bo{grid-template-columns:1fr;gap:8px}.bo section{padding:10px 14px}.bm .bar{width:26%}}
.bm{color:var(--text);font-size:14px;line-height:1.35}
.bm .d{font-weight:600;font-size:17px;margin-bottom:8px}
.bm .d:focus:not(:focus-visible){outline:0}.bm .note{font-size:13px;color:var(--muted);margin-bottom:8px}
.bm table{width:100%;border-collapse:collapse}
.bm thead{position:sticky;top:0;background:var(--card);box-shadow:0 1px var(--border)}
.bm th,.bm td{padding:6px 4px;border:0;border-bottom:1px solid var(--border);text-align:right;vertical-align:baseline;font-variant-numeric:tabular-nums}
.bm th{font-size:13px;font-weight:400;color:var(--muted)}.bm tbody th{font-size:14px;color:var(--text)}.bm td,.bm tbody th{white-space:nowrap}
.bm th:first-child,.bm .r{text-align:left}.bm .r{padding-left:32px}
.bm .r i{display:inline-block;width:1.2em;font-style:normal}
.bm .inside i{color:var(--inside)}.bm .above,.bm .below{font-weight:600}.bm .above{color:var(--above)}.bm .below{color:var(--below)}.bm .none{color:var(--muted)}
@media(max-width:700px){.bc .g .l{display:flex;align-items:flex-end;min-height:2.8em}}
@media(max-width:560px){.bc .g{grid-template-columns:1fr 1fr;gap:8px 16px}.bc .f{grid-column:1/-1}.bc .g .f .l{min-height:0}.bc .m{grid-template-columns:1fr 1fr 1fr;gap:10px}.bc .n{font-size:22px}.bc{padding:16px 14px 14px}.bm,.bm tbody th{font-size:13px}.bm th,.bm td{padding:6px 0 6px 10px}.bm th:first-child{padding-left:0}.bm .r{padding-left:12px}.bc .t,.bc .q{min-height:2.8em}}
@media(max-width:560px){
.bc .p{display:grid;grid-template-columns:repeat(7,1fr);row-gap:20px;height:auto}
.bc .p label,.bc .p u{height:50px;flex-direction:column;justify-content:center}
.bc .p i{flex:none;width:100%;margin:10px 0}.bc .p i.above{transform:translateY(-8px)}.bc .p i.below{transform:translateY(8px)}
.bc .p label::after,.bc .p u::after{content:attr(data-date);height:18px;font-size:12px;color:var(--muted)}
.bc .p:not(:has(u))+.a{display:none}
}
@media(max-width:390px){.bm{margin-inline:-12px}}
@media(max-width:359px){.bm th,.bm td{padding-left:8px}.bm .r i{width:1em}}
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
    return "chưa có số" if value is None else f"{value:,.0f} {UNIT}".replace(",", ".")


def _stretches(days) -> list[list[pd.Timestamp]]:
    """Neighbouring days together."""
    stretches: list[list[pd.Timestamp]] = []
    for day in days:
        if stretches and day - stretches[-1][-1] == rel.DAY:
            stretches[-1].append(day)
        else:
            stretches.append([day])
    return stretches


def _dates(days) -> str:
    """01/03, 05/03–09/03"""
    return ", ".join(f"{s[0]:%d/%m}" + (f"–{s[-1]:%d/%m}" if len(s) > 1 else "") for s in _stretches(days))


def reasons(seen: rel.Reliability) -> list[str]:
    """The open warnings in words, in the order of `seen.warnings`."""
    said = {rel.OFTEN_ABOVE: "Gần đây nhu cầu hay cao hơn mức đã báo",
            rel.HIGH_ERROR: f"{len(seen.days)} ngày gần nhất dự báo sai nhiều hơn bình thường",
            rel.WORSE_YEAR: f"Trong {seen.compared_days} ngày so được, dự báo sai nhiều hơn cách lấy trung bình 7 ngày"}
    return [said[why] for why in seen.warnings]


def reason(seen: rel.Reliability) -> str:
    """Why the page says what it says: every open warning, and what is missing."""
    said = reasons(seen)
    if seen.missing == "yesterday":
        said.append(f"Chưa có số của hôm qua ({seen.target - rel.DAY:%d/%m})")
    if seen.missing == "week":
        said.append(f"Mới có số của {seen.known_week} trong 7 ngày gần nhất. Dự báo này dựa nhiều vào số tạm nên chưa đủ tin cậy")
    if seen.missing == "forecast":
        said.append("Chưa có dự báo cho ngày mai" + (f". Dự báo mới nhất là cho ngày {seen.target:%d/%m/%Y}" if seen.target is not None else ""))
    return "<br>".join(said)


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
    cells = ['<u><i class="empty"></i></u>'] * empty
    marks = [(day.date, day.where, f"{day.date:%d/%m}: đã dùng {day.demand:.0f} {UNIT}, dự kiến {day.forecast:.0f}, mức {day.lower:.0f} – {day.upper:.0f}, {WHERE[day.where]}")
             for day in seen.days]
    for stretch in _stretches(seen.skipped):  # a long outage is one mark, or the days with a number would have no room
        for days in [stretch] if len(stretch) > 7 else [[day] for day in stretch]:
            marks.append((days[0], "empty", f"{_dates(days)}: chưa có số"))
    for date, kind, text in sorted(marks):
        cells.append(f'<label data-date="{date:%d/%m}"><input type="radio" name="bc-day" aria-label="{text}"><i class="{kind}"></i><span class="t" aria-hidden="true">{text}</span></label>')
    left, right = f"{first:%d/%m}", f"{max(last, *seen.skipped):%d/%m}" if seen.skipped else f"{last:%d/%m}"
    if empty:
        left, right = "Ô trống: chưa có ngày", left if left == right else f"{left}–{right}"
    most = ""
    if seen.above:
        most = f", vượt mức cao đã báo nhiều nhất {seen.largest_above:.0f} {UNIT}"
    skipped = f'<div class="skip"><s class="empty"></s>Không tính {_dates(seen.skipped)} vì chưa có số.</div>' if seen.skipped else ""
    spoken = f"Từ {first:%d/%m} đến {last:%d/%m}: {seen.inside} ngày trong mức, {seen.above} ngày cao hơn, {seen.below} ngày thấp hơn"
    return f"""<div class="h" role="heading" aria-level="3">{n} ngày gần nhất, nhu cầu thật có nằm trong mức đã báo không?</div>
<div class="s"><div class="p" role="radiogroup" aria-label="{spoken}">{"".join(cells)}</div>
<div class="a"><span>{left}</span><span>{right}</span></div><div class="q">Chỉ vào hoặc chạm một ô để xem số của ngày đó.</div></div>
<div class="k"><span><s class="inside"></s>Trong mức: <b>{seen.inside} trên {n} ngày</b></span><span><s class="above"></s>Cao hơn: <b>{seen.above} ngày</b>{most}</span><span><s class="below"></s>Thấp hơn: <b>{seen.below} ngày</b></span></div>{skipped}"""


def _colours(mode: str) -> str:
    return ";".join(f"--{name}:{value}" for name, value in COLOURS[mode].items())


def card(seen: rel.Reliability, mode: str = "light", reference_mae: float | None = None, *, ops_start=None) -> str:
    """The page itself. Every value is a number or a date, so nothing from the store can become markup."""
    warned, day, n = bool(seen.warnings), seen.target, len(seen.days)
    weekday, monday = WEEKDAYS[day.day_of_week], rel.last_monday(day)

    first = pd.Timestamp(ops_start) if ops_start else pd.NaT
    since = f" · tính từ dự báo đầu tiên ngày {first:%d/%m}" if first > monday else ""

    def history(value, start):
        return "—" if start < first else _bags(value)

    sign = '<span class="sign" role="img" aria-label="Cảnh báo"></span>' if warned else ""
    # The days stand in the name: under "Sai số trung bình" the error of these days was read as the usual one.
    named = f"Sai số {n} ngày gần nhất" if n else "Sai số trung bình"
    over = f"Mới có {n} ngày<br>" if 0 < n < rel.ENOUGH_DAYS else ""
    over = over + f"<b>Bình thường khoảng {_decimal(reference_mae)} {UNIT}</b>" if reference_mae is not None else over
    # With the warning on, readers asked whether it is still going on. Days inside the range do not answer that: the range itself had grown.
    if seen.warnings and n > rel.ENOUGH_DAYS:
        over += f"Riêng {rel.ENOUGH_DAYS} ngày gần nhất: {_decimal(seen.error_week)} {UNIT}"
    over = over or "&nbsp;"
    box = "f warning" if warned else "f"
    # The strip below counts the same days: where fewer than 8 in 10 were inside, the page names the aim and claims nothing.
    often = "Khoảng 8 trong 10 ngày nằm trong mức đã báo" if n and not warned and 10 * seen.inside >= 8 * n else "Mục tiêu: 8 trong 10 ngày nằm trong mức đã báo"
    # On a Monday the last week is the last seven days: one number, said once.
    last_week = "" if monday == day - 7 * rel.DAY else f'<div><b>{history(seen.last_week, monday)}</b>Trung bình tuần trước <span class="w">({monday:%d/%m}–{monday + 6 * rel.DAY:%d/%m})</span></div>'
    error = "chưa có số" if seen.error is None else f"{_decimal(seen.error)} <span>{UNIT}</span>"
    return f"""<style>{STYLE}</style><div class="bc" style="{_colours(mode)}">
<div class="d" role="heading" aria-level="2"><span class="when">{weekday}, {day:%d/%m/%Y}</span></div><div class="g">
<div class="{box}"><div class="l">Dự kiến dùng</div><div class="n">{sign}{seen.bags:.0f} <span>{UNIT}</span></div><div class="x"><b>{CONCLUSION[seen.conclusion]}</b>{reason(seen)}</div></div>
<div class="error"><div class="l">{named}</div><div class="n">{error}</div><div class="x">{over}</div></div>
<div class="range"><div class="l">Có thể thấp đến – cao đến</div><div class="n">{seen.lower:.0f} – {seen.upper:.0f} <span>{UNIT}</span></div><div class="x">{often}</div></div></div>
<div class="h" role="heading" aria-level="3">Lịch sử nhu cầu gần nhất{since}</div><div class="m"><div><b>{history(seen.last_seven, day - 7 * rel.DAY)}</b>Trung bình 7 ngày qua <span class="w">({_dates([day - 7 * rel.DAY + k * rel.DAY for k in range(7)])})</span></div>{last_week}<div><b>{history(seen.same_weekday, day - 7 * rel.DAY)}</b>{weekday} tuần trước ({day - 7 * rel.DAY:%d/%m})</div></div>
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
        used = f"{day['actual']:.0f}" if known else MISSING
        forecast = said = MISSING
        if issued:
            forecast = f"{rel.whole_forecast(day['forecast'], day['lower'], day['upper']):.0f}"
            said = f"{day['lower']:.0f} – {day['upper']:.0f}"
        if place:
            result = f'<td class="r {place}"><i aria-hidden="true">{MARK[place]}</i>{WHERE[place]}</td><td>{_signed(int(used) - int(forecast))}</td>'
        else:
            result = f'<td class="r none">{"chưa có dự báo" if known else "chưa có số"}</td><td>{MISSING}</td>'
        lines.append(f'<tr><th scope="row">{date:%d/%m}</th><td>{used}</td><td>{forecast}</td><td>{said}</td>{result}</tr>')
    return ('<table><thead><tr><th scope="col">Ngày</th><th scope="col">Đã dùng (túi)</th><th scope="col">Dự kiến</th><th scope="col">Mức đã báo</th>'
            f'<th scope="col" class="r">Kết quả</th><th scope="col">Lệch</th></tr></thead><tbody>{"".join(lines)}</tbody></table>')


def _signed(bags: int) -> str:
    return f"{bags:+d}".replace("-", "−") if bags else "0"


def _short_of_a_month(days: pd.DataFrame) -> str:
    """Why this month cannot simply be compared with the others."""
    first, last = days.index[0], days.index[-1]
    notes = [f"từ {first:%d/%m}"] * (not first.is_month_start) + [f"đến {last:%d/%m}"] * (not last.is_month_end)
    missing = days["actual"].isna().sum()
    if missing:
        notes.append(f"{missing} ngày chưa có số")
    return ", ".join(notes)


def month_page(name: str, days: pd.DataFrame, mode: str = "light") -> str:
    """The days of one month. Its totals are in the list above and are not said again."""
    first, last = days.index[0], days.index[-1]
    part = "" if first.is_month_start and last.is_month_end else f" ({_dates(days.index)})"
    missing = days.index[days["actual"].isna()]
    note = f"Chưa có số ngày {_dates(missing)}.<br>" if len(missing) else ""
    return f"""<style>{STYLE}</style><div class="bm" style="{_colours(mode)}"><div class="d" role="heading" aria-level="3">Tháng {name}{part}</div>
<div class="note">{note}Lệch: số đã dùng trừ số dự kiến.</div>
{_days_table(days)}</div>"""


def _adaptive_outlook(plan: dict, first: pd.Timestamp) -> None:
    st.markdown("**Dự báo trực tiếp theo từng tầm · Thử nghiệm**")
    st.caption("Ba mô hình dự báo tổng nhu cầu từ cùng một ngày. Kết quả ở đây độc lập với thẻ dự báo chính và gợi ý vận động hiến.")
    names = {"huber": "Huber", "tree": "Cây quyết định", "ridge": "Ridge"}
    features = {"week": "Theo thứ", "recent": "Gần đây", "trend": "Xu hướng"}
    rows = []
    for h, row in plan["periods"].items():
        model = row.get("champion")
        bounds = f'{_bags(row["lower"])} – {_bags(row["upper"])}' if "lower" in row else "Chưa đủ dữ liệu"
        rows.append({
            "Tầm dự báo": f"{h} ngày",
            "Đến hết": (first + (int(h) - 1) * rel.DAY).strftime("%d/%m/%Y"),
            "Tổng": _bags(row["total"]),
            "Mức thấp – cao (80%)": bounds,
            "Champion": names[model["kind"]] if model else "Dự phòng",
            "Bộ đặc trưng": features[model["features"]] if model else "—",
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with st.expander("Xem quyết định và dự báo từng ngày"):
        st.caption("Theo thứ dùng thứ trong tuần và nhu cầu cách 7 ngày. Gần đây thêm hôm qua và trung bình 7, 28 ngày. "
                   "Xu hướng thêm tháng và trung bình 28, 56 ngày vào bộ Theo thứ.")
        for h, row in plan["periods"].items():
            if "error" in row:
                st.warning(f"{h} ngày · Nhánh này gặp lỗi, dùng tổng dự phòng sau khi đối chiếu với tầm ngắn hơn.")
                continue
            m = row["champion"]
            window = f'{m["window"]} ngày' if m["window"] else "toàn bộ lịch sử"
            st.write(f'{h} ngày · {names[m["kind"]]} / {features[m["features"]]} · {window} · '
                     f'{m["samples"]} nhãn từ {m["first"]} đến {m["last"]}.')
            if "scheduled_total" in row:
                st.caption(f'Huber huấn luyện lại mỗi 90 ngày dự báo {_bags(row["scheduled_total"])} túi '
                           f'· mốc huấn luyện {row["scheduled_cutoff"]}.')
            for failed in row.get("failed_trials", []):
                st.warning(f'Đã dừng Challenger hạng {failed["rank"]} do lỗi dự báo.')
            if trials := row.get("challengers"):
                phase = "Đang kéo dài thử nghiệm" if row["extended"] else "Đang chạy thử"
                st.caption(f'{phase} · {len(trials)} Challenger · đã đối chiếu {row["matched"]} kỳ.')
                st.dataframe([{
                    "Hạng": r["rank"], "Challenger": names[r["kind"]], "Đặc trưng": features[r["features"]],
                    "Lịch sử": f'{r["window"]} ngày' if r["window"] else "Toàn bộ",
                    "Dự báo (túi)": r["total"],
                } for r in trials], hide_index=True)
            elif trial := row.get("challenger"):
                st.caption(f'Challenger {names[trial["kind"]]} / {features[trial["features"]]} · đã đối chiếu {row["matched"]} kỳ.')
            if verdict := row.get("verdict"):
                if verdict["action"] == "rollback":
                    st.write("Tự động chuyển về Huber theo lịch. MAE của Champion cao hơn trên 10% ở cả hai giai đoạn.")
                    for i, (active, control) in enumerate(verdict["blocks"], 1):
                        st.caption(f'Giai đoạn {i} · Champion {active:.2f} · Huber theo lịch {control:.2f} túi.')
                    if cancelled := verdict.get("cancelled"):
                        st.caption(f'Đã dừng chạy thử {len(cancelled)} Challenger.')
                elif outcomes := verdict.get("outcomes"):
                    first_result = outcomes[0]
                    st.caption(f'Lần xét {verdict["look"]} · {first_result["disjoint"]} kỳ không chồng lấn '
                               f'trong {verdict["n"]} kỳ. MAE của Champion {first_result["champion_mae"]:.2f}, '
                               f'Huber theo lịch {first_result["scheduled_mae"]:.2f} túi.')
                    decisions = {"reject": "Loại", "extend": "Chạy thêm", "promote": "Thay Champion",
                                 "superseded": "Đã chọn ứng viên khác"}
                    checks = {"margin": "MAE", "bias": "Độ lệch", "uncertainty": "Độ bất định"}
                    st.dataframe([{
                        "Hạng": r["candidate"]["rank"], "Challenger": names[r["candidate"]["kind"]],
                        "MAE (túi)": round(r["challenger_mae"], 2),
                        "Chưa đạt": ", ".join(checks[k] for k, ok in r["checks"].items() if not ok) or "—",
                        "Quyết định": decisions[r["action"]],
                    } for r in outcomes], hide_index=True)
                else:
                    st.write("Đổi Champion" if verdict["action"] == "promote" else "Giữ Champion",
                             f'· MAE của Champion {verdict["champion_mae"]:.2f}, '
                             f'Challenger {verdict["challenger_mae"]:.2f} túi.')
                    if "checks" in verdict:
                        st.caption(f'Huber theo lịch đạt MAE {verdict["scheduled_mae"]:.2f} túi. '
                                   f'Có {verdict["disjoint"]} kỳ không chồng lấn trong {verdict["n"]} kỳ.')
                        labels = {"margin": "mức giảm MAE", "bias": "độ lệch trung bình",
                                  "uncertainty": "độ bất định trên các kỳ không chồng lấn"}
                        failed = [labels[k] for k, ok in verdict["checks"].items() if not ok]
                        if failed:
                            st.caption("Chưa đạt yêu cầu về " + ", ".join(failed) + ".")
            if selection := row.get("selection"):
                if ranking := selection.get("ranking"):
                    st.caption(f'MAE của Champion trên {selection.get("validation_n", 42)} mốc: {selection["baseline"]:.2f} túi. '
                               'Ba phương án có MAE thấp nhất trong lần xét vừa qua:')
                    method = {"refit": "Huấn luyện lại", "fine_tune": "Fine-tuning", "alternative": "Cấu hình khác"}
                    st.dataframe([{
                        "Mô hình": names[r["kind"]], "Đặc trưng": features[r["features"]],
                        "Lịch sử": f'{r["window"]} ngày' if r["window"] else "Toàn bộ",
                        "Cập nhật": method[r["update"]], "MAE (túi)": round(r["mae"], 2),
                    } for r in ranking[:3]], hide_index=True)
                elif selection["decision"] == "rollback":
                    st.caption("Đã khôi phục Champion trước đó.")
                else:
                    st.caption("Chưa đủ kỳ có dữ liệu thực tế để so sánh.")
        st.caption("Các ngày sau ngày đầu là phần phân bổ theo thứ trong tuần để khớp tổng 7 và 30 ngày.")
        st.dataframe(pd.DataFrame({"Ngày": pd.date_range(first, periods=30).strftime("%d/%m/%Y"),
                                   "Số túi": plan["daily"]}), hide_index=True)


def _day_by_day(daily: list, first: pd.Timestamp) -> str:
    peak, rows = max(1, max(daily)), []
    for i, bags in enumerate(daily):
        day = first + i * rel.DAY
        rows.append(f"""<tr class="{'week' if i == 6 else ''}"><th scope="row">{day:%d/%m} · {WEEKDAYS[day.day_of_week]}</th>
<td class="bar" aria-hidden="true"><i style="width:{100 * bags / peak:.1f}%"></i></td><td>{bags:.0f}</td></tr>""")
    return f"""<div class="bm" style="{_colours(_mode())}"><table><thead><tr><th scope="col">Ngày</th>
<th colspan="2" scope="col">Dự kiến (túi)</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>"""


def _outlook(plan: dict, first: pd.Timestamp) -> None:
    if plan.get("adaptive") and st.radio(
        "Cách lập kế hoạch", ["Hiện hành", "Mô hình riêng cho 1, 7 và 30 ngày"], horizontal=True,
    ) != "Hiện hành":
        _adaptive_outlook(plan["adaptive"], first)
        return
    cards = []
    for n in HORIZONS:
        period = plan["periods"][str(n)]
        last = pd.Timestamp(period["through"])
        detail = "Chưa đủ kỳ để ước tính khoảng cho tổng."
        if "lower" in period:
            detail = f'Khoảng tham khảo cho tổng<br>{_bags(period["lower"])} – {_bags(period["upper"])}'
        cards.append(f"""<section><b>{n} ngày tới</b><small>{first:%d/%m/%Y} – {last:%d/%m/%Y}</small>
<strong>{_bags(period["total"])}</strong><small>{detail}</small></section>""")
    st.markdown("**Tổng nhu cầu dự kiến · Thử nghiệm**")
    st.html(f'<div class="bo" style="{_colours(_mode())}">{"".join(cards)}</div>')
    st.caption("Hai kỳ cùng bắt đầu từ ngày trên thẻ. Kỳ 30 ngày gồm đúng 30 ngày liên tiếp, không theo tháng dương lịch. "
               "Khoảng tham khảo dựa trên sai số của tổng các kỳ trước, với mục tiêu bao phủ 8 trong 10 kỳ. "
               "Cảnh báo trên thẻ chỉ áp dụng cho dự báo một ngày.")
    with st.expander("Xem dự báo từng ngày", on_change="rerun") as panel:
        if not panel.open:
            return
        st.caption(f"Ngày đầu dùng dự báo trên thẻ. Các ngày sau dùng trung bình cùng thứ trong {WEEKS} tuần qua, "
                   "bỏ qua ngày thiếu số. Đường kẻ đậm đánh dấu hết 7 ngày đầu.")
        st.html(_day_by_day(plan["daily"], first))


MODEL_WORDS = {"ridge": "Ridge", "lasso": "Lasso", "elasticnet": "Elastic Net", "quantile_regression": "Hồi quy phân vị", "hist_gbdt": "HistGBDT", "lightgbm": "LightGBM", "xgboost": "XGBoost"}
CHOICES = {"Ngày mai": 1, "7 ngày tới": 7, "30 ngày tới": 30}


def _reason_of(model: dict) -> str:
    kind, _, what = model["reason"].partition(":")
    return {"initial": "Bản đầu tiên", "calendar": "Đến lịch cập nhật", "alert": "Có cảnh báo sai số", "trial won": "Thắng khi chạy thử", "rollback": "Người vận hành quay lại bản này"}.get(kind) or (
        rule_words(what, 1).capitalize() + ("" if what == "error_rise" else " thay đổi"))


def _longer(plan: dict, first: pd.Timestamp, days: int, recent: float | None) -> None:
    """The total of the next 7 or 30 days, by the model made for that period."""
    period = plan["periods"][str(days)]
    beside = "" if recent is None else f"<small>{days} ngày vừa qua đã dùng {_bags(recent)}</small>"
    bounds = f'{_bags(period["lower"])} – {_bags(period["upper"])}' if "lower" in period else "Chưa có"
    if period.get("failed"):
        st.warning("Mô hình của kỳ này gặp lỗi. Tổng dưới đây tạm tính từ trung bình cùng thứ của các tuần gần đây.")
    st.html(f"""<div class="bo" style="{_colours(_mode())}"><section><b>Tổng dự kiến dùng</b><small>{first:%d/%m/%Y} – {pd.Timestamp(period["through"]):%d/%m/%Y}</small>
<strong>{_bags(period["total"])}</strong>{beside}</section><section><b>Có thể thấp đến – cao đến</b><small>Mục tiêu: 8 trong 10 kỳ nằm trong mức này</small>
<strong>{bounds}</strong><small>Tính từ sai số của {period["completed"]} kỳ đã qua</small></section></div>""")
    with st.expander("Xem từng ngày", on_change="rerun") as panel:
        if panel.open:
            st.caption("Tổng ở trên do mô hình của kỳ này dự báo. Từng ngày là phần chia ra theo thứ trong tuần cho khớp tổng.")
            st.html(_day_by_day(plan["daily"][:days], first))


def compared_with_stock(low: float, middle: float, high: float, stock: int) -> tuple[str, str]:
    """What usable stock means beside the forecast: (kind, sentence). It says what to check, never how much to order."""
    if stock >= high:
        return "success", f"{stock} túi đủ cả khi nhu cầu lên mức cao ({high:.0f} túi)."
    if stock >= middle:
        return "info", f"{stock} túi đủ cho mức dự kiến ({middle:.0f} túi), nhưng thiếu {high - stock:.0f} túi nếu nhu cầu lên mức cao. Nên hỏi trước nguồn bổ sung."
    if stock >= low:
        return "warning", f"{stock} túi thấp hơn mức dự kiến {middle - stock:.0f} túi. Kiểm tra lại tồn kho và lịch hàng về, rồi báo người phụ trách."
    return "error", f"{stock} túi thấp hơn cả mức thấp ({low:.0f} túi). Báo người phụ trách ngay."


def _use(seen: rel.Reliability, plan: dict | None, days: int) -> None:
    """What a person at the blood bank does with the number."""
    period = plan["periods"][str(days)] if days > 1 else None
    if period and "lower" not in period:
        return
    low, middle, high = (period["lower"], period["total"], period["upper"]) if period else (seen.lower, seen.bags, seen.upper)
    with st.expander("Dùng con số này thế nào?", on_change="rerun") as panel:
        if not panel.open:
            return
        stock = st.number_input("Số túi chắc chắn dùng được trong kỳ này", min_value=0, value=None, step=1, key=f"bc_stock_{days}",
                                help="Tồn còn hạn, trừ số đã giữ cho người bệnh, cộng số chắc chắn sẽ về. Số này không được lưu.")
        if stock is not None:
            kind, said = compared_with_stock(low, middle, high, stock)
            getattr(st, kind)(said)
        st.caption("**Chọn mức nào để chuẩn bị?** Thiếu và thừa hại như nhau thì nhìn mức dự kiến. Thiếu một túi hại hơn nhiều so với thừa một túi thì nhìn mức cao: "
                   "mức này ứng với việc coi thiếu một túi nặng khoảng gấp 9 lần thừa một túi. Khoa quyết định, hệ thống không đặt hàng.")
        if days == 1 and seen.days:
            short = [d.demand - d.forecast for d in seen.days if d.demand > d.forecast]
            over = [d.forecast - d.demand for d in seen.days if d.demand < d.forecast]
            st.caption(f"Trong {len(seen.days)} ngày gần nhất: {len(short)} ngày dùng nhiều hơn dự kiến, tổng {sum(short):.0f} túi; "
                       f"{len(over)} ngày dùng ít hơn, tổng {sum(over):.0f} túi. Vượt cả mức cao: {seen.above} ngày.")


def _life(life: dict) -> str:
    """What the system has noticed about the forecasts for tomorrow, what it does about it, and when it looks again."""
    look, found = life.get("look") or {}, []
    for g in life.get("still_open") or []:
        named = (look.get("strongest") or {}).get(g)
        found.append({"upper_misses": "nhiều ngày dùng vượt mức cao", "error_rise": "sai số cao hơn bình thường"}.get(g) or f"sai số còn phụ thuộc vào {rule_words(g, 1)}" + (f" ({rule_words(named, 1)})" if named else ""))
    said = (f'Hệ thống nhận thấy: {"; ".join(found)}. ' if found else "Cảnh báo vượt mức cao còn mở vì tính cả những ngày do mô hình trước dự báo. Mô hình đang dùng chưa có dấu hiệu bất thường. " if life.get("alert")
            else "Hệ thống không thấy dấu hiệu bất thường nào ở dự báo ngày mai. ")
    if trial := life.get("trial"):
        return said + f'{MODEL_WORDS.get(trial["model"], trial["model"])} đang chạy thử bên cạnh mô hình đang dùng từ {pd.Timestamp(trial["since"]):%d/%m/%Y}, đã so được {trial["nights"]} ngày.'
    if watch := life.get("watch"):
        return said + f'Mô hình đã được cập nhật ngày {pd.Timestamp(watch["since"]):%d/%m/%Y} và đang được theo dõi.'
    if found and life.get("again"):
        return said + f'Vấn đề chưa được giải quyết. Sớm nhất {pd.Timestamp(life["again"]):%d/%m/%Y} hệ thống xét lại. Nên kiểm tra thêm trước khi dùng con số.'
    return said


def _memory(learns_from) -> str:
    """Said only where the system has a choice."""
    return "" if learns_from is None else ", toàn bộ lịch sử" if learns_from == "all" else f", {learns_from} ngày gần nhất"


def _models(plan: dict) -> None:
    """Which model answers which question, when it last learned, and why."""
    with st.expander("Mô hình đang dùng", on_change="rerun") as panel:
        if not panel.open:
            return
        st.dataframe([{"Dự báo": {1: "Ngày mai"}.get(m["days"], f'{m["days"]} ngày tới'), "Mô hình": MODEL_WORDS.get(m["model"], m["model"]), "Phiên bản": f'v{m["version"]}',
                       "Cập nhật": f'{pd.Timestamp(m["date"]):%d/%m/%Y}', "Cách cập nhật": {"fine-tuned": "Fine-tune"}.get(m["update"], "Train từ đầu") + _memory(m.get("learns_from")), "Lý do": _reason_of(m)}
                      for m in plan["models"]], hide_index=True, width="stretch")
        if life := plan.get("life"):
            st.caption(_life(life))
        for days, period in plan["periods"].items():
            if trial := period.get("trial"):
                st.caption(f'Kỳ {days} ngày: {MODEL_WORDS.get(trial["model"], trial["model"])} đang chạy thử từ {pd.Timestamp(trial["since"]):%d/%m/%Y}, đã so được {trial["periods"]} kỳ.')
            if period.get("error_ratio", 0) > 1:
                st.caption(f"Kỳ {days} ngày: sai số gần đây cao hơn mọi giai đoạn trước khi vận hành." + (" Hệ thống đang chờ đủ số kỳ đã kết thúc để xét lại mô hình này." if period.get("waiting") else " Mô hình này được xét lại khi dự báo ngày mai có dấu hiệu bất thường."))


def _monthly(snap: dict, target: pd.Timestamp) -> None:
    with st.expander("Xem theo tháng", on_change="rerun") as panel:
        if not panel.open:
            return
        rows = pd.DataFrame([*(snap.get("monitoring") or []), *(snap.get("unscored") or [])])
        history = rel.monthly_history(rows, target, snap.get("pending_totals", ()))
        if history.empty:
            st.caption("Chưa có ngày nào trước ngày dự báo.")
            return
        names = history.index.strftime("%m/%Y")
        by_month = {name: history[names == name] for name in names.unique()[::-1]}
        overview = []
        for name, days in by_month.items():
            total, error, outside = rel.month_totals(days)
            overview.append({"month": name, "note": _short_of_a_month(days), "used": MISSING if total is None else _bags(total).removesuffix(f" {UNIT}"),
                             "error": MISSING if error is None else _decimal(error), "outside": MISSING if outside is None else outside})
        usual = (snap.get("state") or {}).get("reference_mae")
        # The two columns can disagree: readers took 11 days outside a narrow range for the worst month.
        st.caption("**Sai số:** mỗi ngày dự báo lệch bao nhiêu túi, tính riêng từng tháng" + (f"; bình thường khoảng {_decimal(usual)}" if usual is not None else "")
                   + ". **Ngày ngoài mức** còn tùy mức đã báo tháng đó rộng hay hẹp. Bấm vào tháng để xem từng ngày.")
        chosen = months.choose(overview)
        with st.container(key="bc_month_days"):
            st.html(month_page(chosen, by_month[chosen], _mode()))


def overlay_on() -> bool:
    """The presenter's version of the page, for technical readers. Hospital staff never have it."""
    return os.getenv("BLOODCAST_DEMO_OVERLAY") == "1"


def _definitions(seen: rel.Reliability, state: dict) -> None:
    """Only what holds for this system: a reason to check that it cannot give is not explained."""
    rules, policy = _rules(), state.get("policy") or {}
    window, level = rules.window_days, rules.alert_level
    if rel.system_counts(policy):
        window, level = policy.get("window_days", window), policy[rel.ABOVE_ALERT]
    why = [f"- nhu cầu cao hơn mức đã báo ít nhất {level} ngày trong {window} ngày gần nhất;"]
    limits = [v for k, v in (state.get("rule_thresholds") or {}).items() if k in ("score_ratio_warning", "score_ratio_critical") and v is not None]
    if limits:
        why.append(f"- điểm phạt dự báo (pinball) trung bình trong {window} ngày, tính chung cho số dự kiến, mức thấp và mức cao, lớn hơn {_decimal(min(limits), 2)} lần so với lúc kiểm tra mô hình trước khi vận hành;")
    if seen.compared_days >= rules.comparison_days:
        why.append(f"- trong {rules.comparison_days} ngày so được, dự báo sai nhiều hơn rõ ràng so với cách lấy trung bình 7 ngày: cả khoảng tin cậy 95% của phần chênh lệch nằm trên 0;")
    why[-1] = why[-1][:-1] + "."
    check = ""
    if (ratio := policy.get("extreme_value_ratio")) is not None:
        check = f"**Kiểm tra số liệu.** Hệ thống hỏi lại khi tổng bằng 0, dưới 1/{ratio:g} hoặc trên {ratio:g} lần mức trung bình các ngày trước."
    with st.expander("Định nghĩa kỹ thuật"):
        st.markdown(f"""
**Dự kiến dùng** là trung vị nhu cầu ước tính cho ngày ghi trên thẻ, dùng thông tin đến hết hôm trước.

**Mức thấp – cao** đi từ phân vị 10% đến phân vị 90% của nhu cầu, tức là đặt ra để khoảng 8 trong 10 ngày nằm trong mức đã báo.

**Dự báo đầu tiên** đến từ mô hình huấn luyện bằng số liệu có trước ngày bắt đầu vận hành. Sai số và số ngày trong mức chỉ tính từ ngày bắt đầu, nên lúc đầu còn ít ngày.

**Sai số** là trung bình số túi chênh lệch giữa dự báo và thực tế, dù cao hay thấp, tính trước khi làm tròn.
Trên thẻ là {rules.window_days} ngày gần nhất có cả số đã dùng và dự báo; ngày thiếu bị bỏ qua, nên dải ô có thể kéo dài hơn {rules.window_days} ngày lịch. Trong "Xem theo tháng" là các ngày của tháng đó.

**Cần kiểm tra thêm** hiện khi có ít nhất một lý do:
{chr(10).join(why)}

**Chưa có cảnh báo sai số** chỉ có nghĩa là không có lý do nào ở trên, không có nghĩa là dự báo sẽ đúng. Thay đổi của nhu cầu được theo dõi riêng, không báo trên trang này.
**Chưa đủ ngày để nhận xét** là hệ thống chưa có đủ {window} ngày để xét cảnh báo lần đầu. **Chưa có kết luận** là không có cảnh báo nào nhưng thiếu dự báo hoặc thiếu số của hôm qua.

**Ngày chưa có số:** để tính dự báo cho các ngày sau, mô hình dùng tạm số của cùng thứ tuần trước; nếu số đó cũng thiếu thì dùng số của ngày liền trước. Số tạm không dùng để huấn luyện hay chấm điểm, và không hiện trên trang.{" Trước đó hệ thống dừng lại và hỏi; chỉ khi có người ghi là chưa biết thì mới dự báo tiếp." if (policy.get("extreme_value_ratio") is not None) else ""}

{check}

##### So với cách lấy trung bình 7 ngày

Chỉ tính ngày có đủ số của cả 7 ngày liền trước. {against_the_average(seen)}
""")


def _used_before(snap: dict, first: pd.Timestamp, days: int) -> float | None:
    """What was used in the `days` days before, or None if a day of them has no number."""
    rows = {str(r["date"])[:10]: r.get("actual", r.get("y")) for r in snap.get("monitoring") or []}
    values = [rows.get(str((first - k * rel.DAY).date())) for k in range(1, days + 1)]
    return None if any(v is None for v in values) else float(sum(values))


def _entry_link(env: str, product: str) -> None:
    url = os.getenv("BLOODCAST_ENTRY_URL", "").strip() if env == "prod" else ""
    if url.startswith(("https://", "http://")):
        st.markdown(f"[Nhập số túi {product} đã dùng](<{url}>)")


def _render_dashboard_body(env: str, snap: dict[str, Any]) -> None:
    state = snap.get("state") or {}
    today = pd.Timestamp.today() if follows_calendar(state) else None
    seen = rel.assess_snapshot(snap, _rules(), today, interval=overlay_on())
    product = hospital.product_name(state)
    if seen.target is None:
        st.info(f"{CONCLUSION[seen.conclusion]}: {reason(seen)[0].lower()}{reason(seen)[1:]}.")
        _entry_link(env, product)
        return

    with st.container(horizontal=True, vertical_alignment="center", gap="small", key="bc_title"):
        st.subheader(f"Dự báo nhu cầu {product}", anchor=False, width="content")
        tour.show(seen, f"{WEEKDAYS[seen.target.day_of_week]}, {seen.target:%d/%m/%Y}", state.get("reference_mae"))
    tomorrow = today is None or seen.target == today.normalize() + rel.DAY
    label = "Dự báo cho ngày mai. " if tomorrow and snap.get("outlook") else ""
    st.caption(label + "Không phải số lượng cần đặt hàng." + (f" {counts}" if (counts := (state.get("display") or {}).get("counts")) else ""))
    if "review_actual" in snap:
        actual = snap["review_actual"]
        if actual is None:
            st.write(f"Nguồn chưa có số thực tế ngày {seen.target:%d/%m/%Y}.")
        else:
            where = {rel.INSIDE: "trong", rel.ABOVE: "cao hơn", rel.BELOW: "thấp hơn"}[str(rel.where(actual, seen.lower, seen.upper))]
            st.write(f"**Thực tế ngày {seen.target:%d/%m} (biết sau khi dự báo): {_bags(actual)}**, {where} mức đã báo.")
    if seen.missing == "forecast" and today is not None:
        st.error(f"**Chưa có dự báo cho ngày mai ({today + rel.DAY:%d/%m/%Y}).** Lượt chạy tối nay chưa xong hoặc đã dừng. Báo người trực hệ thống, "
                 f"và chuẩn bị theo quy trình thường ngày. Số dưới đây là của ngày {seen.target:%d/%m/%Y}.")
    elif seen.missing == "week":
        st.warning(f"**Không đủ dữ liệu.** Mới có số của {seen.known_week} trong 7 ngày gần nhất.")
    if differs := state.get("source_differs"):
        st.warning("Nguồn vừa có số khác với số đã nhập cho ngày " + ", ".join(f"{pd.Timestamp(d):%d/%m/%Y}" for d in differs[:5]) + ". Mở trang nhập số liệu để chọn số đúng.")
    if snap.get("pending_totals"):
        st.caption(f"Thẻ này dùng số liệu lúc lập dự báo ngày {seen.target:%d/%m/%Y}.")
    plan = snap.get("outlook")
    plan = plan if plan and plan["first"] == str(seen.target.date()) and seen.missing != "forecast" else None
    days = 1
    if plan and plan.get("models"):
        days = CHOICES[st.segmented_control("Dự báo cho", list(CHOICES), default="Ngày mai", required=True, key="bc_period")]
    if days == 1:
        st.html(card(seen, _mode(), state.get("reference_mae"), ops_start=state.get("ops_start")))
    else:
        _longer(plan, seen.target, days, _used_before(snap, seen.target, days))
    for item in snap.get("pending_totals", ()):
        value = "ghi “Chưa biết”" if item["total"] is None else f"nhập {_bags(item['total'])}"
        st.write(f"**{pd.Timestamp(item['day']):%d/%m}** đã {value}, dùng từ dự báo ngày {pd.Timestamp(item['first_night']):%d/%m/%Y}.")
    _entry_link(env, product)
    if seen.late_forecasts:
        st.caption(f"{seen.late_forecasts} dự báo ra sau khi ngày đã bắt đầu nên không tính vào sai số ở trên.")
    if not overlay_on() and seen.missing not in ("forecast", "week"):
        _use(seen, plan, days)
    if plan and plan.get("models"):
        _models(plan)
    elif plan:
        _outlook(plan, seen.target)
    if overlay_on():
        donation.show(seen, snap, env)
        _definitions(seen, state)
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
