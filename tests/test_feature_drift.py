"""Point-in-time, public synthetic data only."""

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from test_policies import START, day, empty_mlflow, make, nights  # noqa: F401

from bloodcast.ops import feature_drift as drift
from bloodcast.ops.scoring import QuantileScore


def predict(rows):
    return np.tile(rows["level_90"].to_numpy()[:, None], (1, 3))


def test_discrete_constants_noise_and_unused_features():
    noise = np.random.default_rng(42).normal(size=56)
    old = pd.DataFrame({"level_90": 5, "rain": 1, "unused": 0, "noise": noise[:28]})
    new = old.assign(level_90=2, unused=1, noise=noise[28:])
    rows = drift.rank(old, new, predict)
    assert [r["feature"] for r in rows] == ["level_90", "unused", "noise", "rain"]
    assert rows[0]["ks"] == 1 and rows[0]["cdf_gap"] == -1 and rows[0]["impact"] == 3
    assert rows[1]["ks"] == 1 and rows[1]["impact"] == 0
    assert rows[2]["ks"] < drift.KS_LIMIT
    assert rows[3]["ks"] == rows[3]["impact"] == 0


def test_paired_weeks_persistence_and_issue_cutoff():
    index = pd.date_range(day(-500), day(5))
    frame = pd.DataFrame(
        {
            "level_90": 10.0,
            "weekday": index.day_of_week,
            "season": np.cos(2 * np.pi * (np.arange(len(index)) % 364) / 364),
        },
        index=index,
    )
    scores = pd.Series(2.0, index=index)
    frame.loc[day(-40) :, "level_90"] = 50

    def screen(t, previous, **kwargs):
        return drift.check(t, frame, frame, predict, scores, 1.0, previous, "v1", day(-60), **kwargs)

    first = screen(day(-7), {})
    assert first["reason"] == "unconfirmed"
    result = screen(START, first)
    assert result["reason"] == "trigger" and result["persistent"] == result["changed"] == ["level_90"]
    assert result["current"][-1] == str(day(-1).date())
    assert result["reference"][-1] == str(day(-365).date())
    frame.loc[START:] = np.nan
    scores.loc[START:] = 99999
    assert screen(START, first) == result
    assert screen(START, dict(first, version="v0"))["reason"] == "unconfirmed"
    assert screen(START, first, hold="paused")["reason"] == "paused"
    assert screen(START, first, gaps=1)["reason"] == "missing"
    scores.loc[:START] = 1
    assert screen(START, first)["reason"] == "no_degradation"
    scores.loc[day(-1)] = np.nan
    assert screen(START, first)["reason"] == "missing"
    frame.loc[day(-365), "level_90"] = np.inf
    report = screen(START, first)
    assert report["features"][0]["reference_n"] == 27 and not report["eligible"]
    json.dumps(report, allow_nan=False)


SPEC = {"name": "last", "kind": "residual_quantile", "base": "naive"}


def context():
    frame = pd.DataFrame({"lag_1": 10.0, "y": 12.0}, index=pd.date_range(day(-50), day(32)))
    frame.loc[day(-1), "y"] = 9999
    return SimpleNamespace(
        frame=frame,
        quantiles=[0.1, 0.5, 0.9],
        ops={"policy": {}},
        imputed={day(-1)},
        scorer=QuantileScore(frame["y"], [0.1, 0.5, 0.9]),
    )


def step(ctx, n, pending=None, loss=1.0, version="1", hold=None):
    return drift.advance(ctx, day(n), SPEC, version, lambda x: np.zeros((len(x), 3)), pending, loss, hold)


@pytest.mark.parametrize("loss,decision", [(1.0, "review"), (0.0, "reject")])
def test_only_pairs_after_trigger_count_restart_and_tie(loss, decision):
    ctx = context()
    trial, winner = step(ctx, 0, loss=900)
    assert not winner and trial["n"] == 0 and trial["trained_through"] == str(day(-2).date())
    assert trial["prediction"] == [12.0, 12.0, 12.0]
    del ctx._drift_fit
    trial, _ = step(ctx, 1, trial, None)
    assert trial["n"] == 0
    for n in range(2, 30):
        assert trial["status"] == "shadow"
        trial, winner = step(ctx, n, trial, loss)
    assert trial["n"] == 28 and trial["status"] == decision
    assert bool(winner) == (decision == "review")
    assert trial["candidate_pinball"] == 0 and trial["champion_pinball"] == loss


