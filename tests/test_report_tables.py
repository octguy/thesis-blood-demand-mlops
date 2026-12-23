"""The thesis tables come from sealed bundles only, and say which one."""

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ("adaptive_6_retry", "scheduled", "fixed", "ma7")


def _seal(bundle):
    files = sorted(p for p in bundle.rglob("*") if p.is_file() and p.name != "SHA256SUMS")
    (bundle / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(bundle)}\n" for p in files))


def _bundle(root, year, verdict="COMPLETE"):
    root.mkdir()
    days = [str(d.date()) for d in pd.date_range(f"{year}-01-01", f"{year}-12-31")]
    events = [(days[0], "train", "1", {"reason": "initial"}), (days[0], "promote", "1", {"reason": "initial champion"}),
              (days[30], "gate_pass", "candidate", {"reason": "alert:upper_misses", "champion_pinball": 4.0, "candidate_pinball": 4.1}),
              (days[30], "train", "2", {"reason": "alert:upper_misses"}),
              (days[45], "promote", "2", {"champion_pinball": 4.0, "challenger_pinball": 3.9, "replaced": "1"}),
              (days[140], "gate_fail", "candidate", {"reason": "schedule", "champion_pinball": 4.0, "candidate_pinball": 4.4, "retry": True})]
    incidents = [json.dumps([{"rule": "upper_misses", "level": "WARNING", "first_seen": days[27]}] if 28 <= i < 38 else []) for i in range(365)]
    tables = {
        "model_events": pd.DataFrame([(d, e, v, json.dumps(x), "t") for d, e, v, x in events],
                                     columns=["date", "event", "model_version", "details", "recorded_at"]),
        "alerts": pd.DataFrame([(days[28], "upper_misses", "WARNING", 6, 6, "", "t")],
                               columns=["date", "rule", "level", "value", "threshold", "detail", "recorded_at"]),
        "incident_history": pd.DataFrame({"forecast_date": days, "incidents": incidents}),
        "night_runs": pd.DataFrame({
            "forecast_date": [days[0], *days], "seconds": [None, *[8.0] * 365], "status": ["interrupted", *["ok"] * 365],
            "started_at": ["2026-12-23T00:00:00+00:00", *[(pd.Timestamp("2026-12-23T00:01:00+00:00") + pd.Timedelta(seconds=20 * i)).isoformat() for i in range(365)]]}),
    }
    release = {"commit": "c" * 40, "config_bundle_sha256": "d" * 64, "data_sha256": "e" * 64, "image_id": "sha256:" + "f" * 64}
    with zipfile.ZipFile(root / "export.zip", "w") as z:
        for name, table in tables.items():
            z.writestr(f"{name}.csv", table.to_csv(index=False))
        z.writestr("state.json", json.dumps({"release": release, "ops_start": days[0], "last_run_day": days[-1]}))
    (root / "verify.json").write_text(json.dumps({"verdict": verdict, "skipped": 0, "nights": 365, "planned": 365}))
    (root / "verify.txt").write_text(f"RESULT: {verdict}: 19 passed, 0 failed, 0 skipped of 19 checks\n")
    (root / "evaluation").mkdir()
    daily = pd.concat([pd.DataFrame({"date": days, "actual": 80.0, "served_lower": 60.0, "forecast": 75.0,
                                     "served_upper": [79.0 if i < 73 else 100.0 for i in range(365)], "served_pinball": 4.0 + k / 10,
                                     "raw_pinball": 4.0, "covered": [i >= 73 for i in range(365)], "absolute_error": 5.0,
                                     "upper": [79.0 if i < 50 else 100.0 for i in range(365)],
                                     "width": 40.0, "policy": p}) for k, p in enumerate(POLICIES)])
    daily.loc[daily.policy == "ma7", ["served_lower", "served_upper"]] = None  # MA7 serves its own interval, as in the real file
    daily.to_csv(root / "evaluation/daily.csv", index=False)
    pd.DataFrame({"policy": POLICIES, "days": 365, "served_pinball": [4.0, 4.1, 4.2, 4.3], "raw_pinball": 4.0, "coverage": 0.8,
                  "mae": 5.0, "width": 40.0}).to_csv(root / "evaluation/summary.csv", index=False)
    pd.DataFrame([(f"{a} - {b}", kind, "served_pinball", 365, -0.1, block, -0.2, 0.05) for kind, a, b in
                  (("primary", "scheduled", "fixed"), ("primary", "adaptive_6_retry", "scheduled")) for block in (14, 7, 28)],
                 columns=["pair", "kind", "metric", "days", "mean_difference", "block_days", "low", "high"]
                 ).to_csv(root / "evaluation/pairs.csv", index=False)
    _seal(root)
    return root


