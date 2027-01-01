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
POLICIES = ["A", "S1", "S2", "B", "C"]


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
                   "fit_seconds_in_the_year": 1.0, "evening_seconds": 60.0, **counts} for p in (*POLICIES, "average of 7 days plus past errors")]).to_csv(folder / "metrics.csv", index=False)
    pd.DataFrame([{"policy": p, "against": q, "gain": -.01, "gain_low": -.03, "gain_high": .02, "gain_low_block7": -.03, "gain_high_block7": .02, "gain_low_block28": -.03,
                   "gain_high_block28": .02, "verdict": "not told apart"} for p, q in values["comparisons"]]).to_csv(folder / "comparisons.csv", index=False)
    same = pd.read_csv(folder / "comparisons.csv").set_index(["policy", "against"])
    same.loc[("C", "B"), [c for c in same if c.startswith("gain")]] = 0.0
    same.loc[("C", "B"), "verdict"] = "không có khác biệt nào xảy ra"
    same.reset_index().to_csv(folder / "comparisons.csv", index=False)
    pd.DataFrame([{"policy": p, "date": d.date(), "pinball": 1 + i, "covered": True} for i, p in enumerate(POLICIES) for d in dates]).to_csv(folder / "daily_scores.csv", index=False)
    pd.DataFrame([{"policy": p, "month": f"{year}-{m:02d}", "pinball": 1.0, "coverage_80": .8, "days_above": 2} for p in POLICIES for m in range(1, 13)]).to_csv(folder / "monthly.csv", index=False)
    pd.DataFrame(columns=["date", "event", "policy"]).to_csv(folder / "events.csv", index=False)
    pd.DataFrame(columns=["policy", "date"]).to_csv(folder / "differences.csv", index=False)
    return folder


def fault_folder(folder, run, day=15, others=tuple(POLICIES[1:])):
    folder.mkdir()
    (folder / "study.yaml").write_text(yaml.safe_dump({"day_of_the_month": f"{'main' if day == 15 else 'secondary'} (day {day})", "fault_day_of_month": day, "policy_study": {"content_sha256": content_hash(run)}}), encoding="utf-8")
    row = {"injected": 12, "blocked": 7, "recovered": 11, "wrong_days": 5, "missing_days": 1, "total_deviation": 41.6, "manual_actions": 9, "routine_checks_in_the_year": 53}
    kinds = [("A", c) for c in ("daily", "weekly", "monthly")] + [(p, "system") for p in others]
    # What a missed fault costs a policy with its own check, beside the main row: it must not be mixed into the main table.
    rows = [{"policy": p, "check": c, "fault": f, **row} for f in FAULTS for p, c in kinds] + [{"policy": "B", "check": "weekly", "fault": "one zero too many", **row, "wrong_days": 999}]
    pd.DataFrame(rows).to_csv(folder / "summary.csv", index=False)
    pd.DataFrame([{"policy": p, "fault": f, "verdict": None if f == "total" else "như nhau"} for p in others for f in [*FAULTS, "total"]]).to_csv(folder / "verdicts.csv", index=False)
    pd.DataFrame([{"goal": "Chặn", "policy": p, "hits": 47, "of": 48, "result": "failed"} for p in others]
                 + [{"goal": "Cả bảng", "policy": "all", "hits": 0, "of": 2, "result": "failed"}]).to_csv(folder / "criteria.csv", index=False)
    pd.DataFrame([{"policy": p, "check": "system", "fault": f, "fault_day": "2030-02-15", "blocked": False, "not_injected": None, "real_demand_of_missed": 4.0, "next_day_forecast": "wrong"}
                  for p in others for f in ("one zero too many", "outage")]).to_csv(folder / "cases.csv", index=False)
    pd.DataFrame(columns=["policy", "night", "day", "why"]).to_csv(folder / "false_stops.csv", index=False)
    pd.DataFrame([{"nights": 365, "night_seconds": 1.0}]).to_csv(folder / "script_time.csv", index=False)
    return folder