def test_gate_pause_version_and_changed_training_history():
    ctx = context()
    trial, _ = step(ctx, 0)
    ctx.frame.loc[START:, "y"] = 900
    assert step(ctx, 0)[0] == trial
    assert step(ctx, 1, trial, version="2")[0]["status"] == "version_changed"
    assert step(ctx, 1, trial, hold="paused")[0]["status"] == "paused"
    ctx.frame.loc[day(-3), "y"] = 900
    assert step(ctx, 1, trial)[0]["status"] == "training_changed"
    ctx.ops["policy"]["refit_gate"] = {"window_days": 28, "tolerance": 1}
    assert step(ctx, 0)[0]["status"] == "blocked"


def test_real_night_recipe_uses_only_issued_model_inputs_and_keeps_serving(make, monkeypatch):  # noqa: F811
    ctx = make("once", 40)
    nights(ctx, 27)
    ctx.ops["feature_drift"] = "observe"
    nights(ctx, 29, 27)
    rows = ctx.store.query("SELECT recipe FROM data_versions ORDER BY forecast_date")
    assert "feature_drift" not in json.loads(rows[26]["recipe"])
    evidence = json.loads(rows[28]["recipe"])["feature_drift"]
    check = evidence["check"]
    assert check["reason"] == "missing"  # no previous year
    assert [r["feature"] for r in check["features"]] == ["lag_7"]
    assert "trial" not in evidence
    assert len(ctx.store.query("SELECT DISTINCT model_version FROM forecasts")) == 1

    def failed(*args):
        raise ValueError("bad model response")

    monkeypatch.setattr(drift, "night", failed)
    nights(ctx, 30, 29)
    ctx.study_protocol = True
    nights(ctx, 31, 30)
    latest = ctx.store.query("SELECT recipe FROM data_versions ORDER BY forecast_date DESC LIMIT 2")
    assert json.loads(latest[1]["recipe"])["feature_drift"] == {"error": "ValueError"}
    assert "feature_drift" not in json.loads(latest[0]["recipe"])


def test_trial_in_live_loop_cannot_replace_the_champion(make):  # noqa: F811
    ctx = make("once", 70)
    # The synthetic fixture has only one year. Add a contrasting, fully observed season.
    old = ctx.frame.loc[START : day(69)].copy()
    old.index -= drift.YEAR
    old["lag_7"] = 1.0
    ctx.frame = pd.concat([old, ctx.frame])
    ctx.ops["feature_drift"] = "trial"
    ctx.store.set_state({"reference_score": 0.01})
    champion = ctx.store.get_state()["champion"]
    nights(ctx, 36)
    del ctx._drift_fit
    nights(ctx, 64, 36)
    rows = ctx.store.query("SELECT recipe FROM data_versions ORDER BY forecast_date")
    reports = [json.loads(row["recipe"])["feature_drift"] for row in rows]
    assert reports[35]["check"]["reason"] == "trigger"
    assert reports[35]["trial"]["n"] == 0
    assert reports[42]["check"]["reason"] == "in_trial"
    assert reports[63]["trial"]["status"] in ("review", "reject")
    assert reports[63]["trial"]["n"] == 28
    assert ctx.store.get_state()["champion"] == champion
    assert ctx.store.get_state()["challenger"] is None
    assert ctx.store.query("SELECT DISTINCT model_version FROM forecasts") == [{"model_version": champion}]
    assert len(ctx.store.query("SELECT * FROM model_events WHERE event='train'")) == 1


