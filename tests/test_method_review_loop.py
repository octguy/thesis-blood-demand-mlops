"""Part IV of the method review through the real nightly loop: S0, S1 and S2 on the small made-up world of the fault study."""

import hashlib
import os
import shutil
import sys
from pathlib import Path

import mlflow
import pandas as pd
import pytest
from test_fault_study import FAULT_DAY, IDENTITY, world
from test_policies import empty_mlflow  # noqa: F401  (fixture)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import run_method_review as tool  # noqa: E402

from bloodcast.ops import received  # noqa: E402

faults, nightly = tool.faults, tool.nightly


def test_the_checks_are_judged_against_policy_a_by_the_fault_study(tmp_path, monkeypatch, empty_mlflow):  # noqa: F811
    old = mlflow.get_tracking_uri()
    monkeypatch.setattr("mlflow.utils.environment._infer_requirements", lambda *a, **k: ["mlflow"])
    monkeypatch.setattr(received, "add_version", lambda home, path, sha256, cache=None: {"dvc_md5": hashlib.md5(Path(path).read_bytes()).hexdigest(), "size": 1, "sha256": sha256, "file": "received.csv"})
    for name in [k for k in os.environ if k.startswith(nightly.OVERRIDES)]:
        monkeypatch.delenv(name)
    chosen = {"starting_model": "average", "cadence_days": 6, "alert_level": 2}
    s, home = tool.fault_values(world(tmp_path), chosen, ("S0", "S1", "S2")), tmp_path / "IV"
    for name in s["policies"]:
        (home / "clean" / "runs" / name).mkdir(parents=True)
        shutil.copyfile(empty_mlflow, home / "clean" / "runs" / name / "mlflow.db")
    real, seen = faults.cases_of, []

    def stops_once(*job):
        if job[4] == "S1" and not seen:
            seen.append("stopped")
            raise RuntimeError("the machine went down")
        return real(*job)

    monkeypatch.setattr(faults, "cases_of", stops_once)
    try:
        with pytest.raises(RuntimeError, match="went down"):
            tool.fault_part(home, s, IDENTITY, FAULT_DAY.day, own_process=False)
        tool.fault_part(home, s, IDENTITY, FAULT_DAY.day, own_process=False)
    finally:
        mlflow.set_tracking_uri(old)
    assert pd.read_csv(home / "differences.csv").empty  # the loop and the replay agree on S0, S1 and S2
    said, late, outage = tool.fault_verdicts(home / "faults")
    assert set(said) == set(faults.FAULTS) and said[faults.MISSING] == faults.LESS and tool.judge_checks(said)["passes"]
    assert outage in (faults.LESS, faults.MORE, faults.SAME, faults.MIXED)
    assert set(late) == {f"{faults.SYSTEM}, against S0 checked {faults.EVENING}", *(f"{a}, against S0 checked {nightly.MAIN_CHECK}" for a in faults.ANSWERED)}
    assert all(set(v) == set(faults.FAULTS) for v in late.values())
    assert not (home / "faults" / "work").exists()
