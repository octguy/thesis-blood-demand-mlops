"""Exploratory: when the weekday pattern really changes, which way of updating recovers best?

    python tools/run_changed_demand_study.py CSV --out reports/thesis_study/exploratory/updates

Real platelet demand with one known change. Rules written before the first run:
- From a chosen day on, Saturday and Sunday demand is 20% lower and Tuesday and Wednesday demand 20% higher. Eight cases: the
  change starts 30, 75, 120 or 165 days into 2018 and into 2019. Lags, means and the 90-day level are built again from it.
- Ways: keep the copy; retrain every 90 days on everything, or on the last 365 or 180 days; retrain on everything, or on the
  last 180 days, the day after the weekday alarm of run_relation_drift.py (then no check for 84 days); schedule and alarm
  together; for LightGBM also 10 rounds of fine-tuning every 90 days.
- Every way that follows the calendar updates on the same dates, 90 days apart. Alarms are checked every 7 days.
- Score: pinball after the 56-day calibration on the 180 calendar days from the change, the same days for every way. Updates are
  counted in that window.
The cases share days, so they are not independent: the table gives the mean, the worst and the best case and no p-value.
"""

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import run_relation_drift as relation
import run_robustness_study as t
from probe_retraining import Q
from run_update_study import continued

from bloodcast import policy
from bloodcast.evaluate import pinball_daily
from bloodcast.features import build_features
from bloodcast.models import make_model

DAY, STEP, WARM, SCORE, SIZE = pd.Timedelta(days=1), 90, 112, 180, 0.2
STARTS = (30, 75, 120, 165)
WAYS = {"keep": (None, False, None), "schedule, everything": (STEP, False, None), "schedule, last 365 days": (STEP, False, 365), "schedule, last 180 days": (STEP, False, 180),
        "alarm, everything": (None, True, None), "alarm, last 180 days": (None, True, 180), "schedule and alarm, everything": (STEP, True, None)}
PUSH = {5: -SIZE, 6: -SIZE, 1: SIZE, 2: SIZE}


def rebuild(frame, s, y):
    """All features from this demand. Weather columns of the frame are already those of the day before."""
    weather = frame[[c for c in frame if c.startswith("exog_")]].rename(columns=lambda c: c.removeprefix("exog_")).shift(-1).ffill()
    full = {**s["features"], "holidays": t.read(s["holidays_file"])["holidays"]}
    return build_features(y, weather.reindex(y.index).bfill(), full)


def changed(whole, s, begin):
    push = np.array([PUSH.get(d, 0.0) for d in whole.index.day_of_week]) * (whole.index >= begin)
    return rebuild(s["_frame"], s, whole * (1 + push))


def walk(frame, gaps, spec, start, end, cadence, alarm, window):
    """Forecast night by night in blocks between updates. Returns raw quantiles of the period and the dates of the refits."""
    observed, first = ~frame.index.isin(gaps), pd.Timestamp(start)

    def learn(day, days=None):
        keep = (frame.index < day) & observed
        return make_model(spec).fit(frame[keep & (frame.index >= day - days * DAY) if days else keep])

    warm = pd.date_range(first - WARM * DAY, first - DAY)
    raw = [pd.DataFrame(learn(warm[0]).predict(frame.loc[warm]), index=warm, columns=Q)]
    model, refits, quiet, before = learn(first), [], first, 1.0
    rng = np.random.default_rng(0)
    level = frame["level_90"]
    error = ((frame["y"].loc[warm] - raw[0][0.5]) / level.loc[warm]).mask(warm.isin(gaps)).fillna(0.0)
    stops = {*pd.date_range(first, end, freq=7 * DAY), *(pd.date_range(first, end, freq=cadence * DAY) if cadence else [])}
    stops = [*sorted(stops), pd.Timestamp(end) + DAY]
    for day, after in zip(stops, stops[1:]):
        days = pd.date_range(day, after - DAY)
        if day > first:
            elapsed = (day - first).days
            due, fire = bool(cadence) and elapsed % cadence == 0, False
            if alarm and elapsed % 7 == 0 and day >= quiet:
                last = pd.date_range(day - relation.WINDOW * DAY, day - DAY)
                p = relation.p_values(error.loc[last].to_numpy(), {"weekday": np.eye(7)[last.day_of_week]}, rng)["weekday"]
                fire, before = p <= relation.LIMIT and before <= relation.LIMIT, p
            if due or fire:
                model = learn(day, window)
                refits.append(day)
                if fire:
                    quiet, before = day + relation.WINDOW * DAY, 1.0
        got = pd.DataFrame(model.predict(frame.loc[days]), index=days, columns=Q)
        raw.append(got)
        error = pd.concat([error, ((frame["y"].loc[days] - got[0.5]) / level.loc[days]).mask(days.isin(gaps)).fillna(0.0)])
    return pd.concat(raw), refits