def _run(*args):
    return subprocess.run([sys.executable, str(ROOT / "tools/report_tables.py"), *map(str, args)],
                          capture_output=True, text=True, check=False)


def test_every_table_is_written_and_names_its_bundle(tmp_path):
    a, b, out = _bundle(tmp_path / "a", 2018), _bundle(tmp_path / "b", 2019), tmp_path / "out"
    done = _run("--bundle-2018", a, "--bundle-2019", b, "--out", out)
    assert done.returncode == 0, done.stderr
    for year, bundle in ((2018, a), (2019, b)):
        seal = hashlib.sha256((bundle / "SHA256SUMS").read_bytes()).hexdigest()
        for name in ("phat-hanh", "van-hanh", "chat-luong", "cap", "quyet-dinh", "canh-bao"):
            text = (out / f"{year}-{name}.tex").read_text()
            assert seal in text.splitlines()[0], name
            assert seal[:12] in text.split("\\nguon")[1], name
        assert (out / f"{year}-28-ngay.pdf").stat().st_size > 1000
    quality = (out / "2019-chat-luong.tex").read_text()
    assert "4.000 & 4.000 & 5.00 & 80.0 & 73" in quality  # upper misses counted from the daily rows
    assert "4.300 & 4.000 & 5.00 & 80.0 & 50" in quality  # MA7 has no served bounds: its own upper bound counts
    assert "$-0.100$ & $[-0.200,\\,0.050]$" in (out / "2019-cap.tex").read_text()
    decisions = (out / "2019-quyet-dinh.tex").read_text()
    assert "31/01 & vượt cận trên & $+2.5$\\% & 15/02, v2 thay v1 & $-2.5$\\%" in decisions
    assert "21/05 & lịch, thử lại & $+10.0$\\% & không qua cổng &" in decisions
    assert "Vượt cận trên & 1 & 10 & 28/01" in (out / "2019-canh-bao.tex").read_text()
    assert "365 trên 365" in (out / "2019-van-hanh.tex").read_text() and "20.0" in (out / "2019-van-hanh.tex").read_text()
    numbers = (out / "so-lieu.tex").read_text()
    assert "so@2019/retries\\endcsname{1}" in numbers
    assert "so@2019/adaptive_6_retry/pinball" in numbers and "so@2019/pass" in numbers
    assert "12/2018" in (out / "cuoi-nam.tex").read_text() and "01/2019" in (out / "cuoi-nam.tex").read_text()


@pytest.mark.parametrize("damage", ["verdict", "changed", "year"])
def test_a_bundle_that_is_not_sealed_evidence_is_refused(tmp_path, damage):
    a = _bundle(tmp_path / "a", 2018)
    b = _bundle(tmp_path / "b", 2018 if damage == "year" else 2019, "FAILED" if damage == "verdict" else "COMPLETE")
    if damage == "changed":
        (b / "evaluation/summary.csv").write_text("policy\n")
    done = _run("--bundle-2018", a, "--bundle-2019", b, "--out", tmp_path / "out")
    assert done.returncode == 2 and not (tmp_path / "out").exists()
