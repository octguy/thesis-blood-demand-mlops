"""What does each level of automation add? The main comparisons of docs/dac-ta-vong-doi.md, part 3, from the histories of tools/run_levels.py.

    PYTHONPATH=src:tools python tools/compare_levels.py platelets HOME CSV --out DIR
    PYTHONPATH=src:tools python tools/compare_levels.py changed HOME DAILY.csv --out DIR
    PYTHONPATH=src:tools python tools/compare_levels.py private HOME configs/hospital_NAME.yaml --out DIR

HOME holds one folder per run, `2018-S1` ... `2019-C`, or `cta_bus-S1` ... `gb_power-C`. DAILY.csv is the daily table that
tools/run_changed_pattern_study.py writes: the manual schedules and the simple average come from there, as they were defined before.
The score is the pinball loss of the interval that people saw, per day of the period, on the periods that every level has. Positive: the
first named is better. Intervals are a circular block bootstrap (10,000 draws, seed 42) that never joins two runs; p-values are Holm over
the main comparisons of one table. `clear` needs both an interval without 0 and p below 0.05. Not clear never means equal.
"""

from __future__ import annotations

import argparse
import contextlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from bloodcast.evaluate import pinball_daily
from bloodcast.ops.store import Store

Q, DAY, DRAWS, SEED = [0.1, 0.5, 0.9], pd.Timedelta(days=1), 10_000, 42
LEVELS, DAYS = ("S1", "S2", "B", "C"), (1, 7, 30)
BLOCKS = {1: 14, 7: 28, 30: 60}  # at least twice the length of the period: periods that overlap are alike
STEPS = (("S2", "S1"), ("B", "S2"), ("C", "B"), ("C", "S1"))
SCORES = ["pinball", "abs_error", "inside", "above", "width"]


def read(folder: Path) -> dict:
    """What one run issued and did. `raw`: what the model said before the interval was adjusted."""
    path = next(p for p in folder.glob("*.db") if p.name != "m.db")
    store = Store(path, readonly=True)
    with contextlib.closing(store.conn):
        rows = pd.DataFrame(store.query("SELECT target_date, model_version, lower, forecast, upper, served_lower, served_upper FROM forecasts WHERE role = 'champion' ORDER BY target_date"))
        plans = {pd.Timestamp(r["forecast_date"]): json.loads(r["outlook"])["periods"] for r in store.query("SELECT forecast_date, outlook FROM night_details WHERE outlook IS NOT NULL")}
        events = [{**json.loads(r["details"]), "date": r["date"], "event": r["event"], "version": r["model_version"]} for r in store.query("SELECT * FROM model_events ORDER BY rowid")]
        state = store.get_state()
        nights = {pd.Timestamp(r["forecast_date"]): [a["rule"] for a in json.loads(r["incidents"])] for r in store.query("SELECT forecast_date, incidents FROM incident_history ORDER BY forecast_date")}
        alerts = store.query("SELECT date, rule FROM alerts ORDER BY rowid")
    f = f0 = rows.set_index(pd.DatetimeIndex(rows["target_date"]))
    f = pd.DataFrame({"low": f["served_lower"].fillna(f["lower"]), "middle": f["forecast"], "high": f["served_upper"].fillna(f["upper"])}).astype(float)
    shown = {1: f} | {d: pd.DataFrame({t: [p[str(d)].get(k, np.nan) for k in ("lower", "total", "upper")] for t, p in plans.items()}, index=["low", "middle", "high"]).T.astype(float) / d for d in DAYS[1:]}
    raw = pd.DataFrame({"low": f0["lower"], "middle": f0["forecast"], "high": f0["upper"]}).astype(float)
    return {"shown": shown, "raw": raw, "nights": nights, "versions": f0["model_version"].astype(str), "alerts": alerts, "events": events, "state": state, "failed": sum(bool(p[str(d)].get("failed")) for p in plans.values() for d in DAYS[1:])}


def mean_of(y: pd.Series, days: int) -> pd.Series:
    """The real demand per day of the period that begins on each day. Empty if one of its days has no number or lies after the end."""
    return y.rolling(days).sum().shift(1 - days) / days


def scored(real: pd.Series, shown: pd.DataFrame) -> pd.DataFrame:
    f = shown.dropna()
    y = real.reindex(f.index).dropna()
    f = f.loc[y.index]
    return pd.DataFrame({"pinball": np.asarray(pinball_daily(y, f.set_axis(Q, axis=1), Q)), "abs_error": (f["middle"] - y).abs(), "inside": ((f["low"] <= y) & (y <= f["high"])).astype(float),
                         "above": (y > f["high"]).astype(float), "width": f["high"] - f["low"]}, index=y.index)


