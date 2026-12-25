#!/usr/bin/env python3
"""Were the days the forecast page marked "Cần kiểm tra thêm" really worse? (docs/giao-thuc-do-tin-cay.md, part I, "Kiểm tra trên 2019")

    .venv/bin/python tools/page_label_check.py --policy-study DIR --output NEW_FILE.csv

Reads daily_scores.csv of one finished policy study and asks the page itself (`bloodcast.reliability.assess`) what it would have
said every morning, from the first day of the study on, as after a new installation: days before the study are not known to it.
Writes one line per policy and conclusion: number of days and of separate episodes, mean error in bags, and the share of days with
demand above the range. For the marked days also the difference to the "Có thể tham khảo" days with its interval: whole blocks of
days are drawn from the year (settings of the page); draws without a day of both kinds say nothing and are counted.
A day without a real number gets its label like every other morning, but no error: `scored_days` are the days the means are over.
It describes only. Nothing is chosen from it, and the rule of the page does not change with it.
"""

from __future__ import annotations

import argparse
import os
import sys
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


def conclusions(days: pd.DataFrame, rules: rel.Rules) -> pd.DataFrame:
    """What the page said for each day, knowing only the days before it."""
    rows = days.rename(columns={"y_true": "actual", "raw_median": "forecast", "raw_lower": "lower", "raw_upper": "upper"}).assign(target_date=days["date"])
    said = [rel.assess(rows.iloc[:i], rows.iloc[i].to_dict(), rules) for i in range(len(rows))]
    return pd.DataFrame({"conclusion": [s.conclusion for s in said], "reasons": ["; ".join(s.warnings) for s in said],
                         "error": (days["raw_median"] - days["y_true"]).abs().to_numpy(), "above": days["above"].where(days["y_true"].notna()).astype(float).to_numpy()}, index=pd.DatetimeIndex(days["date"]))


def difference(told: pd.DataFrame, column: str, boot: dict) -> dict:
    told = told[told[column].notna()]  # after the labels: the days left out stay gaps, which no block crosses
    marked, usable = told["conclusion"] == rel.CHECK, told["conclusion"] == rel.USABLE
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


def table(scores: pd.DataFrame, policies: list[str], rules: rel.Rules) -> pd.DataFrame:
    """`policies`: those of the study; daily_scores.csv also has the yardstick, which no page shows."""
    found = []
    for policy in policies:
        told = conclusions(scores[scores["policy"] == policy].sort_values("date").reset_index(drop=True), rules)
        for said in (rel.USABLE, rel.CHECK, rel.NONE):
            mine = told["conclusion"] == said
            row = {"policy": policy, "conclusion": said, "days": int(mine.sum()), "scored_days": int((mine & told["error"].notna()).sum()), "episodes": int((mine & ~mine.shift(fill_value=False)).sum()),
                   "mean_error": told.loc[mine, "error"].mean(), "share_above": told.loc[mine, "above"].mean(),
                   "reasons": "; ".join(sorted({r for r in told.loc[mine, "reasons"] if r}))}
            found.append(row | (difference(told, "error", rules.bootstrap) if said == rel.CHECK else {}))
    return pd.DataFrame(found)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--policy-study", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if a.output.exists():
        raise SystemExit(f"{a.output} is already there")
    if a.policy_study.resolve() in a.output.resolve().parents:
        raise SystemExit("The output must stand outside the study: a sealed folder takes no new file")
    policies = list(yaml.safe_load((a.policy_study / "study.yaml").read_text(encoding="utf-8"))["values"]["policies"])
    made = table(pd.read_csv(a.policy_study / "daily_scores.csv", parse_dates=["date"]), policies, rel.load_rules(ROOT))
    made.to_csv(a.output, index=False)
    print(made.to_string(index=False))


if __name__ == "__main__":
    main()
