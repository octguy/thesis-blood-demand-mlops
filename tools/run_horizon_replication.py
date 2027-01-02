"""Exploratory: does the model of 7- and 30-day totals also win in 2017 and 2018, and against simpler averages?

    python tools/run_horizon_replication.py CSV --out reports/thesis_study/exploratory/updates

Written after a review showed that one year holds only eleven separate 30-day periods. Rules fixed before the first run:
- The same Huber model, inputs and 90-day calendar as `scheduled` in backtest_horizons.py, whose 2019 forecasts must come back
  exactly. Its design was settled after looking at 2019, so 2017 and 2018 are the cleaner evidence.
- "same weekday" is the method of the page without its first day, which the page takes from the one-day model.
- Simple references: the mean of the last 7, 28 and 90 days, carried forward. All methods share the same start days.
- Intervals: circular blocks on the calendar of each year (28 days for 7-day totals, 60 for 30-day totals), days without a score
  stay empty, so every start day can be drawn. Years are drawn apart and weighted by their scored days.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import run_robustness_study as t

from bloodcast.ops import horizons

DAY, YEARS, BLOCKS, DRAWS = pd.Timedelta(days=1), (2017, 2018, 2019), {7: 28, 30: 60}, 10_000
METHODS = ("average 7", "average 28", "average 90", "same weekday", "own model")


def forecasts(y, year, h):
    start, end = pd.Timestamp(year, 1, 1), pd.Timestamp(year, 12, 31)
    first = pd.date_range(start, end)
    actual = y.rolling(h).sum().shift(1 - h).reindex(first)
    past = y.shift()
    out = pd.DataFrame({f"average {n}": h * past.rolling(n, min_periods=1).mean().reindex(first) for n in (7, 28, 90)})
    frame, _ = horizons.design(y, end)
    for origin in pd.date_range(start, end, freq=f"{horizons.CADENCE}D"):
        days = pd.date_range(origin, min(origin + (horizons.CADENCE - 1) * DAY, end))
        model = horizons.fit(horizons.design(y, origin), h, origin, "huber", "recent", 0)
        out.loc[days, "own model"] = horizons.predict(model, frame.loc[days], h)
    for day in first:
        recent = y.loc[day - 56 * DAY:day - DAY]
        profile = recent.groupby(recent.index.day_of_week).mean().round()
        out.loc[day, "same weekday"] = profile.loc[pd.date_range(day, periods=h).day_of_week].sum()
    return out.assign(actual=actual).dropna()


def draws_of(gain, year, block, rng):
    """Means of circular calendar blocks. Empty days stay empty."""
    full = gain.reindex(pd.date_range(f"{year}-01-01", f"{year}-12-31")).to_numpy()
    n = len(full)
    begins = rng.integers(0, n, (DRAWS, int(np.ceil(n / block))))
    index = ((begins[:, :, None] + np.arange(block)) % n).reshape(DRAWS, -1)[:, :n]
    return np.nanmean(full[index], axis=1)


def tested(gain, block):
    years = [(y, g) for y, g in gain.groupby(gain.index.year)]
    samples = sum(len(g) / len(gain) * draws_of(g, y, block, np.random.default_rng(42 + y)) for y, g in years)
    low, high = np.quantile(samples, [0.025, 0.975])
    p = (1 + np.sum(np.abs(samples - samples.mean()) >= abs(gain.mean()))) / (DRAWS + 1)
    return {"n": len(gain), "estimate": gain.mean(), "low": low, "high": high, "block": block, "p": p}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if t.study.file_hash(a.csv) != t.read(t.OUT / "T5/result.yaml")["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    raw = t.nightly.sources.load({"name": "zenodo_platelet", "path": str(a.csv), "start_date": "2016-01-01", "nrows": 1461}).demand
    y = raw[raw["series"] == "platelet_total"].set_index("date")["y"].asfreq("D")
    stored = pd.read_csv(t.study.OUT / "exploratory/horizons/scores.csv", parse_dates=["first"])
    scores, tests = [], []
    for h, block in BLOCKS.items():
        table = pd.concat([forecasts(y, year, h) for year in YEARS])
        old = stored[(stored.h == h) & (stored["mode"] == "scheduled")].set_index("first")["forecast"]
        np.testing.assert_array_equal(table.loc["2019", "own model"], old.loc[table.loc["2019"].index])
        error = table[list(METHODS)].sub(table["actual"], axis=0).abs()
        for year, part in [*error.groupby(error.index.year), ("pooled", error)]:
            scores += [{"h": h, "year": year, "method": m, "n": len(part), "mae": part[m].mean()} for m in METHODS]
        for option, reference in (("own model", "average 7"), ("own model", "same weekday"), ("own model", "average 28"), ("own model", "average 90"), ("same weekday", "average 7")):
            gain = error[reference] - error[option]
            for year, part in [*gain.groupby(gain.index.year), ("pooled", gain)]:
                tests.append({"h": h, "option": option, "reference": reference, "year": year, **tested(part, block)})
    pd.DataFrame(scores).to_csv(a.out / "horizon_scores.csv", index=False, float_format="%.6f")
    pd.DataFrame(tests).to_csv(a.out / "horizon_tests.csv", index=False, float_format="%.6f")
    print(pd.DataFrame(scores).pivot(index=["h", "method"], columns="year", values="mae").round(1).to_string())
    print(pd.DataFrame(tests).round(3).to_string())


if __name__ == "__main__":
    main()
