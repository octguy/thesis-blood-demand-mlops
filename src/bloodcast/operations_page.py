"""The operations page of the API (GET /operations): the panels of the Grafana operations dashboard without Grafana.

The panels, their SQL and their annotations are written by docker/grafana/generate_operations.py into
operations_panels.json, so this page and the optional Grafana dashboard show the same rows. A visitor chooses only a
store and two dates; the SQL is fixed. The page is plain HTML with SVG charts: no script, nothing loaded from elsewhere.
Service metrics (request rate, latency) and alert rules stay in Prometheus, which the page links to.
"""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
from datetime import UTC, date, datetime, timedelta
from html import escape
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

BOARDS = json.loads(Path(__file__).with_name("operations_panels.json").read_text(encoding="utf-8"))
DAY = 86400
COLORS = {"red": "#c4162a", "orange": "#c15c00", "blue": "#1f60c4", "gray": "#6b7280", "green": "#19730e",
          "purple": "#8f3bb8", "yellow": "#9a7500", "text": "#111827", "dark-green": "#0f766e"}
WIDTH, HEIGHT, LEFT, RIGHT, TOP, BOTTOM = 640, 220, 52, 8, 8, 24
STYLE = """
body{font:14px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1400px;padding:16px;color:#1f2937;background:#fff}
h1{font-size:20px;margin:0}h2{font-size:14px;margin:0 0 6px}header,form,.tiles,.legend{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:end}
form{margin:12px 0}.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));align-items:stretch}section{border:1px solid #d1d5db;border-radius:6px;padding:10px;min-width:0}
.value{font-size:18px;font-weight:600;overflow-wrap:anywhere}.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,480px),1fr));gap:12px}
.block{margin:12px 0}.scroll{overflow:auto;max-height:420px}table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:4px 8px;border-bottom:1px solid #e5e7eb;vertical-align:top}th,td.short{white-space:nowrap}td.long{min-width:150px}.last .scroll{max-height:none}.wide{grid-column:1/-1}
.error{color:#c4162a;font-weight:600}.note{color:#4b5563}svg{width:100%;height:auto;display:block}svg text{font-size:11px;fill:#4b5563}
"""


def _http(name: str) -> str:
    url = os.environ.get(name, "").strip().rstrip("/")
    return url if url.startswith(("http://", "https://")) else ""


def _ms(day: date, end: bool = False) -> int:
    stamp = int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()) * 1000
    return stamp + DAY * 1000 - 1 if end else stamp


