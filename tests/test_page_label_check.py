"""tools/page_label_check.py: the page's own conclusions, day by day, against what then happened."""

import json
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
    assert said[0] == rel.NONE and set(said[1:7]) == {rel.FEW} and set(said[7:37]) == {rel.CALM}  # the seventh high day itself comes too late for its own morning
    assert said[37] == rel.CHECK and said[37 + 21] == rel.CHECK and said[37 + 22] == rel.CALM
    assert told["reasons"].iloc[37] == rel.OFTEN_ABOVE


def test_the_table_counts_every_day_once_and_compares_the_marked_days():
    made = check.table(year([50] * 30 + [90] * 14 + [50] * 40), ["B"], RULES).set_index("conclusion")
    assert made["days"].sum() == 84 and made.loc[rel.CHECK, "episodes"] == 1
    told = check.conclusions(year([50] * 30 + [90] * 14 + [50] * 40), RULES)
    by = told.groupby("conclusion")["error"].mean()
    assert made.loc[rel.CHECK, "error_more"] == pytest.approx(by[rel.CHECK] - by[rel.CALM])
    assert made.loc[rel.CHECK, "error_more_low"] <= made.loc[rel.CHECK, "error_more_high"]


def test_a_year_without_marked_days_has_no_difference():
    made = check.table(year([50] * 60), ["B"], RULES)
    assert made.set_index("conclusion").loc[rel.CHECK, "days"] == 0 and "error_more" not in made


def test_a_day_without_a_number_keeps_its_label_and_leaves_the_interval_alone():
    days = year([50] * 30 + [90] * 14 + [50] * 40)
    days.loc[10, "y_true"] = np.nan
    made = check.table(days, ["B"], RULES).set_index("conclusion")
    assert made.loc[rel.CALM, "days"] == made.loc[rel.CALM, "scored_days"] + 1
    assert np.isfinite(made.loc[rel.CHECK, ["error_more", "error_more_low", "error_more_high"]].astype(float)).all()


def test_the_yardstick_has_no_page():
    days = year([50] * 40)
    assert set(check.table(pd.concat([days, days.assign(policy="average of 7 days plus past errors")]), ["B"], RULES)["policy"]) == {"B"}


def test_no_draw_with_both_kinds_gives_no_interval():
    told = pd.DataFrame({"conclusion": [rel.CALM] * 20 + [rel.CHECK], "error": [1.0] * 20 + [5.0]}, index=[*pd.date_range("2018-01-01", periods=20), pd.Timestamp("2018-03-01")])
    made = check.difference(told, "error", BOOT)
    assert made["error_more"] == 4 and ("error_more_low" not in made or np.isfinite(made["error_more_low"]))


def test_a_finished_study_gets_no_new_file(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["x", "--policy-study", str(tmp_path), "--rule", "old", "--output", str(tmp_path / "labels.csv")])
    with pytest.raises(SystemExit, match="outside the study"):
        check.main()


def a_store(tmp_path, policy=None):
    from bloodcast.ops.store import Store

    store = Store(tmp_path / "ops.db")
    for n, day in enumerate(pd.date_range("2018-01-01", periods=40).strftime("%Y-%m-%d")):
        store.insert("forecasts", dict(target_date=day, series="s", role="champion", model_version="1", lower=40.0, forecast=50.0, upper=60.0,
                                       served_lower=None, served_upper=None, created_for=day))
        store.insert("actuals", dict(date=day, series="s", y=50 if n < 20 else 58))
        open_alerts = [{"rule": rel.ERROR_ALERT, "level": "CRITICAL"}] if n >= 25 else [{"rule": "demand_drift", "level": "WARNING"}]
        store.insert("incident_history", dict(forecast_date=day, incidents=json.dumps(open_alerts)))
    store.set_state({"policy": policy or {}})
    store.close()
    return tmp_path / "ops.db"


def test_the_new_rule_reads_the_alert_stored_for_each_day_and_the_old_one_does_not(tmp_path, monkeypatch):
    out = tmp_path / "labels.csv"
    monkeypatch.setattr(sys, "argv", ["x", "--store", str(a_store(tmp_path, {"upper_misses": 6})), "--rule", "old,level,new", "--output", str(out)])
    check.main()
    made = pd.read_csv(out).set_index(["rule", "conclusion"])
    assert made.loc[("old", rel.CHECK), "days"] == made.loc[("level", rel.CHECK), "days"] == 0 and made.loc[("new", rel.CHECK), "days"] == 15
    assert made.loc[("new", rel.CHECK), "reasons"] == rel.HIGH_ERROR and made.loc[("new", rel.CHECK), "mean_error"] == 8


def test_a_store_without_a_level_of_its_own_has_only_the_old_rule(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["x", "--store", str(a_store(tmp_path)), "--output", str(tmp_path / "labels.csv")])
    with pytest.raises(SystemExit, match="no level"):
        check.main()


def test_a_study_cannot_be_asked_for_the_new_rule(tmp_path, monkeypatch):
    study = tmp_path / "study"
    study.mkdir()
    monkeypatch.setattr(sys, "argv", ["x", "--policy-study", str(study), "--output", str(tmp_path / "labels.csv")])
    with pytest.raises(SystemExit, match="stores no alert"):
        check.main()
