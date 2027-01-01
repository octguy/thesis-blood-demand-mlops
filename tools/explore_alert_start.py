"""Exploratory, written after the results were seen: does the gain of comparing the models every 28 days depend on the model one starts with?

    PYTHONPATH=src:tools python tools/explore_alert_start.py RUNS --out reports/thesis_study/best_when/alert_by_start.csv

RUNS is the folder of tools/run_best_when.py. One row per starting model and situation (or real series): the score of each alert, in percent
above the lowest of the three, and the changes of model in a year."""

import argparse
from pathlib import Path

import pandas as pd

WAYS = ["never", "7", "every 28 days"]


def table(d: pd.DataFrame, by: str) -> pd.DataFrame:
    d = d[(d["choice"] == "alert") & d["option"].isin(WAYS)]
    score = d.groupby([by, "model", "option"])["pinball"].mean().unstack()[WAYS]
    out = (score.div(score.min(axis=1), axis=0) - 1).mul(100).add_suffix(", % above lowest")
    out["every 28 days, % better than 7"] = 100 * (score["7"] / score["every 28 days"] - 1)
    return out.join(d.groupby([by, "model", "option"])["switches"].mean().unstack()[WAYS].add_suffix(", changes")).rename_axis([by, "start"]).reset_index().rename(columns={by: "where"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    made = pd.concat(pd.read_csv(f) for f in sorted(a.runs.glob("sim-??.csv")))
    real = pd.concat(pd.read_csv(f).assign(where=f.stem.removeprefix("real-")) for f in sorted(a.runs.glob("real-*.csv")))
    real["where"] += " " + real["period"].astype(str)
    both = pd.concat([table(made, "situation"), table(real, "where")])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    both.to_csv(a.out, index=False, float_format="%.4g")
