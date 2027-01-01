"""Rolling forecasts share tomorrow, but never labels or uncertainty across horizons."""

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from bloodcast import api, dashboard
from bloodcast.ops import outlook
from bloodcast.ops.store import Store
from bloodcast.reliability import DAY
from bloodcast.replay_player import recorded_snapshot

FIRST = pd.Timestamp("2020-02-27")
CHAMPION = {"forecast": 13.8, "lower": 0, "upper": 100, "served_lower": 5, "served_upper": 13.9}


def context(tmp_path):
    days = pd.date_range(FIRST - 150 * DAY, FIRST + 30 * DAY)
    return SimpleNamespace(store=Store(tmp_path / "staff.db"), imputed=set(), total=pd.Series(10.0, index=days))


def test_only_past_observations_and_one_consistent_trajectory(tmp_path):
    ctx = context(tmp_path)
    ctx.total += ctx.total.index.day_of_week
    ctx.imputed.add(FIRST - 6 * DAY)
    ctx.total.loc[FIRST - 6 * DAY] = 9999
    plan = outlook.issue(ctx, FIRST, CHAMPION)
    ctx.total.loc[FIRST:] = 9999
    assert outlook.issue(ctx, FIRST, CHAMPION) == plan
    assert plan["daily"] == [13] + [10 + d.day_of_week for d in pd.date_range(FIRST + DAY, periods=29)]
    for n, last in [(7, "2020-03-04"), (30, "2020-03-27")]:
        assert plan["periods"][str(n)] == {"total": sum(plan["daily"][:n]), "through": last, "completed": 0}
    ctx.imputed.update(pd.date_range(FIRST - 40 * DAY, FIRST))
    assert outlook.issue(ctx, FIRST, CHAMPION) is None
    ctx.store.close()


def test_intervals_use_errors_of_whole_issued_totals_only(tmp_path):
    ctx = context(tmp_path)
    for day in pd.date_range(FIRST - 100 * DAY, FIRST):
        row = {"periods": {"7": {"total": 78}, "30": {"total": 325}}}
        ctx.store.insert("night_details", {"forecast_date": str(day.date()), "outlook": json.dumps(row)})
    ctx.imputed.add(FIRST - 45 * DAY)
    plans = outlook.issue(ctx, FIRST, CHAMPION)["periods"]
    assert plans["7"] == {"through": "2020-03-04", "total": 73, "completed": 94 - 7, "lower": 65, "upper": 81}
    assert plans["30"] == {"through": "2020-03-27", "total": 303, "completed": 71 - 30}
    ctx.imputed.clear()
    plans = outlook.issue(ctx, FIRST, CHAMPION)["periods"]
    assert plans["30"] == {"through": "2020-03-27", "total": 303, "completed": 71, "lower": 278, "upper": 328}
    ctx.store.close()


def test_old_read_only_store_then_new_night_snapshot_and_page(tmp_path, monkeypatch):
    ctx = context(tmp_path)
    store = ctx.store
    store.set_state({"run_mode": "demo", "target_series": "platelet_total"})
    store.conn.execute("ALTER TABLE night_details DROP COLUMN outlook")
    store.insert("forecasts", dict(target_date="2020-02-26", role="champion", series="platelet_total", **CHAMPION))
    store.insert("night_details", {"forecast_date": "2020-02-26"})
    store.close()
    monkeypatch.setenv("BLOODCAST_DB", str(store.path))
    monkeypatch.delenv("BLOODCAST_STORE_URL", raising=False)
    monkeypatch.delenv("BLOODCAST_DEMO_OVERLAY", raising=False)
    client = TestClient(api.app)
    assert client.get("/snapshot").json()["outlook"] is None
    ctx.store = store = Store(store.path)
    plan = outlook.issue(ctx, FIRST, CHAMPION)
    store.insert("forecasts", dict(target_date=plan["first"], role="champion", series="platelet_total", **CHAMPION))
    store.insert("night_details", {"forecast_date": plan["first"], "outlook": json.dumps(plan)})
    store.close()
    snap = client.get("/snapshot").json()
    assert snap["outlook"] == plan
    assert client.get("/forecasts/latest").json() == snap["latest"]
    monkeypatch.setattr(dashboard, "get", lambda *a, **kw: snap)
    app = AppTest.from_string("from bloodcast.dashboard import page\npage()").run(timeout=30)
    assert not app.exception
    assert "Xem dự báo từng ngày" in [e.label for e in app.expander]
    assert "30 ngày liên tiếp" in " ".join(c.value for c in app.caption)
    snap["state"]["run_mode"] = "live"
    app.run()
    assert not app.exception and "Xem dự báo từng ngày" not in [e.label for e in app.expander]
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    bundle = client.get("/replay/bundle").json()
    assert recorded_snapshot(bundle, 0)["outlook"] is None
    assert recorded_snapshot(bundle, 1)["outlook"] == plan


def test_backtest_uses_only_complete_future_windows(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    from backtest_outlook import scores

    ctx = context(tmp_path)
    plan = outlook.issue(ctx, FIRST, CHAMPION)
    ctx.store.close()
    actual = ctx.total.loc[: FIRST + 28 * DAY].copy()
    actual.loc[FIRST:] = 20
    assert not list(scores(actual, [plan], 30))
    result, = scores(actual, [plan], 7)
    assert (result["origin"], result["actual"], result["baseline"]) == (FIRST - DAY, 140, 70)
    assert result["total_mae"] == 67 and result["daily_mae"] == 67 / 7
    assert not list(scores(actual.drop(FIRST + DAY), [plan], 7))
