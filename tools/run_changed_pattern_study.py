"""Does the full system help where the pattern of demand changes? Plan: docs/giao-thuc-quy-luat-thay-doi.md, locked before any score.

    PYTHONPATH=src:tools python tools/run_changed_pattern_study.py RAW --out reports/thesis_study/exploratory/changed_pattern

RAW holds cta.csv (Chicago Data Portal, 6iiy-9s97) and neso_2013.csv ... neso_2022.csv (NESO, historic demand data)."""

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse
import copy
import hashlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import run_robustness_study as t
from pandas.tseries.holiday import EasterMonday, GoodFriday, USFederalHolidayCalendar
from robustness_statistics import centred_p

from bloodcast import policy
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.evaluate import pinball_daily
from bloodcast.features import build_features
from bloodcast.models import make_model, quantile_model_spec

Q, DAY = [0.1, 0.5, 0.9], pd.Timedelta(days=1)
FIRST, START, END, SCALE = pd.Timestamp("2013-01-01"), pd.Timestamp("2018-01-01"), pd.Timestamp("2022-12-31"), 65.33
WARM, CADENCE, MANUAL = 112, 90, ("M-year", "M-half-year", "M-react")
SETTINGS = {"shadow_days": 28, "margin_percent": 0, "gate": "better", "recheck_days": 28, "monitor_days": 28, "calibration_days": 56}
UK = ["2013-05-06", "2014-05-05", "2015-05-04", "2016-05-02", "2017-05-01", "2018-05-07", "2019-05-06", "2020-05-08", "2021-05-03", "2022-05-02", "2022-06-02", "2022-06-03", "2022-09-19"]


def uk_holidays():
    days, years = {pd.Timestamp(d) for d in UK}, range(2013, 2023)
    days |= set(GoodFriday.dates(FIRST, END)) | set(EasterMonday.dates(FIRST, END))
    for y in years:
        last = lambda month: max(d for d in pd.date_range(f"{y}-{month:02d}-01", periods=31) if d.month == month and d.day_of_week == 0)  # noqa: B023, E731
        days |= {last(8)} | ({last(5)} if y != 2022 else set())
        for fixed in (f"{y}-01-01", f"{y}-12-25", f"{y}-12-26"):  # a weekend moves to the next free working day
            d = pd.Timestamp(fixed)
            while d.day_of_week >= 5 or d in days:
                d += DAY
            days |= {pd.Timestamp(fixed), d}
    return sorted(days)


def us_holidays():
    return sorted(d for d in USFederalHolidayCalendar().holidays(FIRST, END) if not (d.month == 6 and d.year < 2021))


def series(raw: Path) -> dict:
    cta = pd.read_csv(raw / "cta.csv", index_col="service_date", parse_dates=True).sort_index().loc[FIRST:END]
    grid = pd.concat(pd.read_csv(raw / f"neso_{y}.csv", usecols=["SETTLEMENT_DATE", "ND"]) for y in range(2013, 2023))
    grid = grid.groupby(pd.to_datetime(grid["SETTLEMENT_DATE"], format="mixed", dayfirst=True))["ND"].mean() * 48
    found = {"cta_bus": (cta["bus"], us_holidays()), "cta_rail": (cta["rail_boardings"], us_holidays()), "gb_power": (grid, uk_holidays())}
    for name, (y, _) in found.items():
        if not y.index.equals(pd.date_range(FIRST, END)) or not (y > 0).all():
            raise SystemExit(f"{name}: a day is missing, twice there or not above 0")
    return {k: (y.astype(float) * SCALE / y.loc[:"2016-12-31"].mean(), h) for k, (y, h) in found.items()}


def table(y, holidays):
    cfg = {**t.read(t.study.CONFIG.parent / "zenodo_operations.yaml")["features"], "exogenous": []}
    return build_features(y, None, {**cfg, "holidays": [{"name": "holiday", "start": str(d.date()), "end": str(d.date())} for d in holidays]})


def specs() -> dict:
    pool = t.read(t.study.CONFIG.parent / "ops_zenodo_prod2019.yaml")["policy"]["models"]
    out = {}
    for name, spec in copy.deepcopy(pool).items():
        spec["columns"] = [c for c in spec["columns"] if not c.startswith("exog_")]
        out[name] = quantile_model_spec(spec, Q)
    return out


def refitted(args):
    """Forecasts of one model that is fitted again every `step` days, each period with its own calendar."""
    key, frame, spec, periods, step = args[:5]
    if step == "year":
        periods, step = [(f"{y}-01-01", f"{y}-12-31") for y in range(2017, 2023)], 10_000
    return key, pd.concat([rolling_origin_quantiles(frame, spec, str(a), step, str(b), finetune=args[5] if len(args) > 5 else None)[Q] for a, b in periods])