def engineer_folder(folder, run, faults, status="chính thức"):
    folder.mkdir()
    for of in (run, faults):
        (of / "seal.json").write_text(json.dumps({"of": of.name}), encoding="utf-8")
    values = {p: json.dumps({"độ phủ (%)": 81.25}) for p in POLICIES}
    pd.DataFrame([{"row": row, "aspect": aspect, "fault": fault, "policy": p, **values, "against": "A", "conclusion": "kém hơn", "gain": -1.5, "gain_low": -2.5, "gain_high": -.5, "condition": "một năm", "part": "chỉnh khoảng",
                   "note": None, "status": status} for row, aspect, fault in ((1, "Độ chính xác", None), ("4a", "Trả lời muộn", "thiếu ngày")) for p in POLICIES[1:]]).to_csv(folder / "aspects.csv", index=False)
    pd.DataFrame([{"question": "Quay lại được không?", "policy": p, "answer": "không", "evidence": None, "note": None, "status": status} for p in POLICIES]).to_csv(folder / "traceability.csv", index=False)
    pd.DataFrame([{"policy": p, "sentence": f"{p} so với A: kém hơn 5%.", "status": status} for p in "BC"]).to_csv(folder / "sentences.csv", index=False)
    (folder / "aspects.md").write_text(" ".join(hashlib.sha256((of / "seal.json").read_bytes()).hexdigest() for of in (run, faults)), encoding="utf-8")
    return folder


