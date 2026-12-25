import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FAULTS = ["missing day", "duplicated day", "negative number", "zero instead of empty", "one zero too many", "outage"]


def content_hash(folder):
    files = {p.relative_to(folder).as_posix(): p for p in sorted(folder.rglob("*")) if p.is_file()}
    return hashlib.sha256(json.dumps({name: hashlib.sha256(p.read_bytes()).hexdigest() for name, p in files.items()
                                      if name not in ("seal.json", "seal.json.part", "sessions.log")}).encode()).hexdigest()


def policy_folder(folder, year):
    folder.mkdir()
    values = yaml.safe_load((ROOT / "configs/public/policy_study.yaml").read_text(encoding="utf-8"))
    start = pd.Timestamp(f"{year}-01-01")
    dates = pd.date_range(start, f"{year}-12-31")
    s = {**values, "start": str(start.date()), "end": str(dates[-1].date()),
         # the choices of reports/thesis_study, which run_policy_study.py fills in
         "alert_level": 7, "cadence_days": 90, "shadow_days": 28, "calibration_days": 56, "extreme_value_ratio": 5}
    s["calendar"] = {**(values.get("calendar") or {}), "scored_days": len(dates), "forecast_days": len(dates), "months": 12}
    (folder / "study.yaml").write_text(yaml.safe_dump({"values": s, "commit": "c" * 40, "data_sha256": "d" * 64}), encoding="utf-8")
    counts = dict.fromkeys(["alerts", "alert_days", "comparisons", "proposals", "switches", "confirmations", "fits_in_the_year", "evenings_timed"], 0)
    pd.DataFrame([{"policy": p, "days": len(dates), "pinball": 1.234, "mae": 2.5, "coverage_80": .5, "days_above": 3, "days_below": 4, "mean_width": 9.0,
                   "fit_seconds_in_the_year": 1.0, "evening_seconds": 60.0, **counts} for p in ("A", "B", "C", "average of 7 days plus past errors")]).to_csv(folder / "metrics.csv", index=False)
    pd.DataFrame([{"policy": p, "against": q, "gain": -.01, "gain_low": -.03, "gain_high": .02, "gain_low_block7": -.03, "gain_high_block7": .02, "gain_low_block28": -.03,
                   "gain_high_block28": .02, "verdict": "not told apart"} for p, q in (("C", "A"), ("B", "A"), ("C", "B"))]).to_csv(folder / "comparisons.csv", index=False)
    same = pd.read_csv(folder / "comparisons.csv").set_index(["policy", "against"])
    same.loc[("C", "B"), [c for c in same if c.startswith("gain")]] = 0.0
    same.loc[("C", "B"), "verdict"] = "không có khác biệt nào xảy ra"
    same.reset_index().to_csv(folder / "comparisons.csv", index=False)
    pd.DataFrame([{"policy": p, "date": d.date(), "pinball": 1 + i, "covered": True} for i, p in enumerate("ABC") for d in dates]).to_csv(folder / "daily_scores.csv", index=False)
    pd.DataFrame([{"policy": p, "month": f"{year}-{m:02d}", "pinball": 1.0, "coverage_80": .8, "days_above": 2} for p in "ABC" for m in range(1, 13)]).to_csv(folder / "monthly.csv", index=False)
    pd.DataFrame(columns=["date", "event", "policy"]).to_csv(folder / "events.csv", index=False)
    pd.DataFrame(columns=["policy", "date"]).to_csv(folder / "differences.csv", index=False)
    return folder


def fault_folder(folder, run):
    folder.mkdir()
    (folder / "study.yaml").write_text(yaml.safe_dump({"day_of_the_month": "main (day 15)", "policy_study": {"content_sha256": content_hash(run)}}), encoding="utf-8")
    row = {"injected": 12, "blocked": 7, "recovered": 11, "wrong_days": 5, "missing_days": 1, "total_deviation": 41.6, "manual_actions": 9, "routine_checks_in_the_year": 53}
    kinds = [("A", c) for c in ("daily", "weekly", "monthly")] + [("B", "system"), ("C", "system")]
    # What a missed fault costs a policy with its own check, beside the main row: it must not be mixed into the main table.
    rows = [{"policy": p, "check": c, "fault": f, **row} for f in FAULTS for p, c in kinds] + [{"policy": "B", "check": "weekly", "fault": "one zero too many", **row, "wrong_days": 999}]
    pd.DataFrame(rows).to_csv(folder / "summary.csv", index=False)
    pd.DataFrame([{"policy": p, "fault": f, "verdict": None if f == "total" else "như nhau"} for p in "BC" for f in [*FAULTS, "total"]]).to_csv(folder / "verdicts.csv", index=False)
    pd.DataFrame([{"goal": "Chặn", "policy": p, "hits": 47, "of": 48, "result": "failed"} for p in "BC"]
                 + [{"goal": "Cả bảng", "policy": "all", "hits": 0, "of": 2, "result": "failed"}]).to_csv(folder / "criteria.csv", index=False)
    pd.DataFrame([{"policy": p, "check": "system", "fault": f, "fault_day": "2030-02-15", "blocked": False, "not_injected": None, "real_demand_of_missed": 4.0, "next_day_forecast": "wrong"}
                  for p in "BC" for f in ("one zero too many", "outage")]).to_csv(folder / "cases.csv", index=False)
    pd.DataFrame(columns=["policy", "night"]).to_csv(folder / "false_stops.csv", index=False)
    pd.DataFrame([{"nights": 365, "night_seconds": 1.0}]).to_csv(folder / "script_time.csv", index=False)
    return folder


