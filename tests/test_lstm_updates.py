"""The update experiment uses only historical labels and sequences ending at today's predictors."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_lstm_updates as updates

from bloodcast.features import build_features


def test_seeded_walk_reuses_weights_excludes_gaps_and_cannot_see_future(monkeypatch):
    torch = pytest.importorskip("torch")
    torch.set_num_threads(1)
    days = pd.date_range("2016-01-01", periods=420)
    rng = np.random.default_rng(43)
    y = pd.Series(rng.normal(60, 5, len(days)), index=days)
    weather = pd.DataFrame(rng.normal(size=(len(days), 3)), index=days, columns=["max_temp", "min_temp", "rainy"])
    cfg = {"lags": [1, 2, 3, 7, 14, 28], "rolling_windows": [7, 28], "weekday_indicators": True,
               "holiday_indicators": True, "holidays": [{"name": "test", "start": "2016-03-04", "end": "2016-03-08"}]}
    start, gap, cutoff = days[-23], days[-17], days[-3]
    fit, continued = updates.fit, []

    def observe(x, labels, rows, seed, previous):
        if previous is not None:
            if continued:
                assert previous is continued[-1]
            before = [p.detach().clone() for module in previous[:2] for p in module.parameters()]
        model = fit(x, labels, rows, seed, previous)
        if previous is not None:
            assert all(new is old for new, old in zip(model, previous))
            assert any(not torch.equal(p, q) for p, q in zip(before, [p for m in model[:2] for p in m.parameters()]))
            continued.append(model)
        return model

    monkeypatch.setattr(updates, "fit", observe)

    def run():
        return updates.walk(build_features(y, weather, cfg), [gap], start, 10, 42)

    pred, costs = run()
    assert len(continued) == 2
    assert all(row["last"] < row["origin"] for row in costs)
    assert [r["rows"] for r in costs if r["method"] == "continue"] == [9, 10]
    assert [r["rows"] for r in costs if r["method"] == "window"] == [337, 336, 336]
    assert [r["rows"] for r in costs if r["method"] == "full"] == [377, 387]
    for name in ("full", "continue"):
        pd.testing.assert_frame_equal(pred[name].iloc[:10], pred["fixed"].iloc[:10])
        assert not pred[name].iloc[10:].equals(pred["fixed"].iloc[10:])
    continued.clear()
    y.loc[cutoff:] += 500
    weather.loc[cutoff:] -= 500
    changed, _ = run()
    for name in updates.METHODS:
        pd.testing.assert_frame_equal(pred[name].loc[:cutoff], changed[name].loc[:cutoff], check_exact=True)
