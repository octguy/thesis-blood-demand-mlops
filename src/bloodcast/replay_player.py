"""Self-contained zero-reload HTML5 Canvas/JS interactive replay player (2 tabs).

Designed to run inside `st.iframe(...)` with zero external CDN requests.
All causal filtering happens in-browser: on frame `idx` (`target_date = forecasts[idx].d`),
only monitoring rows and alerts strictly before `target_date` are visible, while lifecycle
events up to `target_date` are shown.
"""

from __future__ import annotations

import json
from typing import Any

from bloodcast.operator_view import (
    comparison, feature_label, incident_rows, model_links, next_gate, policy_label, reading,
)

# Static markup only. Widget state stays in Streamlit, playback stays in the browser.
TIME_PANEL = """
<style>
.st-key-bc_time, #bc-clock {
  position: fixed; right: 14px; z-index: 1000;
  background: var(--st-background-color, Canvas); color: var(--st-text-color, CanvasText);
  border: 1px solid color-mix(in srgb, currentColor 16%, transparent);
  box-shadow: 0 4px 20px #10233c18;
}
#bc-clock {
  top: 76px; min-height: 42px; border-radius: 20px; padding: 0 11px;
  display: flex; align-items: center; gap: 7px; cursor: pointer; font-size: 13px;
}
#bc-clock .clock-icon {
  position: relative; width: 20px; height: 20px;
  border: 2px solid currentColor; border-radius: 50%;
}
#bc-clock .clock-icon::before, #bc-clock .clock-icon::after {
  content: ""; position: absolute; left: 7px; bottom: 7px;
  height: 7px; width: 2px; border-radius: 2px; background: currentColor;
}
#bc-clock .clock-icon::after { height: 6px; transform-origin: 1px 5px; transform: rotate(120deg); }
#bc-clock:hover, #bc-clock[aria-expanded=true] { color: #257de0; border-color: currentColor; }
.st-key-bc_time {
  top: 126px; width: min(348px, calc(100vw - 28px)); padding: 14px;
  max-height: calc(100dvh - 146px); overflow: auto; border-radius: 14px;
  opacity: 0; visibility: hidden; transform: translateX(8px);
  transition: opacity .16s, transform .16s, visibility .16s;
}
.st-key-bc_time.open { opacity: 1; visibility: visible; transform: none; }
@media (prefers-reduced-motion: reduce) { .st-key-bc_time { transition: none; } }
</style>
<button id="bc-clock" aria-label="Nguồn và thời gian"
        aria-expanded="false" aria-controls="bc-panel">
  <span class="clock-icon" aria-hidden="true"></span><span id="bc-clock-text">Nguồn và thời gian</span>
</button>
<script>
(() => {
  const button = document.getElementById("bc-clock");
  const panel = document.querySelector(".st-key-bc_time");
  if (!panel || !button) return;
  panel.id = "bc-panel";
  const idle = () => {
    clearTimeout(panel.hideTimer);
    panel.hideTimer = setTimeout(() => {
      if (panel.matches(":active, :hover") || panel.querySelector('[role="combobox"][aria-expanded="true"], :focus-visible')
          || panel.querySelector("#bc-transport")?.shadowRoot?.querySelector(":focus-visible")) {
        idle();
      } else close();
    }, 4000);
  };
  const close = () => {
    clearTimeout(panel.hideTimer);
    panel.listeners?.abort();
    panel.classList.remove("open");
    button.setAttribute("aria-expanded", "false");
    document.getElementById("bc-clock-text").textContent = "Nguồn và thời gian";
    button.setAttribute("aria-label", "Nguồn và thời gian");
  };
  const open = () => {
    panel.listeners?.abort();
    panel.listeners = new AbortController();
    const options = {signal: panel.listeners.signal};
    panel.classList.add("open");
    button.setAttribute("aria-expanded", "true");
    document.getElementById("bc-clock-text").textContent = "Đóng điều khiển";
    button.setAttribute("aria-label", "Đóng điều khiển");
    for (const event of ["pointermove", "keydown", "input", "click", "scroll"])
      panel.addEventListener(event, idle, options);
    document.addEventListener("pointerdown", e => {
      if (!panel.contains(e.target) && !button.contains(e.target) &&
          !e.target.closest('[role="listbox"], [data-baseweb="popover"]')) close();
    }, options);
    window.addEventListener("blur", () => {
      if (document.activeElement?.tagName === "IFRAME") close();
    }, options);
    document.addEventListener("keydown", e => {
      if (e.key === "Escape") { close(); button.focus(); }
    }, options);
    idle();
  };
  button.onclick = e => {
    if (panel.classList.contains("open")) return close();
    open();
    if (!e.detail) panel.querySelector("input:checked")?.focus();
  };
  const mode = document.getElementById("bc-view-state")?.dataset.mode;
  if (mode === "live" && panel.dataset.mode === "replay") close();
  else if (panel.classList.contains("open")) open();
  panel.dataset.mode = mode || "";

})();
</script>
"""


def show_replay(get, *, source: str, dark: bool) -> None:
    """Mount the read-only demo. Only entering or reloading it requests a bundle."""
    import httpx
    import streamlit as st

    environment = source.title()
    try:
        bundle = get("/replay/bundle", env=source, timeout=15.0)
    except httpx.HTTPError as exc:
        st.warning(f"Chưa tải được bản ghi từ {environment} ({exc}).")
        return
    rows = bundle.get("forecasts") or []
    if not rows:
        st.info(f"{environment} · Chưa có dự báo để phát lại.")
        return
    meta = bundle.get("meta") or {}
    st.session_state["mlflow_runs_url"] = model_links(meta, rows[-1].get("v")).get("runs", "")
    label = meta.get("series_label") or meta.get("target_series") or "máu"
    st.header(f"Dự báo nhu cầu {label}")
    origin = "Zenodo 14651033 · " if "Zenodo" in meta.get("data_source", "") else ""
    end = " · Đã kết thúc" if meta.get("replay_completed") else ""
    st.caption(f"{environment} · Phát lại · {origin}{rows[0]['d']} – {rows[-1]['d']}{end} · Chỉ đọc")
    if meta.get("data_source"):
        st.sidebar.caption(meta["data_source"])
    st.iframe(render_smooth_replay_html(bundle, dark=dark), height="content", alt="Phát lại theo ngày")