def run_tool(out, run, faults=None, *more):
    return subprocess.run([sys.executable, str(ROOT / "tools/report_study_tables.py"), "--policy-study", str(run), "--out", str(out), *(["--fault-study", str(faults)] if faults else []), *map(str, more)],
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
    assert "chưa phân biệt được" in rows["C so với A"] and "không có khác biệt nào xảy ra" in rows["C so với B"]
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


def test_the_five_policies_stand_in_every_table(tmp_path):
    run = policy_folder(tmp_path / "run", 2030)
    out, faults = tmp_path / "out", fault_folder(tmp_path / "faults", run)
    (faults / "false_stops.csv").write_text("policy,night,day,why\nB,2030-03-02,2030-03-01,real gap\nC,2030-03-02,2030-03-01,real gap\n")
    done = run_tool(out, run, faults)
    assert done.returncode == 0, done.stderr
    for name in ("chinh-sach", "hoat-dong", "chenh-lech", "loi-bang", "loi-ket-luan", "loi-tieu-chi"):
        text = (out / f"vh2030-{name}.tex").read_text(encoding="utf-8")
        assert all(p in text for p in ("S1", "S2")), name
    assert "S2 so với S1" in (out / "vh2030-chenh-lech.tex").read_text(encoding="utf-8")
    numbers = (out / "vh2030-loi-so-lieu.tex").read_text(encoding="utf-8")
    assert r"bao-nham\endcsname{0}" in numbers and r"thieu-that\endcsname{1}" in numbers


def test_a_declared_comparison_that_is_gone_is_refused(tmp_path):
    run = policy_folder(tmp_path / "run", 2030)
    pd.read_csv(run / "comparisons.csv").iloc[1:].to_csv(run / "comparisons.csv", index=False)
    done = run_tool(tmp_path / "out", run)
    assert done.returncode == 2 and "that were declared" in done.stderr


def test_other_fault_days_hold_three_policies_and_stand_by_themselves(tmp_path):
    run = policy_folder(tmp_path / "run", 2030)
    out, faults = tmp_path / "out", fault_folder(tmp_path / "faults", run)
    days = [fault_folder(tmp_path / f"day{d}", run, d, ("B", "C")) for d in (22, 1)]
    done = run_tool(out, run, faults, "--other-day", days[0], "--other-day", days[1])
    assert done.returncode == 0, done.stderr
    text = (out / "vh2030-loi-ngay-bang.tex").read_text(encoding="utf-8")
    assert "Ngày 1 & Ngày 22" in text and "như nhau; chặn 7/12" in text and "S1" not in text
    assert "S1" in (out / "vh2030-loi-bang.tex").read_text(encoding="utf-8")
    done = run_tool(tmp_path / "again", run, faults, "--other-day", faults)
    assert done.returncode == 2 and "not a fault study of another day" in done.stderr


@pytest.mark.parametrize("broken", [None, "trial", "other study", "policy"])
def test_the_table_of_the_engineers(tmp_path, broken):
    run = policy_folder(tmp_path / "run", 2030)
    out, faults = tmp_path / "out", fault_folder(tmp_path / "faults", run)
    table = engineer_folder(tmp_path / "table", run, faults, "bản thử" if broken == "trial" else "chính thức")
    if broken == "other study":
        (faults / "seal.json").write_text("{}", encoding="utf-8")
    elif broken == "policy":
        pd.read_csv(table / "aspects.csv").iloc[1:].to_csv(table / "aspects.csv", index=False)
    done = run_tool(out, run, faults, "--engineer-table", table)
    if broken:
        assert done.returncode == 2 and not out.exists()
        return
    assert done.returncode == 0, done.stderr
    text = (out / "vh2030-ky-su-bang.tex").read_text(encoding="utf-8")
    assert "\\textbf{kém hơn} $-1.500$ $[-2.500;\\,-0.500]$" in text and "độ phủ (\\%) 81.2" in text and "Trả lời muộn: thiếu ngày" in text
    assert "S1 & S2 & B & C" in (out / "vh2030-ky-su-tung-bac.tex").read_text(encoding="utf-8")
    compact = (out / "vh2030-ky-su-tom-tat.tex").read_text(encoding="utf-8")
    assert "Khía cạnh & B & C" in compact and "kém hơn (1 loại lỗi)" in compact
    assert "kém hơn 5\\%" in (out / "vh2030-ky-su-so-lieu.tex").read_text(encoding="utf-8")
    assert run_tool(out, run, faults).returncode == 0 and not list(out.glob("vh2030-ky-su-*"))


def test_sealed_summary_accepts_omitted_nested_files_only(tmp_path):
    run = policy_folder(tmp_path / "run", 2030)
    nested = run / "runs" / "record.json"
    nested.parent.mkdir()
    nested.write_text("{}")
    faults = fault_folder(tmp_path / "faults", run)
    for folder in (run, faults):
        seal = {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(folder.rglob("*")) if p.is_file()}
        (folder / "seal.json").write_text(json.dumps(seal))
    nested.unlink()
    out = tmp_path / "out"
    assert run_tool(out, run, faults).returncode == 2
    done = run_tool(out, run, faults, "--sealed-summary")
    assert done.returncode == 0, done.stderr
    for path in (run / "events.csv", faults / "criteria.csv"):
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        done = run_tool(out, run, faults, "--sealed-summary")
        assert done.returncode == 2 and "disagrees with the seal" in done.stderr
        path.unlink()
        assert run_tool(out, run, faults, "--sealed-summary").returncode == 2
        path.write_bytes(original)


def test_locked_2018_fault_labels_and_macros_use_the_locked_prefix(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    from report_locked_metrics import locked_2018

    run = policy_folder(tmp_path / "R2018_paid", 2018)
    fault = fault_folder(tmp_path / "R2018_paid_F15", run)
    for folder in (run, fault):
        seal = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}
        (folder / "seal.json").write_text(json.dumps(seal))

    policy, result = locked_2018(tmp_path, {"alert_level": 7})
    result.macros()
    assert policy.prefix == "vh2018-chot"
    for stem in ("bang", "ket-luan", "kiem-tra", "tieu-chi"):
        name = f"vh2018-chot-loi-{stem}"
        assert f"\\label{{tab:{name}}}" in result.made[f"{name}.tex"]
    assert "so@vh2018-chot-loi/S2/sai\\endcsname" in result.made["vh2018-chot-loi-so-lieu.tex"]
