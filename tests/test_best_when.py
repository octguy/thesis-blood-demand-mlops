"""The fast rules of tools/run_best_when.py against the reference in bloodcast.policy, and the promises of its simulated series."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_best_when as best

from bloodcast import policy


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("level", [None, 0, 5, 7])
def test_same_models_in_use_as_the_reference(seed, level):
    rng, n = np.random.default_rng(seed), best.WARM + 300
    days = pd.date_range("2017-09-11", periods=n)
    y = np.round(65 + 15 * rng.normal(size=n) + 20 * (np.arange(n) > 220))
    raw = np.sort(65 + rng.normal(0, 4, (4, n, 1)) + np.array([-14, 0, 14]) + rng.normal(0, 1, (4, n, 3)), axis=2)
    settings = policy.Settings(alert_level=level, shadow_days=28, margin_percent=0, gate="better", recheck_days=28, monitor_days=28, calibration_days=56)
    table, events = policy.replay({str(m): pd.DataFrame(raw[m], days, best.Q) for m in range(4)}, pd.Series(y, days), "0", settings, days[best.WARM])
    served = np.array([best.shown(r, y, 56) for r in raw])
    used = best.in_use(np.array([best.loss(y, r) for r in raw]), served, y, best.WARM, 0, level)[best.WARM:]
    assert used.astype(str).tolist() == table["model"].tolist()
    np.testing.assert_allclose(served[used, np.arange(best.WARM, n)], table[policy.SERVED].to_numpy(dtype=float))
    assert level is None or seed or len(events)


def test_situations_share_everything_before_the_change():
    weekday, whole = np.arange(7) - 3.0, np.random.default_rng(1).normal(0, 15, (50, 7))
    made, change = best.simulated(3, weekday, whole)
    begin = len(best.DAYS) - 365
    assert set(made) == set(best.SITUATIONS) and begin + 14 <= change < begin + 180
    for name, y in made.items():
        same = (y == made["stable"]).to_numpy()
        assert name == "growth" or same[:change].all()
        assert name == "stable" or not same[change:change + 30].all()
    assert (made["bump"] == made["stable"]).iloc[change + 30:].all()
    assert made["drop"].iloc[change:].mean() == pytest.approx(0.6 * made["stable"].iloc[change:].mean(), rel=0.01)


def test_refits_follow_their_own_calendar():
    first, last = best.START - best.WARM * best.DAY, best.DAYS[-1]
    assert [len(best.origins(first, best.START, last, e)) for e in (0, 28, 90, 180)] == [2, 18, 7, 4]
    assert all(best.START in best.origins(first, best.START, last, e) for e in (0, 28, 90, 180))


def test_without_a_baseline_the_models_forecast_the_demand_itself():
    spec = best.models(0, False)["ridge"]
    assert "target_anchor" not in spec and "lag_1" in str(spec) and "dev_lag_1" not in str(spec) and "exog_" not in str(spec)
    assert best.models(365, True)["ridge"]["target_anchor"] == "level_365"


@pytest.mark.parametrize("name", ["ridge", "quantile_regression", "lightgbm"])
def test_forecasts_are_those_of_the_backtest_and_sharing_fits_changes_nothing(name):
    from bloodcast.backtest import rolling_origin_quantiles

    weekday, whole = np.arange(7) - 3.0, np.random.default_rng(1).normal(0, 15, (50, 7))
    made, change = best.simulated(0, weekday, whole)
    last, first, fitted = best.DAYS[-1], best.START - best.WARM * best.DAY, {}
    for situation in ("stable", "drop"):
        frame = best.tables(made[situation], None, [{"name": "holiday", "start": f"{y}-05-01", "end": f"{y}-05-03"} for y in range(2015, 2019)])[90]
        spec = best.models(90, False)[name]
        mine = best.forecasts(frame, spec, 365, 90, best.START, last, fitted=fitted, name=lambda d, s=situation: (d, "before" if d <= best.DAYS[change] else s))
        reference = pd.concat([rolling_origin_quantiles(frame, spec, str(a), 90, str(b), window=365)[best.Q] for a, b in ((first, best.START - best.DAY), (best.START, last))])
        np.testing.assert_allclose(mine, reference.to_numpy())
    assert {k[1] for k in fitted} == {"before", "stable", "drop"}