def loss(y, f):
    return pd.Series(np.asarray(pinball_daily(y.loc[f.index], f, Q)), f.index)


def simple(y, days):
    """Added after the scores were seen: methods without a model, whose interval comes from their own last 56 errors."""
    out = {}
    for name, f in {"last week": y.shift(7), "4 same weekdays": sum(y.shift(7 * i) for i in range(1, 5)) / 4, "7-day mean": y.shift(1).rolling(7).mean()}.items():
        errors = (y - f).shift(1).rolling(56)
        table = pd.DataFrame({0.1: f + errors.quantile(0.1), 0.5: f, 0.9: f + errors.quantile(0.9)}).loc[days]
        out[name] = pd.DataFrame(np.sort(table.to_numpy(), axis=1), days, Q)
    return out


def quarterly(y, forecasts, shown, days):
    """Added after a reviewer asked for it: a person who picks, every quarter, the model with the lowest loss of the 90 days before."""
    out = []
    for first in pd.date_range(START, END, freq="QS"):
        best = min(forecasts, key=lambda m: loss(y, forecasts[m].loc[first - 90 * DAY:first - DAY]).mean())
        out.append(shown[best].loc[first:first + pd.offsets.QuarterEnd(0)])
    return pd.concat(out).loc[days]


def react(frame, y, spec_of, yearly, picks):
    """M-react: the yearly pipeline, and a person who looks at the error at the end of each month."""
    out = yearly.copy()
    error = lambda f: (f[0.5] - y.loc[f.index]).abs()  # noqa: E731
    fits, wait = [], pd.Timestamp("1900-01-01")
    for month in pd.date_range(START, END, freq="ME"):
        usual = error(picks["2017"] if month.year == 2018 else out.loc[str(month.year - 1)]).mean()
        now = error(out.loc[month - 27 * DAY:month]).mean()
        since = month + 14 * DAY
        if now > 1.5 * usual and since > wait and since <= END:
            until = min(pd.Timestamp(f"{since.year}-12-31"), END)
            model = make_model(spec_of[picks[since.year]]).fit(frame[frame.index < since])
            days = frame.loc[since:until]
            out.loc[days.index] = model.predict(days)
            fits.append(str(since.date()))
            wait = since + 90 * DAY
    return out, fits