def run_tool(out, run, faults=None):
    return subprocess.run([sys.executable, str(ROOT / "tools/report_study_tables.py"), "--policy-study", str(run), "--out", str(out), *(["--fault-study", str(faults)] if faults else [])],
                          capture_output=True, text=True, check=False, cwd=ROOT, env={**os.environ, "PYTHONPATH": "src", "OMP_NUM_THREADS": "1"})


def told(folder, verdict, **gains):
    table = pd.read_csv(folder / "comparisons.csv")
    for column, value in {"verdict": verdict, **gains}.items():
        table.loc[0, column] = value
    table.to_csv(folder / "comparisons.csv", index=False)


def test_the_verdict_is_that_of_the_study(tmp_path):
    run, out = policy_folder(tmp_path / "run", 2030), tmp_path / "out"
    told(run, "not told apart", gain=0.0)  # an equal loss alone does not show that nothing differed
    done = run_tool(out, run)
    assert done.returncode == 0, done.stderr
    rows = {line[:10]: line for line in (out / "vh2030-chenh-lech.tex").read_text(encoding="utf-8").splitlines()}
    assert "chưa phân biệt" in rows["C so với A"] and "không có khác biệt nào xảy ra" in rows["C so với B"]
    assert "Trung bình 7 ngày cộng sai số quá khứ" in (out / "vh2030-chinh-sach.tex").read_text(encoding="utf-8")


@pytest.mark.parametrize(("verdict", "message"), [("như nhau", "unknown verdict"), ("clearly better", "contradicts its interval"),
                                                           ("không có khác biệt nào xảy ra", "contradicts its interval")])
def test_a_verdict_that_cannot_be_is_refused(tmp_path, verdict, message):
    run = policy_folder(tmp_path / "run", 2030)
    told(run, verdict)
    done = run_tool(tmp_path / "out", run)
    assert done.returncode == 2 and message in done.stderr and not (tmp_path / "out").exists()


def test_a_folder_with_the_old_name_of_the_average_is_refused(tmp_path):
    run = policy_folder(tmp_path / "run", 2030)
    pd.read_csv(run / "metrics.csv").replace("average of 7 days plus past errors", "average of 7 days").to_csv(run / "metrics.csv", index=False)
    done = run_tool(tmp_path / "out", run)
    assert done.returncode == 2 and "before protocol change 54" in done.stderr and not (tmp_path / "out").exists()


def test_every_file_names_its_source_and_another_year_needs_no_change(tmp_path):
    run = policy_folder(tmp_path / "run", 2030)
    faults, out = fault_folder(tmp_path / "faults", run), tmp_path / "out"
    done = run_tool(out, run, faults)
    assert done.returncode == 0, done.stderr
    made = {p.name: p.read_text(encoding="utf-8") for p in out.glob("*.tex")}
    assert {"nc-mo-hinh.tex", "vh2030-chinh-sach.tex", "vh2030-loi-bang.tex", "vh2030-loi-so-lieu.tex"} <= made.keys()
    assert hashlib.sha256((run / "metrics.csv").read_bytes()).hexdigest() in made["vh2030-chinh-sach.tex"]
    assert all("SHA-256" in text.splitlines()[1] for text in made.values())
    assert "1.234" in made["vh2030-chinh-sach.tex"]
    assert "11/12" in made["vh2030-loi-bang.tex"] and "66/72" in made["vh2030-loi-bang.tex"] and "999" not in made["vh2030-loi-bang.tex"]
    assert "15/02/2030" in made["vh2030-loi-so-lieu.tex"]
    # A sentence of the report may be printed only when its result holds: here every policy has the same losses.
    assert "so@vh2030-loi/cau/ngat\\endcsname" in made["vh2030-loi-so-lieu.tex"]
    assert "cau/it-hon" not in made["vh2030-loi-so-lieu.tex"] and "cau/go-thua" not in made["vh2030-loi-so-lieu.tex"]
    assert run_tool(out, run).returncode == 0  # without a fault study its tables go
    assert not list(out.glob("vh2030-loi-*"))


@pytest.mark.parametrize("broken", ["file", "unfinished", "no last row", "other run", "scoreless day", "differences"])
def test_incomplete_evidence_is_refused(tmp_path, broken):
    run = policy_folder(tmp_path / "run", 2030)
    faults, out = fault_folder(tmp_path / "faults", run), tmp_path / "out"
    criteria = pd.read_csv(faults / "criteria.csv")
    if broken == "file":
        (faults / "cases.csv").unlink()
    elif broken == "unfinished":
        criteria.loc[len(criteria) - 1, "result"] = "chưa đủ"
        criteria.to_csv(faults / "criteria.csv", index=False)
    elif broken == "no last row":
        criteria.iloc[:-1].to_csv(faults / "criteria.csv", index=False)
    elif broken == "other run":
        (run / "events.csv").write_text("date,event,policy\n2030-01-01,train,A\n", encoding="utf-8")
    elif broken == "scoreless day":
        pd.read_csv(run / "metrics.csv").assign(days=300).to_csv(run / "metrics.csv", index=False)
    else:
        (run / "differences.csv").write_text("policy,date\nA,2030-01-01\n", encoding="utf-8")
    done = run_tool(out, run, faults)
    assert done.returncode == 2 and "refused" in done.stderr
    assert not out.exists()
