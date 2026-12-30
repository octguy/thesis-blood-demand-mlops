"""Invented data only: the tools of the five answers find what was put in and nothing else."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))

import compare_refit_gain  # noqa: E402
import probe_refit_groups  # noqa: E402
import run_relation_drift as relation  # noqa: E402


@pytest.fixture
def frame():
    rng, index = np.random.default_rng(1), pd.date_range("2016-01-04", periods=500)
    names = ["dev_lag_1", "dev_lag_2", "dev_lag_3", "dev_roll_mean_7", "exog_max_temp", "exog_min_temp", "exog_rainy"]
    f = pd.DataFrame(rng.normal(size=(500, 7)), index=index, columns=names)
    return f.assign(y=100 + rng.normal(0, 5, 500), level_90=100.0)


def test_relation_check_names_the_weekday_and_only_then(frame):
    days = frame.index[:84]
    inputs, errors = relation.inputs_of(frame, days), np.random.default_rng(2).normal(size=84)
    assert min(relation.p_values(errors, inputs, np.random.default_rng(3)).values()) > relation.LIMIT
    p = relation.p_values(errors + 3 * (days.day_of_week >= 5), inputs, np.random.default_rng(3))
    assert p["weekday"] <= relation.LIMIT < min(p["recent demand"], p["weather"])


def test_checks_read_only_days_before_the_check(frame):
    for day, days, _ in relation.prepare(frame, frame.index):
        assert days[-1] == day - relation.DAY and len(days) == relation.WINDOW


def test_weekday_change_sees_a_new_profile_not_a_new_level(frame):
    later = frame.index >= "2017-01-02"
    raised = frame.assign(y=frame["y"] * np.where(later, 1.3, 1))
    assert compare_refit_gain.weekday_change(raised, [], "2017-01-02", frame.index[-1], draws=499)[1] > 0.05
    moved = frame.assign(y=frame["y"] * np.where(later & (frame.index.day_of_week >= 5), 0.7, 1))
    assert compare_refit_gain.weekday_change(moved, [], "2017-01-02", frame.index[-1], draws=499)[1] < 0.05


def test_every_input_belongs_to_one_group(frame):
    assert {probe_refit_groups.group_of(c) for c in [*frame.columns[:7], "weekday_Monday", "holiday"]} == set(probe_refit_groups.GROUPS)
