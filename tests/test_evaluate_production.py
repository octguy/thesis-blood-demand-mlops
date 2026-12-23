"""Production against fixed, scheduled and MA7, on synthetic nights with one day missing from the source."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import yaml

from test_production_2019 import _csv, _history
from test_verification_evidence import _clean, _files, _rewrite

from bloodcast.evaluate import pinball_daily

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ["adaptive_6_retry", "scheduled", "fixed", "ma7"]
MISSING = "2019-02-10"
PLANNED = [str(d.date()) for d in pd.date_range("2019-01-01", "2019-03-15") if str(d.date()) != MISSING]
OVERRIDES = ("MLFLOW_TRACKING_URI", "MLFLOW_REGISTRY_URI", "MLFLOW_RUN_ID", "BLOODCAST_STORE_DIR")


@pytest.fixture(scope="module")
def verified(tmp_path_factory):
    """A history the verifier calls COMPLETE, and its report."""
    clean = _clean(_history(tmp_path_factory.mktemp("missing"), missing_day=MISSING), tmp_path_factory.mktemp("clean"))
    clean.report = clean.db.parent / "verified.json"
    done = clean.check("--refit", "--report-json", str(clean.report))
    assert done.returncode == 0, done.stdout + done.stderr
    return clean


def _run(clean, out, *, export=None, report=None, config=None, source=None, cwd=ROOT, env=None):
    clear = {k: v for k, v in os.environ.items() if k not in OVERRIDES}
    return subprocess.run(
        [sys.executable, str(ROOT / "tools/evaluate_production.py"), "--export", str(export or clean.export),
         "--verified", str(report or clean.report), "--config", str(config or clean.history["cfg"]),
         "--source", str(source or clean.history["tmp"] / "fake.csv"), "--out", str(out)],
        capture_output=True, text=True, cwd=cwd, env={**clear, **(env or {})})


def _registry(db):
    """Every row that says what Production has: runs, versions, aliases."""
    with sqlite3.connect(db) as con:
        return {t: con.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
                for t in ("runs", "model_versions", "registered_model_aliases", "experiments")}


@pytest.fixture(scope="module")
def result(verified, tmp_path_factory):
    out, cwd = tmp_path_factory.mktemp("evaluation") / "out", tmp_path_factory.mktemp("cwd")
    production = verified.history["tmp"] / "mlflow.db"
    before = _registry(production), (verified.history["tmp"] / "ops/t.db").read_bytes()
    done = _run(verified, out, cwd=cwd)
    assert done.returncode == 0, done.stdout + done.stderr
    after = _registry(production), (verified.history["tmp"] / "ops/t.db").read_bytes()
    return SimpleNamespace(
        daily=pd.read_csv(out / "daily.csv"), summary=pd.read_csv(out / "summary.csv", index_col="policy"),
        pairs=pd.read_csv(out / "pairs.csv"), files=sorted(p.name for p in out.iterdir()),
        untouched=before == after, left=list(cwd.iterdir()))


def test_every_policy_is_scored_on_the_planned_days(result):
    assert result.files == ["daily.csv", "pairs.csv", "summary.csv"]
    assert list(result.summary.index) == POLICIES
    for policy in POLICIES:  # against the plan, not only against each other
        assert list(result.daily.loc[result.daily.policy == policy, "date"]) == PLANNED
        assert (result.summary.loc[policy, "forecasts"], result.summary.loc[policy, "days"]) == (74, 73)
    assert result.summary.loc["adaptive_6_retry", "scored_nightly"] == 72  # the last day's demand arrives a day later


def test_production_is_scored_from_the_export(result, verified):
    fc = _csv(_files(verified.export), "forecasts.csv")
    fc = fc[(fc.role == "champion") & (fc.target_date != MISSING)].set_index("target_date")
    mine = result.daily[result.daily.policy == "adaptive_6_retry"].set_index("date")
    served = pinball_daily(mine.actual, fc[["served_lower", "forecast", "served_upper"]], [0.1, 0.5, 0.9])
    assert np.allclose(mine.served_pinball, served, atol=1e-12)
    assert result.summary.loc["adaptive_6_retry", "served_pinball"] == pytest.approx(served.mean())
    assert result.summary.loc["adaptive_6_retry", "mae"] == pytest.approx((mine.actual - fc.forecast).abs().mean())
    ma7 = result.daily[result.daily.policy == "ma7"]
    assert (ma7.raw_pinball == ma7.served_pinball).all()  # MA7 serves its own interval


def test_policies_differ_only_after_the_first_retraining(result):
    first = result.daily.groupby("policy").first()
    assert np.allclose(first.loc["fixed", "served_pinball"], first.loc[["scheduled", "adaptive_6_retry"], "served_pinball"])
    served = {p: result.daily.loc[result.daily.policy == p, "served_pinball"].to_numpy() for p in ("fixed", "scheduled")}
    assert not np.array_equal(served["fixed"], served["scheduled"])


def test_pairs_carry_the_planned_intervals(result):
    pairs = result.pairs
    assert list(pairs.drop_duplicates("pair").pair) == [
        "scheduled - fixed", "adaptive_6_retry - scheduled", "adaptive_6_retry - ma7", "adaptive_6_retry - fixed"]
    assert list(pairs.drop_duplicates("pair").kind) == ["primary", "primary", "secondary", "secondary"]
    assert (pairs.groupby("pair").block_days.apply(list).map(lambda b: b == [14, 7, 28])).all()
    assert (pairs.low <= pairs.high).all()
    for row in pairs.itertuples():
        a, b = row.pair.split(" - ")
        gap = result.summary.loc[a, "served_pinball"] - result.summary.loc[b, "served_pinball"]
        assert row.mean_difference == pytest.approx(gap)


def test_production_registry_is_untouched(result):
    assert result.untouched
    assert result.left == []  # nothing written next to the caller either


@pytest.mark.parametrize("name", OVERRIDES)
def test_an_override_of_the_stores_is_refused(verified, tmp_path, name):
    done = _run(verified, tmp_path / "out", env={name: "x"})
    assert done.returncode == 2 and name in done.stderr and not (tmp_path / "out").exists()


def _incomplete(verified, tmp):
    report = json.loads(verified.report.read_text())
    (tmp / "v.json").write_text(json.dumps({**report, "verdict": "INCOMPLETE"}))
    return {"report": tmp / "v.json"}


def _old_report(verified, tmp):
    (tmp / "v.json").write_text(json.dumps({"skipped": 0, "nights": 74, "planned": 74}))
    return {"report": tmp / "v.json"}


def _cut_export(verified, tmp):
    return {"export": _rewrite(verified, "forecasts.csv", lambda f: f.iloc[1:])}


def _last_actual(verified, tmp):
    raw = pd.read_csv(verified.history["tmp"] / "fake.csv")
    raw.loc[(pd.Timestamp("2019-03-15") - pd.Timestamp("2017-01-01")).days - 1, "D2"] += 1
    raw.to_csv(tmp / "source.csv", index=False)
    return {"source": tmp / "source.csv"}


def _other_config(verified, tmp):
    ops = yaml.safe_load(Path(verified.history["cfg"]).read_text())
    ops["retraining"]["schedule_days"] = 10
    (tmp / "ops.yaml").write_text(yaml.safe_dump(ops))
    return {"config": tmp / "ops.yaml"}


@pytest.mark.parametrize("change", [_incomplete, _old_report, _cut_export, _last_actual, _other_config])
def test_only_the_verified_export_is_accepted(verified, tmp_path, change):
    done = _run(verified, tmp_path / "out", **change(verified, tmp_path))
    assert done.returncode == 2, done.stdout + done.stderr
    assert not (tmp_path / "out").exists()


def test_an_infinite_served_bound_is_never_averaged(verified, tmp_path):
    """Even with a report that calls the export COMPLETE, as an older verifier did for this one."""
    def edit(fc):
        fc.loc[(fc.target_date == "2019-03-15") & (fc.role == "champion"), "served_upper"] = float("inf")
        return fc

    export = _rewrite(verified, "forecasts.csv", edit)
    report = {**json.loads(verified.report.read_text()), "export_sha256": hashlib.sha256(export.read_bytes()).hexdigest()}
    (tmp_path / "v.json").write_text(json.dumps(report))
    done = _run(verified, tmp_path / "out", export=export, report=tmp_path / "v.json")
    assert done.returncode == 1 and "2019-03-15" in done.stderr, done.stdout + done.stderr
    assert not (tmp_path / "out").exists()
