import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "src")]

import run_update_replays as r


def test_the_two_replays_of_a_year_differ_only_in_the_way_of_updating(monkeypatch, tmp_path):
    monkeypatch.chdir(ROOT)
    for year in r.YEARS:
        refit, tuned = (r.settings(year, way, tmp_path) for way in ("refit", "tuned"))
        assert tuned["policy"].pop("finetune") == {"lightgbm": 10}
        assert refit == tuned
        assert refit["simulation"]["end"] == f"{year}-12-31" and refit["initial_validation"]["end"] == f"{year - 1}-12-31"


def test_2018_never_sees_a_row_of_2019(monkeypatch, tmp_path):
    monkeypatch.chdir(ROOT)
    cfg = r.settings(2018, "refit", tmp_path)
    assert cfg["source_nrows"] == 366 + 365 + 365 and "answers" not in cfg["simulation"]
