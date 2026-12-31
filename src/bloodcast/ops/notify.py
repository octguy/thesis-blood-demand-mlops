"""Tell a person that something waits for them. A screen that nobody has open tells nobody.

`BLOODCAST_NOTIFY_URL`: an https address that takes `{"text": ...}` (Slack, Teams, Mattermost or a bridge of the hospital). Without it the message
is only in the log. A message says which system, which day, who has to act and what to do. It holds no demand, no forecast and no error,
so it may leave the hospital network. What was sent is kept in the state (`notifications`). Sending never stops or delays a night by more
than a few seconds. Only live systems send; `BLOODCAST_NOTIFY_REPLAY=1` lets a replay do it too, for a rehearsal."""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

import httpx
import pandas as pd

from ..run_tags import rule_words

LOG = logging.getLogger("bloodcast.night")
KEPT = 50
DATA, TECHNICAL = "trực nhập số liệu", "trực kỹ thuật"
# kind: (who has to act, what to do)
WORK = {
    "missing_day": (DATA, "Mở trang nhập số liệu, nhập số hoặc chọn “Chưa biết” cho ngày còn thiếu. Dự báo đang dừng chờ."),
    "unusual_value": (DATA, "Mở trang nhập số liệu, sửa số hoặc xác nhận số đúng. Dự báo đang dừng chờ."),
    "source_differs": (DATA, "Nguồn vừa có số khác với số đã nhập. Mở trang nhập số liệu và chọn số đúng."),
    "night_failed": (TECHNICAL, "Lượt dự báo tối nay bị lỗi. Xem nhật ký rồi chạy lại."),
    "alert": (TECHNICAL, "Mở trang vận hành để xem cảnh báo và quyết định của hệ thống."),
}


def text(kind: str, day, name: str, detail: str = "") -> str:
    who, what = WORK[kind]
    return f"[{name}] {day}: {detail + '. ' if detail else ''}Người xử lý: {who}. {what}"


def days(which) -> str:
    return "ngày " + ", ".join(f"{pd.Timestamp(d):%d/%m/%Y}" for d in list(which)[:5])


def send(ctx, kind: str, day, detail: str = "", *, mode: str | None = None) -> bool:
    """One message for each kind, day and detail. Returns whether it left this machine."""
    state = ctx.store.get_state()
    key, sent = f"{kind} {day} {detail}".strip(), state.get("notifications", [])
    if any(n["key"] == key for n in sent):
        return False
    said, url, gone = text(kind, day, state.get("registered_model") or ctx.ops["registered_model"], detail), os.environ.get("BLOODCAST_NOTIFY_URL", "").strip(), False
    live = (mode or state.get("run_mode")) == "live" or os.environ.get("BLOODCAST_NOTIFY_REPLAY") == "1"
    LOG.warning("NOTIFY %s", said)
    if live and url.startswith(("https://", "http://")):
        try:
            httpx.post(url, json={"text": said}, timeout=5).raise_for_status()
            gone = True
        except httpx.HTTPError as exc:
            LOG.error("The notification could not be sent: %s", type(exc).__name__)
    ctx.store.set_state({"notifications": [*sent, {"key": key, "to": WORK[kind][0], "at": datetime.now(UTC).isoformat(timespec="seconds"), "sent": gone}][-KEPT:]})
    ctx.store.commit()
    return gone


def after_night(ctx, day, alerts: list[dict], *, mode: str | None = None) -> None:
    """Alerts that began in this night."""
    for alert in alerts:
        send(ctx, "alert", day, rule_words(alert["rule"], 1), mode=mode)


def stopped(ctx, day, stop: Exception, *, mode: str | None = None) -> None:
    """The night gave no forecast."""
    kind = {"UnknownDays": "missing_day", "UnusualValue": "unusual_value"}.get(type(stop).__name__, "night_failed")
    which = getattr(stop, "days", None) or ([stop.day] if hasattr(stop, "day") else [])
    send(ctx, kind, day, days(which) if which else type(stop).__name__, mode=mode)
