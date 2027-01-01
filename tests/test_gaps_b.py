"""Synthetic cases only. No pretrained weights, network or external series required."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_gaps_b as gap
from gaps_b_bolt import batches


def test_weekday_uses_four_weeks_and_only_observed_errors():
    y = pd.Series(np.arange(100, dtype=float))
    y.iloc[63] = np.nan
    raw = gap.weekday(y)
    assert raw.loc[70, 0.5] == np.mean([56, 56, 49, 42])
    assert raw.loc[70, 0.9] - raw.loc[70, 0.5] == 17.5
    pd.testing.assert_frame_equal(raw.loc[:70], gap.weekday(y.mask(y.index >= 70, 999)).loc[:70])


def test_ets_does_not_use_future_observations_for_width_or_center():
    y = pd.Series(np.random.default_rng(5).normal(25, 3, 150), pd.date_range("2018-01-01", periods=150))
    y.iloc[80] = np.nan
    a, b, t = y.index[[90, 149, 130]]
    raw, _ = gap.ets(y, a, b, 30)
    y.loc[t:] *= 10
    other, _ = gap.ets(y, a, b, 30)
    assert raw.index.equals(pd.date_range(a, b))
    assert np.isfinite(raw.to_numpy()).all()
    pd.testing.assert_frame_equal(raw.loc[:t], other.loc[:t], check_exact=True)


def test_common_year_preserves_switches_and_refuses_missing_scores():
    index = pd.date_range("2018-12-01", "2019-12-31")
    frame = pd.DataFrame(1., index=index, columns=[*gap.nightly.SHOWN, "y_true"])
    frame["model"] = "a"
    frame.loc["2018-12-15":, "model"] = "b"
    frame.loc["2019-01-01":, "model"] = "a"
    frame.loc["2019-03-01", "y_true"] = np.nan
    run = SimpleNamespace(s={"year": 2019, "start": "2018-12-01"}, gaps=pd.DatetimeIndex(["2019-03-01"]),
                          frame=pd.DataFrame({"y": 1.}, index=index))
    score, days = gap.collect(run, "G5", "C", frame)
    assert score["days"] == days.pinball.count() == 364
    assert score["prior_switches"] == score["switches"] == 1
    with pytest.raises(ValueError, match="Incomplete"):
        gap.collect(run, "G5", "C", frame.drop(pd.Timestamp("2019-03-02")))


def test_holm_verdict_uses_exactly_two_primary_contrasts(monkeypatch):
    output = {}
    monkeypatch.setattr(gap, "save", output.__setitem__)
    gap.results([{"gap": "G5", "main": True, "p": 0.03, "gain": 1, "identical": False},
                 {"gap": "G6", "main": True, "p": 0.04, "gain": -1, "identical": False},
                 {"gap": "G6", "main": False}])
    assert output["primary"].p_holm.tolist() == [0.06, 0.06]
    assert set(output["primary"].verdict) == {"inconclusive"}


def test_primary_pairs_average_losses_by_day_and_restart_only_for_baselines():
    rows = []
    for date in pd.date_range("2019-01-01", periods=2):
        for month in range(1, 13):
            for policy in ["B", "C"]:
                rows.append(("G5", f"2018-{month:02d}-01", date, policy, month * date.day))
    for year in gap.YEARS:
        for date in pd.date_range(f"{year}-01-01", periods=2):
            for policy in ["B", "C", "ETS", "weekday", "Chronos", "Chronos-Small", "Chronos-Base"]:
                rows.append(("G6", f"{year}-01-01", date, policy, (policy == "Chronos") * date.day))
    daily = pd.DataFrame(rows, columns=["gap", "start", "date", "policy", "pinball"])
    pairs = list(gap.pairs(daily))
    extra = [(start, name, ref) for _, start, name, ref, _, main in pairs if ref.startswith("Chronos-") and not main]
    assert extra == [(f"{year}-01-01", name, ref) for year in (2018, 2019) for name in ("B", "C")
                     for ref in ("Chronos-Small", "Chronos-Base")]
    primary = [(g, gain.tolist()) for g, _, _, _, gain, main in pairs if main]
    assert primary == [("G5", [-6, -12]), ("G6", [1, 2])]


def test_all_baselines_use_prior_56_real_scores():
    dates = pd.date_range(end="2019-03-03", periods=120)
    raw = pd.DataFrame(1., index=dates, columns=gap.Q)
    y = pd.Series(3., index=dates)
    # Eleven misses among the last 56 give the 46th order statistic. Dropping one changes the bound.
    y.iloc[-12:-2] = 12.
    y.loc["2019-03-01"] = np.nan
    y.loc["2019-03-02"] = 12.
    run = SimpleNamespace(s={"start": "2019-03-03", "end": "2019-03-03", "warm_up_days": 112,
                             "policies": {"B": "scheduled"}, "shadow_days": 28, "margin_percent": 0,
                             "recheck_days": 28, "miss_window_days": 28, "comparison_days": 28,
                             "calibration_days": 56, "calibration_gamma": 0},
                          gaps=pd.DatetimeIndex(["2019-03-01"]))
    y.iloc[-58] = 12.
    for name in ["weekday", "ETS", "Chronos", "Chronos-Small", "Chronos-Base"]:
        shown = gap.baseline(run, name, raw, y)
        assert shown.served_upper.iloc[0] == 12.
        assert shown.served_median.iloc[0] == 1.


@pytest.mark.parametrize("size", ["small", "base"])
def test_bolt_rejects_other_size_and_truncated_forecasts(tmp_path, size):
    days = pd.date_range("2017-09-11", "2019-12-31")
    raw = pd.DataFrame(2., index=days, columns=gap.Q)
    path = tmp_path / f"bolt-{size}.csv"
    raw.assign(revision=gap.MODELS["tiny"]["revision"]).to_csv(path, index_label="date")
    with pytest.raises(ValueError, match="revision"):
        gap.read_bolt(tmp_path, size)
    pinned = raw.assign(revision=gap.MODELS[size]["revision"])
    pinned.iloc[:-1].to_csv(path, index_label="date")
    with pytest.raises(ValueError, match="dates"):
        gap.read_bolt(tmp_path, size)
    pinned.to_csv(path, index_label="date")
    assert gap.read_bolt(tmp_path, size).equals(raw)


def test_tiny_error_is_absolute_and_checks_every_quantile_and_day():
    dates = pd.date_range("2017-09-11", "2019-12-31")
    reference = pd.DataFrame(100., index=dates, columns=gap.Q)
    current = reference.copy()
    current.iloc[0, 2] += 0.0009
    assert gap.tiny_error(reference, current) == pytest.approx(0.0009)
    current.loc["2019-03-01", 0.1] += 0.0011
    with pytest.raises(ValueError, match="exceeds"):
        gap.tiny_error(reference, current)
    with pytest.raises(ValueError, match="dates"):
        gap.tiny_error(reference, reference.iloc[1:])


def test_base_resumes_from_last_complete_batch(tmp_path):
    dates = pd.date_range("2017-09-11", periods=33)
    calls = []

    def predict(batch):
        calls.append(batch[0])
        if len(calls) == 2:
            raise InterruptedError
        return np.full((len(batch), 3), dates.get_loc(batch[0]), dtype="float32")

    with pytest.raises(InterruptedError):
        batches(dates, predict, tmp_path)
    resumed = batches(dates, predict, tmp_path)
    assert calls == list(dates[[0, 16, 16, 32]])
    assert resumed.index.equals(dates)
    assert resumed[0.5].tolist() == [0.] * 16 + [16.] * 16 + [32.]
    np.save(tmp_path / "0.npy", np.ones((15, 3)))
    with pytest.raises(ValueError, match="Invalid forecast batch"):
        batches(dates, predict, tmp_path)