@pytest.mark.parametrize("blocked", ["scheduled_soon", "end_of_run", "cooldown", "busy", "paused"])
def test_no_fit_when_suppressed(blocked, monkeypatch, tmp_path):
    from bloodcast.ops.store import Store

    ctx = context()
    ctx.ops.update(
        feature_drift="trial",
        simulation={"start": str(day(-35).date())},
        initial_validation={"start": str(day(-145).date())},
        policy={"kind": "scheduled", "cadence_days": 40 if blocked == "scheduled_soon" else 90},
    )
    ctx.store = Store(tmp_path / "test.db")
    state = {"ops_start": day(-35), "reference_score": 1, "automation_paused": blocked == "paused"}
    if blocked == "end_of_run":
        state["ops_end"] = day(28)
    if blocked == "cooldown":
        ctx.store.insert(
            "data_versions",
            {
                "forecast_date": str(day(-1).date()),
                "recipe": json.dumps({"feature_drift": {"cooldown_until": str(day(1).date())}}),
            },
        )
    monkeypatch.setattr(drift, "check", lambda *a, hold, **kw: {"reason": hold or "trigger"})
    result, candidate = drift.night(ctx, START, state, "1", SPEC, day(-35), blocked == "busy", ["lag_1"], predict)
    assert result["check"]["reason"] == blocked and "trial" not in result and candidate is None
    ctx.store.close()


def test_issued_rows_win_over_revisions_and_missing_weather_blocks_trial(tmp_path):
    from bloodcast.ops.store import Store

    ctx = context()
    ctx.ops.update(feature_drift="observe", policy={"kind": "once"})
    ctx.store = Store(tmp_path / "issued.db")
    dates = pd.date_range(day(-28), day(-1))
    old = dates - drift.YEAR
    ctx.frame = pd.DataFrame({"level_90": 1.0, "exog_temp": 23.0}, index=old.union(dates))
    ctx.data = SimpleNamespace(exog=pd.DataFrame({"temp": 23.0}, index=old.union(dates).union([START]) - drift.DAY))
    state = {"ops_start": day(-35), "reference_score": 1.0}
    for d in dates:
        ctx.store.insert(
            "night_details",
            {
                "forecast_date": str(d.date()),
                "imputed": 0,
                "features": json.dumps({"level_90": 9.0, "exog_temp": 23.0, "unused": 400.0}),
            },
        )
        ctx.store.insert("monitoring", {"date": str(d.date()), "score": 2.0, "model_version": "1"})
    previous = {"date": str(day(-7).date()), "version": "1", "eligible": ["level_90"]}
    ctx.store.insert(
        "data_versions",
        {"forecast_date": previous["date"], "recipe": json.dumps({"feature_drift": {"check": previous}})},
    )

    def run():
        return drift.night(ctx, START, state, "1", SPEC, day(-35), None, ["level_90", "exog_temp"], predict)[0]

    result = run()
    assert "trial" not in result and result["check"]["reason"] == "trigger"
    assert result["check"]["features"][0]["current_mean"] == 9
    ctx.store.conn.execute("UPDATE monitoring SET model_version='2' WHERE date=?", (str(day(-15).date()),))
    assert run()["check"]["reason"] == "mixed_versions"
    ctx.data.exog.loc[day(-1), "temp"] = np.nan
    assert run()["check"]["reason"] == "missing"
    ctx.store.close()


def test_replay_only_credits_predictions_after_the_paired_trial(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    from run_feature_drift import replay

    ctx = context()
    dates = pd.date_range(START, day(69))
    ctx.frame = pd.DataFrame({"lag_1": 1.0, "y": 3.0}, index=pd.date_range(day(-400), dates[-1]))
    ctx.frame.loc[START:, ["lag_1", "y"]] = [10.0, 12.0]
    ctx.scorer.actual = ctx.frame["y"]
    ctx.imputed = set()
    ctx.ops.update(feature_drift="trial", model=SPEC)

    stale = SimpleNamespace(
        required_columns=["lag_1"], predict=lambda frame: np.repeat(frame[["lag_1"]].to_numpy(), 3, axis=1)
    )
    preds, records, used = replay(ctx, dates, {START: (stale, START)}, 0.1, scheduled=False)
    assert records[str(day(35).date())]["trial"]["n"] == 0
    assert records[str(day(63).date())]["trial"]["status"] == "review"
    assert used == list(dates[63:])
    assert (preds.iloc[:63] == 10).all(axis=None)
    assert (preds.iloc[63:] == 12).all(axis=None)
