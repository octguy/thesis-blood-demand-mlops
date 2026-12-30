"""Every number of the five answers in one table: estimate, interval, sample size, p-value and the file it comes from.

    python tools/five_question_statistics.py CSV

Reads what run_update_study.py, compare_refit_gain.py and probe_refit_groups.py wrote, adds the tests of questions 2 and 3, and
writes evidence.csv, detector.csv and funnel.csv beside them. All of it is exploratory: both years had been seen before.
Two-sided p-values from centred block bootstrap means, Holm over all rows with a p-value. Blocks: 14 days for daily scores;
28 days for 7-day totals and 60 for 30-day totals, because those periods overlap.
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import robustness_statistics as statistics
import run_robustness_study as t
from lightgbm import LGBMRegressor
from scipy.stats import binomtest

from bloodcast.features import build_features
from bloodcast.models import make_model
from bloodcast.ops import feature_drift as fd

OUT = t.study.OUT / "exploratory/updates"
HORIZONS = OUT.with_name("horizons")
DAY = pd.Timedelta(days=1)


def tested(gain, block, boot):
    samples = t.resampled(gain, block, boot["draws"], boot["seed"])
    low, high = np.quantile(samples, [0.025, 0.975])
    return {"n": len(gain), "estimate": gain.mean(), "low": low, "high": high, "block": block, "p": statistics.centred_p(samples, gain.mean())}


def horizons(demand, boot):
    """Total of the next 7 and 30 days against the mean of the last 7 days carried forward, on the same start days."""
    scores, rows = pd.read_csv(HORIZONS / "scores.csv", parse_dates=["first"]), []
    average = demand.rolling(7, min_periods=1).mean().shift()
    for h, block in ((7, 28), (30, 60)):
        errors = {}
        for mode, name in (("current", "page: same weekday of 8 weeks"), ("scheduled", "own model per horizon, refit every 90 days")):
            d = scores[(scores.h == h) & (scores["mode"] == mode)].dropna(subset=["actual"]).set_index("first")
            base = (d["actual"] - h * average.reindex(d.index)).abs()
            error = (d["actual"] - d["forecast"]).abs()
            rows.append({"question": 2, "claim": f"{h}-day total, {name}, against 7-day average", "unit": "bags per period", "option": error.mean(),
                         "reference": base.mean(), **tested(base - error, block, boot)})
            errors[mode] = error
        rows.append({"question": 2, "claim": f"{h}-day total, own model per horizon, against the page", "unit": "bags per period", "option": errors["scheduled"].mean(),
                     "reference": errors["current"].mean(), **tested(errors["current"] - errors["scheduled"], block, boot)})
    return rows


def stored():
    """Rows of questions 1, 4 and 5 from the tables of the other tools."""
    pairs, gain, group = (pd.read_csv(OUT / f) for f in ("comparisons.csv", "refit_gain.csv", "refit_groups.csv"))
    pairs = pairs[pairs["year"] == "pooled"].set_index(["option", "against", "model"])
    gain = gain.set_index(["way", "model"])
    picked = [(1, f"learn from everything, against the last {w} days", pairs.loc["full", f"window_{w}", "mean of 2"]) for w in (90, 180, 365)]
    picked += [(5, "retrain every 90 days, against no update", pairs.loc["full", "fixed", "mean of 2"])]
    tuned = next(o for o in pairs.index.get_level_values(0) if o.startswith("finetune"))
    picked += [(5, f"LightGBM fine-tuned, against {name}", pairs.loc[tuned, other, "lightgbm"]) for other, name in (("full", "retrained"), ("fixed", "no update"))]
    picked += [(4, "refit gain, learning demand itself", gain.loc["direct", "mean of 7"]), (4, "refit gain, learning the distance to the 90-day level", gain.loc["level", "mean of 7"]),
               (4, "difference between those two gains", gain.loc["direct minus level", "mean of 7"]), (4, "refit gain from the weekday coefficients alone", group.set_index("group").loc["weekday"])]
    return [{"question": q, "claim": c, "unit": "pinball, bags", "n": 729, "estimate": r["gain"], "low": r["gain_low"], "high": r["gain_high"],
             "low_block7": r["gain_low_block7"], "high_block7": r["gain_high_block7"], "low_block28": r["gain_low_block28"], "high_block28": r["gain_high_block28"], "block": 14, "p": r["p"]} for q, c, r in picked]


def training(frame, gaps, s):
    """Labels of every fit of the year, and the time of one fit of LightGBM on the last of them, one thread, median of nine."""
    origins = pd.date_range(s["start"], s["end"], freq=f"{s['cadence_days']}D")
    observed = frame[~frame.index.isin(gaps)]
    rows = [{"fit_as_of": o.date(), "first_label": observed.index[0].date(), "last_label": observed.index[observed.index < o][-1].date(), "labels": int((observed.index < o).sum())} for o in origins]
    pd.DataFrame(rows).to_csv(OUT / "training_rows.csv", index=False)
    spec, took = s["specs"]["lightgbm"], {"retrain": [], "finetune": []}
    old, whole, new = observed[observed.index < origins[-2]], observed[observed.index < origins[-1]], observed.loc[origins[-2]:origins[-1] - DAY]
    for _ in range(9):
        began = time.perf_counter()
        make_model(spec).fit(whole)
        took["retrain"].append(time.perf_counter() - began)
        model = make_model(spec).fit(old)
        began = time.perf_counter()
        for member in model.inner.members:
            again = LGBMRegressor(**{**member.model.get_params(), "n_estimators": 10})
            again.fit(new[member.columns], new["y"] - new[model.anchor], init_model=member.model)
        took["finetune"].append(time.perf_counter() - began)
    pd.DataFrame([{"way": w, "labels": len(whole if w == "retrain" else new), "median_seconds": np.median(v)} for w, v in took.items()]).to_csv(OUT / "timing.csv", index=False, float_format="%.4f")


def detector(years):
    """Put a known change into the last 28 days of every weekly check and see what is named."""
    rows = []
    for year, (frame, gaps, s) in years.items():
        start = pd.Timestamp(s["start"])
        model = make_model(s["specs"][t.QR]).fit(frame[(frame.index < start) & ~frame.index.isin(gaps)])
        columns, y = model.required_columns, frame["y"]
        weather = frame[[c for c in frame if c.startswith("exog_")]]
        holidays = t.read(s["holidays_file"])["holidays"]
        raw = weather.rename(columns=lambda c: c.removeprefix("exog_")).shift(-1)
        for day in pd.date_range(start + 28 * DAY, s["end"], freq="7D"):
            days = pd.date_range(day - 28 * DAY, day - DAY)
            reference = frame[columns].reindex(days - fd.YEAR)
            if reference.isna().any(axis=None):
                continue
            shifted = y.copy()
            shifted.loc[days[0] - DAY:] *= 1.3
            demand = build_features(shifted, raw.reindex(shifted.index).ffill(), {**s["features"], "holidays": holidays})
            hot = frame[columns].loc[days].copy()
            hot["exog_min_temp"] += 8
            for case, current in (("no change added", frame[columns].loc[days]), ("demand +30%", demand[columns].reindex(days)), ("lowest temperature +8 degrees", hot)):
                found = {r["feature"]: r for r in fd.rank(reference, current, model.predict)}
                changed = {f for f, r in found.items() if r["ks"] >= fd.KS_LIMIT}
                both = {f for f in changed if found[f]["impact"] >= fd.IMPACT}
                rows.append({"year": year, "check": day.date(), "case": case, "demand_moved": any(f.startswith(("dev_", "level_")) for f in changed),
                             "demand_moved_and_matters": any(f.startswith(("dev_", "level_")) for f in both), "level_matters": "level_90" in both,
                             "temperature_moved": "exog_min_temp" in changed, "temperature_moved_and_matters": "exog_min_temp" in both,
                             "demand_impact": max(found[f]["impact"] for f in found if f.startswith(("dev_", "level_"))), "temperature_impact": found["exog_min_temp"]["impact"]})
    return pd.DataFrame(rows)


def funnel(folder):
    """How many weekly checks pass each condition of the detector, from the stored replay."""
    rows = []
    for year in (2018, 2019):
        nights = json.loads((folder / f"nights-{year}.json").read_text())["untouched_trial"]
        checks = [n["check"] for n in nights.values() if n.get("check")]
        steps = {"checks": len(checks), "a feature moved": sum(bool(c["changed"]) for c in checks), "and matters to the forecast": sum(bool(c["eligible"]) for c in checks),
                 "two weeks running": sum(bool(c["persistent"]) for c in checks),
                 "and the score got 10% worse": sum(bool(c["persistent"]) and c["pinball"] is not None and c["pinball"] > c["loss_limit"] for c in checks),
                 "trial opened": sum(c["reason"] == "trigger" for c in checks)}
        rows += [{"year": year, "step": k, "checks": v} for k, v in steps.items()]
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--drift", type=Path, help="folder with nights-2018.json and nights-2019.json of run_feature_drift.py")
    a = ap.parse_args()
    identity = t.read(t.OUT / "T5/result.yaml")
    if t.study.file_hash(a.csv) != identity["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    plan, cfg, rules = map(t.read, (t.nightly.CONFIG, t.study.CONFIG, t.nightly.THRESHOLDS))
    boot, years = rules["bootstrap"], {}
    for year in plan["years"]:
        s = t.nightly.resolve(year, plan, cfg, rules, identity)
        s["source"]["path"] = str(a.csv)
        years[year] = (*t.nightly.make_frame(s), s)
    training(*years[2019])
    found = detector(years)
    found.to_csv(OUT / "detector.csv", index=False, float_format="%.4f")
    if a.drift:
        funnel(a.drift).to_csv(OUT / "funnel.csv", index=False)
    frame, gaps, _ = years[2019]
    evidence = horizons(years[2019][0]["y"].mask(frame.index.isin(gaps)), boot)
    outcomes = [o for y in (2018, 2019) for o in json.loads((OUT.parent / f"summary-{y}.json").read_text())["metrics"]["scheduled_trial"]["outcomes"].values()]
    wins = sum(o["status"] == "review" for o in outcomes)
    exact = binomtest(wins, len(outcomes)).proportion_ci()
    evidence.append({"question": 3, "claim": "trials opened by drift that the new copy won", "unit": "share", "n": len(outcomes), "estimate": wins / len(outcomes), "low": exact.low, "high": exact.high})
    evidence = pd.DataFrame(evidence + stored()).sort_values("question", kind="stable")
    evidence["p_holm"] = np.nan
    known = evidence["p"].notna()
    evidence.loc[known, "p_holm"] = statistics.adjust(evidence.loc[known, "p"])[0]
    evidence.to_csv(OUT / "evidence.csv", index=False, float_format="%.6f")
    print(evidence.drop(columns=["unit"]).to_string())
    print(found.groupby("case").mean(numeric_only=True).drop(columns="year").round(3).T.to_string(), found.groupby("case").size().to_dict())
    if a.drift:
        print(pd.read_csv(OUT / "funnel.csv").pivot(index="step", columns="year", values="checks"))


if __name__ == "__main__":
    main()