def render_smooth_replay_html(bundle: dict[str, Any], dark: bool = False) -> str:
    """Return a self-contained HTML document implementing the cached 2-tab smooth replay player."""
    meta = bundle.get("meta") or {}
    policy = meta.get("policy") or {}
    last_train = meta.get("ops_start")
    checks = {}
    events = iter(bundle.get("events", []))
    event = next(events, None)
    for forecast in bundle.get("forecasts", []):
        day = forecast["d"]
        while event and event["d"] <= day:
            if event["ev"] in ("gate_pass", "gate_fail") and (
                event["det"].get("reason", "").startswith("alert:")
                or event["det"].get("reason") == "schedule"
            ):
                last_train = event["d"]
            event = next(events, None)
        checks[day] = next_gate(policy, last_train, day)
    bundle = {
        **bundle,
        "checks": checks,
        "policyLabel": policy_label(policy, meta.get("shadow_days")),
        "incidentRows": {
            day: incident_rows(items, policy) for day, items in bundle.get("incidents", {}).items()
        },
        "evidence": {
            v: {**model_links(meta, v), "features": feature_label(run)}
            for v, run in meta.get("runs", {}).items()
        },
        "events": [{**e, "score": comparison(e["det"])} for e in bundle.get("events", [])],
        "alerts": [
            {**a, "reading": reading(a["r"], a.get("val"), a.get("th"))}
            for a in bundle.get("alerts", [])
        ],
    }
    safe_json = json.dumps(bundle, ensure_ascii=False).replace("</", "<\\/")
    theme_cls = "dark" if dark else "light"

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<style>
  :root, :host {{
    --bg: #ffffff;
    --surface: #f8fafc;
    --surface-2: #f1f5f9;
    --border: #e2e8f0;
    --text: #0f172a;
    --muted: #64748b;
    --forecast: #257de0;
    --actual: #f47230;
    --stockout: #dc2626;
    --stockout-bg: #fef2f2;
    --stockout-bd: #fecaca;
    --warn: #d97706;
    --warn-bg: #fffbeb;
    --warn-bd: #fde68a;
    --ok: #059669;
    --ok-bg: #ecfdf5;
    --ok-bd: #a7f3d0;
    --info: #2563eb;
    --info-bg: #eff6ff;
    --info-bd: #bfdbfe;
    --promote: #0f766e;
    --challenger: #7c3aed;
    --raw: #94a3b8;
    --rule: #666666;
    --grid: #e2e8f0;
    --shadow: 0 1px 2px rgba(15,23,42,0.05);
  }}
  body.dark, :host(.dark) {{
    --bg: #0e1117;
    --surface: #161b22;
    --surface-2: #1f2937;
    --border: #30363d;
    --text: #e6edf3;
    --muted: #9ca3af;
    --forecast: #338ced;
    --actual: #e76624;
    --stockout: #f87171;
    --stockout-bg: rgba(239,68,68,0.12);
    --stockout-bd: rgba(248,113,113,0.4);
    --warn: #fbbf24;
    --warn-bg: rgba(245,158,11,0.12);
    --warn-bd: rgba(251,191,36,0.4);
    --ok: #34d399;
    --ok-bg: rgba(16,185,129,0.12);
    --ok-bd: rgba(52,211,153,0.4);
    --info: #60a5fa;
    --info-bg: rgba(59,130,246,0.12);
    --info-bd: rgba(96,165,250,0.4);
    --promote: #14b8a6;
    --challenger: #a78bfa;
    --raw: #64748b;
    --rule: #9ca3af;
    --grid: #27303a;
    --shadow: none;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
    font-size: 13.5px;
    line-height: 1.42;
  }}
  .wrap {{ padding: 4px 4px 24px; max-width: 100%; }}

  /* Sticky Playback Deck */
  .deck {{
    position: sticky;
    top: 0;
    z-index: 20;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 12px 8px;
    box-shadow: var(--shadow);
    margin-bottom: 10px;
  }}
  .deck-top {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 8px;
  }}
  .btn-group {{ display: flex; flex-wrap: wrap; align-items: center; gap: 5px; }}
  button.ctrl, select.ctrl {{
    min-height: 34px;
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 12.5px;
    font-weight: 500;
    cursor: pointer;
    transition: background .12s, border-color .12s;
  }}
  button.ctrl:hover {{ background: var(--surface-2); border-color: var(--forecast); }}
  button.ctrl:disabled {{ opacity: .45; cursor: default; }}
  button.ctrl[aria-pressed="true"] {{
    color: var(--forecast);
    border-color: currentColor;
    background: var(--info-bg);
  }}
  .rate {{ color: var(--muted); font-size: 12px; margin-left: 4px; }}
  @media (max-width: 920px) {{
    .deck button.ctrl, .deck select.ctrl {{ padding: 5px 6px; }}
    .rate span {{ display: none; }}
  }}
  @media (max-width: 540px) {{
    .deck {{ padding: 8px; }}
    button.ctrl {{ padding: 5px 7px; }}
    .long {{ display: none; }}
    .transport {{ justify-content: center; width: 100%; }}
    .deck .pill.toast {{ max-width: 100%; }}
  }}
  button.ctrl.primary {{
    background: var(--forecast);
    color: #fff;
    border-color: var(--forecast);
    min-width: 98px;
  }}
  button.ctrl.primary:hover {{ opacity: .92; }}
  button.spd {{
    background: transparent;
    color: var(--muted);
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 3px 7px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }}
  button.spd.active {{
    background: var(--surface-2);
    color: var(--forecast);
    border-color: var(--border);
  }}
  .status-row {{
    width: 100%;
    font-variant-numeric: tabular-nums;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    font-size: 12px;
  }}
  .pill {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 9px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--bg);
    font-weight: 600;
    white-space: nowrap;
  }}
  @media (min-width: 620px) {{ .status-row {{ flex-wrap: nowrap; }} }}
  .pill.date {{ color: var(--text); }}
  .pill.champ {{ color: var(--forecast); border-color: var(--info-bd); background: var(--info-bg); }}
  .pill.shadow {{ color: var(--challenger); border-color: rgba(124,58,237,.35); background: rgba(124,58,237,.08); }}
  .pill.toast {{
    color: var(--promote);
    border-color: var(--ok-bd);
    background: var(--ok-bg);
    min-width: 0;
    flex: 0 1 auto;
    max-width: 360px;
    overflow: hidden;
    text-overflow: ellipsis;
  }}

  /* Scrubber + Event Markers */
  .scrub-wrap {{ position: relative; padding: 2px 0 4px; }}
  input[type=range].scrubber {{
    width: 100%;
    margin: 0;
    accent-color: var(--forecast);
    cursor: pointer;
  }}
  #markerCanvas {{
    display: block;
    width: 100%;
    height: 12px;
    margin-top: 2px;
    border-radius: 3px;
  }}
  .chips {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 5px;
    margin-top: 4px;
  }}
  button.chip {{
    background: var(--bg);
    color: var(--muted);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 3px 6px;
    font-size: 11px;
    cursor: pointer;
  }}
  button.chip:hover {{ color: var(--text); border-color: var(--forecast); }}
  button.chip.promote {{ color: var(--promote); border-color: var(--ok-bd); }}
  button.chip.alert {{ color: var(--stockout); border-color: var(--stockout-bd); }}

  :host .deck {{ padding: 0; margin: 0; border: 0; background: none; box-shadow: none; }}
  :host .btn-group {{ justify-content: space-between; width: 100%; }}
  :host .long {{ display: none; }}
  :host .transport button.ctrl {{ padding: 4px; flex: 1; min-width: 38px; }}
  :host button.ctrl.primary {{ flex: 2; min-width: 88px; }}
  :host .rate {{ display: flex; width: 100%; justify-content: space-between; align-items: center; margin: 3px 0; }}
  :host .rate span {{ display: inline; }}
  :host select.ctrl {{ min-height: 30px; }}
  :host .status-row {{ flex-wrap: wrap; }}
  :host .pill.date {{ width: 100%; padding: 2px 0; background: none; border: 0; font-size: 14px; }}
  :host button.ctrl {{ font-size: 12px; padding: 5px 8px; }}
  :host details {{ margin-top: 6px; }}
  :host summary {{ cursor: pointer; font-size: 12px; color: var(--muted); }}
  :host details .btn-group, :host .status-row {{ margin: 8px 0; }}
  :host .deck {{ font: 13px/1.4 system-ui, sans-serif; color: var(--text); }}
  /* Tabs */
  .tabs {{
    display: flex;
    gap: 4px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 12px;
  }}
  button.tab {{
    background: transparent;
    color: var(--muted);
    border: none;
    border-bottom: 2.5px solid transparent;
    padding: 8px 14px;
    font-size: 13.5px;
    font-weight: 600;
    cursor: pointer;
    margin-bottom: -1px;
  }}
  button.tab:hover {{ color: var(--text); }}
  button.tab.active {{ color: var(--forecast); border-bottom-color: var(--forecast); }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; }}

  /* Banners & Cards */
  .banner {{
    border-radius: 8px;
    border: 1px solid var(--border);
    padding: 9px 12px;
    margin-bottom: 10px;
    font-size: 13px;
  }}
  .banner.ok {{ background: var(--ok-bg); border-color: var(--ok-bd); }}
  .banner.warning {{ background: var(--warn-bg); border-color: var(--warn-bd); }}
  .banner.critical {{ background: var(--stockout-bg); border-color: var(--stockout-bd); }}
  .banner.info {{ background: var(--info-bg); border-color: var(--info-bd); }}
  .banner.critical {{ color: var(--stockout); }}

  .card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    margin-bottom: 10px;
  }}
  .card h3 {{ margin: 0 0 4px; font-size: 20px; font-weight: 700; }}
  .sub {{ color: var(--muted); font-size: 12.5px; margin-bottom: 8px; }}

  .grid-3 {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }}
  .grid-4 {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; }}
  .grid-2 {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; }}
  @media (max-width: 760px) {{
    .grid-4 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .grid-2 {{ grid-template-columns: 1fr; }}
  }}
  @media (max-width: 540px) {{
    .grid-3, .grid-4 {{ grid-template-columns: 1fr; }}
  }}

  .kpi {{
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 9px 11px;
  }}
  .kpi .lbl {{ font-size: 11.5px; color: var(--muted); margin-bottom: 3px; }}
  .kpi .val {{ font-size: 24px; font-weight: 700; letter-spacing: -0.02em; }}
  .kpi .delta {{ font-size: 11.5px; color: var(--muted); margin-top: 2px; }}
  .kpi .delta.bad {{ color: var(--stockout); font-weight: 600; }}
  .kpi .delta.good {{ color: var(--ok); font-weight: 600; }}

  .chart-head {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 4px;
  }}
  .chart-title {{ font-size: 14px; font-weight: 700; }}
  .legend {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    font-size: 11.5px;
    color: var(--muted);
    margin-bottom: 4px;
  }}
  .leg-item {{ display: inline-flex; align-items: center; gap: 4px; }}
  .swatch {{ display: inline-block; width: 12px; height: 3px; border-radius: 2px; }}
  .dot-sw {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; }}
  .chart-box {{ position: relative; width: 100%; }}
  canvas.plot {{ display: block; width: 100%; }}
  .tooltip {{
    position: absolute;
    pointer-events: none;
    display: none;
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 6px 9px;
    font-size: 11.5px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.14);
    z-index: 30;
    white-space: nowrap;
  }}

  /* Tables */
  .tbl-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
  th, td {{
    text-align: left;
    padding: 6px 8px;
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
  }}
  th {{ color: var(--muted); font-weight: 600; background: var(--surface); }}
  td.wrap-col {{ white-space: normal; min-width: 180px; }}
  tr:last-child td {{ border-bottom: none; }}
  .tag-ok {{ color: var(--ok); font-weight: 600; }}
  .tag-bad {{ color: var(--stockout); font-weight: 600; }}
  .tag-low {{ color: var(--forecast); font-weight: 600; }}
  .tag-warn {{ color: var(--warn); font-weight: 600; }}
  .pbar {{
    height: 6px;
    background: var(--surface-2);
    border-radius: 999px;
    overflow: hidden;
    margin-top: 5px;
  }}
  .pbar > div {{ height: 100%; background: var(--challenger); border-radius: 999px; }}
