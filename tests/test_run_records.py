"""What a reader needs to run the experiments again by hand: files that are complete, a tool that notices a difference, and a guide that names real things."""

import re

import numpy as np
import pandas as pd
import pytest

import fetch_public_data
import run_records
from bloodcast.privacy import ROOT

GUIDE = ROOT / "experiments/README.md"


def test_every_run_in_the_history_has_all_its_forecasts_and_decisions():
    runs, forecasts = pd.read_csv(run_records.KEPT / "runs.csv"), pd.read_csv(run_records.KEPT / "forecasts.csv.gz")
    assert len(runs) == 20 and runs["steps_failed"].sum() == 0 and runs["commit"].str.len().eq(40).all() and not runs["series"].str.contains("rbc|hospital", case=False).any()
    counted = forecasts.groupby(["run", "days"]).size().unstack()
    assert (counted.sub(runs.set_index("run")["nights"], axis=0) == 0).all(axis=None) and set(counted) == {1, 7, 30}
    assert runs["independent_check"].str.contains("0 failed|1 failed").all()  # one: the traces that were not switched on
    decided = pd.read_csv(run_records.KEPT / "decisions.csv.gz")
    assert set(decided["run"]) == set(runs["run"])
    for name in runs["series"].unique():
        y = pd.read_csv(run_records.KEPT / f"series/{name}.csv", index_col="date", parse_dates=True)["demand"]
        assert y.index.equals(pd.date_range(y.index[0], y.index[-1])) and y.isna().sum() == (name == "platelets")


def test_the_scores_follow_from_the_stored_forecasts_alone():
    f = pd.read_csv(run_records.KEPT / "forecasts.csv.gz", parse_dates=["date"]).query("run == '2019-C' and days == 1").set_index("date")
    y = pd.read_csv(run_records.KEPT / "series/platelets.csv", index_col="date", parse_dates=True)["demand"].reindex(f.index).dropna()
    f = f.loc[y.index]
    loss = sum(np.where(y > f[c], q * (y - f[c]), (1 - q) * (f[c] - y)) for q, c in ((0.1, "low"), (0.5, "middle"), (0.9, "high"))) / 3
    table = pd.read_csv(ROOT / "reports/thesis_study/config_driven/levels_scores.csv").query("part == 2019 and way == 'C' and days == 1")
    assert loss.mean() == pytest.approx(table["pinball"].item(), abs=1e-5)


def test_a_rerun_that_differs_is_noticed(monkeypatch, tmp_path, capsys):
    ours, decided = (pd.read_csv(run_records.KEPT / f"{n}.csv.gz", keep_default_na=n == "forecasts").query("run == '2018-C'") for n in ("forecasts", "decisions"))
    cut = "2018-03-31"
    mine, chosen = ours[ours["date"] <= cut].copy(), decided[decided["date"] <= cut].copy()
    monkeypatch.setattr(run_records, "read", lambda folder: (mine, chosen, {"steps_failed": 0}))
    assert run_records.check(tmp_path / "2018-C") and "TÁI LẬP ĐƯỢC" in capsys.readouterr().out
    mine.iloc[30, mine.columns.get_loc("high")] += 0.01
    assert not run_records.check(tmp_path / "2018-C") and mine.iloc[30]["date"] in capsys.readouterr().out
    mine.iloc[30, mine.columns.get_loc("high")] -= 0.01
    chosen = chosen.iloc[:-1]
    assert not run_records.check(tmp_path / "2018-C") and not run_records.check(tmp_path / "unknown")


def test_wrong_data_is_never_kept(tmp_path):
    (tmp_path / "source.csv").write_text("not what we used")
    with pytest.raises(SystemExit, match="SAI"):
        fetch_public_data.get(tmp_path / "kept.csv", (tmp_path / "source.csv").as_uri(), "0" * 64)
    assert not (tmp_path / "kept.csv").exists()


def test_the_guide_names_only_what_exists():
    for page in (GUIDE, ROOT / "experiments/DATASETS.md", ROOT / "experiments/METHOD.md"):
        text = page.read_text(encoding="utf-8")
        for link in re.findall(r"\]\((?!https?:|#)([^)#]+)", text):
            assert (page.parent / link).exists(), f"{page.name}: {link}"
    text = GUIDE.read_text(encoding="utf-8")
    for tool in set(re.findall(r"`?(?:tools/)?([a-z_0-9]+\.py)", text)):
        assert (ROOT / "tools" / tool).exists(), tool
    assert "đã chạy lại" in text
