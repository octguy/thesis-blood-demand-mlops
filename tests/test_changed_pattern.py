"""tools/run_changed_pattern_study.py: nobody sees the future, and the numbers are the ones of the stored tables."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_changed_pattern_study as study  # noqa: E402

OUT = ROOT / "reports/thesis_study/exploratory/changed_pattern"


def test_the_holidays_are_the_official_ones():
    uk, us = study.uk_holidays(), study.us_holidays()
    assert [str(d.date()) for d in uk if d.year == 2022] == ["2022-01-01", "2022-01-03", "2022-04-15", "2022-04-18", "2022-05-02", "2022-06-02", "2022-06-03", "2022-08-29", "2022-09-19", "2022-12-25", "2022-12-26", "2022-12-27"]
    assert pd.Timestamp("2020-05-08") in uk and pd.Timestamp("2020-05-04") not in uk
    assert sum(d.year == 2019 for d in us) == 10 and {pd.Timestamp("2021-12-31"), pd.Timestamp("2022-06-20")} <= set(us)  # observed days


def test_simple_methods_and_the_reacting_person_use_only_the_past():
    days = pd.date_range("2016-01-01", "2022-12-31")
    rng = np.random.default_rng(1)
    y = pd.Series(60 + 10 * (days.day_of_week < 5) + rng.normal(0, 3, len(days)), days)
    y.loc["2020-03-20":] *= 0.4
    frame, spec = study.table(y, []), study.specs()["quantile_regression"]
    spec["model"]["columns"] = ["dev_lag_1", "dev_roll_mean_7", *(c for c in frame if c.startswith("weekday_"))]
    flat = pd.DataFrame({q: y.shift(7) + e for q, e in zip(study.Q, (-5, 0, 5))}).loc[study.START:]
    picks = {**dict.fromkeys(range(2018, 2023), "m"), "2017": pd.DataFrame({q: y.shift(7) for q in study.Q}).loc["2017"]}
    out, fits = study.react(frame, y, {"m": spec}, flat, picks)
    assert fits and fits[0] == "2020-04-14"  # the end of March, and two weeks to do it
    cut = pd.Timestamp("2020-06-01")
    later = y.copy()
    later.loc[cut:] = 5.0
    again, _ = study.react(study.table(later, []), later, {"m": spec}, flat, picks)
    pd.testing.assert_frame_equal(out.loc[:cut - study.DAY], again.loc[:cut - study.DAY])
    window = pd.date_range(study.START, study.END)
    for name, f in study.simple(y, window).items():
        pd.testing.assert_frame_equal(f.loc[:cut], study.simple(later, window)[name].loc[:cut])


def test_the_interval_of_a_known_mean():
    row = study.compare(pd.Series(np.random.default_rng(0).normal(1, 1, 700)))
    assert row["low_28"] < row["gain"] < row["high_28"] and row["low_28"] > 0.8 and row["p"] < 0.001
    assert study.compare(pd.Series(np.zeros(100) + 2.0))["low_90"] == pytest.approx(2)


def test_the_stored_verdicts_follow_from_the_stored_numbers():
    tests, scores = pd.read_csv(OUT / "tests.csv"), pd.read_csv(OUT / "scores.csv")
    main = tests[tests["main"]].sort_values("p")
    assert len(main) == 9 and set(main["against"]) == set(study.MANUAL)
    np.testing.assert_allclose(main["p_holm"], (main["p"] * np.arange(9, 0, -1)).clip(upper=1).cummax(), atol=2e-6)
    assert (main["clear"] == ((main[["low_28", "low_14", "low_90"]] > 0).all(axis=1) & (main["p_holm"] < 0.05))).all()
    whole = scores[scores["year"] == "2018-2022"].set_index(["series", "way"])["pinball"]
    np.testing.assert_allclose(tests["gain"], [whole[r.series, r.against] - whole[r.series, r.option] for r in tests.itertuples()], atol=2e-6)