def job(args):
    way, model, year, offset, frame, gaps, spec, start, end = args
    begin = pd.Timestamp(start) + offset * DAY
    if way == "fine-tune every 90 days":
        first = pd.Timestamp(start)
        make = continued(10)
        raw = pd.concat([make(frame, spec, str((first - WARM * DAY).date()), 10_000, str((first - DAY).date()), gaps), make(frame, spec, start, STEP, end, gaps)])
        refits = list(pd.date_range(first + STEP * DAY, end, freq=STEP * DAY))
    else:
        raw, refits = walk(frame, gaps, spec, start, end, *WAYS[way])
    y = frame["y"].mask(frame.index.isin(gaps)).loc[raw.index]
    days = y.loc[begin:begin + (SCORE - 1) * DAY].dropna().index
    served = policy.served_quantiles(raw, y, 56)
    after = [r for r in refits if begin < r < begin + SCORE * DAY]
    return {"way": way, "model": model, "year": year, "change_after_days": offset, "days": len(days), "pinball": pinball_daily(y.loc[days], served.loc[days], Q).mean(),
            "mae": (served.loc[days, 0.5] - y.loc[days]).abs().mean(), "updates_in_window": len(after), "first_update_after": (after[0] - begin).days if after else np.nan}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)  # before the minutes of computing, not after
    identity = t.read(t.OUT / "T5/result.yaml")
    if t.study.file_hash(a.csv) != identity["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    plan, cfg, rules = map(t.read, (t.nightly.CONFIG, t.study.CONFIG, t.nightly.THRESHOLDS))
    jobs = []
    for year in plan["years"]:
        s = t.nightly.resolve(year, plan, cfg, rules, identity)
        s["source"]["path"] = str(a.csv)
        s["_frame"], gaps = t.nightly.make_frame(s)
        raw = t.nightly.sources.load({**s["source"], "nrows": s["source_rows"]}).demand
        whole = raw[raw["series"] == s["target_series"]].set_index("date")["y"].asfreq("D")
        whole = whole.fillna(whole.shift(s["fill_from_days_before"])).ffill()
        same = rebuild(s["_frame"], s, whole)
        demand = [c for c in same if not c.startswith("exog_")]
        pd.testing.assert_frame_equal(same[demand], s["_frame"][demand], check_exact=False, atol=1e-9)
        for offset in STARTS:
            frame = changed(whole, s, pd.Timestamp(s["start"]) + offset * DAY)
            frame[[c for c in frame if c.startswith("exog_")]] = s["_frame"][[c for c in frame if c.startswith("exog_")]]
            for model in ("quantile_regression", "lightgbm"):
                ways = [*WAYS, *(["fine-tune every 90 days"] if model == "lightgbm" else [])]
                jobs += [(w, model, year, offset, frame, gaps, s["specs"][model], s["start"], s["end"]) for w in ways]
    with ProcessPoolExecutor(a.workers) as pool:
        cases = pd.DataFrame(pool.map(job, jobs, chunksize=2))
    kept = cases[cases["way"] == "keep"].set_index(["model", "year", "change_after_days"])["pinball"]
    cases["gain"] = [kept[m, y, c] - p for m, y, c, p in cases[["model", "year", "change_after_days", "pinball"]].itertuples(index=False)]
    cases.to_csv(a.out / "changed_demand_cases.csv", index=False, float_format="%.9f")
    table = cases.groupby(["model", "way"], sort=False).agg(cases=("gain", "size"), pinball=("pinball", "mean"), mae=("mae", "mean"), gain=("gain", "mean"), worst=("gain", "min"), best=("gain", "max"),
                                                              better=("gain", lambda g: int((g > 0).sum())), updates=("updates_in_window", "mean"), first_update=("first_update_after", "median")).reset_index()
    table.to_csv(a.out / "changed_demand.csv", index=False, float_format="%.9f")
    print(table.round(3).to_string())


if __name__ == "__main__":
    main()
