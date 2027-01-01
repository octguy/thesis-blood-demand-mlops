"""Data entry page: one day's demand, a missing day, a correction, or several days at once. Sign-in required, off by default.

    BLOODCAST_ENTRY_USERS="$(python -m bloodcast.ops.entry password NAME)" OPS_CONFIG=CONFIG \
        uvicorn bloodcast.entry_page:app --host 127.0.0.1 --port 8600

It is an app of its own: the public API (api.py) and the dashboards stay read-only and know nothing of it. Every
save goes through ops.entry: save for one day, as on the command line, and save_csv for several. Without BLOODCAST_ENTRY_USERS it does not start.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from html import escape
from urllib.parse import parse_qs

import pandas as pd
import yaml
from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from python_multipart.multipart import parse_options_header
from starlette.formparsers import MultiPartException, MultiPartParser

from .hospital import product_name
from .ops import database, entry, received

CONFIG = os.environ.get("OPS_CONFIG", "configs/public/ops_zenodo_prod2019.yaml")
COOKIE = "bloodcast_entry"
SESSION_SECONDS = 8 * 3600
MAX_FORM = 4096
MAX_UPLOAD = 2 * entry.MAX_CSV + MAX_FORM  # the pasted table and the file arrive in one form
TRIES, TRIES_SECONDS = 10, 300  # failed sign-ins before everyone waits


def _users(text: str) -> dict[str, tuple[bytes, str]]:
    users = {}
    for line in text.replace(",", " ").split():
        try:
            name, salt, digest = line.split(":")
            users[name] = (bytes.fromhex(salt), digest)
        except ValueError:
            raise RuntimeError("BLOODCAST_ENTRY_USERS is not in the form that `python -m bloodcast.ops.entry password` prints") from None
    if not users:
        raise RuntimeError("The data entry page needs BLOODCAST_ENTRY_USERS. Without a user it does not start.")
    return users


USERS = _users(os.environ.get("BLOODCAST_ENTRY_USERS", ""))
SESSIONS: dict[str, dict] = {}
FAILED: list[float] = []

with open(CONFIG, encoding="utf-8") as config:
    TITLE = f"Nhập số túi {product_name(yaml.safe_load(config))} đã dùng"

app = FastAPI(title="Bloodcast data entry", docs_url=None, redoc_url=None, openapi_url=None)


# The browser writes its own file button in its own language. Without scripts that one stays.
# The policy below lets this one script run and no other, by its hash.
PICK = r"""
const file = document.getElementById("file"), chosen = document.getElementById("chosen");
file.className = "own"; document.querySelector(".pick").hidden = chosen.hidden = false;
const show = () => { chosen.textContent = file.files.length ? file.files[0].name : "Chưa chọn tệp nào"; };
file.addEventListener("change", show); show();
const feedback = document.getElementById("feedback");
if (feedback) {
    const form = feedback.closest("form");
    const next = form.querySelector("[type=checkbox]") || (feedback.querySelector(".bad") ? document.getElementById("rows") : feedback);
    next.focus({preventScroll: true});
    feedback.scrollIntoView({block: "start"});
}
const reason = document.getElementById("reason"), unknown = document.querySelector('[name=known][value=no]');
const updateReason = () => {
    const option = reason.querySelector('[value=unreliable]');
    if (!unknown.checked && option.selected) reason.value = "";
    option.disabled = option.hidden = !unknown.checked;
};
document.querySelectorAll('[name=known]').forEach(input => input.addEventListener("change", updateReason));
updateReason();
const date = document.getElementById("day"), saved = document.getElementById("saved");
const days = JSON.parse(saved.dataset.days), numbers = JSON.parse(saved.dataset.numbers);
const known = document.querySelector('[name=known][value=yes]'), cells = ["emergency", "regular"].map(id => document.getElementById(id));
let typed = "typed" in saved.dataset;
const key = () => {
    const match = date.value.trim().match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
    return match ? [match[3], match[2].padStart(2, "0"), match[1].padStart(2, "0")].join("-") : "";
};
// What is saved for this day stands in the form, until somebody types: a form that looks empty was read as "not saved".
const fill = () => {
    const pair = numbers[key()];
    cells.forEach((cell, i) => { cell.disabled = unknown.checked; if (unknown.checked) cell.value = ""; else if (!typed) cell.value = pair && pair.length ? pair[i] : ""; });
    document.getElementById("correct").hidden = !(pair && pair.length);
    if (!(pair && pair.length)) reason.value = "";
};
const show_day = () => {
    saved.textContent = days[key()] || "";
    if (!typed) { const none = numbers[key()]; (none && !none.length ? unknown : known).checked = true; }
    fill(); updateReason();
};
date.addEventListener("input", show_day);
cells.forEach(cell => cell.addEventListener("input", () => { typed = true; }));
document.querySelectorAll('[name=known]').forEach(input => input.addEventListener("change", fill));
show_day();
"""


@app.middleware("http")
async def _headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update({
        "Content-Security-Policy": "default-src 'none'; script-src 'sha256-" + base64.b64encode(hashlib.sha256(PICK.encode()).digest()).decode() + "'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin"})
    return response


async def _body(request: Request, most: int) -> bytes | None:
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > most:
            return None
    return body


async def _form(request: Request) -> dict[str, str]:
    body = await _body(request, MAX_FORM) or b""
    return {k: v[-1] for k, v in parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True).items()}


async def _upload(request: Request) -> dict[str, str | bytes] | str:
    """The form with the table: its text fields, and `file` as bytes if one was selected. Text: why it cannot be read."""
    body = await _body(request, MAX_UPLOAD)
    if body is None:
        return f"Bảng lớn hơn {entry.MAX_CSV // 1024} KB. Chia thành nhiều lần nhập."
    kind, options = parse_options_header(request.headers.get("content-type", ""))
    # The parser drops a part that was cut off, and a table left in the box would be saved in place of the file.
    if kind != b"multipart/form-data" or not body.rstrip().endswith(b"--" + options.get(b"boundary", b"?") + b"--"):
        return "Biểu mẫu gửi lên bị thiếu. Gửi lại."

    async def stream():
        yield body

    try:
        parts = await MultiPartParser(request.headers, stream(), max_files=1, max_fields=5).parse()
    except MultiPartException:
        return "Biểu mẫu gửi lên bị thiếu. Gửi lại."
    form = {k: v for k, v in parts.items() if isinstance(v, str) and k != "file"}
    if (file := parts.get("file")) is not None and not isinstance(file, str) and file.filename:  # no name: none selected
        form["file"] = await file.read()
    return form


def _session(request: Request) -> dict | None:
    session = SESSIONS.get(request.cookies.get(COOKIE, ""))
    return session if session and session["until"] > time.time() else None


def _sent_by(session: dict | None, form: dict) -> bool:
    return session is not None and hmac.compare_digest(form.get("token", "").encode(), session["token"].encode())


STYLE = """
:root{color-scheme:light}*{box-sizing:border-box}
body{margin:0;background:#f5f6f8;color:#1c2430;font:16px/1.5 system-ui,sans-serif}
main{max-width:900px;margin:0 auto;padding:24px 16px 56px}
header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
h1{font-size:24px;margin:0}h2{font-size:18px;margin:32px 0 8px}
form.card,.card{background:#fff;border:1px solid #d9dee6;border-radius:8px;padding:20px;margin:16px 0}
label,legend{font-weight:600}fieldset{border:0;padding:0;margin:0 0 16px}.field{margin-bottom:16px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:16px}
input[type=text],input[type=password],select,textarea{width:100%;font:inherit;padding:9px 10px;border:1px solid #8a95a5;border-radius:6px;background:#fff;margin-top:4px}
input:disabled{background:#e9ecf1;border-color:#c3cad4;cursor:not-allowed}ul.hint{margin:4px 0 16px;padding-left:22px}
.choice{display:block;font-weight:400;margin-top:4px}.hint{color:#566274;font-size:14px;margin:4px 0 0}
button{font:inherit;font-weight:600;padding:10px 18px;border-radius:6px;border:1px solid #1f5fae;background:#1f5fae;color:#fff;cursor:pointer}
button.quiet{background:#fff;color:#1f5fae}:focus-visible{outline:3px solid #f0a92b;outline-offset:2px}
.note{border-left:5px solid;border-radius:6px;padding:12px 16px;margin:16px 0;background:#fff}
.late,.ask{border-color:#b86e00}.remind{border-color:#1f5fae}.done{border-color:#2e7d32}.bad{border-color:#b3261e}.note p{margin:4px 0}
.table{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;background:#fff}
th,td{text-align:left;padding:8px;border-bottom:1px solid #d9dee6;vertical-align:top}td.n{white-space:nowrap}
code{font-size:13px}summary{cursor:pointer;font-weight:600;color:#1f5fae;text-decoration:underline}details[open] summary{margin-bottom:16px}
.pick{display:inline-block;margin-top:4px;padding:8px 14px;border:1px solid #1f5fae;border-radius:6px;color:#1f5fae;cursor:pointer}
.own{position:absolute;width:1px;height:1px;opacity:0}.own:focus-visible+.pick{outline:3px solid #f0a92b;outline-offset:2px}[hidden]{display:none!important}
a{color:#1f5fae}
#feedback{scroll-margin-top:12px;margin-bottom:12px}#feedback:focus{outline:none}
#saved{margin-top:6px;color:#214d7a;font-weight:600}
.log td,.note,#chosen{overflow-wrap:anywhere}
@media(max-width:800px){
.log,.log tbody,.log tr{display:block}
.log thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.log tr{margin:0 0 14px;border:1px solid #d9dee6;border-radius:8px;background:#fff;padding:8px 12px}
.log{background:none}
.log td{display:grid;grid-template-columns:42% 1fr;gap:8px;padding:6px 0}
.log td:last-child{border:0}
.log td[data-label]::before{content:attr(data-label);font-weight:600;white-space:normal}
.log td[colspan]{display:block}
}
@media(max-width:480px){.pair{grid-template-columns:1fr}}
"""


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        f'<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
        f'initial-scale=1"><title>{escape(title)}</title><style>{STYLE}</style></head><body><main>{body}</main></body></html>',
        status_code=status)


def _note(kind: str, title: str, text: str) -> str:
    return f'<div class="note {kind}" role="{"alert" if kind == "bad" else "status"}"><strong>{escape(title)}</strong><p>{escape(text)}</p></div>'


def _lines(rows: list[tuple[int, str]], head: str) -> str:
    cells = "".join(f"<tr><td class=n>{line}</td><td>{escape(why)}</td></tr>" for line, why in rows)
    return f'<div class="table"><table><thead><tr><th>Dòng</th><th>{head}</th></tr></thead><tbody>{cells}</tbody></table></div>'


def _ask(what: str, button: str) -> str:
    return _note("ask", "Cần xác nhận, chưa lưu", f"{what} Nếu đúng, đánh dấu ô xác nhận rồi bấm {button}.")


def _day(day) -> str:
    return pd.Timestamp(day).strftime("%d/%m/%Y")


def _local(moment: str) -> str:
    """A stored time (UTC) as the clock of the hospital shows it: seven hours ahead all year."""
    return datetime.fromisoformat(moment).astimezone(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M")


def _units(emergency, regular) -> str:
    return entry._said((emergency, regular)) if None in (emergency, regular) else f"{emergency + regular} ({emergency} + {regular})"


def _saved_values(desk: entry.Desk, cells: dict, entries: dict, day: str, typed: bool = False) -> str:
    """What is known of each day, for the line below the date and, with scripts, for the fields: [] is a day marked as unknown.
    `typed`: the fields hold what somebody sent, so they stay."""
    days = {str(d.date()): "Chưa nhập." for d in pd.date_range(desk.first, desk.today)}
    days.update({str(d.date()): "Đã có: " + entry._said(pair) + "." for d, pair in cells.items()})
    days.update({d: "Đã ghi “Chưa biết”." for d, pair in entries.items() if d in days and pair == (None, None)})
    numbers = {str(d.date()): pair for d, pair in cells.items() if None not in pair}
    numbers.update({d: [] for d, pair in entries.items() if d in days and d not in numbers and pair == (None, None)})
    text = days.get(entry.iso(day), "")
    return (f'<div id="saved" aria-live="polite" data-days="{escape(json.dumps(days, ensure_ascii=False))}" data-numbers="{escape(json.dumps(numbers))}"'
            f'{" data-typed" if typed else ""}>{escape(text)}</div>')


def _log(recent: list[dict], live: bool) -> str:
    # In a replay the clock of the computer stands beside days of another year.
    labels = ("Lúc nhập" if live else "Lúc nhập (giờ thật)", "Người nhập", "Ngày dùng túi", "Số cũ", "Số mới", "Lý do", "Xác nhận số bất thường", "Dùng từ dự báo")
    header = "".join(f'<th scope="col">{label}</th>' for label in labels)
    rows = []
    for r in recent:
        old = (r["old_emergency"], r["old_regular"])
        previous = _units(*old) if r["had_entry"] or old != (None, None) else "chưa có"
        action = "Chỉ xác nhận" if r["action"] == received.CONFIRMED else "Bổ sung số" if r["had_entry"] else "Nhập lần đầu"
        values = (_local(r["entered_at"]), r["entered_by"], _day(r["day"]), previous, _units(r["emergency"], r["regular"]),
                  entry.REASONS.get(r["reason"], action), "Xác nhận số đúng" if r["confirmed"] else "Không cần", _day(r["first_night"]))
        shown = [escape(value) for value in values]
        shown[2] = f'<a href="./?day={values[2]}">{values[2]}</a>'
        rows.append("<tr>" + "".join(f'<td{"" if label in ("Người nhập", "Lý do") else " class=n"} data-label="{label}">{value}</td>' for label, value in zip(labels, shown)) + "</tr>")
    body = "".join(rows) or f'<tr><td colspan="{len(labels)}">Chưa có lần nhập nào.</td></tr>'
    return f'<table class="log"><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>'


# --- Sign in --------------------------------------------------------------------------------------------------------


def _login_page(problem: str = "", status: int = 200) -> HTMLResponse:
    return _page(f"Đăng nhập · {TITLE}", f"""
<h1>{escape(TITLE)}</h1>
{_note("bad", "Chưa đăng nhập được", problem) if problem else ""}
<form class="card" method="post" action="login" novalidate>
<div class="field"><label for="name">Tên đăng nhập</label><input id="name" name="name" type="text" autocomplete="username" required></div>
<div class="field"><label for="password">Mật khẩu</label><input id="password" name="password" type="password" autocomplete="current-password" required></div>
<button>Đăng nhập</button></form>""", status)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/login")
def login(form: dict = Depends(_form)) -> Response:
    now = time.time()
    FAILED[:] = [t for t in FAILED if t > now - TRIES_SECONDS]
    if len(FAILED) >= TRIES:
        return _login_page("Sai quá nhiều lần. Đợi 5 phút rồi thử lại.", 429)
    name = form.get("name", "").strip()
    salt, digest = USERS.get(name, (b"no such user", ""))
    if not hmac.compare_digest(entry.hash_password(form.get("password", ""), salt), digest):
        FAILED.append(now)
        return _login_page("Tên hoặc mật khẩu không đúng.", 401)
    for key in [k for k, s in SESSIONS.items() if s["until"] <= now]:
        SESSIONS.pop(key, None)
    key = secrets.token_urlsafe(32)
    SESSIONS[key] = {"name": name, "token": secrets.token_urlsafe(32), "until": now + SESSION_SECONDS, "said": ""}
    response = RedirectResponse("./", 303)
    response.set_cookie(COOKIE, key, max_age=SESSION_SECONDS, httponly=True, samesite="strict")
    return response


@app.post("/logout")
def logout(request: Request, form: dict = Depends(_form)) -> Response:
    if _sent_by(_session(request), form):
        SESSIONS.pop(request.cookies[COOKIE], None)
    return RedirectResponse("./", 303)


# --- Enter a day ----------------------------------------------------------------------------------------------------


def _forecast_link() -> str:
    url = os.environ.get("BLOODCAST_FORECAST_URL", "").strip()
    return f'<a href="{escape(url, quote=True)}">Xem trang dự báo</a>' if url.startswith(("https://", "http://")) else ""


def _deadline(desk: entry.Desk, reading) -> str:
    if reading is not None:
        return f"Lượt dự báo {_day(reading)} đang chạy và đã đọc số liệu. Số lưu bây giờ dùng từ dự báo {_day(desk.usable(reading))}."
    cron = re.fullmatch(r"([0-5]?[0-9])\s+([01]?[0-9]|2[0-3])\s+\*\s+\*\s+\*", desk.schedule.get("cron") or "")
    when = f"{int(cron[2]):02d}:{int(cron[1]):02d} theo lịch" if cron else "lượt dự báo tối nay"
    if desk.schedule.get("every_seconds") or (desk.schedule.get("cron") and not cron):
        when = "lượt dự báo tiếp theo"
    return f"Lưu trước {when} để dùng cho dự báo ngày {_day(desk.next)}."


def _gaps(desk: entry.Desk, entries: dict, cells: dict) -> str:
    left, marked, warning = desk.gaps(entries, cells)
    lines = []
    for name, days in (("Chưa nhập", left), ("Đã ghi “Chưa biết”", marked)):
        links = [f'<a href="./?day={_day(d)}">{_day(d)}</a>' for d in days if warning or (desk.today - d).days < 60]
        if links:
            lines.append(f'{name}{"" if warning or name == "Chưa nhập" else " trong 60 ngày gần đây"}: {", ".join(links)}.')
    if warning and desk.asks and len(left) == 1:  # the usual evening: a reminder about one day, not a fault of what somebody is doing
        day = _day(left[0])
        return _note("remind", f"Nhớ nhập ngày {day}{' (hôm nay)' if left[0] == desk.today else ''}",
                     f"Chưa nhập thì dự báo ngày {_day(desk.next)} sẽ dừng. Chưa có số thì chọn “Chưa biết”.") + "<br>".join(lines)
    if warning:
        return _note("late", "Dự báo sẽ dừng nếu chưa bổ sung", warning + " Vẫn sửa được các ngày khác.") + "<br>".join(lines)
    return "<br>".join(lines) or "60 ngày gần đây đều đã có số liệu."


def _entry_page(session: dict, form: dict, note: str = "", key: str = "", rows: str | None = None, status: int = 200) -> HTMLResponse:
    try:
        desk = entry.Desk(CONFIG)
    except entry.Refused as exc:
        return _page(TITLE, f"<h1>{escape(TITLE)}</h1>" + _note("bad", "Chưa nhập được", str(exc)), 503)
    with received.log_for(desk.store) as log:
        log.execute("BEGIN")
        entries, reading = desk.entries(log)
        recent = database.query(log, f"""
            SELECT eligible.*, EXISTS (SELECT 1 FROM entries p WHERE p.day = eligible.day AND p.id < eligible.id) AS had_entry
            FROM {received.ENTRIES} ORDER BY id DESC LIMIT 30""")
        waiting, differing = desk.waiting(log, session["name"]), desk.differing(log)
    cells = desk.cells(entries)
    gaps = _gaps(desk, entries, cells)
    if pending := desk.awaiting_release(entries):
        gaps += _note("late", "Dự báo tạm dừng để duyệt số đã sửa", "Báo người phụ trách duyệt ngày " + ", ".join(map(_day, pending)) + ". Không cần nhập lại.")
    token = f'<input type="hidden" name="token" value="{session["token"]}">'
    day = form.get("day") or _day(desk.today)
    unknown = form.get("known") == "no"
    reasons = "".join(f'<option value="{k}"{" selected" if form.get("reason") == k else ""}>{escape(v)}</option>' for k, v in entry.REASONS.items())
    value = {k: escape(form.get(k, ""), quote=True) for k in ("emergency", "regular")}
    feedback = f'<div id="feedback" tabindex="-1">{note}</div>' if rows is not None else ""
    # The box to tick belongs to the form that asked: `rows` is the table, None when it was the one-day form.
    tick = (f'<label class="choice" style="margin-bottom:16px"><input type="checkbox" name="confirm" value="{escape(key, quote=True)}"> '
            f'Tôi đã kiểm tra lại, số đúng</label>') if key else ""
    asked = "".join(f"""<form class="card" method="post" action="confirm">{token}<input type="hidden" name="day" value="{_day(d)}">
<input type="hidden" name="confirm" value="{k}"><p style="margin-top:0"><strong>Cần xác nhận.</strong> Dự báo sẽ dừng nếu chưa xác nhận hoặc sửa số. {escape(why)}</p>
<button>Số này đúng</button></form>""" for d, why, k in waiting)
    asked += "".join(f"""<form class="card" method="post" action="settle">{token}<input type="hidden" name="day" value="{_day(d)}">
<p style="margin-top:0"><strong>Nguồn có số khác cho ngày {_day(d)}.</strong> Đã nhập: {escape(entry._said(old))}. Nguồn hiện ghi: {escape(entry._said(new))}. Dự báo vẫn dùng số đã nhập cho đến khi có người chọn.</p>
<button name="use" value="source">Dùng số của nguồn</button> <button class="quiet" name="use" value="entered">Giữ số đã nhập</button></form>""" for d, old, new in differing)
    return _page(TITLE, f"""
<header><h1>{escape(TITLE)}</h1>{_forecast_link()}
<form method="post" action="logout">{token}<button class="quiet">Đăng xuất ({escape(session["name"])})</button></form></header>
{note if rows is None else ""}
<div class="card"><p style="margin-top:0">Hôm nay của hệ thống: <strong>{_day(desk.today)}</strong>. {_deadline(desk, reading)}</p>{gaps}</div>
{asked}
<form class="card" method="post" action="save" novalidate>{token}
<div class="field"><label for="day">Ngày (ngày/tháng/năm)</label><input id="day" name="day" type="text" inputmode="numeric" autocomplete="off" placeholder="ví dụ 09/01/2018" value="{escape(day, quote=True)}" aria-describedby="saved" required>
{_saved_values(desk, cells, entries, day, typed="known" in form)}
<p class="hint">Mở nhanh: <a href="./?day={_day(desk.today)}">hôm nay {_day(desk.today)}</a> · <a href="./?day={_day(desk.today - timedelta(days=1))}">hôm qua {_day(desk.today - timedelta(days=1))}</a></p></div>
<fieldset><legend>Số liệu của ngày này</legend>
<label class="choice"><input type="radio" name="known" value="yes"{"" if unknown else " checked"}> Đã có số (nhập 0 nếu không dùng túi nào)</label>
<label class="choice"><input type="radio" name="known" value="no"{" checked" if unknown else ""}> Chưa biết (để trống hai ô dưới)</label></fieldset>
<div class="pair"><div class="field"><label for="emergency">Cấp cứu (túi)</label><input id="emergency" name="emergency" type="text" inputmode="numeric" autocomplete="off" value="{value["emergency"]}"></div>
<div class="field"><label for="regular">Thường (túi)</label><input id="regular" name="regular" type="text" inputmode="numeric" autocomplete="off" value="{value["regular"]}"></div></div>
<div class="field" id="correct"><label for="reason">Lý do sửa</label><select id="reason" name="reason"><option value="">Chọn lý do</option>{reasons}</select>
<p class="hint">Chỉ cần khi sửa số đã có của ngày này. Số cũ vẫn được giữ trong nhật ký.</p></div>
{tick if rows is None else ""}
<button>Lưu</button>
<p class="hint">Chỉ nhập tổng số túi trong ngày. Không nhập thông tin người bệnh. Kiểm tra lại nếu tổng bằng 0, quá thấp hoặc quá cao so với các ngày trước.</p></form>
<details class="card"{" open" if rows is not None else ""}><summary>Nhập nhiều ngày cùng lúc từ một bảng</summary>
<form method="post" action="save-days" enctype="multipart/form-data">{token}
<a href="template.csv" download>Tải bảng mẫu CSV</a>
<p class="hint">Ghi ngày theo dạng ngày/tháng/năm, ví dụ 09/01/2018. Khi chưa biết số, ghi <code>x</code> vào cột <code>chua_biet</code> và để trống hai ô số. Có số thì để trống cột này.</p>
<p class="hint">Chỉ ghi <code>ly_do</code> khi sửa số đã có, đúng một trong các lý do sau.</p>
<ul class="hint">{"".join(f"<li>{escape(v)}</li>" for v in entry.REASONS.values())}</ul>
{feedback if not key else ""}
<div class="field"><label for="rows">Dán bảng CSV</label><textarea id="rows" name="rows" rows="8" spellcheck="false" placeholder="{",".join(entry.COLUMNS)}">
{escape(rows or "")}</textarea>
</div>
<div class="field"><label for="file">Hoặc chọn tệp CSV (tối đa {entry.MAX_CSV // 1024} KB)</label><br><input id="file" name="file" type="file" accept=".csv,text/csv"><label class="pick" for="file" hidden>Chọn tệp</label> <span id="chosen" aria-live="polite" hidden>Chưa chọn tệp nào</span>
<p class="hint">Có tệp thì chỉ dùng tệp. Trong Excel, lưu tệp với loại “CSV UTF-8”.</p></div>
{feedback if key else ""}
{tick if rows is not None else ""}
<button>Lưu tất cả</button></form></details>
<h2>Nhật ký nhập{f" ({len(recent)} lần gần nhất)" if recent else ""}</h2>
{_log(recent, desk.live)}
<p class="hint">Trong ngoặc: cấp cứu + thường. Bấm vào ngày dùng túi để sửa số của ngày đó.</p><script>{PICK}</script>""", status)


@app.get("/")
def home(request: Request, day: str = "") -> Response:
    session = _session(request)
    if not session:
        return _login_page()
    note, session["said"] = session["said"], ""
    return _entry_page(session, {"day": day[:10]}, note, rows="" if session.pop("table", False) else None)


@app.post("/save")
def save(request: Request, form: dict = Depends(_form)) -> Response:
    session = _session(request)
    if not session:
        return _login_page("Phiên đăng nhập đã hết. Đăng nhập lại rồi nhập lại số liệu; lần vừa rồi chưa được lưu.", 401)
    if not _sent_by(session, form):
        return _entry_page(session, form, _note("bad", "Chưa lưu", "Trang đã cũ. Kiểm tra lại số liệu rồi bấm Lưu lần nữa."), status=403)
    try:
        saved = entry.save(CONFIG, entry.iso(form.get("day", "")), form.get("emergency"), form.get("regular"), by=session["name"],
                           unknown=form.get("known") == "no", reason=form.get("reason", ""), confirmed=form.get("confirm", ""))
    except entry.NeedsConfirmation as exc:
        return _entry_page(session, form, _ask(str(exc), "Lưu"), exc.key, status=422)
    except entry.Refused as exc:
        return _entry_page(session, form, _note("bad", "Chưa lưu", str(exc)), status=422)
    return _saved(session, saved, day=saved["day"])


def _saved(session: dict, saved: dict, day: str = "", table: bool = False) -> Response:
    session["table"] = table
    message = saved.get("receipt", saved["message"])
    session["said"] = f'<div class="note done" role="status"><strong>{escape(message)}</strong></div>'
    return RedirectResponse(f"./?day={_day(day)}" if day else "./", 303)  # reloading the page does not send the entry again


@app.post("/confirm")
def confirm(request: Request, form: dict = Depends(_form)) -> Response:
    session = _session(request)
    if not session:
        return _login_page("Phiên đăng nhập đã hết. Đăng nhập lại; chưa có gì được lưu.", 401)
    if not _sent_by(session, form):
        return _entry_page(session, {}, _note("bad", "Chưa lưu", "Trang đã cũ. Kiểm tra lại số liệu rồi xác nhận lần nữa."), status=403)
    try:
        saved = entry.confirm(CONFIG, entry.iso(form.get("day", "")), by=session["name"], confirmed=form.get("confirm", ""))
    except entry.NeedsConfirmation as exc:
        return _entry_page(session, {}, _note("ask", "Số liệu đã đổi, chưa xác nhận", str(exc)), status=422)
    except entry.Refused as exc:
        return _entry_page(session, {}, _note("bad", "Chưa lưu", str(exc)), status=422)
    return _saved(session, saved)


@app.post("/settle")
def settle(request: Request, form: dict = Depends(_form)) -> Response:
    session = _session(request)
    if not session:
        return _login_page("Phiên đăng nhập đã hết. Đăng nhập lại; chưa có gì được lưu.", 401)
    if not _sent_by(session, form):
        return _entry_page(session, {}, _note("bad", "Chưa lưu", "Trang đã cũ. Kiểm tra lại số liệu rồi chọn lần nữa."), status=403)
    try:
        saved = entry.settle(CONFIG, entry.iso(form.get("day", "")), form.get("use", ""), by=session["name"])
    except entry.Refused as exc:
        return _entry_page(session, {}, _note("bad", "Chưa lưu", str(exc)), status=422)
    return _saved(session, saved, day=saved["day"])


@app.get("/template.csv")
def template(request: Request) -> Response:
    if not _session(request):
        return _login_page(status=401)
    output = io.StringIO()
    csv.writer(output).writerows([entry.COLUMNS, ("10/01/2018", 3, 64, "", ""), ("11/01/2018", "", "", "x", ""),
                                  ("12/01/2018", "", "", "x", entry.REASONS["unreliable"])])
    return Response(output.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="mau-nhap.csv"'})


@app.post("/save-days")
def save_days(request: Request, form: dict | str = Depends(_upload)) -> Response:
    session = _session(request)
    if not session:
        return _login_page("Phiên đăng nhập đã hết. Đăng nhập lại rồi nhập lại số liệu; lần vừa rồi chưa được lưu.", 401)
    if isinstance(form, str):
        return _entry_page(session, {}, _note("bad", "Chưa lưu dòng nào", form), rows="", status=422)
    table = form.get("file", form.get("rows", "").encode())
    rows = table.decode("utf-8-sig", "replace")
    if not _sent_by(session, form):
        return _entry_page(session, {}, _note("bad", "Chưa lưu", "Trang đã cũ. Kiểm tra lại số liệu rồi bấm Lưu tất cả lần nữa."), rows=rows, status=403)
    try:
        saved = entry.save_csv(CONFIG, table, by=session["name"], confirmed=form.get("confirm", ""))
    except entry.NeedsConfirmation as exc:
        return _entry_page(session, {}, _ask(f"{len(exc.rows)} dòng.", "Lưu tất cả") + _lines(exc.rows, "Cần kiểm tra lại"), exc.key, rows, status=422)
    except entry.BadRows as exc:
        note = _note("bad", "Chưa lưu dòng nào", f"{len(exc.rows)} dòng cần sửa.")
        return _entry_page(session, {}, note + _lines(exc.rows, "Lỗi"), rows=rows, status=422)
    except entry.Refused as exc:
        return _entry_page(session, {}, _note("bad", "Chưa lưu dòng nào", str(exc)), rows=rows, status=422)
    return _saved(session, saved, table=True)
