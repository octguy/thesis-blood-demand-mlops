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
    next_data = hz.design(history, T + 150 * DAY)
    next_state, result = hz.issue(next_data, json.loads(json.dumps(state)), FALLBACK)
    assert (next_state, result) == hz.issue(next_data, state, FALLBACK, workers=1)
    updates = hz.review(next_data, next_state, result)
    assert set(updates) == {"1", "7", "30"}
    for key, lane in updates.items():
        s = lane["selection"]
        assert pd.Timestamp(s["validation_last"]) + int(key) * DAY <= T + 150 * DAY
        assert {entry["update"] for entry in s["ranking"]} == {"refit", "fine_tune", "alternative"}
        assert len(s["ranking"]) == 46
        assert {r["window"] for r in s["ranking"]} == {0, 90, 180, 337, 365}
        assert s["validation_n"] == 84 and len(s["fold_starts"]) == 6
        assert pd.Timestamp(s["fold_starts"][0]) > T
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
    lane.update(
        challenger=candidate, shadow=[[str((T - d * DAY).date()), 10, 8, 1] for d in range(35, 0, -1)]
    )
    lane["pending"][0].update(candidate=candidate["cutoff"], other=float(history.loc[T : T + 6 * DAY].sum()))
    state, trial = hz.issue(hz.design(history, T + 6 * DAY), state, FALLBACK)
    assert trial["periods"]["7"]["matched"] == 35
    state, _ = hz.issue(hz.design(history, T + 7 * DAY), state, FALLBACK, paused=True)
    assert state["7"]["champion"] == original and len(state["7"]["shadow"]) == 36
    state, trial = hz.issue(hz.design(history, T + 8 * DAY), state, FALLBACK)
    assert trial["periods"]["7"]["verdict"]["action"] == "promote"
    db.set_state({"horizons": state, "last_run_day": "2019-01-09"})
    db.commit()
    hz.rollback(db, 7, operator="test", reason="check")
    restored = db.get_state()["horizons"]
    assert restored["7"]["champion"] == original
    assert restored["1"] == state["1"]
    assert all(r["version"] is None for r in restored["7"]["pending"])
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
    data = hz.design(history, T + 150 * DAY)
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


def test_disjoint_shadow_controls_bias_and_uncertainty():
    rows = [[str((T + i * DAY).date()), 10, 8, 1] for i in range(36)]
    assert hz.shadow_verdict(rows[:35], 7) is None
    assert hz.shadow_verdict(rows, 7)["action"] == "promote"
    better_control = [[date, 10, 0, 1] for date, *_ in rows]
    assert not hz.shadow_verdict(better_control, 7)["checks"]["margin"]
    biased = [[date, 10, (-1) ** i * 8, 1] for i, (date, *_) in enumerate(rows)]
    assert hz.shadow_verdict(biased, 7)["checks"] == {"margin": True, "bias": False, "uncertainty": True}
    unstable = [[date, 10, 8, 12 if i % 7 == 0 else 1] for i, (date, *_) in enumerate(rows)]
    assert hz.shadow_verdict(unstable, 7)["checks"] == {"margin": True, "bias": True, "uncertainty": False}
    assert hz.shadow_verdict(rows, 30) is None


def test_sustained_degradation_falls_back_to_live_control(history):
    state, _ = hz.issue(hz.design(history, T), {}, FALLBACK)
    before = state["7"]["champion"]
    state["7"].update(monitor=[[12, 10]] * 28, challenger=dict(before, cutoff="2019-01-02"))
    later = hz.design(history, T + 95 * DAY)
    state["7"]["pending"] = []
    frozen, _ = hz.issue(later, state, FALLBACK, paused=True)
    assert frozen["7"]["champion"] == before and frozen["7"]["challenger"]
    restored, plan = hz.issue(later, frozen, FALLBACK)
    lane = restored["7"]
    assert lane["champion"] == lane["scheduled"] != before
    assert lane["previous"] == before and lane["challenger"] is None
    assert plan["periods"]["7"]["verdict"]["action"] == "rollback"
    assert hz._degradation([[11, 10]] * 14 + [[20, 10]] * 14, 7) is None
    assert hz._degradation([[20, 10]] * 59, 30) is None


def test_upgrade_does_not_reconstruct_a_missing_control(history):
    state, _ = hz.issue(hz.design(history, T), {}, FALLBACK)
    lane = state["7"]
    lane.pop("scheduled")
    lane["pending"][0].pop("scheduled")
    lane.update(shadow=[[10, 2]], challenger=dict(lane["champion"], cutoff="2018-12-31"))
    upgraded, plan = hz.issue(hz.design(history, T + 7 * DAY), state, FALLBACK)
    assert not upgraded["7"]["shadow"] and not upgraded["7"]["monitor"]
    assert plan["periods"]["7"]["scheduled_cutoff"] == "2019-01-08"


def test_90_day_window_and_gap_exclude_only_short_recipes(history):
    clean = hz.design(history, T)
    assert hz.fit(clean, 30, T, "ridge", "recent", 90)["samples"] == 61
    history.loc[T - 35 * DAY] = np.nan
    with pytest.raises(hz.InsufficientLabels):
        hz.fit(hz.design(history, T), 30, T, "ridge", "recent", 90)
    champion = hz.fit(clean, 30, T, "huber", "recent", 0)
    later = hz.design(history, T + 160 * DAY)
    selection, _ = hz.propose(later, 30, champion)
    assert {r["window"] for r in selection["ranking"]} == {0, 180, 337, 365}


def test_replay_matches_public_controls():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "reports/thesis_study/exploratory/horizons"
    scores = pd.read_csv(root / "scores.csv")
    errors = scores.pivot(index=["h", "first"], columns="mode", values="error")
    assert not errors.isna().any().any()
    assert (scores.error == (scores.forecast - scores.actual).abs()).all()
    summary = pd.read_csv(root / "summary.csv").set_index(["h", "mode"])
    means = errors.groupby(level=0).mean()
    np.testing.assert_allclose(means, summary.mae.unstack(), atol=1e-6)
    paired = pd.read_csv(root / "paired.csv").set_index(["h", "reference"])
    gains = means.drop(columns="adaptive").sub(means.adaptive, axis=0)
    np.testing.assert_allclose(gains, paired.gain.unstack(), atol=1e-6)
    weekly = errors.loc[7]
    by_start = weekly.groupby(pd.to_datetime(weekly.index).day_of_week).mean()
    published = pd.read_csv(root / "weekly.csv").set_index("weekday_mon0")
    np.testing.assert_allclose(by_start, published[by_start.columns], atol=1e-6)
    shadow = pd.read_csv(root / "november_shadow.csv").set_index("first")
    assert (shadow.challenger < shadow.actual).all()
    for name, mode in [("champion", "single_control"), ("scheduled", "scheduled")]:
        np.testing.assert_array_equal((shadow[name] - shadow.actual).abs(), weekly.loc[shadow.index, mode])