</style>
</head>
<body class="{theme_cls}">
<div class="wrap">
  <div class="deck">
    <div class="deck-top">
      <span class="pill date" id="pillDate">—</span>
      <div class="btn-group transport" role="group" aria-label="Điều khiển phát lại">
        <button class="ctrl" id="btnRewind" aria-label="Tua lùi" title="Tua lùi liên tục">◀◀<span class="long"> Tua lùi</span></button>
        <button class="ctrl" id="btnPrev" aria-label="Lùi một ngày">−1<span class="long"> ngày</span></button>
        <button class="ctrl primary" id="btnPlay" title="Phát từng ngày, mỗi giây một ngày">▶ Phát</button>
        <button class="ctrl" id="btnNext" aria-label="Tiến một ngày">+1<span class="long"> ngày</span></button>
        <button class="ctrl" id="btnForward" aria-label="Tua nhanh" title="Tua nhanh liên tục"><span class="long">Tua nhanh </span>▶▶</button>
        <label class="rate"><span>Tốc độ tua</span>
          <select class="ctrl" id="speed" aria-label="Tốc độ tua" title="Tốc độ tua tiến và lùi">
            <option value="1">1 ngày/s</option>
            <option value="5">5 ngày/s</option>
            <option value="15" selected>15 ngày/s</option>
            <option value="30">30 ngày/s</option>
            <option value="60">60 ngày/s</option>
          </select>
        </label>
      </div>
    </div>
    <div class="scrub-wrap">
      <input type="range" class="scrubber" id="scrubber" aria-label="Ngày phát lại" min="0" max="0" value="0" />
      <canvas id="markerCanvas"></canvas>
    </div>
    <details>
      <summary>Mốc thời gian và sự kiện</summary>
      <div class="btn-group">
        <button class="ctrl" id="btnReset">↺ Về đầu</button>
        <button class="ctrl" id="btnWeek">+7 ngày</button>
        <button class="ctrl" id="btnNextEv">Sự kiện kế →</button>
      </div>
      <div class="status-row">
        <span class="pill champ" id="pillChamp">—</span>
        <span class="pill shadow" id="pillShadow" style="display:none;"></span>
        <span class="pill toast" id="pillToast" style="display:none;"></span>
      </div>
      <div class="chips" id="milestoneChips"></div>
    </details>
  </div>

  <div class="tabs">
    <button class="tab active" data-tab="daily">Dự báo ngày</button>
    <button class="tab" data-tab="ops">Giám sát mô hình</button>
  </div>

  <!-- TAB 1: DAILY USAGE -->
  <div class="panel active" id="panel-daily">
    <div class="card">
      <h3><span id="planHeading"></span> <button class="spd" id="planInfo" aria-label="Ý nghĩa dự báo" aria-expanded="false" aria-controls="planNote">ⓘ</button></h3>
      <div class="sub" id="planNote" hidden>Dự báo nhu cầu, không phải số lượng cần đặt hàng.</div>
      <div class="sub" id="planSub"></div>
      <div class="grid-3">
        <div class="kpi">
          <div class="lbl">Dự báo trung vị</div>
          <div class="val" id="planMed">—</div>
          <div class="delta" id="planMedDelta">—</div>
        </div>
        <div class="kpi">
          <div class="lbl">Cận dưới</div>
          <div class="val" id="planLo">—</div>
          <div class="delta" id="planLoDelta">—</div>
        </div>
        <div class="kpi">
          <div class="lbl">Cận trên</div>
          <div class="val" id="planHi">—</div>
          <div class="delta" id="planHiDelta">—</div>
        </div>
      </div>
      <div class="sub" style="margin:6px 0 0;" id="planFoot"></div>
    </div>

    <div class="grid-4">
      <div class="kpi">
        <div class="lbl" id="dLblMae">Sai số tuyệt đối TB (28 ngày)</div>
        <div class="val" id="dValMae">—</div>
        <div class="delta" id="dSubMae">—</div>
      </div>
      <div class="kpi">
        <div class="lbl">Vượt cận trên</div>
        <div class="val" id="dValOver">—</div>
        <div class="delta" id="dSubOver">—</div>
      </div>
      <div class="kpi">
        <div class="lbl">Dưới cận dưới</div>
        <div class="val" id="dValUnder">—</div>
        <div class="delta" id="dSubUnder">—</div>
      </div>
      <div class="kpi">
        <div class="lbl">Trong khoảng dự báo</div>
        <div class="val" id="dValCov">—</div>
        <div class="delta" id="dSubCov">—</div>
      </div>
    </div>

    <div class="banner info" id="trustBanner"></div>
    <details class="card" id="missReview" hidden>
      <summary style="cursor:pointer">Xem các ngày vượt cận trên</summary>
      <div class="sub">Đối chiếu cùng phụ trách ca · Chỉ tham khảo nhu cầu</div>
      <div class="tbl-wrap">
        <table>
          <thead><tr><th>Ngày</th><th>Thực tế</th><th>Cận trên</th><th>Mức vượt</th></tr></thead>
          <tbody id="missRows"></tbody>
        </table>
      </div>
    </details>

    <div class="card">
      <div class="chart-head">
        <div class="chart-title">Diễn biến nhu cầu thực tế &amp; khoảng dự báo</div>
        <div class="btn-group">
          <button class="spd active" id="zoom60">60 ngày</button>
          <button class="spd" id="zoomAll">Toàn bộ YTD</button>
        </div>
      </div>
      <div class="legend">
        <span class="leg-item"><span class="swatch" style="background:var(--forecast);"></span>Dự báo và khoảng dự báo</span>
        <span class="leg-item"><span class="swatch" style="background:var(--actual);"></span>Thực tế</span>
        <span class="leg-item"><span class="dot-sw" style="background:var(--stockout);"></span>Vượt cận trên</span>
        <span class="leg-item"><span class="dot-sw" style="background:var(--raw);"></span>Dưới cận dưới</span>
      </div>
      <div class="chart-box">
        <canvas class="plot" id="mainCanvas" height="270"></canvas>
        <div class="tooltip" id="mainTip"></div>
      </div>
    </div>

    <div class="card">
      <div class="chart-title" style="margin-bottom:6px;">Sổ đối chiếu 14 ngày gần nhất</div>
      <div class="tbl-wrap">
        <table>
          <thead><tr>
            <th>Ngày</th><th>Thực tế</th><th>Dự báo</th>
            <th>Khoảng dự báo</th><th>Chênh lệch</th><th>Đánh giá</th>
          </tr></thead>
          <tbody id="ledgerBody"></tbody>
        </table>
      </div>
    </div>
  </div>

  <!-- TAB 2: OPERATOR MONITORING -->
  <div class="panel" id="panel-ops">
    <div class="sub" id="opsDate"></div>
    <div class="card">
      <strong id="openCount"></strong>
      <div class="tbl-wrap"><table id="openRows"></table></div>
      <div style="margin:10px 0 4px" id="decision"></div>
      <div class="sub" id="policy"></div>
      <div id="evidence"></div>
    </div>
    <div class="grid-4">
      <div class="kpi">
        <div class="lbl">Raw Pinball loss (28 ngày)</div>
        <div class="val" id="mValPin">—</div>
        <div class="delta" id="mSubPin">—</div>
      </div>
      <div class="kpi">
        <div class="lbl">Độ phủ CQR (28 ngày)</div>
        <div class="val" id="mValCov">—</div>
        <div class="delta" id="mSubCov">—</div>
      </div>
      <div class="kpi">
        <div class="lbl">Vượt cận trên / 28 ngày</div>
        <div class="val" id="mValMiss">—</div>
        <div class="delta" id="mSubMiss">—</div>
      </div>
      <div class="kpi">
        <div class="lbl" id="mLblChamp">Champion &amp; Shadow</div>
        <div class="val" id="mValChamp">—</div>
        <div class="delta" id="mSubChamp">—</div>
        <div class="pbar" id="mShadowBarWrap" style="display:none;"><div id="mShadowBar" style="width:0%"></div></div>
      </div>
    </div>

    <div class="card" id="shadowCard" style="display:none;">
      <div class="chart-head">
        <div class="chart-title" id="shadowTitle">Shadow Duel</div>
        <div class="sub" style="margin:0;" id="shadowMeta"></div>
      </div>
      <div class="legend">
        <span class="leg-item"><span class="swatch" style="background:var(--forecast);"></span>Champion</span>
        <span class="leg-item"><span class="swatch" style="background:var(--challenger);"></span>Shadow Challenger</span>
        <span class="leg-item"><span class="dot-sw" style="background:var(--actual);"></span>Thực tế</span>
      </div>
      <div class="chart-box">
        <canvas class="plot" id="shadowCanvas" height="220"></canvas>
      </div>
    </div>

    <div class="card">
      <div class="chart-title">Raw Pinball loss cuộn 28 ngày (kèm mốc Promote)</div>
      <div class="sub">Trước hiệu chỉnh CQR · Đường xám là mức ban đầu.</div>
      <div class="chart-box">
        <canvas class="plot" id="pinballCanvas" height="215"></canvas>
      </div>
    </div>

    <div class="grid-2">
      <div class="card" style="margin-bottom:0;">
        <div class="chart-title">Coverage 28 ngày: CQR vs Raw</div>
        <div class="legend" style="margin-top:2px;">
          <span class="leg-item"><span class="swatch" style="background:var(--forecast);"></span>Calibrated (CQR)</span>
          <span class="leg-item"><span class="swatch" style="background:var(--raw);"></span>Raw model</span>
          <span class="leg-item"><span class="swatch" style="background:var(--promote);"></span>Mục tiêu 80%</span>
        </div>
        <div class="chart-box">
          <canvas class="plot" id="covCanvas" height="205"></canvas>
        </div>
      </div>
      <div class="card" style="margin-bottom:0;">
        <div class="chart-title">Số ngày vượt Q90 (cuộn 28 ngày)</div>
        <div class="sub" id="missChartSub" style="margin-bottom:4px;">So với kỳ vọng 10% (~2,8 ngày) và ngưỡng kích hoạt Adaptive.</div>
        <div class="chart-box">
          <canvas class="plot" id="missCanvas" height="205"></canvas>
        </div>
      </div>
    </div>

    <div class="card" style="margin-top:10px;">
      <div class="chart-title" style="margin-bottom:6px;">Lịch sử quyết định</div>
      <div class="tbl-wrap">
        <table>
          <thead><tr>
            <th>Ngày</th><th>Quyết định</th><th>Version</th><th>Họ model</th>
            <th>Nguồn kích hoạt</th><th>So sánh Pinball</th>
          </tr></thead>
          <tbody id="eventsBody"></tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div class="chart-title" style="margin-bottom:6px;">Lịch sử cảnh báo</div>
      <div class="tbl-wrap">
        <table>
          <thead><tr>
            <th>Ngày</th><th>Mức độ</th><th>Quy tắc</th><th>Khi phát cảnh báo</th>
          </tr></thead>
          <tbody id="alertsBody"></tbody>
        </table>
      </div>
    </div>
  </div>
</div>

