"""What a person has to know in time: a number that came late, a forecast that is not there, a week without numbers, an alert, and what
usable stock means beside the forecast. Synthetic data only."""

import json
from types import SimpleNamespace

import httpx
import pandas as pd
import pytest
from test_entry import desk, feed, log, ops_config, page, run, signed_in, usual  # noqa: F401  (fixtures)

from bloodcast import dashboard as dash
from bloodcast import flows
from bloodcast import reliability as rel
from bloodcast.ops import entry, notify, received
from bloodcast.ops.store import issued_late

RULES = rel.Rules(28, 7, 7, 365, {"block_days": 14, "draws": 200, "seed": 1, "confidence_percent": 95})


def test_a_number_that_comes_after_unknown_waits_for_a_person_and_is_never_lost(desk, monkeypatch):  # noqa: F811
    entry.save(desk.cfg, "2019-01-01", unknown=True, by="lan")
    assert run(desk) == ["2019-01-02"] and desk.state().get("source_differs") in (None, [])
    desk.until("2019-01-01")  # the number arrives
    client = signed_in(page(desk, monkeypatch))
    a, b = usual(desk, "2019-01-02")
    entry.save(desk.cfg, "2019-01-02", a, b, by="lan")
    assert "Nguồn có số khác cho ngày 01/01/2019" in client.get("/").text
    assert run(desk) == ["2019-01-03"] and desk.state()["source_differs"] == ["2019-01-01"]
    with pytest.raises(entry.Refused, match="Chọn một ngày"):
        entry.settle(desk.cfg, "2019-01-01", "both", by="lan")
    entry.settle(desk.cfg, "2019-01-01", "source", by="lan")
    assert "Nguồn có số khác" not in client.get("/").text
    last = log(desk)[-1]
    source = desk.path.read_text().splitlines()[-1].split(",")
    assert (last["emergency"], last["regular"]) == (int(source[-2]), int(source[-1])) and last["entered_by"] == "lan"


def test_an_entry_can_be_kept_against_the_source_and_is_asked_about_once(desk):  # noqa: F811
    a, b = usual(desk, "2019-01-01")
    entry.save(desk.cfg, "2019-01-01", a + 1, b, by="lan")
    assert run(desk) == ["2019-01-02"]
    desk.until("2019-01-01")

    def differing():
        with received.log_for(desk.db) as con:
            return [str(d.date()) for d, _, _ in entry.Desk(desk.cfg).differing(con)]
    if tuple(int(v) for v in desk.path.read_text().splitlines()[-1].split(",")[-2:]) != (a + 1, b):
        assert differing() == ["2019-01-01"]
        entry.settle(desk.cfg, "2019-01-01", "entered", by="lan")
        assert log(desk)[-1]["emergency"] == a + 1
    assert differing() == []


def test_one_release_note_lets_one_correction_through(desk, monkeypatch):  # noqa: F811
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "corrected by hand")
    for day, night in (("2018-12-31", "2019-01-02"), ("2018-12-30", None)):
        a, b = usual(desk, day)
        entry.save(desk.cfg, day, a, b - 1 if int(desk.lines[(pd.Timestamp(day) - pd.Timestamp("2017-01-01")).days + 1].decode().strip().split(",")[-1]) == b else b, by="lan", reason="typing")
        new = "2019-01-01" if night else "2019-01-02"
        entry.save(desk.cfg, new, *usual(desk, new), by="lan")
        if night:
            assert run(desk) == [night]
    with pytest.raises(RuntimeError, match="already approved an earlier correction"):
        run(desk)
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "the second one, looked at too")
    assert run(desk) == ["2019-01-03"]


class Kept:
    def __init__(self, **state):
        self.state = state

    def get_state(self):
        return self.state

    def set_state(self, new):
        self.state |= new

    def commit(self):
        pass