def _day(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%d")


def _number(value, unit: str | None = None) -> str:
    if value is None:
        return "—"
    if unit == "percentunit":
        return f"{value * 100:.1f}%"
    if isinstance(value, (int, float)):
        return (f"{value:.3f}".rstrip("0").rstrip(".") or "0") + (" s" if unit == "suffix: s" else "")
    return str(value)


def _chart(panel: dict, rows: list[dict], spans: list[dict], marks: list[dict], start: int, end: int) -> str:
    """One SVG. `start` and `end` are seconds; a gap longer than the panel's limit breaks a line."""
    unit, names = panel["unit"], [k for k in (rows[0] if rows else {}) if k != "time"]
    values = [r[n] for r in rows for n in names if r[n] is not None]
    if not values:
        return '<p class="note">No values in this range.</p>'

    def scale(v):  # symmetric log: one extreme day must not flatten the rest
        return math.copysign(math.log2(1 + abs(v)), v) if panel["symlog"] else v

    low, high = min(values), max(values)
    if panel["minimum"] is not None:
        low = min(low, panel["minimum"])
    if low == high:
        low, high = low - 0.5, high + 0.5

    def x(t):
        return LEFT + (WIDTH - LEFT - RIGHT) * (min(max(t, start), end) - start) / max(end - start, 1)

    def y(v):
        return TOP + (HEIGHT - TOP - BOTTOM) * (1 - (scale(v) - scale(low)) / (scale(high) - scale(low)))

    out = [f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{escape(panel["title"], True)}">']
    for s in spans:
        if s["timeEnd"] >= start and s["time"] <= end:
            out.append(f'<rect class="alert" x="{x(s["time"]):.1f}" y="{TOP}" width="{max(x(s["timeEnd"]) - x(s["time"]), 1):.1f}" '
                       f'height="{HEIGHT - TOP - BOTTOM}" fill="{s["color"]}"><title>{escape(s["text"])}</title></rect>')
    for i in range(5):
        level = low + (high - low) * i / 4
        out.append(f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(level):.1f}" y2="{y(level):.1f}" stroke="#e5e7eb"/>'
                   f'<text x="{LEFT - 4}" y="{y(level) + 4:.1f}" text-anchor="end">{escape(_number(level, unit))}</text>')
        t = start + (end - start) * i / 4
        if i == 0 or _day(t) != _day(start + (end - start) * (i - 1) / 4):
            out.append(f'<text x="{x(t):.1f}" y="{HEIGHT - 6}" text-anchor="{("start", "middle", "middle", "middle", "end")[i]}">{_day(t)}</text>')
    legend = ["Logarithmic scale"] if panel["symlog"] else []
    for name in names:
        look = panel["series"].get(name, {})
        color = COLORS.get(look.get("color"), COLORS["blue"])
        points = [(r["time"], r[name]) for r in rows if r[name] is not None]
        if not points:
            continue
        if look.get("line", True):
            path, last = [], None
            for t, v in points:
                broken = last is None or (panel["gap"] and t - last > panel["gap"])
                path.append(f"{'M' if broken else 'L'}{x(t):.1f} {y(v):.1f}")
                last = t
            dash = ' stroke-dasharray="8 6"' if look.get("dash") else ""
            out.append(f'<path d="{"".join(path)}" fill="none" stroke="{color}" stroke-width="{look.get("width", 2)}"{dash}/>')
        if look.get("points") or not look.get("line", True) or len(points) == 1:
            out += [f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="2" fill="{color}"/>' for t, v in points]
        legend.append(f'<span><b style="color:{color}">{"- -" if look.get("dash") else "●" if not look.get("line", True) else "—"}</b> {escape(look.get("shown") or name)}</span>')
    for m in marks:
        if start <= m["time"] <= end:
            out.append(f'<line class="decision" x1="{x(m["time"]):.1f}" x2="{x(m["time"]):.1f}" y1="{TOP}" y2="{HEIGHT - BOTTOM}" stroke="{m["color"]}" stroke-dasharray="3 3"/>')
    half = (WIDTH - LEFT - RIGHT) * DAY / max(end - start, 1) / 2
    shown = {n: panel["series"].get(n, {}).get("shown") or n for n in names}
    for r in rows:  # the browser shows <title> on hover
        notes = [s["text"] for s in spans if s["time"] <= r["time"] < s["timeEnd"]] + [m["text"] for m in marks if m["time"] == r["time"]]
        tip = "\n".join([_day(r["time"]), *(f"{shown[n]}: {_number(r[n], unit)}" for n in names if r[n] is not None), *map(str, notes)])
        out.append(f'<rect x="{x(r["time"]) - half:.1f}" y="{TOP}" width="{max(2 * half, 1):.1f}" height="{HEIGHT - TOP - BOTTOM}" fill="transparent"><title>{escape(tip)}</title></rect>')
    return "".join(out) + f'</svg><div class="legend">{"".join(legend)}</div>'


def _color(colors: dict, text: str) -> str | None:
    """The colour of a value: by its exact text, or by a pattern (docker/grafana/generate_operations.py, begins)."""
    return COLORS.get(colors.get(text) or next((c for p, c in colors.items() if p.startswith("^") and re.match(p, text)), None))


def _table(panel: dict, rows: list[dict]) -> str:
    if not rows:
        return '<p class="note">Nothing to show.</p>'
    # A table with nothing to list says so in one cell, and its columns without any value are not shown.
    said = len(rows) > 1 or list(rows[0].values()).count(None) < len(rows[0]) - 1
    names = [k for k in rows[0] if k not in panel["hidden"] and not k.endswith("_link") and (said or rows[0][k] is not None)]
    body = []
    for r in rows:
        cells = []
        for n in names:
            text, link = ("" if r[n] is None else f"{r[n]:.{panel['decimals'][n]}f}" if n in panel["decimals"] and isinstance(r[n], (int, float)) else _number(r[n])), str(r.get(f"{n}_link") or "")
            color = _color(panel["colors"].get(n, {}), text)
            if link.startswith(("http://", "https://")) and text:
                cells.append(f'<td class={"long" if len(text) > 40 else "short"}><a href="{escape(link, True)}" target="_blank" rel="noopener noreferrer"{f" style=color:{color}" if color else ""}>{escape(text)}</a></td>')
                continue
            cells.append(f'<td{" class=long" if len(text) > 40 else " class=short" if len(text) < 24 else ""}{f" style=color:{color}" if color else ""}>{escape(text)}</td>')
        body.append(f"<tr>{''.join(cells)}</tr>")
    heads = [panel["names"].get(n, n) for n in names]
    return f'<div class="scroll"><table><thead><tr>{"".join(f"<th>{escape(n)}</th>" for n in heads)}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def _filled(value, words: dict):
    """The same panel with every variable replaced by its value."""
    if isinstance(value, str):
        for name, text in words.items():
            value = value.replace(name, text)
        return value
    if isinstance(value, dict):
        return {k: v if k in ("sql", "postgres") else _filled(v, words) for k, v in value.items()}
    return [_filled(v, words) for v in value] if isinstance(value, list) else value


def render(query, env: str, start: date | None, end: date | None, dialect: str = "sql") -> str:
    """`query(sql, env=...)` returns the rows of a read-only store as dicts. `dialect`: "sql" (SQLite) or "postgres"."""
    board = BOARDS[env]
    days = query("SELECT MIN(target_date) AS first, MAX(target_date) AS last FROM forecasts WHERE role = 'champion'", env=env)[0]
    if end is None:
        end = date.fromisoformat(days["last"][:10]) if days["last"] else datetime.now(UTC).date()
    if start is None:  # a year, or less when the store is younger
        start = end - timedelta(days=364)
        if days["first"]:
            start = min(max(start, date.fromisoformat(days["first"][:10])), end)
    if start > end:
        raise HTTPException(400, "The start date is after the end date.")
    replace = {"$__from": str(_ms(start)), "$__to": str(_ms(end, True)), "${env}": f"bloodcast-{env}",
               "__PREFECT_URL__": _http("BLOODCAST_PREFECT_URL").replace("'", "%27"),
               "__MLFLOW_URL__": _http("BLOODCAST_MLFLOW_URL").replace("'", "%27")}

    def run(sql):
        for name, value in replace.items():
            sql = sql.replace(name, value)
        return query(sql, env=env)

    titles = {}
    for name, sql in board["variables"].items():
        try:
            got = run(sql[dialect])
            titles["${" + name + "}"] = str(next(iter(got[0].values()))) if got else ""
        except sqlite3.Error:
            titles["${" + name + "}"] = ""
    done = query("SELECT value FROM state WHERE key = 'replay_completed'", env=env)
    again = "" if done and done[0]["value"] == "true" else '<meta http-equiv="refresh" content="60">'  # nothing new can come
    parts, trial, heading = {"now": [], "stat": [], "timeseries": [], "table": []}, [], ""
    for panel in board["panels"]:
        original, panel = panel["title"], _filled(panel, titles)
        title = panel["title"]
        try:
            rows = run(panel[dialect])
            if panel["type"] == "stat":
                value = rows[0]["value"] if rows else None
                color = _color(panel["colors"].get("value", {}), str(value)) or "inherit"
                shown = escape(_number(value))
                link = rows[0].get("value_link") if rows else None
                if link and link.startswith(("http://", "https://")):
                    shown = f'<a href="{escape(link, True)}" target="_blank" rel="noopener noreferrer">{shown}</a>'
                body = f'<div class="value" style="color:{color}">{shown}</div>'
            elif panel["type"] == "table":
                body = _table(panel, rows)
            else:
                notes = [(a["span"], [{**r, "color": a["color"]} for r in run(a[dialect])]) for a in board["annotations"] if original in a["panels"]]
                if panel["section"] and rows:  # a trial has its own days
                    rows = [{"time": _ms(date.fromisoformat(r["day"])) // 1000, **{k: v for k, v in r.items() if k not in ("day", "night")}} for r in rows]
                    first_night, last_night = rows[0]["time"], rows[-1]["time"] + DAY
                    body = _chart(panel, rows, [], [], first_night, last_night)
                else:
                    body = _chart(panel, rows, [r for span, rs in notes if span for r in rs],
                                  [r for span, rs in notes if not span for r in rs], _ms(start) // 1000, _ms(end, True) // 1000)
        except sqlite3.Error as exc:  # an unreadable panel must look broken, not empty
            body = f'<p class="error">Query failed: {escape(str(exc))}</p>'
        if panel["section"]:
            heading = panel["section"]
        (trial if panel["section"] else parts["now" if panel["type"] == "stat" and "$__to" not in panel[dialect] else panel["type"]]).append(f'<section{" class=wide" if panel["wide"] and panel["section"] else ""} title="{escape(panel["description"], True)}"><h2>{escape(title)}</h2>{body}</section>')

    links = []
    prometheus = _http("BLOODCAST_PROMETHEUS_URL")
    if prometheus:
        graph = prometheus + "/graph?g0.tab=0&g0.range_input=1h&g0.expr="
        links += [("Service alerts", prometheus + "/alerts"),
                  ("Requests per second", graph + quote("sum by (path) (rate(bloodcast_http_requests_total[1m]))")),
                  ("p95 latency", graph + quote("histogram_quantile(0.95, sum by (le, path) (rate(bloodcast_http_request_seconds_bucket[5m])))"))]
    if env == "prod" and _http("BLOODCAST_PREFECT_URL"):
        links.append(("Maintenance", _http("BLOODCAST_PREFECT_URL") + "/deployments"))
    if env == "prod" and _http("BLOODCAST_MLFLOW_DEV_URL"):
        links.append(("Workbench", _http("BLOODCAST_MLFLOW_DEV_URL") + "/#/experiments?workflowType=machine_learning"))
    anchors = " · ".join(f'<a href="{escape(u, True)}" target="_blank" rel="noopener noreferrer">{t}</a>' for t, u in links)
    everything = urlencode({"env": env})
    # Closed to one line when this store never had a trial.
    has_trial = not titles.get("${shadow_none}")
    shadow = (f'<details class="block" open><summary><b>{escape(heading)}</b></summary><div class="charts">{"".join(trial)}</div></details>'
              if has_trial else f'<p class="block">{escape(heading)}</p>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{again}<title>Operations · {env.capitalize()}</title><style>{STYLE}</style></head><body>
<header><h1>Operations · {env.capitalize()}</h1><span>{anchors}</span></header>
<form method="get"><input type="hidden" name="env" value="{env}"><label>From <input type="date" name="start" value="{start}" required></label>
<label>Day shown <input type="date" name="end" value="{end}" required></label><button>Show</button><a href="?{everything}">Latest year</a>
</form>
<h2>Now</h2><div class="tiles">{"".join(parts["now"])}</div>
<h2>Days in the time range</h2>
<div class="tiles">{"".join(parts["stat"])}</div>
{"".join(f'<div class="block">{t}</div>' for t in parts["table"][:-1])}{shadow}<p><b>{escape(titles["${availability}"])}</b> {escape(board["key"])}</p><div class="charts">{"".join(parts["timeseries"])}</div>
<h2>Full history · all dates</h2>{"".join(f'<div class="block last">{t}</div>' for t in parts["table"][-1:])}</body></html>"""


def router(query, dialect=lambda env: "sql") -> APIRouter:
    routes = APIRouter()

    @routes.get("/operations", response_class=HTMLResponse, include_in_schema=False)
    def operations(env: str = Query("prod", pattern="^(prod|dev)$"), start: date | None = None, end: date | None = None) -> HTMLResponse:
        return HTMLResponse(render(query, env, start, end, dialect(env)), headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"})

    return routes
