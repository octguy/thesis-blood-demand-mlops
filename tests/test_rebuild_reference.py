"""The 2018 replay rebuilt on another machine and compared with the reference file."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml

from test_production_2019 import _config

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
_spec = importlib.util.spec_from_file_location("rebuild_reference", ROOT / "tools/rebuild_reference.py")
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)


def _rows():
    number = {"lower": 40.0, "forecast": 60.0, "upper": 80.0, "served_lower": 39.0, "served_upper": 81.0}
    rows = [{"date": f"2018-01-{d:02d}", "kind": "forecast", "role": "champion", "version": "1", **number}
            for d in range(1, 11)]
    rows += [{"date": "2018-01-05", "kind": "gate_pass", "role": "", "version": "candidate"},
             {"date": "2018-01-08", "kind": "promote", "role": "", "version": "2"}]
    return pd.DataFrame(rows, columns=tool.COLUMNS)


def test_equal_replays_have_no_difference():
    report = tool.compare(_rows(), _rows())
    assert report == {"forecasts": 10, "decisions": 2, "max_difference": 0.0, "mean_difference": 0.0,
                      "forecasts_beyond_tolerance": 0, "decisions_different": 0, "first_different_day": None}


def test_a_small_shift_is_measured_but_only_counted_beyond_the_tolerance():
    other = _rows()
    other.loc[2, "upper"] += 5e-9
    other.loc[6, "forecast"] += 0.01
    report = tool.compare(_rows(), other)
    assert report["max_difference"] == pytest.approx(0.01)
    assert (report["forecasts_beyond_tolerance"], report["first_different_day"]) == (1, "2018-01-07")
    assert report["mean_difference"] == pytest.approx((0.01 + 5e-9) / 50)


@pytest.mark.parametrize("change", ["other decision", "decision gone", "later day", "other version"])
def test_a_changed_decision_is_found_when_every_forecast_agrees(change):
    other = _rows()
    if change == "other decision":
        other.loc[10, "kind"] = "gate_reject"
    elif change == "decision gone":
        other = other.drop(index=10)
    elif change == "later day":
        other.loc[10, "date"] = "2018-01-06"
    else:
        other.loc[10, "version"] = "3"
    report = tool.compare(_rows(), other)
    assert report["decisions_different"] > 0 and report["first_different_day"] == "2018-01-05"
    assert report["forecasts_beyond_tolerance"] == 0


def test_missing_or_empty_forecasts_are_different():
    short, empty = _rows().drop(index=9), _rows()
    empty.loc[3, "served_lower"] = float("nan")
    assert tool.compare(_rows(), short)["forecasts_beyond_tolerance"] == 1
    assert tool.compare(_rows(), short)["first_different_day"] == "2018-01-10"
    assert tool.compare(_rows(), empty)["first_different_day"] == "2018-01-04"


def _run(*args, env=None):
    clear = {k: v for k, v in os.environ.items() if k not in ("MLFLOW_TRACKING_URI", "BLOODCAST_STORE_DIR")}
    return subprocess.run([sys.executable, str(ROOT / "tools/rebuild_reference.py"), *map(str, args)],
                          capture_output=True, text=True, cwd=ROOT, env={**clear, **(env or {})})


def test_a_replay_is_written_and_rebuilt_without_a_difference(tmp_path):
    cfg = Path(_config(tmp_path))
    ops = yaml.safe_load(cfg.read_text())
    ops["simulation"] = {"start": "2019-01-01", "end": "2019-01-20"}
    cfg.write_text(yaml.safe_dump(ops))
    source, reference, report = tmp_path / "fake.csv", tmp_path / "reference.csv", tmp_path / "report.json"
    common = ["--config", cfg, "--source", source, "--sha256", tool.sha256(source)]
    done = _run(*common, "--write", reference)
    assert done.returncode == 0, done.stdout + done.stderr
    written = pd.read_csv(reference)
    assert (written.kind == "forecast").sum() >= 20 and {"train", "promote"} <= set(written.kind)

    done = _run(*common, "--compare", reference, "--report-json", report)
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(report.read_text())["max_difference"] == 0.0

    written.loc[written.kind == "forecast", "forecast"] += 0.5
    written.to_csv(reference, index=False)
    assert _run(*common, "--compare", reference).returncode == 1

    assert _run("--config", cfg, "--source", source, "--compare", reference).returncode == 2  # not the Zenodo file
    assert _run(*common, "--compare", reference, env={"MLFLOW_TRACKING_URI": "http://127.0.0.1:1"}).returncode == 2
