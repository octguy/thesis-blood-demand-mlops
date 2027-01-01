"""Public-format synthetic fixtures only. Run with --runxfail to exhibit known faults."""

import sys
from pathlib import Path

import pandas as pd
import pytest
from test_daily import _fake_zenodo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gaps_c_files as files
import gaps_c_future as future
import run_gaps_c as tool

from bloodcast.ops import policies, received
from bloodcast.validate import DataValidationError


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "synthetic.csv"
    _fake_zenodo(path, start="2018-04-01", end="2018-06-20")
    raw = pd.read_csv(path)
    raw.index = pd.date_range("2018-04-01", files.LAST)
    raw.loc[files.LAST, ["D1", "D2"]] = [7, 42]
    for y in (2016, 2017, 2019):
        raw[f"Y{y}"] = 0
    content = dict(files.cases(raw[sorted(raw.columns, key=lambda c: c in {"D1", "D2"})]))
    path.write_bytes(content["clean"])
    return {"name": "zenodo_platelet", "start_date": "2018-04-01", "path": path}, content


def ingest(source, name):
    spec, content = source
    spec["path"].write_bytes(content[name])
    return files.ingest(spec, {"level_window": 30}, {"policy": {"kind": "pool", "extreme_value_ratio": 5}})


def test_file_controls_and_refusals(source):
    clean = ingest(source, "clean")
    for name in files.CONTROLS:
        pd.testing.assert_frame_equal(ingest(source, name), clean)
    with pytest.raises(policies.UnknownDays):
        ingest(source, "cut_row")
    with pytest.raises(KeyError, match="D2"):
        ingest(source, "renamed")


@pytest.mark.parametrize("name", ["cut_digit", "swapped_labels"])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Zenodo loader accepts plausible changed numbers")
def test_reject_or_preserve_input(source, name):
    clean = ingest(source, "clean")
    try:
        altered = ingest(source, name)
    except (ValueError, KeyError, DataValidationError):
        return
    pd.testing.assert_frame_equal(altered, clean)


def test_missing_week_requires_reconciliation(source):
    with pytest.raises(received.MissingWeeks, match="thiếu 7 dòng"):
        ingest(source, "missing_7")


def test_cut_digit_below_lower_limit_requires_confirmation(source):
    spec, content = source
    spec["path"].write_bytes(content["clean"])
    raw = pd.read_csv(spec["path"])
    raw.index = pd.date_range("2018-04-01", files.LAST)
    raw.loc[files.LAST, ["D1", "D2"]] = [1, 21]
    case = spec, dict(files.cases(raw))
    ingest(case, "clean")
    with pytest.raises(policies.UnusualValue):
        ingest(case, "cut_digit")


def test_suffix_starts_at_target_including_weather(source, tmp_path):
    spec, _ = source
    s = {"source": spec, "source_rows": 81, "end": "2018-06-20", "calendar": {"missing_dates": []}}
    t = pd.Timestamp("2018-06-19")
    changed = tool.alter(s, t, tmp_path / "future.csv")
    assert future.check_suffix(s, changed, t) == 2
    with pytest.raises(ValueError, match="Suffix"):
        future.check_suffix(s, s, t)