<script>
const BUNDLE = {safe_json};
(function() {{
  const meta = BUNDLE.meta || {{}};
  const unit = meta.unit || "đơn vị";
  const nominal = Number(meta.nominal_coverage || 0.8);
  const refScore = meta.reference_score != null ? Number(meta.reference_score) : null;
  const warnRatio = Number(meta.score_ratio_warning || 1.5);
  const upperTh = meta.upper_miss_threshold != null ? Number(meta.upper_miss_threshold) : null;
  const shadowReq = Number(meta.shadow_days || 14);
  const fc = BUNDLE.forecasts || [];
  const challMap = BUNDLE.challenger_forecasts || {{}};
  const mon = BUNDLE.monitoring || [];
  const alerts = BUNDLE.alerts || [];
  const events = BUNDLE.events || [];

  const VN_DOW = ["Chủ Nhật","Thứ Hai","Thứ Ba","Thứ Tư","Thứ Năm","Thứ Sáu","Thứ Bảy"];
  const VN_DOW_S = ["CN","T2","T3","T4","T5","T6","T7"];
  const RULE_LBL = {{
    error_too_high: "Pinball loss cao",
    coverage_too_low: "Coverage thấp",
    upper_misses: "Nhu cầu vượt cận trên",
    demand_drift: "PSI drift nhu cầu"
  }};
  const EV_LBL = {{
    train: "Train",
    gate_pass: "Quality gate: PASS",
    gate_fail: "Quality gate: FAIL",
    promote: "Promote → Champion",
    reject: "Reject (giữ Champion)"
  }};
  const REASON_LBL = {{
    initial: "Khởi tạo",
    "initial champion": "Khởi tạo Champion",
    schedule: "Lịch định kỳ",
    "alert:upper_misses": "Cảnh báo vượt cận trên",
    "alert:error_too_high": "Cảnh báo Pinball cao",
    "alert:coverage_too_low": "Cảnh báo Coverage thấp",
    "alert:demand_drift": "Cảnh báo drift nhu cầu"
  }};

  function esc(s) {{
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }}
  function css(name) {{
    return getComputedStyle(document.body).getPropertyValue(name).trim();
  }}
  function parseDay(ds) {{
    const [y, m, d] = ds.split("-").map(Number);
    return new Date(y, m - 1, d);
  }}
  function fmtDM(ds) {{
    return ds.slice(8, 10) + "/" + ds.slice(5, 7);
  }}
  function fmtDMY(ds) {{
    return ds.slice(8, 10) + "/" + ds.slice(5, 7) + "/" + ds.slice(0, 4);
  }}
  function fmtNum(v, nd = 1) {{
    return v == null || isNaN(v) ? "—" : Number(v).toFixed(nd);
  }}
  function effLo(r) {{ return r.slo != null ? r.slo : r.lo; }}
  function effHi(r) {{ return r.shi != null ? r.shi : r.hi; }}

  function displayInterval(r) {{
    const lo = effLo(r), hi = effHi(r);
    const bound = r.a > hi ? hi : lo;
    let digits = 1;
    if (r.a != null && (r.a > hi || r.a < lo)) {{
      while (digits < 16 && r.a.toFixed(digits) === bound.toFixed(digits)) digits++;
    }}
    const gap = r.a == null ? null : Math.abs(r.a.toFixed(digits) - bound.toFixed(digits)).toFixed(digits);
    return {{lo:lo.toFixed(digits), hi:hi.toFixed(digits), gap}};
  }}

  // Precompute rolling 28d upper misses on monitoring
  const rollMisses = new Array(mon.length).fill(null);
  let missPrefix = new Array(mon.length + 1).fill(0);
  for (let i = 0; i < mon.length; i++) {{
    const isMiss = mon[i].a != null && mon[i].a > effHi(mon[i]) ? 1 : 0;
    missPrefix[i + 1] = missPrefix[i] + isMiss;
    if (i >= 27) rollMisses[i] = missPrefix[i + 1] - missPrefix[i - 27];
  }}

  // Precompute event/alert index maps by forecast date
  const fcDateIdx = new Map();
  fc.forEach((f, i) => fcDateIdx.set(f.d, i));

  // Build shadow windows from events
  const shadowWindows = [];
  const openChall = {{}};
  events.forEach(e => {{
    if (e.ev === "train" && e.det && String(e.det.role || "").includes("challenger")) {{
      openChall[e.v] = {{ version: e.v, start: e.d, end: null, outcome: null }};
    }} else if ((e.ev === "promote" || e.ev === "reject") && openChall[e.v]) {{
      openChall[e.v].end = e.d;
      openChall[e.v].outcome = e.ev;
      shadowWindows.push(openChall[e.v]);
      delete openChall[e.v];
    }}
  }});
  Object.values(openChall).forEach(w => shadowWindows.push(w));

  function activeShadowOn(ds) {{
    for (let i = shadowWindows.length - 1; i >= 0; i--) {{
      const w = shadowWindows[i];
      if (ds >= w.start && (w.end == null || ds < w.end)) return w;
    }}
    return null;
  }}

  function closedShadowOn(ds) {{
    for (let i = shadowWindows.length - 1; i >= 0; i--) {{
      const w = shadowWindows[i];
      if (w.end != null && ds === w.end) return w;
    }}
    return null;
  }}

  // State
  // Start with a full 28-day history when possible.
  let idx = fc.length >= 60 ? 30 : 0;
  let direction = 0;
  let winding = false;
  let activeTab = "daily";
  let zoomMode = "60";
  let rafId = null;
  let lastTs = null;
  let frac = 0;
  let mainGeom = null;

  // The Streamlit host provides one slot. Keep the same controls and event
  // handlers in the standalone document when the slot is absent.
  const slot = window.frameElement && parent.document.getElementById("bc-transport");
  const dock = slot && (slot.shadowRoot || slot.attachShadow({{mode:"open"}}));
  if (dock) {{
    slot.classList.toggle("dark", document.body.classList.contains("dark"));
    dock.replaceChildren(document.querySelector("style").cloneNode(true), document.querySelector(".deck"));
  }}
  const $ = id => document.getElementById(id) || dock?.getElementById(id);
  const scrubber = $("scrubber");
  scrubber.max = Math.max(0, fc.length - 1);
  scrubber.value = idx;

  // Milestone chips
  function buildMilestones() {{
    const box = $("milestoneChips");
    const added = new Set();
    const list = [];
    function add(label, targetIdx, cls = "") {{
      if (targetIdx == null || targetIdx < 0 || targetIdx >= fc.length) return;
      if (added.has(targetIdx)) return;
      added.add(targetIdx);
      list.push({{ label, targetIdx, cls }});
    }}
    if (fc.length) add(fmtDM(fc[0].d) + " Đầu kỳ", 0);
    events.forEach(e => {{
      const ti = fcDateIdx.get(e.d);
      if (ti == null) return;
      if (e.ev === "promote" && e.v !== "1") add("Promote v" + e.v + " (" + fmtDM(e.d) + ")", ti, "promote");
      else if (e.ev === "gate_pass") add("Gate PASS (" + fmtDM(e.d) + ")", ti);
      else if (e.ev === "reject") add("Reject v" + e.v + " (" + fmtDM(e.d) + ")", ti);
    }});
    const decIdx = fc.findIndex(f => f.d.slice(5, 7) === "12");
    if (decIdx >= 0) add("Tháng 12", decIdx, "alert");
    if (fc.length > 1) add(fmtDM(fc[fc.length - 1].d) + " Cuối kỳ", fc.length - 1);

    list.slice(0, 8).forEach(m => {{
      const b = document.createElement("button");
      b.className = "chip" + (m.cls ? " " + m.cls : "");
      b.textContent = m.label;
      b.onclick = () => {{ stopPlay(); setIdx(m.targetIdx); }};
      box.appendChild(b);
    }});
  }}

  function setupCanvas(canvas, cssH) {{
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(260, Math.floor(rect.width));
    const h = cssH;
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {{
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      canvas.style.height = h + "px";
    }}
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return {{ ctx, w, h }};
  }}

  function drawMarkers() {{
    const canvas = $("markerCanvas");
    if (!fc.length) return;
    const {{ ctx, w, h }} = setupCanvas(canvas, 12);
    ctx.fillStyle = css("--surface-2");
    ctx.fillRect(0, 2, w, 6);
    const denom = Math.max(1, fc.length - 1);
    alerts.forEach(a => {{
      const i = fcDateIdx.get(a.d);
      if (i == null) return;
      const x = (i / denom) * w;
      ctx.fillStyle = a.lvl === "CRITICAL" ? css("--stockout") : css("--warn");
      ctx.fillRect(x - 1, 2, 2.2, 6);
    }});
    events.forEach(e => {{
      const i = fcDateIdx.get(e.d);
      if (i == null) return;
      const x = (i / denom) * w;
      if (e.ev === "promote") {{
        ctx.fillStyle = css("--promote");
        ctx.fillRect(x - 1.5, 0, 3, 11);
      }} else if (e.ev === "gate_pass" || e.ev === "reject") {{
        ctx.fillStyle = css("--challenger");
        ctx.fillRect(x - 1, 1, 2, 9);
      }}
    }});
  }}

  function drawGridY(ctx, padL, padR, padT, padB, w, h, yMin, yMax, ticks, fmtFn) {{
    ctx.font = "11px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    const plotH = h - padT - padB;
    for (let t = 0; t <= ticks; t++) {{
      const frac = t / ticks;
      const val = yMin + (yMax - yMin) * frac;
      const y = padT + plotH * (1 - frac);
      ctx.strokeStyle = css("--grid");
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(w - padR, y);
      ctx.stroke();
      ctx.fillStyle = css("--muted");
      ctx.fillText(fmtFn(val), padL - 6, y);
    }}
  }}

  function drawTicksX(ctx, padL, padR, h, padB, n, labelFn) {{
    ctx.font = "11px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillStyle = css("--muted");
    const count = Math.min(7, Math.max(2, n));
    const plotW = ctx.canvas.clientWidth - padL - padR;
    for (let k = 0; k < count; k++) {{
      const i = Math.round((k / Math.max(1, count - 1)) * Math.max(0, n - 1));
      const x = padL + (n <= 1 ? plotW / 2 : (i / (n - 1)) * plotW);
      ctx.fillText(labelFn(i), x, h - padB + 6);
    }}
  }}

  function humanizeReason(det) {{
    if (!det) return "—";
    if (det.reason) {{
      const s = String(det.reason);
      if (REASON_LBL[s]) return REASON_LBL[s];
      if (s.startsWith("demo:")) return "Đề xuất thử nghiệm (" + s.slice(5) + ")";
      if (s.startsWith("alert:")) {{
        const c = s.slice(6);
        return "Cảnh báo: " + (RULE_LBL[c] || c);
      }}
      return s;
    }}
    if (det.shadow_days != null) return "Hoàn tất Shadow (" + det.shadow_days + " ngày)";
    return "—";
  }}

  function sliceCausal(ds) {{
    // Binary search helper (mon, alerts, events are sorted ascending by d)
    let mEnd = 0;
    while (mEnd < mon.length && mon[mEnd].d < ds) mEnd++;
    let aEnd = 0;
    while (aEnd < alerts.length && alerts[aEnd].d < ds) aEnd++;
    let eEnd = 0;
    while (eEnd < events.length && events[eEnd].d <= ds) eEnd++;
    return {{ mEnd, aEnd, eEnd }};
  }}

  function updateUI() {{
    if (!fc.length) return;
    const curFc = fc[idx];
    const ds = curFc.d;
    const dt = parseDay(ds);
    const dowName = VN_DOW[dt.getDay()];
    const {{ mEnd, aEnd, eEnd }} = sliceCausal(ds);
    const mHist = mon.slice(0, mEnd);
    const aHist = alerts.slice(0, aEnd);
    const eHist = events.slice(0, eEnd);

    const curKind = (meta.version_kinds && meta.version_kinds[curFc.v]) || meta.champion_kind || "—";
    $("pillDate").textContent = dowName + ", " + fmtDMY(ds);
    $("opsDate").textContent = fmtDMY(ds) + " · Champion v" + curFc.v;
    $("pillChamp").textContent = "Champion v" + curFc.v + " (" + curKind + ")";
    scrubber.value = idx;
    scrubber.setAttribute("aria-valuetext", fmtDMY(ds));
    $("btnPrev").disabled = $("btnRewind").disabled = $("btnReset").disabled = idx === 0;
    $("btnNext").disabled = $("btnForward").disabled = $("btnWeek").disabled =
      $("btnNextEv").disabled = idx === fc.length - 1;
    $("btnPlay").disabled = fc.length < 2;

    const sh = activeShadowOn(ds);
    const shClosed = sh ? null : closedShadowOn(ds);
    if (sh) {{
      let scored = 0;
      for (let i = 0; i < mEnd; i++) {{
        if (mHist[i].d >= sh.start && challMap[mHist[i].d]) scored++;
      }}
      $("pillShadow").style.display = "inline-flex";
      $("pillShadow").textContent = "Shadow v" + sh.version + " (" + Math.min(scored, shadowReq) + "/" + shadowReq + "n)";
    }} else {{
      $("pillShadow").style.display = "none";
    }}

    // Derive the latest notice from the visible history, even when rewinding.
    const e = eHist.at(-1), a = aHist.at(-1);
    const toast = $("pillToast");
    toast.style.display = e || a ? "inline-flex" : "none";
    toast.textContent = e && (!a || e.d >= a.d)
      ? (EV_LBL[e.ev] || e.ev) + " v" + e.v + " (" + fmtDM(e.d) + ")"
      : a ? a.lvl + " " + (RULE_LBL[a.r] || a.r) + " (" + fmtDM(a.d) + ")" : "";

    // Compute 28d operational metrics strictly from mHist
    const tail = mHist.slice(-28);
    const n28 = tail.length;
    let sumAE = 0, over28 = 0, under28 = 0, in28 = 0, maxSf = 0, rawOver28 = 0, rawIn28 = 0, sumWidth = 0;
    const aeArr = [];
    for (let i = 0; i < n28; i++) {{
      const r = tail[i];
      const lo = effLo(r), hi = effHi(r);
      const ae = r.ae != null ? r.ae : Math.abs(r.a - r.f);
      sumAE += ae;
      aeArr.push(ae);
      sumWidth += (hi - lo);
      if (r.a > hi) {{
        over28++;
        if (r.a - hi > maxSf) maxSf = r.a - hi;
      }} else if (r.a < lo) {{
        under28++;
      }} else {{
        in28++;
      }}
      if (r.a > r.hi) rawOver28++;
      if (r.a >= r.lo && r.a <= r.hi) rawIn28++;
    }}
    aeArr.sort((a, b) => a - b);
    const mae = n28 ? sumAE / n28 : null;
    const medAE = n28
      ? (n28 % 2 === 1
          ? aeArr[(n28 - 1) / 2]
          : (aeArr[n28 / 2 - 1] + aeArr[n28 / 2]) / 2)
      : null;
    const cov28 = n28 ? in28 / n28 : null;
    const rawCov28 = n28 ? rawIn28 / n28 : null;
    const avgW = n28 ? sumWidth / n28 : null;

    // 7d mean & same weekday mean
    const tail7 = mHist.slice(-7);
    const mean7 = tail7.length ? tail7.reduce((s, r) => s + r.a, 0) / tail7.length : null;
    const sameDow = mHist.filter(r => parseDay(r.d).getDay() === dt.getDay()).slice(-4);
    const dowMean = sameDow.length ? sameDow.reduce((s, r) => s + r.a, 0) / sameDow.length : null;

    const incidents = BUNDLE.incidents?.[ds];
    const recentCritical = incidents ? incidents.some(a => a.rule === "error_too_high" && a.level === "CRITICAL") : aHist.some(a => {{
      const diff = (dt - parseDay(a.d)) / 86400000;
      return diff >= 0 && diff <= 14 && a.r === "error_too_high" && a.lvl === "CRITICAL";
    }});
    const recentAny = incidents ? incidents.length > 0 : aHist.some(a => {{
      const diff = (dt - parseDay(a.d)) / 86400000;
      return diff >= 0 && diff <= 7;
    }});
    const kCrit = upperTh != null ? upperTh : 6;
    const kWarn = Math.max(4, kCrit - 2);

    const lastM = n28 ? tail[n28 - 1] : null;
    const curPin = lastM && lastM.rs != null ? lastM.rs : null;
    const curServedCov = lastM && lastM.src != null ? lastM.src : cov28;
    const curRawCov = lastM && lastM.rc != null ? lastM.rc : rawCov28;

    // ---------- TAB 1: DAILY USAGE ----------
    if (activeTab === "daily") {{
      const tb = $("trustBanner");
      const critical = over28 >= kCrit || (cov28 != null && cov28 < 0.65) || recentCritical;
      const warning = over28 >= kWarn || (cov28 != null && cov28 < 0.72) || recentAny;
      const level = n28 < 7 ? "info" : critical ? "critical" : warning ? "warning" : "ok";
      const titles = {{info:"Chưa đủ dữ liệu", critical:"Độ tin cậy thấp", warning:"Cần theo dõi", ok:"Độ tin cậy ổn định"}};
      tb.className = "banner " + level;
      const stats = n28 < 7 ? `Đã đối chiếu ${{n28}}/7 ngày`
        : `Mục tiêu ${{Math.round(nominal * 100)}}% · Thực tế ${{Math.round(cov28 * 100)}}% (${{in28}}/${{n28}} ngày) · Vượt cận trên ${{over28}}/${{n28}} ngày`;
      tb.innerHTML = `<strong>${{titles[level]}}</strong> · ${{stats}}`;
      $("missReview").hidden = !(over28 && (level === "warning" || level === "critical"));
      $("missRows").innerHTML = tail.filter(r => r.a > effHi(r)).reverse().map(r => {{
        const shown = displayInterval(r);
        return `<tr><td>${{fmtDMY(r.d)}}</td><td>${{r.a}}</td><td>${{shown.hi}}</td><td>+${{shown.gap}}</td></tr>`;
      }}).join("");

      const loT = fmtNum(effLo(curFc)), hiT = fmtNum(effHi(curFc)), mid = fmtNum(curFc.f);
      const lastDataD = mHist.length ? fmtDMY(mHist[mHist.length - 1].d) : "—";
      $("planHeading").textContent = dowName + ", " + fmtDMY(ds);
      $("planSub").textContent = `Thực tế đến ${{lastDataD}} · Độ phủ mục tiêu ${{Math.round(nominal * 100)}}%`;
      $("planLo").textContent = loT + " " + unit;
      $("planLoDelta").textContent = fmtNum(loT - mid) + " " + unit + " so với trung vị";
      $("planMed").textContent = mid + " " + unit;
      const diff7 = mid - fmtNum(mean7);
      $("planMedDelta").textContent = mean7 != null
        ? (diff7 >= 0 ? "+" : "") + fmtNum(diff7) + " so với TB " + tail7.length + " ngày (" + fmtNum(mean7) + " " + unit + ")"
        : "Chưa có thực tế";
      $("planHi").textContent = hiT + " " + unit;
      $("planHiDelta").textContent = "+" + fmtNum(hiT - mid) + " " + unit + " so với trung vị";
      $("planFoot").textContent = (dowMean != null ? "TB " + sameDow.length + " " + dowName + " gần nhất: " + Math.round(dowMean) + " " + unit + " · " : "") +
        "Độ rộng " + fmtNum(hiT - loT) + " " + unit;

      $("dLblMae").textContent = "Sai số tuyệt đối TB (" + n28 + " ngày)";
      $("dValMae").textContent = mae != null ? mae.toFixed(1) + " " + unit : "—";
      $("dSubMae").textContent = medAE != null ? "Trung vị sai số: " + medAE.toFixed(1) + " " + unit : "Đang chờ thực tế";
      $("dValOver").textContent = n28 ? over28 + " / " + n28 + " ngày" : "—";
      $("dSubOver").textContent = over28 > 0 ? "Vượt cao nhất: +" + fmtNum(maxSf) + " " + unit : (n28 ? "Không có ngày vượt" : "—");
      $("dSubOver").className = "delta" + (over28 > 3 ? " bad" : "");
      $("dValUnder").textContent = n28 ? under28 + " / " + n28 + " ngày" : "—";
      $("dSubUnder").textContent = n28 ? "Mức dự kiến " + Math.round((1 - nominal) * 50) + "%" : "—";
      $("dValCov").textContent = cov28 != null ? Math.round(cov28 * 100) + "%" : "—";
      $("dSubCov").textContent = cov28 != null ? ((cov28 - nominal) >= 0 ? "+" : "") + Math.round((cov28 - nominal) * 100) + " điểm % so với mục tiêu " + Math.round(nominal * 100) + "%" + (avgW != null ? " · rộng " + avgW.toFixed(0) : "") : "—";

      drawMainChart(mHist, curFc);

      // Ledger (14 rows newest first)
      const ledRows = mHist.slice(-14).reverse();
      $("ledgerBody").innerHTML = ledRows.length ? ledRows.map(r => {{
        const lo = effLo(r), hi = effHi(r);
        const shown = displayInterval(r);
        const diff = r.a - fmtNum(r.f);
        let badge = `<span class="tag-ok">✅ Trong khoảng</span>`;
        if (r.a > hi) badge = `<span class="tag-bad">🔴 Vượt cận trên (+${{shown.gap}} đv)</span>`;
        else if (r.a < lo) badge = `<span class="tag-low">🔵 Dưới cận dưới (−${{shown.gap}} đv)</span>`;
        const dw = VN_DOW_S[parseDay(r.d).getDay()];
        return `<tr>
          <td>${{dw}} · ${{fmtDMY(r.d)}}</td>
          <td><b>${{r.a}}</b></td>
          <td>${{r.f.toFixed(1)}}</td>
          <td>${{shown.lo}}–${{shown.hi}}</td>
          <td>${{diff >= 0 ? "+" : ""}}${{diff.toFixed(1)}}</td>
          <td>${{badge}}</td>
        </tr>`;
      }}).join("") : `<tr><td colspan="6" style="color:var(--muted);">Chưa có ngày nào có số thực tế để đối chiếu.</td></tr>`;
    }}

    // ---------- TAB 2: OPERATOR MONITORING ----------
    if (activeTab === "ops") {{

      const rows = BUNDLE.incidentRows[ds];
      const critical = incidents?.filter(a => a.level === "CRITICAL").length;
      $("openCount").textContent = rows
        ? `Đang mở · ${{critical}} nghiêm trọng · ${{rows.length - critical}} cảnh báo`
        : "Chưa có bản ghi sự cố";
      $("openRows").innerHTML = rows?.length
        ? "<thead><tr>" + Object.keys(rows[0]).map(k => "<th>" + esc(k) + "</th>").join("") + "</tr></thead><tbody>" +
          rows.map(row => "<tr>" + Object.values(row).map(v => "<td>" + esc(v) + "</td>").join("") + "</tr>").join("") + "</tbody>" : "";
      const finished = meta.replay_completed && idx === fc.length - 1;
      const next = finished ? "Đã kết thúc · Không còn bước tự động"
        : sh ? "Chờ chốt shadow trước khi xét ứng viên mới" : BUNDLE.checks[ds];
      const verdict = eHist.findLast(e => e.ev !== "train");
      const why = verdict?.ev === "gate_fail"
        ? "Giữ v" + curFc.v + " · Gate không đạt · Dừng trước đăng ký"
        : verdict ? EV_LBL[verdict.ev] : "";
      $("decision").textContent = verdict
        ? [fmtDMY(verdict.d), why, humanizeReason(verdict.det), verdict.score].join(" · ") : "";
      $("policy").textContent = [BUNDLE.policyLabel, next].filter(Boolean).join(" · ");
      const proof = BUNDLE.evidence[curFc.v];
      const link = (url, label) => url ? `<a style="color:var(--info)" target="_blank" rel="noopener" href="${{esc(url)}}">${{esc(label)}}</a>` : "";
      $("evidence").innerHTML = [esc(proof?.features), link(proof?.model, "MLflow v" + curFc.v),
        link(proof?.run, "Lần huấn luyện"), link(proof?.runs, "So sánh"),
        sh && link(BUNDLE.evidence[sh.version]?.run, "Shadow v" + sh.version)].filter(Boolean).join(" · ");
      $("opsDate").textContent = [fmtDMY(ds), "Champion v" + curFc.v,
        n28 && `Pinball gốc càng thấp càng tốt · ${{fmtDMY(tail[0].d)}} – ${{fmtDMY(lastM.d)}} (${{n28}} ngày)`].filter(Boolean).join(" · ");
      $("mValPin").textContent = curPin != null ? curPin.toFixed(2) : "—";
      if (curPin != null && refScore != null) {{
        const diff = curPin - refScore;
        $("mSubPin").textContent = (diff >= 0 ? "+" : "") + diff.toFixed(2) + " vs val (" + refScore.toFixed(2) + ")";
        $("mSubPin").className = "delta" + (curPin > refScore * warnRatio ? " bad" : "");
      }} else {{
        $("mSubPin").textContent = "Đang chờ đủ 28 ngày";
        $("mSubPin").className = "delta";
      }}

      $("mValCov").textContent = curServedCov != null ? (curServedCov * 100).toFixed(1) + "%" : "—";
      $("mSubCov").textContent = curRawCov != null && curServedCov != null
        ? "Raw: " + (curRawCov * 100).toFixed(1) + "% · " + ((curServedCov - curRawCov) >= 0 ? "+" : "") + ((curServedCov - curRawCov) * 100).toFixed(1) + " điểm %"
        : "Mục tiêu " + Math.round(nominal * 100) + "%";

      $("mValMiss").textContent = n28 ? over28 + " ngày" : "—";
      $("mSubMiss").textContent = (upperTh != null ? "Ngưỡng k = " + upperTh : "Chưa đặt k") + " · Raw: " + rawOver28;
      $("mSubMiss").className = "delta" + (upperTh != null && over28 >= upperTh ? " bad" : "");

      $("mValChamp").textContent = "v" + curFc.v;
      if (sh) {{
        let scored = 0;
        for (let i = 0; i < mEnd; i++) {{
          if (mHist[i].d >= sh.start && challMap[mHist[i].d]) scored++;
        }}
        const prog = Math.min(scored, shadowReq);
        $("mSubChamp").textContent = "Shadow v" + sh.version + ": " + prog + "/" + shadowReq + " ngày · Chờ thêm " + (shadowReq - prog) + " ngày có thực tế";
        $("mShadowBarWrap").style.display = "block";
        $("mShadowBar").style.width = Math.min(100, (prog / Math.max(1, shadowReq)) * 100) + "%";
        drawShadowDuel(sh, mHist, ds, false);
      }} else if (shClosed) {{
        const outTxt = shClosed.outcome === "promote" ? "Promote v" + shClosed.version : "Reject v" + shClosed.version;
        $("mSubChamp").textContent = "Không có Shadow đang chạy · Vừa chốt: " + outTxt;
        $("mShadowBarWrap").style.display = "none";
        drawShadowDuel(shClosed, mHist, ds, true);
      }} else {{
        $("mSubChamp").textContent = "Không có Challenger đang shadow";
        $("mShadowBarWrap").style.display = "none";
        $("shadowCard").style.display = "none";
      }}

      drawPinballChart(mHist, eHist);
      drawCoverageChart(mHist, eHist);
      drawMissesChart(mEnd, eHist);

      // Events table
      $("eventsBody").innerHTML = eHist.length ? eHist.slice().reverse().map(e => {{
        const d = e.det || {{}};
        const comp = e.score;
        const ver = /^\\d+$/.test(e.v) ? "v" + e.v : e.v;
        const verTxt = e.ev === "gate_fail" ? "Chưa đăng ký" : e.ev === "promote" && d.replaced ? ver + " (thay v" + d.replaced + ")" : ver;
        return `<tr>
          <td>${{esc(e.d)}}</td>
          <td><b>${{esc(EV_LBL[e.ev] || e.ev)}}</b></td>
          <td>${{esc(verTxt)}}</td>
          <td>${{esc(d.model_kind || "—")}}</td>
          <td>${{esc(humanizeReason(d))}}</td>
          <td>${{esc(comp)}}</td>
        </tr>`;
      }}).join("") : `<tr><td colspan="6" style="color:var(--muted);">Chưa có sự kiện vòng đời mô hình.</td></tr>`;

      // Alerts table
      $("alertsBody").innerHTML = aHist.length ? aHist.slice().reverse().slice(0, 40).map(a => {{
        const lvlCls = a.lvl === "CRITICAL" ? "tag-bad" : "tag-warn";
        const lvlTxt = a.lvl === "CRITICAL" ? "🔴 CRITICAL" : "🟠 WARNING";
        return `<tr>
          <td>${{esc(a.d)}}</td>
          <td class="${{lvlCls}}">${{lvlTxt}}</td>
          <td>${{esc(RULE_LBL[a.r] || a.r)}}</td>
          <td>${{esc(a.reading)}}</td>
        </tr>`;
      }}).join("") : `<tr><td colspan="4" style="color:var(--muted);">Chưa có cảnh báo nào tới ngày đang xem.</td></tr>`;
    }}
  }}

  function drawMainChart(mHist, curFc) {{
    const canvas = $("mainCanvas");
    const {{ ctx, w, h }} = setupCanvas(canvas, 270);
    const padL = 44, padR = 24, padT = 14, padB = 26;
    const plotW = w - padL - padR, plotH = h - padT - padB;
    const slice = zoomMode === "60" ? mHist.slice(-60) : mHist;
    const pts = slice.concat([{{ d: curFc.d, f: curFc.f, lo: curFc.lo, hi: curFc.hi, slo: curFc.slo, shi: curFc.shi, a: null, isNext: true }}]);
    let yMin = Infinity, yMax = -Infinity;
    pts.forEach(p => {{
      const lo = effLo(p), hi = effHi(p);
      if (lo < yMin) yMin = lo;
      if (hi > yMax) yMax = hi;
      if (p.a != null) {{
        if (p.a < yMin) yMin = p.a;
        if (p.a > yMax) yMax = p.a;
      }}
    }});
    if (!isFinite(yMin)) {{ yMin = 0; yMax = 100; }}
    const pad = Math.max(4, (yMax - yMin) * 0.08);
    yMin = Math.max(0, yMin - pad);
    yMax = yMax + pad;
    const n = pts.length;
    const xOf = i => padL + (n <= 1 ? plotW / 2 : (i / (n - 1)) * plotW);
    const yOf = v => padT + plotH * (1 - (v - yMin) / Math.max(1e-6, yMax - yMin));
    mainGeom = {{ pts, padL, padR, padT, padB, plotW, plotH, xOf, yOf }};

    drawGridY(ctx, padL, padR, padT, padB, w, h, yMin, yMax, 4, v => Math.round(v));
    drawTicksX(ctx, padL, padR, h, padB, n, i => fmtDM(pts[i].d));

    // Shaded band over historical days
    if (slice.length >= 2) {{
      ctx.beginPath();
      for (let i = 0; i < slice.length; i++) {{
        const x = xOf(i), y = yOf(effHi(slice[i]));
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }}
      for (let i = slice.length - 1; i >= 0; i--) {{
        ctx.lineTo(xOf(i), yOf(effLo(slice[i])));
      }}
      ctx.closePath();
      ctx.fillStyle = css("--forecast");
      ctx.globalAlpha = 0.16;
      ctx.fill();
      ctx.globalAlpha = 1;

      // Forecast median line
      ctx.strokeStyle = css("--forecast");
      ctx.lineWidth = 2;
      ctx.beginPath();
      slice.forEach((p, i) => {{
        const x = xOf(i), y = yOf(p.f);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }});
      ctx.stroke();

      // Actual line
      ctx.strokeStyle = css("--actual");
      ctx.lineWidth = 1.9;
      ctx.beginPath();
      slice.forEach((p, i) => {{
        const x = xOf(i), y = yOf(p.a);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }});
      ctx.stroke();
    }}

    // Outlier dots
    slice.forEach((p, i) => {{
      const hi = effHi(p), lo = effLo(p);
      if (p.a > hi) {{
        ctx.fillStyle = css("--stockout");
        ctx.beginPath(); ctx.arc(xOf(i), yOf(p.a), 4, 0, Math.PI * 2); ctx.fill();
      }} else if (p.a < lo) {{
        ctx.fillStyle = css("--raw");
        ctx.beginPath(); ctx.arc(xOf(i), yOf(p.a), 3.1, 0, Math.PI * 2); ctx.fill();
      }}
    }});

    // Tomorrow forecast range bar at right edge
    const nx = xOf(n - 1), nLo = effLo(curFc), nHi = effHi(curFc);
    ctx.strokeStyle = css("--forecast");
    ctx.globalAlpha = 0.5;
    ctx.lineWidth = 5;
    ctx.beginPath(); ctx.moveTo(nx, yOf(nLo)); ctx.lineTo(nx, yOf(nHi)); ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.fillStyle = css("--forecast");
    ctx.strokeStyle = css("--bg");
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(nx, yOf(curFc.f), 5.5, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
  }}

  function drawShadowDuel(sh, mHist, curDate, isClosed = false) {{
    const card = $("shadowCard");
    const rows = [];
    const mMap = new Map(mHist.map(r => [r.d, r]));
    fc.forEach(f => {{
      const inRange = isClosed ? (f.d >= sh.start && f.d < curDate) : (f.d >= sh.start && f.d <= curDate);
      if (inRange && challMap[f.d]) {{
        const mr = mMap.get(f.d);
        rows.push({{
          d: f.d,
          cp: f,
          ch: challMap[f.d],
          a: mr ? mr.a : null
        }});
      }}
    }});
    if (!rows.length) {{ card.style.display = "none"; return; }}
    card.style.display = "block";
    if (isClosed) {{
      const outTxt = sh.outcome === "promote" ? "Promote v" + sh.version : "Reject v" + sh.version;
      $("shadowTitle").textContent = "Kết quả Shadow vừa chốt (đã đóng) — " + outTxt;
      $("shadowMeta").textContent = fmtDMY(sh.start) + " → " + fmtDMY(curDate) + " · " + rows.length + " ngày đã so sánh";
    }} else {{
      $("shadowTitle").textContent = "Shadow Duel — Champion vs Challenger v" + sh.version;
      $("shadowMeta").textContent = "Từ " + fmtDMY(sh.start) + " · " + rows.length + " ngày hiển thị";
    }}

    const canvas = $("shadowCanvas");
    const {{ ctx, w, h }} = setupCanvas(canvas, 220);
    const padL = 44, padR = 16, padT = 12, padB = 24;
    const plotW = w - padL - padR, plotH = h - padT - padB;
    let yMin = Infinity, yMax = -Infinity;
    rows.forEach(r => {{
      [effLo(r.cp), effHi(r.cp), effLo(r.ch), effHi(r.ch), r.a].forEach(v => {{
        if (v != null) {{ if (v < yMin) yMin = v; if (v > yMax) yMax = v; }}
      }});
    }});
    const pad = Math.max(4, (yMax - yMin) * 0.1);
    yMin = Math.max(0, yMin - pad); yMax += pad;
    const n = rows.length;
    const xOf = i => padL + (n <= 1 ? plotW / 2 : (i / (n - 1)) * plotW);
    const yOf = v => padT + plotH * (1 - (v - yMin) / Math.max(1e-6, yMax - yMin));
    drawGridY(ctx, padL, padR, padT, padB, w, h, yMin, yMax, 4, v => Math.round(v));
    drawTicksX(ctx, padL, padR, h, padB, n, i => fmtDM(rows[i].d));

    // Bands
    if (n >= 2) {{
      [
        ["cp", "--forecast"],
        ["ch", "--challenger"]
      ].forEach(([k, col]) => {{
        ctx.beginPath();
        rows.forEach((r, i) => {{
          const y = yOf(effHi(r[k]));
          if (i === 0) ctx.moveTo(xOf(i), y); else ctx.lineTo(xOf(i), y);
        }});
        for (let i = n - 1; i >= 0; i--) ctx.lineTo(xOf(i), yOf(effLo(rows[i][k])));
        ctx.closePath();
        ctx.fillStyle = css(col);
        ctx.globalAlpha = 0.13;
        ctx.fill();
        ctx.globalAlpha = 1;
      }});
      // Champion line
      ctx.strokeStyle = css("--forecast"); ctx.lineWidth = 2; ctx.setLineDash([]);
      ctx.beginPath();
      rows.forEach((r, i) => {{ if (i === 0) ctx.moveTo(xOf(i), yOf(r.cp.f)); else ctx.lineTo(xOf(i), yOf(r.cp.f)); }});
      ctx.stroke();
      // Challenger dashed line
      ctx.strokeStyle = css("--challenger"); ctx.lineWidth = 2; ctx.setLineDash([5, 3]);
      ctx.beginPath();
      rows.forEach((r, i) => {{ if (i === 0) ctx.moveTo(xOf(i), yOf(r.ch.f)); else ctx.lineTo(xOf(i), yOf(r.ch.f)); }});
      ctx.stroke();
      ctx.setLineDash([]);
    }}
    // Actual points
    ctx.strokeStyle = css("--actual"); ctx.lineWidth = 1.6;
    ctx.beginPath();
    let started = false;
    rows.forEach((r, i) => {{
      if (r.a == null) return;
      if (!started) {{ ctx.moveTo(xOf(i), yOf(r.a)); started = true; }} else ctx.lineTo(xOf(i), yOf(r.a));
    }});
    if (started) ctx.stroke();
    rows.forEach((r, i) => {{
      if (r.a == null) return;
      ctx.fillStyle = css("--actual");
      ctx.beginPath(); ctx.arc(xOf(i), yOf(r.a), 3.6, 0, Math.PI * 2); ctx.fill();
    }});
  }}

  function drawPinballChart(mHist, eHist) {{
    const canvas = $("pinballCanvas");
    const {{ ctx, w, h }} = setupCanvas(canvas, 215);
    const pts = mHist.filter(r => r.rs != null);
    if (pts.length < 2) {{
      ctx.fillStyle = css("--muted");
      ctx.font = "12px -apple-system, sans-serif";
      ctx.fillText("Chưa đủ 28 ngày dữ liệu để vẽ Raw Pinball loss cuộn.", 16, h / 2);
      return;
    }}
    const padL = 44, padR = 16, padT = 16, padB = 24;
    const plotW = w - padL - padR, plotH = h - padT - padB;
    let yMin = Infinity, yMax = -Infinity;
    pts.forEach(p => {{ if (p.rs < yMin) yMin = p.rs; if (p.rs > yMax) yMax = p.rs; }});
    if (refScore != null) {{
      yMin = Math.min(yMin, refScore * 0.9);
      yMax = Math.max(yMax, refScore * warnRatio * 1.12);
    }}
    const pad = (yMax - yMin) * 0.08 || 0.5;
    yMin = Math.max(0, yMin - pad); yMax += pad;
    const xOf = i => padL + (i / (pts.length - 1)) * plotW;
    const yOf = v => padT + plotH * (1 - (v - yMin) / Math.max(1e-6, yMax - yMin));
    drawGridY(ctx, padL, padR, padT, padB, w, h, yMin, yMax, 4, v => v.toFixed(1));
    drawTicksX(ctx, padL, padR, h, padB, pts.length, i => fmtDM(pts[i].d));

    // Promotions vertical lines
    const dMin = pts[0].d, dMax = pts[pts.length - 1].d;
    eHist.filter(e => e.ev === "promote" && e.d >= dMin && e.d <= dMax).forEach(e => {{
      const pi = pts.findIndex(p => p.d >= e.d);
      if (pi < 0) return;
      const px = xOf(pi);
      ctx.strokeStyle = css("--promote"); ctx.lineWidth = 1.4; ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.moveTo(px, padT); ctx.lineTo(px, h - padB); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = css("--promote"); ctx.font = "bold 10px -apple-system, sans-serif";
      ctx.textAlign = "left"; ctx.textBaseline = "top";
      ctx.fillText("Promote v" + e.v, px + 3, padT + 2);
    }});

    if (refScore != null) {{
      ctx.strokeStyle = css("--rule"); ctx.lineWidth = 1; ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo(padL, yOf(refScore)); ctx.lineTo(w - padR, yOf(refScore)); ctx.stroke();
      ctx.fillStyle = css("--rule"); ctx.font = "10.5px -apple-system, sans-serif";
      ctx.textAlign = "right"; ctx.textBaseline = "top";
      ctx.fillText("Validation reference (" + refScore.toFixed(2) + ")", w - padR - 4, yOf(refScore) + 3);

      const wt = refScore * warnRatio;
      ctx.strokeStyle = css("--stockout"); ctx.lineWidth = 1.2; ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.moveTo(padL, yOf(wt)); ctx.lineTo(w - padR, yOf(wt)); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = css("--stockout"); ctx.textBaseline = "bottom";
      ctx.fillText("Warning threshold (" + warnRatio + "×)", w - padR - 4, yOf(wt) - 3);
    }}

    ctx.strokeStyle = css("--forecast"); ctx.lineWidth = 2;
    ctx.beginPath();
    pts.forEach((p, i) => {{ if (i === 0) ctx.moveTo(xOf(i), yOf(p.rs)); else ctx.lineTo(xOf(i), yOf(p.rs)); }});
    ctx.stroke();
  }}

  function drawCoverageChart(mHist, eHist) {{
    const canvas = $("covCanvas");
    const {{ ctx, w, h }} = setupCanvas(canvas, 205);
    const pts = mHist.filter(r => r.rc != null || r.src != null);
    if (pts.length < 2) {{
      ctx.fillStyle = css("--muted");
      ctx.font = "12px -apple-system, sans-serif";
      ctx.fillText("Chưa đủ 28 ngày dữ liệu để vẽ Coverage.", 16, h / 2);
      return;
    }}
    const padL = 42, padR = 14, padT = 12, padB = 24;
    const plotW = w - padL - padR, plotH = h - padT - padB;
    const yMin = 0.3, yMax = 1.0;
    const xOf = i => padL + (i / (pts.length - 1)) * plotW;
    const yOf = v => padT + plotH * (1 - (Math.max(yMin, Math.min(yMax, v)) - yMin) / (yMax - yMin));
    drawGridY(ctx, padL, padR, padT, padB, w, h, yMin, yMax, 4, v => Math.round(v * 100) + "%");
    drawTicksX(ctx, padL, padR, h, padB, pts.length, i => fmtDM(pts[i].d));

    ctx.strokeStyle = css("--promote"); ctx.lineWidth = 1.1; ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(padL, yOf(nominal)); ctx.lineTo(w - padR, yOf(nominal)); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = css("--promote"); ctx.font = "10.5px -apple-system, sans-serif";
    ctx.textAlign = "right"; ctx.textBaseline = "bottom";
    ctx.fillText("Mục tiêu " + Math.round(nominal * 100) + "%", w - padR - 4, yOf(nominal) - 2);

    // Raw dashed
    ctx.strokeStyle = css("--raw"); ctx.lineWidth = 1.8; ctx.setLineDash([4, 3]);
    ctx.beginPath();
    let started = false;
    pts.forEach((p, i) => {{
      if (p.rc == null) return;
      if (!started) {{ ctx.moveTo(xOf(i), yOf(p.rc)); started = true; }} else ctx.lineTo(xOf(i), yOf(p.rc));
    }});
    if (started) ctx.stroke();
    ctx.setLineDash([]);

    // Calibrated solid
    ctx.strokeStyle = css("--forecast"); ctx.lineWidth = 2.1;
    ctx.beginPath();
    started = false;
    pts.forEach((p, i) => {{
      if (p.src == null) return;
      if (!started) {{ ctx.moveTo(xOf(i), yOf(p.src)); started = true; }} else ctx.lineTo(xOf(i), yOf(p.src));
    }});
    if (started) ctx.stroke();
  }}

  function drawMissesChart(mEnd, eHist) {{
    const canvas = $("missCanvas");
    const {{ ctx, w, h }} = setupCanvas(canvas, 205);
    const pts = [];
    for (let i = 0; i < mEnd; i++) {{
      if (rollMisses[i] != null) pts.push({{ d: mon[i].d, v: rollMisses[i] }});
    }}
    if (pts.length < 2) {{
      ctx.fillStyle = css("--muted");
      ctx.font = "12px -apple-system, sans-serif";
      ctx.fillText("Chưa đủ 28 ngày dữ liệu để tính bộ đếm vượt Q90.", 16, h / 2);
      return;
    }}
    const padL = 34, padR = 14, padT = 12, padB = 24;
    const plotW = w - padL - padR, plotH = h - padT - padB;
    const yMax = Math.max(upperTh != null ? upperTh + 1 : 0, 6, ...pts.map(p => p.v));
    const xOf = i => padL + (i / (pts.length - 1)) * plotW;
    const yOf = v => padT + plotH * (1 - v / Math.max(1, yMax));
    drawGridY(ctx, padL, padR, padT, padB, w, h, 0, yMax, 4, v => Math.round(v));
    drawTicksX(ctx, padL, padR, h, padB, pts.length, i => fmtDM(pts[i].d));

    // Area
    ctx.beginPath();
    ctx.moveTo(xOf(0), yOf(0));
    pts.forEach((p, i) => ctx.lineTo(xOf(i), yOf(p.v)));
    ctx.lineTo(xOf(pts.length - 1), yOf(0));
    ctx.closePath();
    ctx.fillStyle = css("--actual");
    ctx.globalAlpha = 0.2;
    ctx.fill();
    ctx.globalAlpha = 1;
    ctx.strokeStyle = css("--actual"); ctx.lineWidth = 2;
    ctx.beginPath();
    pts.forEach((p, i) => {{ if (i === 0) ctx.moveTo(xOf(i), yOf(p.v)); else ctx.lineTo(xOf(i), yOf(p.v)); }});
    ctx.stroke();

    // Expected 10% (2.8)
    ctx.strokeStyle = css("--rule"); ctx.lineWidth = 1; ctx.setLineDash([2, 3]);
    ctx.beginPath(); ctx.moveTo(padL, yOf(2.8)); ctx.lineTo(w - padR, yOf(2.8)); ctx.stroke();
    ctx.setLineDash([]);

    if (upperTh != null) {{
      $("missChartSub").textContent = "Ngưỡng kích hoạt Adaptive k = " + upperTh + " ngày / 28 ngày · Kỳ vọng 10% ≈ 2,8 ngày.";
      ctx.strokeStyle = css("--stockout"); ctx.lineWidth = 1.4; ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.moveTo(padL, yOf(upperTh)); ctx.lineTo(w - padR, yOf(upperTh)); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = css("--stockout"); ctx.font = "10.5px -apple-system, sans-serif";
      ctx.textAlign = "right"; ctx.textBaseline = "bottom";
      ctx.fillText("Adaptive k = " + upperTh, w - padR - 4, yOf(upperTh) - 2);
    }}
  }}

  function setIdx(nextIdx) {{
    idx = Math.max(0, Math.min(fc.length - 1, nextIdx));
    $("mainTip").style.display = "none";
    updateUI();
  }}

  function transport(nextDirection, wind = false) {{
    if (rafId != null) cancelAnimationFrame(rafId);
    direction = nextDirection;
    winding = wind;
    lastTs = null;
    frac = 0;
    $("btnPlay").textContent = direction ? "Ⅱ Tạm dừng" : "▶ Phát";
    $("btnPlay").title = direction ? "Tạm dừng" : "Phát từng ngày, mỗi giây một ngày";
    $("btnRewind").setAttribute("aria-pressed", direction < 0);
    $("btnForward").setAttribute("aria-pressed", winding && direction > 0);
    rafId = direction ? requestAnimationFrame(tick) : null;
  }}

  function stopPlay() {{ transport(0); }}

  function tick(ts) {{
    const elapsed = Math.min(250, ts - (lastTs ?? ts));
    lastTs = ts;
    frac += elapsed * (winding ? Number($("speed").value) : 1) / 1000;
    if (frac >= 1) {{
      const step = Math.floor(frac);
      frac -= step;
      setIdx(idx + direction * step);
      if (idx === 0 || idx === fc.length - 1) return stopPlay();
    }}
    rafId = requestAnimationFrame(tick);
  }}

  $("planInfo").onclick = () => {{
    $("planNote").hidden = !$("planNote").hidden;
    $("planInfo").setAttribute("aria-expanded", !$("planNote").hidden);
  }};
  $("btnPlay").onclick = () => {{
    if (direction) return stopPlay();
    if (idx === fc.length - 1) setIdx(0);
    transport(1);
  }};
  $("btnRewind").onclick = () => direction < 0 ? stopPlay() : transport(-1, true);
  $("btnForward").onclick = () => winding && direction > 0 ? stopPlay() : transport(1, true);
  $("btnPrev").onclick = () => {{ stopPlay(); setIdx(idx - 1); }};
  $("btnNext").onclick = () => {{ stopPlay(); setIdx(idx + 1); }};
  $("btnWeek").onclick = () => {{ stopPlay(); setIdx(idx + 7); }};
  $("btnReset").onclick = () => {{ stopPlay(); setIdx(0); }};
  $("btnNextEv").onclick = () => {{
    stopPlay();
    const curD = fc[idx].d;
    let best = fc.length - 1;
    events.forEach(e => {{
      const ti = fcDateIdx.get(e.d);
      if (ti != null && e.d > curD && ti < best) best = ti;
    }});
    alerts.forEach(a => {{
      // Alerts on date a.d become knowable/visible starting on the first forecast day strictly after a.d.
      const ti = fc.findIndex(f => f.d > a.d);
      if (ti >= 0 && ti > idx && ti < best) best = ti;
    }});
    setIdx(best);
  }};

  scrubber.oninput = () => {{ stopPlay(); setIdx(Number(scrubber.value)); }};

  document.addEventListener("visibilitychange", () => {{
    if (document.hidden) stopPlay();
  }});

  document.querySelectorAll("button.tab").forEach(btn => {{
    btn.onclick = () => {{
      const target = btn.getAttribute("data-tab");
      activeTab = target;
      document.querySelectorAll("button.tab").forEach(b => b.classList.toggle("active", b === btn));
      $("panel-daily").classList.toggle("active", target === "daily");
      $("panel-ops").classList.toggle("active", target === "ops");
      updateUI();
    }};
  }});

  $("zoom60").onclick = () => {{ zoomMode = "60"; $("zoom60").classList.add("active"); $("zoomAll").classList.remove("active"); updateUI(); }};
  $("zoomAll").onclick = () => {{ zoomMode = "all"; $("zoomAll").classList.add("active"); $("zoom60").classList.remove("active"); updateUI(); }};

  // Interactive hover tooltip on main canvas
  $("mainCanvas").addEventListener("mousemove", ev => {{
    if (!mainGeom || !mainGeom.pts.length) return;
    const rect = $("mainCanvas").getBoundingClientRect();
    const mx = ev.clientX - rect.left;
    const rel = Math.max(0, Math.min(1, (mx - mainGeom.padL) / Math.max(1, mainGeom.plotW)));
    const pi = Math.round(rel * (mainGeom.pts.length - 1));
    const p = mainGeom.pts[pi];
    const lo = effLo(p), hi = effHi(p);
    const tip = $("mainTip");
    const shown = displayInterval(p);
    if (p.isNext) {{
      tip.innerHTML = `<b>${{fmtDMY(p.d)}} (Dự báo mục tiêu)</b><br/>Dự báo: ${{fmtNum(p.f)}} · Khoảng: ${{shown.lo}}–${{shown.hi}}`;
    }} else {{
      let stTxt = "✅ Trong khoảng";
      if (p.a > hi) stTxt = `<span class="tag-bad">🔴 Vượt cận trên (+${{shown.gap}})</span>`;
      else if (p.a < lo) stTxt = `<span class="tag-low">🔵 Dưới cận dưới (−${{shown.gap}})</span>`;
      tip.innerHTML = `<b>${{fmtDMY(p.d)}}</b><br/>Thực tế: <b>${{p.a}}</b> · Dự báo: ${{fmtNum(p.f)}}<br/>Khoảng: ${{shown.lo}}–${{shown.hi}}<br/>${{stTxt}}`;
    }}
    tip.style.display = "block";
    const leftPx = Math.min(rect.width - 190, Math.max(8, mainGeom.xOf(pi) + 12));
    tip.style.left = leftPx + "px";
    tip.style.top = "8px";
  }});
  $("mainCanvas").addEventListener("mouseleave", () => {{ $("mainTip").style.display = "none"; }});

  if (typeof ResizeObserver !== "undefined") {{
    let width;
    const ro = new ResizeObserver(([entry]) => {{
      if (entry.contentRect.width === width) return;
      width = entry.contentRect.width;
      drawMarkers();
      updateUI();
    }});
    ro.observe(document.body);
  }}
  stopPlay();
  buildMilestones();
  drawMarkers();
  updateUI();
}})();
</script>
</body>
</html>
"""
