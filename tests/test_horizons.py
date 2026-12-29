import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from bloodcast.ops import horizons as hz
from bloodcast.ops.store import Store
from bloodcast.reliability import DAY

T = pd.Timestamp("2019-01-01")
FALLBACK = [20] * 30


@pytest.fixture
def history():
    days = pd.date_range(T - 600 * DAY, periods=800)
    return pd.Series(np.random.default_rng(47).integers(15, 50, len(days)), index=days, dtype=float)


def test_causal_features_complete_labels_and_updates(history):
    data = hz.design(history, T)
    history.loc[T:] = 1e6
    changed = hz.design(history, T)
    pd.testing.assert_frame_equal(data[0], changed[0])
    pd.testing.assert_series_equal(data[1], changed[1])
    champ = hz.fit(data, 30, T, "huber", "week", 337)
    assert champ["samples"] == 308 and champ["last"] == "2018-12-31"
    history.loc[T - DAY] = np.nan
    assert hz.fit(hz.design(history, T), 30, T, "huber", "week", 337)["samples"] == 307
    history.loc[T - DAY :] = 30
    updated = hz.fit(hz.design(history, T + 10 * DAY), 30, T + 10 * DAY, "huber", "week", 337, champ)
    assert updated["samples"] == 10 and updated["first"] == "2018-12-03"
    assert champ["weights"] != updated["weights"]


def test_parallel_restart_and_same_family_proposal(history):
    data = hz.design(history, T)
    state, plan = hz.issue(data, {}, FALLBACK)
    assert (state, plan) == hz.issue(data, {}, FALLBACK, workers=1)
    next_data = hz.design(history, T + 90 * DAY)
    next_state, result = hz.issue(next_data, json.loads(json.dumps(state)), FALLBACK)
    assert (next_state, result) == hz.issue(next_data, state, FALLBACK, workers=1)
    updates = hz.review(next_data, next_state, result)
    assert set(updates) == {"1", "7", "30"}
    for key, lane in updates.items():
        s = lane["selection"]
        assert pd.Timestamp(s["validation_last"]) + int(key) * DAY <= T + 90 * DAY
        assert {entry["update"] for entry in s["ranking"]} == {"refit", "fine_tune", "alternative"}
        assert len(s["ranking"]) == 19
        assert lane["champion"] == state[key]["champion"]
    report, _ = hz.propose(next_data, 7, hz.fit(data, 7, T, "tree", "trend", 0))
    assert all(i["update"] != "fine_tune" for i in report["ranking"])


def test_shadow_scores_only_mature_windows_pause_rollback_with_pending_results(history, tmp_path):
    db = Store(tmp_path / "demo.db")
    data = hz.design(history, T)
    state, _plan = hz.issue(data, {}, FALLBACK)
    lane = state["7"]
    original = lane["champion"]
    candidate = dict(original, cutoff="2019-01-02")
    lane.update(challenger=candidate, shadow=[[10, 1]] * 27)
    lane["pending"][0].update(candidate=candidate["cutoff"], other=220)
    state, trial = hz.issue(hz.design(history, T + 6 * DAY), state, FALLBACK)
    assert trial["periods"]["7"]["matched"] == 27
    state, _ = hz.issue(hz.design(history, T + 7 * DAY), state, FALLBACK, paused=True)
    assert state["7"]["champion"] == original and len(state["7"]["shadow"]) == 28
    state, trial = hz.issue(hz.design(history, T + 8 * DAY), state, FALLBACK)
    assert trial["periods"]["7"]["verdict"]["action"] == "promote"
    db.set_state({"horizons": state, "last_run_day": "2019-01-09"})
    db.commit()
    hz.rollback(db, 7, operator="test", reason="check")
    restored = db.get_state()["horizons"]
    assert restored["7"]["champion"] == original
    assert restored["1"] == state["1"]
    db.close()


def test_lane_failure_and_reconciliation(history):
    data = hz.design(history, T)
    state, _ = hz.issue(data, {}, FALLBACK)
    state["7"]["champion"]["features"] = "broken"
    state["1"]["champion"]["weights"][0] = 200
    _, result = hz.issue(data, state, [0] * 30)
    assert result["periods"]["7"]["error"] == "KeyError"
    assert result["periods"]["30"]["raw"] < result["periods"]["1"]["raw"]
    assert min(result["daily"]) >= 0
    for h in hz.SPANS:
        assert sum(result["daily"][:h]) == result["periods"][str(h)]["total"]


def test_night_and_dashboard(history, tmp_path, monkeypatch):
    db = Store(tmp_path / "demo.db")
    ctx = SimpleNamespace(total=history, imputed={T - DAY}, store=db)
    plan = {
        "first": str(T.date()),
        "daily": FALLBACK,
        "periods": {str(h): {"through": str((T + (h - 1) * DAY).date()), "total": h * 20} for h in (7, 30)},
    }
    with db.write():
        work = hz.nightly(ctx, T, plan, {})
        db.set_state({"last_run_day": plan["first"], "automation_paused": True})
    assert work[1]["1"]["champion"]["last"] == "2018-12-30"
    monkeypatch.setattr(hz, "review", lambda *args: {"1": {}})
    hz.after_commit(db, *work)
    assert db.get_state()["horizons"] == work[1]
    db.close()
    app = AppTest.from_string(
        f"import pandas as pd\nfrom bloodcast.dashboard import _outlook\n_outlook({plan!r},pd.Timestamp('2019-01-01'))"
    ).run(timeout=30)
    app.radio[0].set_value("Mô hình riêng cho 1, 7 và 30 ngày").run()
    assert not app.exception
    assert app.dataframe[0].value["Tầm dự báo"].tolist() == ["1 ngày", "7 ngày", "30 ngày"]


def test_review_failure_does_not_cancel_another_horizon(history, monkeypatch):
    state, _ = hz.issue(hz.design(history, T), {}, FALLBACK)
    data = hz.design(history, T + 90 * DAY)
    state, result = hz.issue(data, state, FALLBACK)

    def broken(data, h, champion):
        if h == 7:
            raise ValueError("bad candidate")
        return {"decision": "keep"}, None

    monkeypatch.setattr(hz, "propose", broken)
    assert set(hz.review(data, state, result)) == {"1", "30"}


def test_gap_does_not_score_or_calibrate_an_incomplete_week(history):
    state, _ = hz.issue(hz.design(history, T), {}, FALLBACK)
    history.loc[T + 3 * DAY] = np.nan
    updated, result = hz.issue(hz.design(history, T + 7 * DAY), state, FALLBACK)
    assert result["periods"]["7"]["completed"] == 0
    assert result["periods"]["1"]["completed"] == 1
    assert not updated["7"]["recent"]
