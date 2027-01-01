"""Does it help to choose how much history a model learns from? The exploratory comparisons of docs/dac-ta-vong-doi.md, 3.5 and 3.6.

    PYTHONPATH=src:tools python tools/compare_memories.py RUNS CSV --out DIR

RUNS holds the folders of tools/run_levels.py: `tieu-cau` and `thay-doi` (or `muc` and `doi`: the whole history), `nho365` (`--window 365`) and `nho-chon`
(`--memory both`: chosen again at every step; `--memory once`: the first choice is kept for good). What is missing is left out and named. Score, periods and bootstrap are those of tools/compare_levels.py.
Positive: the way named under `new` is better than the one under `old`. The signals of tomorrow also start updates of the two longer forecasts,
so a longer forecast can change although its own memory did not: read only the forecast for tomorrow as an effect of memory. These were thought of after the main scores were seen: no p-values, never `clear`.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from compare_levels import CHANGED, DAYS, adaptation, compare, first_weeks, mean_of, platelets, read, scored

ALL, SPANS = "whole history", {"2018-2019": slice("2018", "2019"), "2020-2022": slice("2020", "2022")}
WAYS = {"365 days": ("nho365", "w365"), "chosen once": ("nho-chon", "wonce"), "chosen at every step": ("nho-chon", "wboth")}


def choices(name: str, h: dict, fixed: str = "all") -> list[dict]:
    """Every version that came into use and what it learned from, for the three forecasts. A run with one fixed memory does not record it: `fixed`."""
    since = {}
    for day, version in h["versions"].items():
        since.setdefault(version, day)
    trained = [(since[str(e["version"])], e) for e in h["events"] if e["event"] == "train" and str(e["version"]) in since]
    rows = [{"run": name, "forecast": 1, "date": day.date(), "model": e["model"], "update": e.get("update"), "learns_from": e.get("learns_from", fixed), "reason": e["reason"]} for day, e in sorted(trained, key=lambda x: x[0])]
    for lane in h["state"]["horizons_in_use"].values():
        rows += [{"run": name, "forecast": lane["days"], **{k: e.get(k) for k in ("date", "model", "update", "reason")}, "learns_from": e.get("learns_from", fixed)} for e in lane["log"]]
    return rows


def with_and_without_signals(runs: Path, series: str, y: pd.Series) -> list[dict]:
    """Tomorrow: how much detecting and replacing (C) adds to updates by the calendar (B), with each fixed memory."""
    folders = {(level, way): home(runs, place) / f"{series}-{level}{end}" for level in "BC" for way, place, end in ((ALL, "doi", ""), ("365 days", "nho365", "-w365"))}
    if not all(map(done, folders.values())):
        return []
    loss = {k: scored(y, read(f)["shown"][1])["pinball"] * 100 / 65.33 for k, f in folders.items()}
    pairs = [(("C", ALL), ("B", ALL)), (("C", "365 days"), ("B", "365 days")), (("B", "365 days"), ("B", ALL)), (("B", "365 days"), ("C", ALL))]
    return [{"series": series, "part": part, "new": " ".join(new), "old": " ".join(old), "new_pinball": loss[new].loc[span].mean(), "old_pinball": loss[old].loc[span].mean(),
             **{k: v for k, v in compare([loss[old].loc[span] - loss[new].loc[span]], 28).items() if k != "p"}} for part, span in SPANS.items() for new, old in pairs]


def home(runs: Path, name: str) -> Path:
    """The folder of the main runs: the name used in experiments/README.md, or the short one."""
    return next((runs / n for n in {"doi": ("thay-doi", "doi"), "muc": ("tieu-cau", "muc")}.get(name, (name,)) if (runs / n).exists()), runs / name)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", type=Path)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    gains, scores, speed, chosen, missing, signals = [], [], [], [], [], []
    demand = {**{n: pd.read_csv(home(a.runs, "doi") / "data" / f"{n}.csv", index_col="date", parse_dates=True)["total"] for n in CHANGED}, "platelets": platelets(a.csv)}
    for series, y in demand.items():
        names, scale = [series] if series in CHANGED else ["2018", "2019"], 100 / 65.33 if series in CHANGED else 1.0
        made = {ALL: [read(home(a.runs, "doi" if series in CHANGED else "muc") / f"{n}-C") for n in names]}
        for way, (folder, suffix) in WAYS.items():
            folders = [a.runs / folder / f"{n}-C-{suffix}" for n in names]
            if all(map(done, folders)):
                made[way] = [read(f) for f in folders]
            else:
                missing.append(f"{series}: {way}")
        for way, runs in made.items():
            if way != ALL:
                chosen += [r | {"way": way} for n, h in zip(names, runs) for r in choices(n, h, "365" if way == "365 days" else "all")]
            if series in CHANGED:
                back = first_weeks(series, {way: scored(y, runs[0]["shown"][1])}, CHANGED[series])[0]
                speed.append({"way": way, **{k: v for k, v in adaptation(series, way, runs[0], y, CHANGED[series]).items() if k != "level"}, "days until as good as before": back["days until as good as before"]})
        if series in CHANGED:
            signals += with_and_without_signals(a.runs, series, y)
        for days in DAYS:
            # A platelet run is one year: a period that ends after it is not counted (docs/dac-ta-vong-doi.md, 3.1).
            targets = [mean_of(y if series in CHANGED else y.loc[n], days) for n in names]
            tables = {way: [scored(t, h["shown"][days])["pinball"] * scale for t, h in zip(targets, runs)] for way, runs in made.items()}
            common = [sorted(set.intersection(*(set(t[k].index) for t in tables.values()))) for k in range(len(names))]
            for part, span in (SPANS if series in CHANGED else {"2018 and 2019": slice(None)}).items():
                cut = {way: [t.loc[c].loc[span] for t, c in zip(parts, common)] for way, parts in tables.items()}
                for way, parts in cut.items():
                    scores.append({"series": series, "days": days, "part": part, "way": way, "periods": sum(map(len, parts)), "pinball": float(np.concatenate(parts).mean())})
                    for old in [w for w in (ALL, "chosen once") if w in cut and w != way and (w == ALL or way == "chosen at every step")]:
                        gains.append({"series": series, "days": days, "part": part, "new": way, "old": old, **{k: v for k, v in compare([o - n for o, n in zip(cut[old], parts)], {1: 28 if series in CHANGED else 14, 7: 28, 30: 60}[days]).items() if k != "p"}})
    a.out.mkdir(parents=True, exist_ok=True)
    for name, rows in {"scores": scores, "gains": gains, "adaptation": speed, "choices": chosen, "signals": signals}.items():
        pd.DataFrame(rows).to_csv(a.out / f"memory_{name}.csv", index=False)
    print("not finished:", "; ".join(missing) or "nothing")


def done(folder: Path) -> bool:
    """Has this run reached the last night of its configuration?"""
    import sqlite3

    import yaml

    if not (folder / "ops.yaml").exists() or not (files := [p for p in folder.glob("*.db") if p.name != "m.db"]):
        return False
    until = yaml.safe_load((folder / "ops.yaml").read_text(encoding="utf-8"))["simulation"]["end"]
    with sqlite3.connect(f"file:{files[0]}?mode=ro", uri=True) as conn:
        return conn.execute("SELECT MAX(target_date) FROM forecasts").fetchone()[0] == until


if __name__ == "__main__":
    main()
