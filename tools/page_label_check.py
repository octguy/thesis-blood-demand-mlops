#!/usr/bin/env python3
"""Were the days the forecast page marked "Cần kiểm tra thêm" really worse? (docs/giao-thuc-do-tin-cay.md, part I, "Kiểm tra trên 2019")

    .venv/bin/python tools/page_label_check.py --store OPS.db --rule old,level,new --output NEW_FILE.csv
    .venv/bin/python tools/page_label_check.py --policy-study DIR --rule old --output NEW_FILE.csv

Rules: "old", the page until 26/12/2026: 7 of the last 28 days above the range, or a clearly worse year. "level": the same with the
system's own alert about days above the range (`upper_misses`, its level is in the policy of the store) in place of the 7.
"new", the page as it is: "level", and also while the system's alert about the error (`error_too_high`) was open.
Those alerts are stored in the operations store, night by night, so "level" and "new" need --store.
Reads the forecasts, demand and alerts of one store (a copy), or daily_scores.csv of one finished policy study, and asks the page itself (`bloodcast.reliability.assess`) what it would have
said every morning, from the first day of the study on, as after a new installation: days before the study are not known to it.
Writes one line per policy and conclusion: number of days and of separate episodes, mean error in bags, and the share of days with
demand above the range. For the marked days also the difference to the "Chưa có cảnh báo sai số" days with its interval: whole blocks of
days are drawn from the year (settings of the page); draws without a day of both kinds say nothing and are counted.
A day without a real number gets its label like every other morning, but no error: `scored_days` are the days the means are over.
It describes only. Rule "new" was written after the 2019 results were seen, so 2019 is no test of it.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(name, "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
import pandas as pd
import yaml

from bloodcast import reliability as rel
from bloodcast.evaluate import contiguous_block_indices


def conclusions(days: pd.DataFrame, rules: rel.Rules, alerts: dict | None = None) -> pd.DataFrame:
    """What the page said for each day, knowing only the days before it. alerts: the rules that were open for
    each day, of a system with its own level for days above the range; None: the page counts by its own settings."""
    rows = days.rename(columns={"y_true": "actual", "raw_median": "forecast", "raw_lower": "lower", "raw_upper": "upper"}).assign(target_date=days["date"])
    said = [rel.assess(rows.iloc[:i], rows.iloc[i].to_dict(), rules, alerts=(alerts or {}).get(rows.iloc[i]["date"], ()), system_counts=alerts is not None) for i in range(len(rows))]
    return pd.DataFrame({"conclusion": [s.conclusion for s in said], "reasons": ["; ".join(s.warnings) for s in said],
                         "error": (days["raw_median"] - days["y_true"]).abs().to_numpy(), "above": days["above"].where(days["y_true"].notna()).astype(float).to_numpy()}, index=pd.DatetimeIndex(days["date"]))


def difference(told: pd.DataFrame, column: str, boot: dict) -> dict:
    told = told[told[column].notna()]  # after the labels: the days left out stay gaps, which no block crosses
    marked, usable = told["conclusion"] == rel.CHECK, told["conclusion"] == rel.CALM
    if not marked.any() or not usable.any():
        return {}
    draws = contiguous_block_indices(told.index, boot["block_days"], boot["draws"], np.random.default_rng(boot["seed"]))
    x, m, u = told[column].to_numpy()[draws], marked.to_numpy()[draws], usable.to_numpy()[draws]
    both = m.any(axis=1) & u.any(axis=1)
    more = {f"{column}_more": told.loc[marked, column].mean() - told.loc[usable, column].mean(), "draws_without_both": int((~both).sum())}
    if not both.any():
        return more
    gaps = (x * m).sum(axis=1)[both] / m.sum(axis=1)[both] - (x * u).sum(axis=1)[both] / u.sum(axis=1)[both]
    outside = (100 - boot["confidence_percent"]) / 200
    low, high = np.quantile(gaps, [outside, 1 - outside])
    return more | {f"{column}_more_low": low, f"{column}_more_high": high}


def table(scores: pd.DataFrame, policies: list[str], rules: rel.Rules, alerts: dict | None = None) -> pd.DataFrame:
    """`policies`: those of the study; daily_scores.csv also has the yardstick, which no page shows."""
    found = []
    for policy in policies:
        told = conclusions(scores[scores["policy"] == policy].sort_values("date").reset_index(drop=True), rules, alerts)
        for said in (rel.CALM, rel.CHECK, rel.FEW, rel.NONE):
            mine = told["conclusion"] == said
            row = {"policy": policy, "conclusion": said, "days": int(mine.sum()), "scored_days": int((mine & told["error"].notna()).sum()), "episodes": int((mine & ~mine.shift(fill_value=False)).sum()),
                   "mean_error": told.loc[mine, "error"].mean(), "share_above": told.loc[mine, "above"].mean(),
                   "reasons": "; ".join(sorted({r for r in told.loc[mine, "reasons"] if r}))}
            found.append(row | (difference(told, "error", rules.bootstrap) if said == rel.CHECK else {}))
    return pd.DataFrame(found)


def from_store(path: Path) -> tuple[pd.DataFrame, dict]:
    """The forecasts people saw, the demand that came, and for each forecast day the alerts that were open when it was made."""
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        days = pd.read_sql("SELECT f.target_date AS date, f.forecast AS raw_median, f.lower AS raw_lower, f.upper AS raw_upper, f.served_lower, f.served_upper, a.y AS y_true "
                           "FROM forecasts f LEFT JOIN actuals a ON a.date = f.target_date AND a.series = f.series WHERE f.role = 'champion' ORDER BY f.target_date", db, parse_dates=["date"])
        nights = db.execute("SELECT forecast_date, incidents FROM incident_history").fetchall()
        policy = json.loads(dict(db.execute("SELECT key, value FROM state")).get("policy") or "{}")
    _, upper = rel.served_range(days.rename(columns={"raw_lower": "lower", "raw_upper": "upper"}))
    alerts = {pd.Timestamp(day): {item["rule"] for item in json.loads(open_alerts)} for day, open_alerts in nights} if rel.system_counts(policy) else {}
    return days.assign(policy="store", above=days["y_true"] > upper), alerts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--policy-study", type=Path)
    source.add_argument("--store", type=Path)
    ap.add_argument("--rule", default="new", help="old, level, new, or several with commas")
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    asked = a.rule.split(",")
    if not set(asked) <= {"old", "level", "new"}:
        raise SystemExit("--rule is old, level or new")
    if a.output.exists():
        raise SystemExit(f"{a.output} is already there")
    if a.policy_study and a.policy_study.resolve() in a.output.resolve().parents:
        raise SystemExit("The output must stand outside the study: a finished study takes no new file")
    if a.policy_study:
        if asked != ["old"]:
            raise SystemExit("A policy study stores no alerts: use --rule old, or --store")
        policies = list(yaml.safe_load((a.policy_study / "study.yaml").read_text(encoding="utf-8"))["values"]["policies"])
        scores, alerts = pd.read_csv(a.policy_study / "daily_scores.csv", parse_dates=["date"]), {}
    else:
        policies, (scores, alerts) = ["store"], from_store(a.store)
        if set(asked) - {"old"} and not alerts:
            raise SystemExit("This store has no level for days above the range: use --rule old")
    known = {"old": None, "level": {day: open_alerts & {rel.ABOVE_ALERT} for day, open_alerts in alerts.items()}, "new": alerts}
    rules = rel.load_rules(ROOT)
    made = pd.concat([table(scores, policies, rules, known[rule]).assign(rule=rule) for rule in asked], ignore_index=True)
    made.insert(0, "rule", made.pop("rule"))
    made.to_csv(a.output, index=False)
    print(made.to_string(index=False))


if __name__ == "__main__":
    main()
