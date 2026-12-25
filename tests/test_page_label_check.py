"""tools/page_label_check.py: the page's own conclusions, day by day, against what then happened."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import page_label_check as check

from bloodcast import reliability as rel

BOOT = {"block_days": 14, "draws": 200, "seed": 42, "confidence_percent": 95}
RULES = rel.Rules(window_days=28, alert_level=7, plain_average_days=7, comparison_days=365, bootstrap=BOOT)


def year(demand):
    n = len(demand)
    y = np.asarray(demand, dtype=float)
    return pd.DataFrame({"policy": "B", "date": pd.date_range("2018-01-01", periods=n), "raw_lower": 40.0, "raw_median": 50.0, "raw_upper": 60.0,
                         "served_lower": 40.0, "served_median": 50.0, "served_upper": 60.0, "y_true": y, "above": y > 60})


def test_a_day_is_marked_only_from_what_was_known_before_it():
    told = check.conclusions(year([50] * 30 + [90] * 7 + [50] * 40), RULES)
    said = told["conclusion"].tolist()
    assert said[0] == rel.NONE and set(said[1:37]) == {rel.USABLE}  # the seventh high day itself comes too late for its own morning
    assert said[37] == rel.CHECK and said[37 + 21] == rel.CHECK and said[37 + 22] == rel.USABLE
    assert told["reasons"].iloc[37] == rel.OFTEN_ABOVE


def test_the_table_counts_every_day_once_and_compares_the_marked_days():
    made = check.table(year([50] * 30 + [90] * 14 + [50] * 40), RULES).set_index("conclusion")
    assert made["days"].sum() == 84 and made.loc[rel.CHECK, "episodes"] == 1
    told = check.conclusions(year([50] * 30 + [90] * 14 + [50] * 40), RULES)
    by = told.groupby("conclusion")["error"].mean()
    assert made.loc[rel.CHECK, "error_more"] == pytest.approx(by[rel.CHECK] - by[rel.USABLE])
    assert made.loc[rel.CHECK, "error_more_low"] <= made.loc[rel.CHECK, "error_more_high"]


def test_a_year_without_marked_days_has_no_difference():
    made = check.table(year([50] * 60), RULES)
    assert made.set_index("conclusion").loc[rel.CHECK, "days"] == 0 and "error_more" not in made
