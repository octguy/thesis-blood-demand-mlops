"""One configuration, five levels, any series: tools/run_levels.py prepares and runs the system itself."""

import numpy as np
import pandas as pd
import pytest
import yaml

import run_levels
from bloodcast import privacy, sources
from bloodcast.ops import design, policies


@pytest.fixture
def folder(tmp_path):
    """A year of a public series that is no whole number, with one real day far below the usual level."""
    days = pd.date_range("2016-01-01", periods=1000)
    y = pd.Series(65.5 + 5 * np.sin(days.day_of_week) + np.random.default_rng(0).normal(0, 2, len(days)), days).round(3)
    y.iloc[-4] = 6.25
    y.rename("total").rename_axis("date").to_csv(tmp_path / "data.csv")
    ops, begins = run_levels.read(run_levels.CONFIG), days[-6]
    pipeline = run_levels.read(run_levels.ROOT / ops["pipeline_config"])
    for spec in ops["policy"]["models"].values():
        spec["columns"] = [c for c in spec["columns"] if not c.startswith("exog_")]
    for key in ("source_nrows", "horizons"):
        del ops[key]
    ops["policy"]["models"] = {k: v for k, v in ops["policy"]["models"].items() if k in ("ridge", "quantile_regression")}
    ops |= {"target_series": "total", "registered_model": "t", "store_name": "t", "simulation": {"start": str(begins.date()), "end": str(days[-1].date())}}
    ops["initial_validation"] |= {"start": str((begins - pd.Timedelta(days=112)).date()), "end": str((begins - pd.Timedelta(days=1)).date())}
    source = {"name": "public_totals", "path": str(tmp_path / "data.csv"), "column": "total", "start_date": "2016-01-01", "published_at": "https://example.org/data"}
    run_levels.place(tmp_path, "C", run_levels.at(ops, "C"), {"source": source, "features": {**pipeline["features"], "exogenous": [], "holidays_file": str(run_levels.ROOT / pipeline["features"]["holidays_file"])}})
    return tmp_path / "C"


def test_a_real_number_that_looks_wrong_is_asked_about_and_the_run_goes_on(folder, monkeypatch):
    monkeypatch.setenv("BLOODCAST_ALLOW_DIRTY", "1")
    monkeypatch.setattr("mlflow.utils.environment._infer_requirements", lambda *a, **k: ["mlflow"])
    run_levels.run(folder, None)
    import compare_levels

    h = compare_levels.read(folder)
    assert len(h["shown"][1]) == 6 and [e["value"] for e in h["events"] if e["event"] == "value_confirmed"] == [6.25]
    assert h["state"]["policy"]["level"] == "C" and not [e for e in h["events"] if e["event"] == "life_cycle_failed"]


def test_the_levels_differ_in_one_word_only(tmp_path):
    run_levels.platelets(tmp_path, tmp_path / "any.csv", ["S1", "S2", "B", "C"])
    made = {p.name: yaml.safe_load((p / "ops.yaml").read_text()) for p in tmp_path.iterdir() if p.is_dir()}
    assert sorted(made) == [f"{y}-{level}" for y in (2018, 2019) for level in ("B", "C", "S1", "S2")]
    for year in ("2018", "2019"):
        same = [{**{k: v for k, v in ops.items() if not k.endswith(("dir", "uri", "config"))}, "policy": {k: v for k, v in ops["policy"].items() if k != "level"}} for name, ops in made.items() if name.startswith(year)]
        assert all(s == same[0] for s in same)
    policies.check(made["2018-S1"])
    assert design.differences({}, made["2018-S1"]) == []


def test_a_public_series_says_where_it_is_public_and_a_hospital_file_never_passes_for_one():
    with pytest.raises(ValueError, match="published_at"):
        sources.load({"name": "public_totals", "path": "x.csv", "column": "total", "start_date": "2016-01-01"})
    assert privacy.is_private({"name": "hospital_daily", "path": "x.csv"}) and privacy.is_private({"name": "public_totals", "path": str(privacy.HOSPITAL_RAW / "x.csv")})