def compare(gain):
    row, v, n = {"gain": gain.mean()}, gain.to_numpy(), len(gain)
    for block in (28, 14, 90):
        rng = np.random.default_rng(42)
        starts = rng.integers(0, n, (10_000, -(-n // block)))
        wide = np.concatenate([v, v[:block]])
        cum = np.concatenate([[0], np.cumsum(wide)])
        full, rest = n // block, n % block
        sums = (cum[starts[:, :full] + block] - cum[starts[:, :full]]).sum(1) + (cum[starts[:, -1] + rest] - cum[starts[:, -1]] if rest else 0)
        means = sums / n
        row |= {f"low_{block}": np.quantile(means, 0.025), f"high_{block}": np.quantile(means, 0.975)} | ({"p": centred_p(means, gain.mean())} if block == 28 else {})
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    data, pool, jobs = series(a.raw), specs(), []
    frames = {k: table(y, h) for k, (y, h) in data.items()}
    main_periods = [(str((START - WARM * DAY).date()), str((START - DAY).date())), (str(START.date()), str(END.date()))]
    for k, frame in frames.items():
        for m, spec in pool.items():
            jobs += [((k, m, "90"), frame, spec, main_periods, CADENCE), ((k, m, "2017"), frame, spec, [("2017-01-01", "2017-12-31")], CADENCE), ((k, m, "year"), frame, spec, None, "year"),
                     *([((k, m, "tuned"), frame, spec, main_periods, CADENCE, 10)] if m == "lightgbm" else []), ((k, m, "182"), frame, spec, [main_periods[1]], 182), ((k, m, "fixed"), frame, spec, main_periods, 10_000)]
    with ProcessPoolExecutor(a.workers) as ex:
        got = dict(ex.map(refitted, jobs))
    daily, events, notes = [], [], []
    for k, (y, _) in data.items():
        frame, days = frames[k], pd.date_range(START, END)
        warm = y.loc[START - WARM * DAY:END]
        start = min(pool, key=lambda m: loss(y, got[k, m, "2017"]).mean())
        picks = {year: min(pool, key=lambda m: loss(y, got[k, m, "year"].loc[str(year - 1)]).mean()) for year in range(2018, 2023)}
        yearly = pd.concat([got[k, picks[year], "year"].loc[str(year)] for year in range(2018, 2023)])
        reacted, fits = react(frame, y, pool, yearly, {**picks, "2017": got[k, picks[2018], "year"].loc["2017"]})
        shown = {"M-year": yearly, "M-half-year": got[k, start, "182"], "M-react": reacted,
                 "S2": policy.served_quantiles(got[k, start, "fixed"], warm, 56).loc[days], "B": policy.served_quantiles(got[k, start, "90"], warm, 56).loc[days]}
        replayed, happened = policy.replay({m: got[k, m, "90"] for m in pool}, warm, start, policy.Settings(alert_level=7, **SETTINGS), START)
        shown["C"] = replayed[policy.SERVED].set_axis(Q, axis=1).loc[days]
        tuned = {m: got[k, m, "tuned" if m == "lightgbm" else "90"] for m in pool}
        shown["C, LightGBM fine-tuned"] = policy.replay(tuned, warm, start, policy.Settings(alert_level=7, **SETTINGS), START)[0][policy.SERVED].set_axis(Q, axis=1).loc[days]
        nineties = {m: got[k, m, "90"] for m in pool}
        shown["quarterly choice"] = quarterly(y, nineties, nineties, days)
        adjusted = {m: policy.served_quantiles(f, warm, 56) for m, f in nineties.items()}
        shown["quarterly choice, adjusted"] = quarterly(y, nineties, adjusted, days)
        shown["M-year, adjusted"] = policy.served_quantiles(pd.concat([got[k, picks[2018], "90"].loc[:START - DAY], yearly]), warm, 56).loc[days]
        for way, f in {**shown, **simple(y, days)}.items():
            f = f.loc[days].astype(float)
            daily.append(pd.DataFrame({"series": k, "way": way, "pinball": loss(y, f), "abs_error": (f[0.5] - y.loc[days]).abs(), "inside": ((f[0.1] <= y.loc[days]) & (y.loc[days] <= f[0.9])).astype(float),
                                       "above": (y.loc[days] > f[0.9]).astype(float), "width": f[0.9] - f[0.1]}, days))
        events += [{"series": k, **{x: e.get(x) for x in ("date", "event", "active", "candidate")}} for e in happened]
        notes.append({"series": k, "starting_model": start, **{f"manual_{year}": m for year, m in picks.items()}, "react_refits": " ".join(fits),
                      "switches": sum(e["event"] == "switch" for e in happened), "days": len(days)})
    d = pd.concat(daily).rename_axis("date")
    scores = pd.concat([d.groupby(["series", "way"])[["pinball", "abs_error", "inside", "above", "width"]].mean().assign(year="2018-2022"),
                        d.groupby(["series", "way", d.index.year.astype(str)])[["pinball", "abs_error", "inside", "above", "width"]].mean().rename_axis(["series", "way", "year"]).reset_index("year")])
    scores[["pinball", "abs_error", "width"]] *= 100 / SCALE
    wide = d.set_index(["series", "way"], append=True)["pinball"].unstack("way") * 100 / SCALE
    rows = [{"series": k, "option": o, "against": r, "main": o == "C" and r in MANUAL, **compare((g[r] - g[o]).droplevel("series"))}
            for k, g in wide.groupby(level="series") for o, r in [("C", m) for m in MANUAL] + [("S2", "M-year"), ("B", "S2"), ("C", "B"), ("C", "S2"), ("C", "last week"), ("C", "4 same weekdays"), ("C", "M-year, adjusted"), ("C", "quarterly choice"), ("C", "quarterly choice, adjusted"),
                                                                                           ("C, LightGBM fine-tuned", "C")]]
    tests = pd.DataFrame(rows)
    order = tests[tests["main"]].sort_values("p")
    tests["p_holm"] = (order["p"] * np.arange(len(order), 0, -1)).clip(upper=1).cummax()
    ends = tests[[c for c in tests if c.startswith("low_")]]
    tests["clear"] = tests["main"] & (ends > 0).all(axis=1) & (tests["p_holm"] < 0.05)
    a.out.mkdir(parents=True, exist_ok=True)
    for name, x in (("scores", scores.reset_index()), ("tests", tests), ("events", pd.DataFrame(events)), ("choices", pd.DataFrame(notes))):
        x.to_csv(a.out / f"{name}.csv", index=False, float_format="%.6f")
    d.to_csv(a.raw.parent / "daily.csv")
    (a.out / "sources.csv").write_text("file,sha256\n" + "".join(f"{p.name},{hashlib.sha256(p.read_bytes()).hexdigest()}\n" for p in sorted(a.raw.glob("*.csv")) if p.name.startswith(("cta", "neso_2"))))
    print(tests.round(4).to_string(), scores.reset_index().query("year == '2018-2022'").round(3).to_string(), pd.DataFrame(notes).T.to_string(), sep="\n")


if __name__ == "__main__":
    main()