def same_weekdays(y: pd.Series, days: int, weeks: int, past: int = 365) -> pd.DataFrame:
    """No model: each day of the period is the mean of the same weekdays of the last `weeks` weeks, with an interval from its own known errors."""
    by_weekday = pd.concat([y.shift(7 * k) for k in range(weeks)], axis=1)  # on day d: the values of d, d - 7, ...
    mean = by_weekday.mean(axis=1).where(by_weekday.count(axis=1) >= weeks // 2)
    # On the evening before T the latest same weekday of T + i is T + i - 7 * ceil((i + 1) / 7).
    middle = sum(mean.shift(7 * (i // 7 + 1) - i) for i in range(days)) / days
    errors = (mean_of(y, days) - middle).shift(days)  # known once the period is over
    known = errors.rolling(past, min_periods=28)
    return pd.DataFrame({"low": middle + known.quantile(0.1), "middle": middle, "high": middle + known.quantile(0.9)}).assign(low=lambda t: t[["low", "middle"]].min(axis=1), high=lambda t: t[["high", "middle"]].max(axis=1))


def means(parts: list[np.ndarray], block: int, seed: int = SEED) -> np.ndarray:
    """Bootstrap means over runs that stay apart: blocks are drawn inside each run, around its end."""
    rng, total = np.random.default_rng(seed), np.zeros(DRAWS)
    for v in parts:
        n = len(v)
        starts = rng.integers(0, n, (DRAWS, -(-n // block)))
        cum = np.concatenate([[0.0], np.cumsum(np.concatenate([v, v[:block]]))])
        sizes = np.full(starts.shape[1], block)
        sizes[-1] = n - block * (starts.shape[1] - 1)
        total += (cum[starts + sizes] - cum[starts]).sum(1)
    return total / sum(map(len, parts))


def compare(parts: list[pd.Series], block: int, check: int | None = None) -> dict:
    """`parts`: the gain per period, one series per run."""
    values = [p.to_numpy(dtype=float) for p in parts]
    gain = float(np.concatenate(values).mean())
    drawn = means(values, block)
    out = {"periods": sum(map(len, values)), "gain": gain, "low": np.quantile(drawn, 0.025), "high": np.quantile(drawn, 0.975), "block": block,
           "p": float((1 + (np.abs(drawn - gain) >= abs(gain) - 1e-15).sum()) / (DRAWS + 1))}
    if check:
        wide = means(values, check)
        out |= {f"low_{check}": np.quantile(wide, 0.025), f"high_{check}": np.quantile(wide, 0.975)}
    return out


def holm(table: pd.DataFrame) -> pd.DataFrame:
    order = table["p"].sort_values()
    table["p_holm"] = (order * np.arange(len(order), 0, -1)).clip(upper=1).cummax()
    outside = [(table[c] > 0) == (table[c.replace("low", "high")] > 0) for c in table if c.startswith("low")]
    zero = [(table[c] != 0) for c in table if c.startswith("low")]
    table["clear"] = np.logical_and.reduce([*outside, *zero]) & (table["p_holm"] < 0.05)
    return table


def closer(runs: list[tuple[pd.Series, pd.Series]], block: int, target: float = 0.8) -> dict:
    """How much nearer the coverage of the first is to the target than that of the second, as the mean over the runs. The same days are drawn for both. Described, not corrected for other comparisons."""
    gaps, drawn = [], np.zeros(DRAWS)
    for k, (new, old) in enumerate(runs):
        gaps.append(abs(old.mean() - target) - abs(new.mean() - target))
        a, b = (means([x.to_numpy(dtype=float)], block, SEED + k) for x in (new, old))
        drawn += (np.abs(b - target) - np.abs(a - target)) / len(runs)
    return {"closer_by": float(np.mean(gaps)), "low": np.quantile(drawn, 0.025), "high": np.quantile(drawn, 0.975), "in_every_run": min(gaps) > 0}


def activity(name: str, h: dict) -> list[dict]:
    """How often each signal and each step came, per horizon."""
    rows, day = [], Counter()
    for e in h["events"]:
        what = {"train": None if e.get("reason") == "initial" else f"update used ({'calendar' if e.get('reason') == 'calendar' else 'signal'})" if e.get("role") == "champion" else None,
                "update_refused": f"update refused ({'calendar' if e.get('reason') == 'calendar' else 'signal'})", "comparison": f"comparison ({e.get('opened_by')})", "promote": "replaced" if "challenger_pinball" in e else None,
                "reject": "kept after a trial", "value_confirmed": "asked a person", "life_cycle_failed": "FAILED", "shadow_abort": "trial stopped"}.get(e["event"])
        day.update([what] if what else [])
        if e["event"] in ("signal", "comparison") and (e["event"] == "signal" or e["opened_by"] == "cannot_judge"):
            day.update(f"acted on {s}" for s in e["signals"])
    rows += [{"run": name, "days": 1, "what": k, "times": v} for k, v in sorted(day.items())]
    for lane in (h["state"].get("horizons_in_use") or {}).values():
        seen = Counter({"updated": f"update used ({'calendar' if d.get('reason') == 'calendar' else 'signal'})", "update_refused": f"update refused ({'calendar' if d.get('reason') == 'calendar' else 'signal'})",
                        "comparison": f"comparison ({d.get('opened_by')})", "promote": "replaced", "reject": "kept after a trial", "life_cycle_failed": "FAILED", "trial_failed": "trial stopped"}[d["event"]] for d in lane["decisions"])
        rows += [{"run": name, "days": lane["days"], "what": k, "times": v} for k, v in sorted(seen.items())]
    if h["failed"]:
        rows.append({"run": name, "days": 0, "what": "FAILED", "times": h["failed"]})
    return rows


CHANGED = {"cta_bus": "2020-03-16", "cta_rail": "2020-03-16", "gb_power": "2020-03-23"}  # the Monday of the week of the order to stay at home
ACTS = ("signal", "comparison", "update_refused")


def adaptation(name: str, level: str, h: dict, y: pd.Series, since: str) -> dict:
    """Days from a change whose date is known from outside to what the system did about it. Part 3.4 of the specification."""
    begins = pd.Timestamp(since)
    after = lambda days: next(((d - begins).days for d in sorted(days) if d >= begins), None)  # noqa: E731
    used = [pd.Timestamp(e["date"]) for e in h["events"] if (e["event"] == "train" and e.get("role") == "champion") or (e["event"] == "promote" and "challenger_pinball" in e)]
    acted = [pd.Timestamp(e["date"]) for e in h["events"] if e["event"] in ACTS or (e["event"] == "train" and e.get("reason") != "initial")]
    usual = y.shift(1).rolling(90, min_periods=28).mean()
    error = (scored(y, h["raw"])["pinball"] / usual).dropna().rolling(28).mean()
    over = error.loc[begins:] > h["state"]["error_limit"]
    high = over.index[over.to_numpy()]
    calm = error.loc[high[0]:].index[~over.loc[high[0]:].to_numpy()] if len(high) else []
    return {"series": name, "level": level, "change": since, "first alert": after([d for d, rules in h["nights"].items() if rules]), "first action": after(acted),
            # Added after the scores were seen: an update by the calendar fell on the sixth day by chance.
            "first action by a signal": after([pd.Timestamp(e["date"]) for e in h["events"] if e["event"] in ("signal", "comparison")]),
            "model replaced": after([pd.Timestamp(e["date"]) for e in h["events"] if e["event"] == "promote" and "challenger_pinball" in e]), "new version in use": after(used),
            "error high": after(high), "error no longer high": after(calm), "highest error against the limit": float(error.loc[begins:begins + 365 * DAY].max() / h["state"]["error_limit"])}


def first_weeks(name: str, made: dict[str, pd.DataFrame], since: str) -> list[dict]:
    """Added after the scores were seen: how each way did right after the change, and when its loss over seven days was first as low as its own mean of 2018 and 2019."""
    begins, rows = pd.Timestamp(since), []
    for way, t in made.items():
        week = t["pinball"].rolling(7).mean().loc[begins + 6 * DAY:]
        calm = week.index[week <= t["pinball"].loc["2018":"2019"].mean()]
        rows.append({"series": name, "way": way, "coverage until 30 April 2020": t["inside"].loc[begins:"2020-04-30"].mean() if "inside" in t else np.nan, "days until as good as before": (calm[0] - begins).days if len(calm) else None})
    return rows


def workload(name: str, h: dict) -> dict:
    """What a run left for people to do or to look at, per year of 365 nights."""
    n, seen = len(h["nights"]), Counter(e["event"] for e in h["events"])
    year, new = 365 / n, Counter(a["rule"] for a in h["alerts"])
    changed = sum((e["event"] == "train" and e.get("role") == "champion") or (e["event"] == "promote" and "challenger_pinball" in e) for e in h["events"])
    return {"run": name, "nights": n, "asked": seen["value_confirmed"] * year, "nights with an open alert": sum(bool(r) for r in h["nights"].values()) / n, "models changed by itself": changed * year,
            **{f"new alert {r}": new[r] * year for r in ("upper_misses", "lower_misses", "error_too_high", "coverage_too_low", "demand_drift")}}


def first_models(name: str, h: dict) -> list[dict]:
    return [{"run": name, "forecast": k, "model": m["model"], "first_day": m.get("first_day"), "last_day": m.get("last_day")} for k, m in h["state"]["starting_models"].items()]


def described(rows: list, name: str, way: str, days: int, table: pd.DataFrame, scale: float = 1.0) -> None:
    said = table[SCORES].mean()
    said[["pinball", "abs_error", "width"]] *= scale
    rows.append({"part": name, "way": way, "days": days, "periods": len(table), **said.to_dict()})


def product(folders: dict[str, dict[str, Path]], y: pd.Series, spans: dict[str, tuple[str, str]]) -> dict[str, pd.DataFrame]:
    """The 14 main comparisons of one product: four steps for each horizon, and the own model against the same weekdays for 7 and 30 days.
    `folders`: name of a run -> level -> its folder. `spans`: name of a run -> its first and last day."""
    runs = {(year, level): read(path) for year, at in folders.items() for level, path in at.items()}
    gains, scores, acts, starts, yearly, inside, work = {}, [], [], [], [], [], []
    for year, (first, last) in spans.items():
        real = y.loc[:last]  # a period that ends after the run is not over
        for days in DAYS:
            target = mean_of(real, days)
            made = {level: scored(target, runs[year, level]["shown"][days]) for level in LEVELS}
            if days > 1:
                made["same weekdays"] = scored(target, same_weekdays(real, days, 8).loc[first:])
            common = sorted(set.intersection(*(set(t.index) for t in made.values())))
            for way, t in made.items():
                described(scores, str(year), way, days, t.loc[common])
            if days == 1:
                inside.append((made["S2"].loc[common, "inside"], made["S1"].loc[common, "inside"]))
            for new, old in (*STEPS, *((("S2", "same weekdays"),) if days > 1 else ())):
                gain = made[old].loc[common, "pinball"] - made[new].loc[common, "pinball"]
                gains.setdefault((days, new, old), []).append(gain)
                yearly.append({"days": days, "new": new, "old": old, "year": year, **compare([gain], BLOCKS[days])})
        for level in LEVELS:
            acts += activity(f"{year}-{level}", runs[year, level])
            work.append(workload(f"{year}-{level}", runs[year, level]))
            starts += first_models(f"{year}-{level}", runs[year, level])
    main = holm(pd.DataFrame([{"days": d, "new": new, "old": old, **compare(parts, BLOCKS[d])} for (d, new, old), parts in gains.items()]))
    assert len(main) == 14
    return {"levels_main": main, "levels_coverage": pd.DataFrame([{"run": k, **closer([pair], BLOCKS[1])} for k, pair in zip(spans, inside)] + [{"run": "mean", **closer(inside, BLOCKS[1])}]), "levels_by_year": pd.DataFrame(yearly), "levels_scores": pd.DataFrame(scores), "levels_activity": pd.DataFrame(acts), "levels_workload": pd.DataFrame(work), "levels_first_models": pd.DataFrame(starts)}


def changed(home: Path, daily: Path) -> dict[str, pd.DataFrame]:
    """The 12 main comparisons on demand that changed: level C against four others on three series, tomorrow only. The rest is described."""
    old = pd.read_csv(daily, parse_dates=["date"]).set_index(["series", "way", "date"])["pinball"]
    ways = {"M-year, adjusted": "chosen every year", "quarterly choice, adjusted": "chosen every quarter", "4 same weekdays": "4 same weekdays"}
    main, scores, acts, starts, work, speed, months, weeks, by_week, parts = [], [], [], [], [], [], [], [], [], {"2018-2022": slice("2018", "2022"), "2018-2019": slice("2018", "2019"), "2020-2022": slice("2020", "2022"), **{str(k): slice(str(k), str(k)) for k in range(2018, 2023)}}
    for name in ("cta_bus", "cta_rail", "gb_power"):
        y = pd.read_csv(home / "data" / f"{name}.csv", index_col="date", parse_dates=True)["total"]
        scale, runs = 100 / 65.33, {level: read(home / f"{name}-{level}") for level in LEVELS}
        for days in DAYS:
            target = mean_of(y, days)
            made = {level: scored(target, runs[level]["shown"][days]) for level in LEVELS}
            if days > 1:
                made["4 same weekdays"] = scored(target, same_weekdays(y, days, 4).loc["2018":])
            common = sorted(set.intersection(*(set(t.index) for t in made.values())))
            for part, span in parts.items():
                for way, t in made.items():
                    described(scores, f"{name} {part}", way, days, t.loc[common].loc[span], scale)
            if days == 1:
                assert len(common) == 1826
                for way, said in ways.items():
                    made[said] = pd.DataFrame({"pinball": old[name, way]})
                by_week.append(pd.DataFrame({way: t["pinball"] * scale for way, t in made.items()}).loc["2020-01-06":"2020-12-27"].groupby(pd.Grouper(freq="W")).mean().assign(demand=y.loc["2020-01-06":"2020-12-27"].groupby(pd.Grouper(freq="W")).mean() * scale)
                               .rename_axis("week_until").reset_index().assign(series=name))
                weeks += first_weeks(name, made, CHANGED[name])
                months.append(pd.DataFrame({way: t["pinball"] * scale for way, t in made.items()}).loc["2020":"2021"].groupby(pd.Grouper(freq="MS")).mean().rename_axis("month").reset_index().assign(series=name))
                again = (old[name, "S2"] - made["S2"]["pinball"]).abs().max()
                for other in ("B", *ways.values()):
                    gain = (made[other]["pinball"] - made["C"]["pinball"]).loc[common] * scale
                    main.append({"series": name, "new": "C", "old": other, **compare([gain], 28, 90), "gain_2018_2019": gain.loc["2018":"2019"].mean(), "gain_2020_2022": gain.loc["2020":"2022"].mean(), "S2_differs_by_at_most": again})
                for part, span in parts.items():
                    scores += [{"part": f"{name} {part}", "way": said, "days": 1, "periods": len(made[said].loc[span]), "pinball": made[said].loc[span, "pinball"].mean() * scale} for said in ways.values()]
        for level in LEVELS:
            acts += activity(f"{name}-{level}", runs[level])
            work.append(workload(f"{name}-{level}", runs[level]))
            speed += [adaptation(name, level, runs[level], y, CHANGED[name])] if level != "S1" else []
            starts += first_models(f"{name}-{level}", runs[level])
    main = holm(pd.DataFrame(main))
    assert len(main) == 12
    return {"changed_main": main, "changed_scores": pd.DataFrame(scores), "changed_activity": pd.DataFrame(acts), "changed_workload": pd.DataFrame(work), "changed_adaptation": pd.DataFrame(speed), "changed_months": pd.concat(months), "changed_first_weeks": pd.DataFrame(weeks), "changed_weeks_2020": pd.concat(by_week), "changed_first_models": pd.DataFrame(starts)}


def platelets(csv: Path) -> pd.Series:
    from bloodcast import sources

    y = sources.load({"name": "zenodo_platelet", "path": str(csv), "start_date": "2016-01-01"}).demand.query("series == 'platelet_total'").set_index("date")["y"]
    return y.asfreq("D")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("platelets", "changed", "private"))
    ap.add_argument("home", type=Path)
    ap.add_argument("file", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.what == "platelets":
        years = ("2018", "2019")
        found = product({k: {level: a.home / f"{k}-{level}" for level in LEVELS} for k in years}, platelets(a.file), {k: (f"{k}-01-01", f"{k}-12-31") for k in years})
    elif a.what == "private":
        from bloodcast import privacy, sources

        given = yaml.safe_load(a.file.read_text(encoding="utf-8"))
        privacy.check_output_dir(a.out, given["source"], str(a.file))
        table = sources.load(given["source"]).demand
        found = product({"all": {level: a.home / level for level in LEVELS}}, table[table["series"] == given["target_series"]].set_index("date")["y"].asfreq("D"), {"all": (str(given["start"]), str(given["end"]))})
    else:
        found = changed(a.home, a.file)
    a.out.mkdir(parents=True, exist_ok=True)
    for name, table in found.items():
        table.to_csv(a.out / f"{name}.csv", index=False, float_format="%.6f")
        print(name, "\n", table.round(4).to_string(max_rows=80), "\n")


if __name__ == "__main__":
    main()