def test_a_message_names_who_acts_and_holds_no_number_of_the_hospital(monkeypatch):
    from bloodcast.ops.policies import UnknownDays, UnusualValue

    sent = []
    monkeypatch.setenv("BLOODCAST_NOTIFY_URL", "https://example.invalid/hook")
    monkeypatch.setattr(httpx, "post", lambda url, json, timeout: sent.append(json["text"]) or SimpleNamespace(raise_for_status=lambda: None))
    ctx = SimpleNamespace(store=Kept(run_mode="live", registered_model="demand"), ops={"registered_model": "demand"})
    day = pd.Timestamp("2019-03-02")
    notify.stopped(ctx, "2019-03-02", UnknownDays([day]))
    notify.stopped(ctx, "2019-03-02", UnusualValue(day, 7777.0, 71.5, 5))
    notify.stopped(ctx, "2019-03-02", RuntimeError("secret 4242"))
    notify.after_night(ctx, "2019-03-02", [{"rule": "upper_misses", "value": 9999}])
    assert len(sent) == 4 and all("Người xử lý" in s for s in sent) and "trực nhập số liệu" in sent[0] and "trực kỹ thuật" in sent[3]
    assert not any(n in s for s in sent for n in ("7777", "71", "9999", "4242"))
    notify.after_night(ctx, "2019-03-02", [{"rule": "upper_misses", "value": 9999}])
    assert len(sent) == 4 and [n["sent"] for n in ctx.store.state["notifications"]] == [True] * 4  # each is said once
    ctx.store.state["run_mode"] = "replay"
    assert not notify.send(ctx, "night_failed", "2019-03-03") and len(sent) == 4
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("no")))
    ctx.store.state["run_mode"] = "live"
    assert not notify.send(ctx, "night_failed", "2019-03-04") and ctx.store.state["notifications"][-1]["sent"] is False


def served(until, days=40, missing=(), late=()):
    dates = pd.date_range(end=pd.Timestamp(until) - rel.DAY, periods=days)
    return pd.DataFrame({"date": dates, "actual": [None if d in pd.DatetimeIndex(missing) else 60.0 for d in dates], "forecast": 62.0, "lower": 50.0, "upper": 75.0,
                         "served_lower": 50.0, "served_upper": 75.0, "issued_late": [d in pd.DatetimeIndex(late) for d in dates]})


LATEST = {"target_date": "2019-06-10", "forecast": 62.0, "lower": 50.0, "upper": 75.0}


def test_after_the_time_of_the_night_the_page_says_that_tomorrow_is_missing():
    state = {"run_mode": "live", "schedule": {"cron": "0 20 * * *"}}
    assert not rel.overdue(state, pd.Timestamp("2019-06-10 20:30")) and rel.overdue(state, pd.Timestamp("2019-06-10 21:00"))
    assert not rel.overdue({**state, "run_mode": "replay"}, pd.Timestamp("2019-06-10 23:00")) and not rel.overdue(state, None)
    rows = served("2019-06-10")
    before, after = (rel.assess(rows, LATEST, RULES, pd.Timestamp("2019-06-10 22:00"), overdue=o) for o in (False, True))
    assert before.missing is None and after.missing == "forecast" and after.conclusion == rel.NONE
    assert rel.assess(rows, {**LATEST, "target_date": "2019-06-11"}, RULES, pd.Timestamp("2019-06-10 22:00"), overdue=True).missing != "forecast"


def test_a_week_mostly_filled_in_has_no_conclusion():
    days = pd.date_range("2019-06-06", "2019-06-09")
    seen = rel.assess(served("2019-06-10", missing=days), LATEST, RULES)
    assert (seen.missing, seen.known_week, seen.conclusion) == ("week", 3, rel.NONE) and "3 trong 7 ngày" in dash.reason(seen)
    assert rel.assess(served("2019-06-10", missing=days[-3:]), LATEST, RULES).missing == "yesterday"


def test_a_forecast_made_after_its_day_began_is_not_in_the_error():
    assert issued_late("2019-06-09T17:30:00+00:00", "2019-06-10") and not issued_late("2019-06-09T13:05:00+00:00", "2019-06-10") and not issued_late(None, "2019-06-10")
    seen = rel.assess(served("2019-06-10", late=["2019-06-08", "2019-06-09"]), LATEST, RULES)
    assert seen.late_forecasts == 2 and pd.Timestamp("2019-06-09") not in [d.date for d in seen.days] and seen.last_seven == 60.0


@pytest.mark.parametrize(("stock", "kind", "says"), [(130, "success", "đủ cả"), (110, "info", "thiếu 13 túi"), (90, "warning", "thấp hơn mức dự kiến 8 túi"), (60, "error", "Báo người phụ trách ngay")])
def test_stock_is_held_against_the_three_levels(stock, kind, says):
    assert dash.compared_with_stock(75, 98, 123, stock)[0] == kind and says in dash.compared_with_stock(75, 98, 123, stock)[1]


def test_a_live_night_that_stops_is_told_and_still_raises(desk, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(notify, "stopped", lambda ctx, day, stop, mode: told.append((str(day), type(stop).__name__, mode)))
    monkeypatch.setattr(flows, "_fed_night", lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
    with pytest.raises(RuntimeError, match="down"):
        flows._nights(desk.cfg, "replay", "2019-01-02", None)
    assert told == [("2019-01-02", "RuntimeError", "replay")] and json is not None
