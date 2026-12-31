"""Operating the system: the Production configuration, store locking, consistent backup and restore, the flows
CLI and the demo script. Synthetic data only; nothing here reads the Zenodo file."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import contextlib
import hashlib
import os
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

from bloodcast import flows
from bloodcast.features import build_features
from bloodcast.ops import policies
from bloodcast.ops import store as store_mod
from bloodcast.ops.store import (
    BackupError,
    Store,
    create_backup,
    restore_backup,
    verify_backup,
)
from bloodcast.profiles import _diff
from bloodcast.sources import SourceData
from bloodcast.tracking import environment_snapshot

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / "configs/public/ops_zenodo_dev2018.yaml"
PROD = ROOT / "configs/public/ops_zenodo_prod2019.yaml"


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# --- Production configuration ------------------------------------------------------------------------------------


def _resolved(monkeypatch, tmp_path, year):
    """Policy C of the study as the study itself writes its configuration, with every number read from where it was decided."""
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    import run_policy_study as tool

    # The values name the version of the public file, which is not in git.
    known = _load(ROOT / "reports/thesis_study/2_selected_models.yaml")
    identity = {"data_dvc_md5": known["data_dvc_md5"], "data_dvc_folder_md5": "0" * 32, "data_sha256": "0" * 64}
    values = tool.resolve(year, tool.read(tool.CONFIG), tool.read(tool.study.CONFIG), tool.read(tool.THRESHOLDS), identity)
    config = tool.write_config(tmp_path / str(year), "C", values)
    return _load(config), _load(config.with_name("pipeline.yaml"))


@pytest.mark.parametrize(("path", "year"), [(PROD, 2019), (PROD.with_name("ops_zenodo_rehearsal2018.yaml"), 2018)])
def test_production_and_its_rehearsal_are_the_pool_of_the_study_and_choose_nothing_themselves(monkeypatch, tmp_path, path, year):
    running, (study, inputs) = _load(path), _resolved(monkeypatch, tmp_path, year)
    names = {"pipeline_config", "experiment", "registered_model", "store_dir", "store_name", "mlflow_tracking_uri"}
    ours = {k: running[k] for k in study if k not in (*names, "monitoring", "simulation")}
    assert ours == {k: v for k, v in study.items() if k in ours} and set(study) - set(ours) == {*names, "monitoring", "simulation"}
    assert [*running["policy"]["models"]] == [*study["policy"]["models"]]  # of two equal models the first one wins
    assert {k: running["simulation"][k] for k in ("start", "end")} == study["simulation"]
    # The one alert that acts is the one of the study. The others only tell people (tests/test_policies.py).
    assert running["monitoring"]["window_days"] == study["monitoring"]["window_days"] and running["monitoring"]["rules"]["upper_misses"] == study["monitoring"]["rules"]["upper_misses"]
    policies.check(running)
    pipeline = _load(ROOT / running["pipeline_config"])
    assert {**pipeline["features"], "holidays_file": Path(pipeline["features"]["holidays_file"]).name} == {**inputs["features"], "holidays_file": Path(inputs["features"]["holidays_file"]).name}
    assert pipeline["source"]["start_date"] == inputs["source"]["start_date"] and "validation" not in pipeline
    used = {c for spec in running["policy"]["models"].values() for c in [*spec["columns"], spec["target_anchor"]]}
    days = pd.date_range("2016-01-01", periods=200)
    made = build_features(pd.Series(50.0, days), pd.DataFrame(1.0, days, pipeline["features"]["exogenous"]), {**pipeline["features"], "holidays": _load(ROOT / pipeline["features"]["holidays_file"])["holidays"]})
    assert used <= set(made.columns)  # every predictor of every model is made each night


def test_production_has_its_own_store_and_generic_names():
    prod, dev = _load(PROD), _load(DEV)
    assert (prod["registered_model"], prod["experiment"], prod["store_name"]) == ("platelet-demand", "training", "prod_zenodo_2019")
    assert prod["tracing"] == {"inference_sample_rate": 1.0, "retention_days": None}
    assert prod["tracking_role"] == "production" and dev["tracking_role"] == "development"
    # Production and Dev never share a store or an MLflow server, so their experiments and models have the same names.
    for key in ("store_name", "mlflow_tracking_uri", "output_dir"):
        assert prod[key] != dev[key]
    # The day the source lacks is answered in writing, never let through by a number of allowed gaps.
    assert prod["simulation"]["answers"] == [{"day": "2019-03-01", "unknown": True, "by": "scripted-operator"}]


def test_dev_and_the_earlier_studies_start_from_the_approved_ridge_without_weather():
    public = ROOT / "configs/public"
    catalog = _load(public / "zenodo_candidates.yaml")
    ridge = catalog["candidates"]["ridge_resq"]
    assert ridge["status"] == "approved" and ridge["columns"] == ["roll_sum_7", "holiday_x_weekday"]
    earlier = [path.name for path in sorted(public.glob("ops_*.yaml")) if not _load(path).get("policy")]
    assert earlier == ["ops_zenodo_daily.yaml", "ops_zenodo_dev2018.yaml"]
    for name in earlier:
        assert _load(public / name)["model"] == ridge, name
    pipeline = _load(public / "zenodo_daily.yaml")
    for features in (pipeline["features"], catalog["features"]):
        assert features["exogenous"] == []
        assert features["rolling_sums"] == [7] and features["holiday_indicators"] is True
    used = {c for spec in catalog["candidates"].values() for c in spec["columns"]}
    assert not [c for c in used if c.startswith("exog_")]
    backtest = {m["name"]: m for m in pipeline["models"]}
    for q in (10, 50, 90):
        spec = backtest[f"ridge_q{q}"]
        assert spec["quantile"] == q / 100
        assert all(spec[k] == ridge[k] for k in ("kind", "params", "lookback_days", "columns"))


def test_the_selection_study_reads_no_weather(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "notebooks"))
    import _study_sources
    from bloodcast.sources import SourceData

    days = pd.date_range("2016-01-01", "2018-12-31")
    demand = pd.DataFrame({"date": days, "series": "platelet_total", "y": 1.0})
    weather = pd.DataFrame({"max_temp": 1.0}, index=days)
    monkeypatch.setattr(_study_sources, "load", lambda cfg: SourceData(demand=demand, exog=weather))
    assert _study_sources.zenodo_source(ROOT)[1] is None


def test_prod_config_header_states_the_2019_history_honestly():
    header = PROD.read_text(encoding="utf-8").split("pipeline_config:")[0]
    for commit in ("bebdd04", "bb19072", "7d37a41"):
        assert commit in header
    assert "06/12/2026" in header and "KHÔNG phải tập kiểm tra chưa từng thấy" in header
    assert "Không chỉnh bất cứ thứ gì theo kết quả 2019" in header


def test_only_production_configurations_may_reach_2019_rows():
    start = pd.Timestamp("2016-01-01")
    for path in (ROOT / "configs/public").glob("ops_*.yaml"):
        ops = _load(path)
        rows = ops.get("source_nrows")
        last = None if rows is None else start + pd.Timedelta(days=rows - 1)
        if path in (PROD, PROD.with_name("ops_zenodo_finetune2019.yaml"), PROD.with_name("ops_zenodo_auto2019.yaml"), ROOT / "configs/public/ops_zenodo_daily.yaml"):
            continue
        assert last is not None and last <= pd.Timestamp("2018-12-31"), f"{path.name} could read 2019 rows"
        assert last <= pd.Timestamp(ops["simulation"]["end"])
    prod = _load(PROD)
    assert start + pd.Timedelta(days=prod["source_nrows"] - 1) == pd.Timestamp(prod["simulation"]["end"])


def test_no_vietnamese_in_flows_and_alert_rules():
    vietnamese = re.compile("[ăâđêôơưáàảãạéèẻẽẹíìỉĩịóòỏõọúùủũụýỳỷỹỵ]", re.IGNORECASE)
    for name in ("src/bloodcast/flows.py", "docker/prometheus/alerts.yml"):
        assert not vietnamese.search((ROOT / name).read_text(encoding="utf-8")), name


# --- Store locking -----------------------------------------------------------------------------------------------


def test_store_connections_wait_for_the_lock(tmp_path, monkeypatch):
    path = tmp_path / "ops.db"
    writer = Store(path)
    assert writer.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 120_000
    writer.conn.commit()
    reader = Store(path, readonly=True)
    assert reader.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 120_000
    reader.conn.close()
    writer.close()

    # A second writer waits for the first instead of failing with "database is locked".
    monkeypatch.setattr(store_mod, "BUSY_TIMEOUT_SECONDS", 20)
    second = Store(path)
    held = threading.Event()

    def hold():
        first = Store(path)  # SQLite connections stay in the thread that made them
        with first.write():
            first.insert("state", {"key": "who", "value": '"first"'}, replace=True)
            held.set()
            time.sleep(1.5)
        first.conn.close()

    thread = threading.Thread(target=hold)
    thread.start()
    held.wait(5)
    started = time.monotonic()
    with second.write():
        second.insert("state", {"key": "who", "value": '"second"'}, replace=True)
    waited = time.monotonic() - started
    thread.join()
    assert waited >= 0.8
    assert second.get_state()["who"] == "second"
    second.conn.close()


# --- Backup and restore ------------------------------------------------------------------------------------------


def _fill(root: Path, marker: str) -> dict[str, Path]:
    ops, mlflow, prefect = root / "ops", root / "mlflow", root / "vol-prefect"
    (mlflow / "artifacts/1").mkdir(parents=True)
    (prefect / "prefect").mkdir(parents=True)
    ops.mkdir(parents=True)
    for db, table in ((ops / "prod.db", "t"), (mlflow / "mlflow.db", "runs"), (prefect / "prefect/prefect.db", "flow")):
        conn = sqlite3.connect(db)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(f"CREATE TABLE {table} (v TEXT)")
        conn.execute(f"INSERT INTO {table} VALUES (?)", (marker,))
        conn.commit()
        conn.close()
    (mlflow / "artifacts/1/model.bin").write_bytes(marker.encode() * 1000)
    return {"ops": ops, "mlflow": mlflow, "prefect": prefect}


def _read(parts: dict[str, Path]) -> dict:
    out = {}
    for name, rel, table in (("ops", "prod.db", "t"), ("mlflow", "mlflow.db", "runs"), ("prefect", "prefect/prefect.db", "flow")):
        conn = sqlite3.connect(parts[name] / rel)
        out[name] = conn.execute(f"SELECT v FROM {table}").fetchall()
        conn.close()
    out["artifact"] = (parts["mlflow"] / "artifacts/1/model.bin").read_bytes()[:5]
    return out


def _leftovers(parts):
    return [p for root in parts.values() for p in root.rglob(".restore-*")]


def test_backup_restore_round_trip_is_consistent_and_complete(tmp_path):
    live = _fill(tmp_path / "live", "before")
    # An open writer leaves -wal files; the snapshot must still be a single consistent file per database.
    held = sqlite3.connect(live["ops"] / "prod.db")
    held.execute("INSERT INTO t VALUES ('uncommitted-is-not-copied')")
    manifest = create_backup(live, tmp_path / "backup")
    held.rollback()
    held.close()
    assert not any(name.endswith(("-wal", "-shm")) for name in manifest["files"])
    assert set(manifest["parts"]) == {"ops", "mlflow", "prefect"}
    assert all(len(f["sha256"]) == 64 for f in manifest["files"].values())
    assert verify_backup(tmp_path / "backup")["created_at"]

    for root in live.values():  # the live system moves on after the backup
        for db in root.rglob("*.db"):
            conn = sqlite3.connect(db)
            table = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchone()[0]
            conn.execute(f"INSERT INTO {table} VALUES ('after')")
            conn.commit()
            conn.close()
    (live["mlflow"] / "artifacts/1/model.bin").write_bytes(b"after" * 10)
    (live["mlflow"] / "artifacts/2.txt").write_text("created after the backup")

    restored = restore_backup(tmp_path / "backup", live)
    assert sorted(restored) == ["mlflow", "ops", "prefect"]
    assert _read(live) == {
        "ops": [("before",)], "mlflow": [("before",)], "prefect": [("before",)], "artifact": b"befor",
    }
    assert not (live["mlflow"] / "artifacts/2.txt").exists()  # restored state, not a merge
    assert not _leftovers(live)


def test_corrupt_or_incomplete_backup_changes_nothing(tmp_path):
    live = _fill(tmp_path / "live", "live")
    create_backup(live, tmp_path / "backup")
    before = _read(live)
    snapshot = tmp_path / "state-before"
    shutil.copytree(tmp_path / "live", snapshot)

    def same_as_before():
        return all(
            a.read_bytes() == b.read_bytes() if a.is_file() else True
            for a in (tmp_path / "live").rglob("*")
            for b in [snapshot / a.relative_to(tmp_path / "live")]
        ) and sorted(str(p.relative_to(tmp_path / "live")) for p in (tmp_path / "live").rglob("*")) == sorted(
            str(p.relative_to(snapshot)) for p in snapshot.rglob("*")
        )

    # One flipped byte in the last part restored must stop the whole restore.
    target = tmp_path / "backup/mlflow/artifacts/1/model.bin"
    good = target.read_bytes()
    target.write_bytes(b"X" + good[1:])
    with pytest.raises(BackupError, match="checksum differs mlflow/artifacts/1/model.bin"):
        restore_backup(tmp_path / "backup", live)
    assert same_as_before() and _read(live) == before

    target.write_bytes(good)
    target.unlink()
    with pytest.raises(BackupError, match="missing mlflow/artifacts/1/model.bin"):
        restore_backup(tmp_path / "backup", live)
    target.write_bytes(good)
    (tmp_path / "backup/ops/extra.txt").write_text("not in the manifest")
    with pytest.raises(BackupError, match="unlisted ops/extra.txt"):
        restore_backup(tmp_path / "backup", live)
    (tmp_path / "backup/ops/extra.txt").unlink()
    (tmp_path / "backup/MANIFEST.json").write_text("{not json")
    with pytest.raises(BackupError, match="MANIFEST"):
        restore_backup(tmp_path / "backup", live)
    assert same_as_before() and not _leftovers(live)


def test_restore_needs_the_same_parts_and_keeps_an_empty_one(tmp_path):
    live = _fill(tmp_path / "live", "live")
    create_backup({"ops": live["ops"]}, tmp_path / "ops-only")
    before = _read(live)
    with pytest.raises(BackupError, match="does not contain .*mlflow.*prefect"):
        restore_backup(tmp_path / "ops-only", live)
    assert _read(live) == before and not _leftovers(live)

    empty = {"ops": live["ops"], "prefect": tmp_path / "empty"}
    empty["prefect"].mkdir()
    create_backup(empty, tmp_path / "with-empty")
    for older in (False, True):  # an older backup has no folder for an empty part
        if older:
            (tmp_path / "with-empty/prefect").rmdir()
        (empty["prefect"] / "later.txt").write_text("written after the backup")
        assert restore_backup(tmp_path / "with-empty", empty) == ["ops", "prefect"]
        assert list(empty["prefect"].iterdir()) == []


def test_cleanup_failure_after_the_swap_is_not_a_failed_restore(tmp_path, monkeypatch, capsys):
    live = _fill(tmp_path / "live", "before")
    create_backup(live, tmp_path / "backup")
    (live["mlflow"] / "artifacts/1/model.bin").write_bytes(b"after" * 10)

    def refuse(path, ignore_errors=False):
        raise OSError("read-only")

    monkeypatch.setattr(shutil, "rmtree", refuse)
    assert restore_backup(tmp_path / "backup", live) == ["mlflow", "ops", "prefect"]
    monkeypatch.undo()
    assert _read(live)["artifact"] == b"befor"
    assert "Restored, but" in capsys.readouterr().err


def test_failure_while_swapping_puts_every_part_back(tmp_path, monkeypatch):
    live = _fill(tmp_path / "live", "live")
    create_backup(live, tmp_path / "backup")
    for root in live.values():
        for db in root.rglob("*.db"):
            conn = sqlite3.connect(db)
            conn.execute(f"INSERT INTO {conn.execute('SELECT name FROM sqlite_master').fetchone()[0]} VALUES ('newer')")
            conn.commit()
            conn.close()
    before = _read(live)
    real, calls = Path.rename, {"n": 0}

    def flaky(self, target):
        calls["n"] += 1
        if calls["n"] == 5:  # some of the first part and none of the others have moved
            raise OSError("disk went away")
        return real(self, target)

    monkeypatch.setattr(Path, "rename", flaky)
    with pytest.raises(OSError, match="disk went away"):
        restore_backup(tmp_path / "backup", live)
    monkeypatch.undo()
    assert _read(live) == before
    assert not _leftovers(live)


def test_backup_cli_streams_a_tar_that_verifies_and_restores(tmp_path):
    live = _fill(tmp_path / "live", "cli")
    args = [a for name, root in live.items() for a in ("--part", f"{name}={root}")]
    run = lambda *a, **kw: subprocess.run([sys.executable, "-m", "bloodcast.ops.store", *a], capture_output=True, check=False, **kw)
    made = run("backup", *args)
    assert made.returncode == 0, made.stderr
    archive = made.stdout
    ok = run("verify", input=archive)
    assert ok.returncode == 0 and b"OK" in ok.stdout
    damaged = bytearray(archive)
    damaged[len(damaged) // 2] ^= 0xFF
    bad = run("verify", input=bytes(damaged))
    assert bad.returncode != 0
    shutil.rmtree(live["ops"])
    live["ops"].mkdir()
    back = run("restore", *args, input=archive)
    assert back.returncode == 0, back.stderr
    assert _read(live)["ops"] == [("cli",)]


# --- Flows CLI ---------------------------------------------------------------------------------------------------


def test_mode_defaults_to_ops_mode_and_rejects_anything_else(monkeypatch):
    monkeypatch.delenv("OPS_MODE", raising=False)
    assert flows._mode() == "replay"
    monkeypatch.setenv("OPS_MODE", "live")
    assert flows._mode() == "live"
    assert flows._mode("demo") == flows._mode("replay") == "replay"  # the old name keeps working
    monkeypatch.setenv("OPS_MODE", "weekly")
    with pytest.raises(SystemExit, match="OPS_MODE"):
        flows._mode()
    assert flows._deployment_name("nightly", "live") == "nightly/nightly-live"
    assert flows._deployment_name("rollback", "replay") == "rollback/rollback"
    with pytest.raises(SystemExit):
        flows._deployment_name("delete-everything", "replay")


def test_controls_and_challenger_log_a_result_the_cli_can_print(monkeypatch, tmp_path):
    logged = []
    fake_log = SimpleNamespace(info=lambda msg, *a: logged.append(msg % a if a else msg))
    monkeypatch.setattr(flows, "get_run_logger", lambda: fake_log)
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **kw: None)
    ctx = SimpleNamespace(
        store=SimpleNamespace(close=lambda: None, write=lambda: __import__("contextlib").nullcontext())
    )
    monkeypatch.setattr(flows, "_load", lambda config: ctx)

    def rollback(ctx, *, reason, operator):
        return {"restored": "1", "replaced": "2", "effective_from": "2019-03-04"}

    flows._control("cfg.yaml", rollback, reason="r", operator="An")
    result = [m for m in logged if m.startswith("RESULT ")]
    assert json.loads(result[-1].removeprefix("RESULT ")) == {
        "restored": "1", "replaced": "2", "effective_from": "2019-03-04",
    }

    seen = {}

    def propose(ctx, spec, reason):
        seen.update(spec=spec, reason=reason)
        return {"passed": True, "candidate_score": 1.0, "champion_score": 2.0, "gate_days": 28,
                "challenger": "3", "date": "2019-03-04"}

    catalog = tmp_path / "catalog.yaml"
    catalog.write_text(yaml.safe_dump({"candidates": {"ridge": {"status": "approved", "kind": "ridge_resq"}}}))
    monkeypatch.setattr(flows, "propose_challenger", propose)
    monkeypatch.setattr(flows, "CANDIDATE_CATALOG", str(catalog))
    flows.challenger_flow.fn("cfg.yaml", "ridge", "try ridge", "An")
    assert seen["reason"] == "try ridge (operator: An)" and seen["spec"]["kind"] == "ridge_resq"
    assert any(m.startswith("RESULT ") and '"challenger": "3"' in m for m in logged)


def test_production_proposals_come_only_from_the_committed_catalog(tmp_path, monkeypatch):
    import inspect

    catalog = tmp_path / "catalog.yaml"
    catalog.write_text(yaml.safe_dump({"candidates": {
        "ridge": {"status": "approved", "kind": "ridge_resq", "columns": ["a"]},
        "lasso": {"status": "proposed", "kind": "lasso_resq", "columns": ["a"]},
    }}))
    # The deployment exposes a catalog name, a reason and an operator; no path, no inline specification.
    assert list(inspect.signature(flows.challenger_flow.fn).parameters) == ["config", "candidate_name", "reason", "operator"]
    monkeypatch.setattr(flows, "CANDIDATE_CATALOG", str(catalog))
    for refused in ("lasso", "unknown", "../outside.yaml", "kind: ridge_resq"):
        with pytest.raises(ValueError):
            flows.challenger_flow.fn("cfg.yaml", refused)
    # `./demo propose` refuses anything that is not a catalog name before touching Docker.
    for refused in ("./my.yaml", "/etc/x.yaml", "my candidate", "a/b"):
        run = subprocess.run(["bash", str(ROOT / "demo"), "propose", refused], capture_output=True, text=True, cwd=ROOT, check=False)
        assert run.returncode == 1 and "commit" in run.stderr and "bàn làm việc" in run.stderr, refused


def _gate_context(cfg, data, store, state):
    """What the check reads of a night's context: the data that the night loaded, and the store."""
    y = pd.read_csv(data).iloc[:, -1].astype(float)
    demand = pd.DataFrame({"date": pd.date_range("2019-01-01", periods=len(y)), "series": "y", "y": y})
    return SimpleNamespace(
        data=SourceData(demand), identity={"data_sha256": flows.current_release(str(cfg))["data_sha256"]},
        store=SimpleNamespace(set_state=state.update, commit=lambda: None, query=store.query),
    )


def test_release_gate_records_new_commits_and_refuses_unrecorded_changes(tmp_path, monkeypatch):
    data = tmp_path / "data.csv"
    data.write_text("a\n1\n")
    pipe = tmp_path / "pipe.yaml"
    pipe.write_text(yaml.safe_dump({"source": {"path": str(data)}}))
    cfg = tmp_path / "ops.yaml"
    cfg.write_text(yaml.safe_dump({"pipeline_config": str(pipe)}))
    state = {}
    ctx = _gate_context(cfg, data, Store(tmp_path / "ops.db"), state)
    monkeypatch.delenv("BLOODCAST_ALLOW_DIRTY", raising=False)
    monkeypatch.delenv("BLOODCAST_RELEASE_NOTE", raising=False)
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40 + "-dirty")
    with pytest.raises(RuntimeError, match="uncommitted"):
        flows._release_gate(ctx, state, str(cfg), bootstrapping=True)
    monkeypatch.setenv("BLOODCAST_ALLOW_DIRTY", "1")
    flows._release_gate(ctx, state, str(cfg), bootstrapping=True)
    assert state["release"]["dirty"] is True and state["releases"][0]["note"] == "bootstrap"
    monkeypatch.delenv("BLOODCAST_ALLOW_DIRTY")
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "b" * 40)
    flows._release_gate(ctx, state, str(cfg))  # new commit, same configuration and data: recorded
    assert [r["commit"] for r in state["releases"]] == ["a" * 40, "b" * 40]
    flows._release_gate(ctx, state, str(cfg))  # same release again: nothing new
    assert len(state["releases"]) == 2
    assert len(state["release"]["environment_sha256"]) == 64
    monkeypatch.setenv("BLOODCAST_IMAGE_ID", "sha256:" + "c" * 64)
    environment_snapshot.cache_clear()
    flows._release_gate(ctx, state, str(cfg))  # the same commit in another image is another release
    environment_snapshot.cache_clear()
    assert state["releases"].pop()["image_id"] == "sha256:" + "c" * 64
    cfg.write_text(yaml.safe_dump({"pipeline_config": str(pipe), "changed": True}))
    with pytest.raises(RuntimeError, match="differs"):
        flows._release_gate(ctx, state, str(cfg))
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "decided on 2026-12-23")
    flows._release_gate(ctx, state, str(cfg))
    assert state["releases"][-1]["note"] == "decided on 2026-12-23" and len(state["releases"]) == 3


def test_release_gate_reads_a_store_with_the_old_name_of_the_configuration_hash(tmp_path, monkeypatch):
    data, pipe, cfg = tmp_path / "data.csv", tmp_path / "pipe.yaml", tmp_path / "ops.yaml"
    data.write_text("a\n1\n")
    pipe.write_text(yaml.safe_dump({"source": {"path": str(data)}}))
    cfg.write_text(yaml.safe_dump({"pipeline_config": str(pipe)}))
    monkeypatch.setenv("BLOODCAST_SOURCE_REVISION", "a" * 40)
    monkeypatch.delenv("BLOODCAST_RELEASE_NOTE", raising=False)
    now = flows.current_release(str(cfg))
    assert "config_sha256" not in now and len(now["config_bundle_sha256"]) == 64
    old = {**now, "config_sha256": now["config_bundle_sha256"]}
    del old["config_bundle_sha256"]
    state = {"release": old, "releases": [old]}
    ctx = _gate_context(cfg, data, Store(tmp_path / "ops.db"), state)
    flows._release_gate(ctx, state, str(cfg))
    assert len(state["releases"]) == 1  # the same release under the old name is not a new one
    cfg.write_text(yaml.safe_dump({"pipeline_config": str(pipe), "changed": True}))
    with pytest.raises(RuntimeError, match="differs"):
        flows._release_gate(ctx, state, str(cfg))


# --- Compose files and the demo script ---------------------------------------------------------------------------


def test_base_compose_works_without_the_overlay_and_pins_third_party_images():
    base = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    for name in ("api", "dashboard"):
        env = base[name]["environment"]
        assert env["PREFECT_API_URL"] == "http://prefect-server:4200/api"
        for key, port in (("OPERATIONS", "API_PORT:-8000"), ("PROMETHEUS", "PROMETHEUS_PORT:-9090"), ("MLFLOW", "MLFLOW_PORT:-5000")):
            assert f"${{{port}}}" in env[f"BLOODCAST_{key}_URL"] and "127.0.0.1" in env[f"BLOODCAST_{key}_URL"]
        # Operator links stay off in a base deployment, which may be public.
        assert env["BLOODCAST_PREFECT_URL"] == "${BLOODCAST_PREFECT_URL:-}"
    assert re.search(r"@sha256:[0-9a-f]{64}$", base["prometheus"]["image"])
    # Grafana is built from docker/grafana, whose base image is pinned by digest; it reads the operations store read-only.
    assert base["grafana"]["build"]["context"] == "docker/grafana"
    assert re.search(r"^FROM grafana/grafana:\S+@sha256:[0-9a-f]{64}", (ROOT / "docker/grafana/Dockerfile").read_text(), re.M)
    assert "ops-data:/ops:ro" in base["grafana"]["volumes"]
    assert base["maintenance"]["profiles"] == ["maintenance"]
    assert {v.split(":")[0] for v in base["maintenance"]["volumes"]} == {
        "ops-data", "mlflow-data", "mlflow-dev-data", "prefect-data",
    }
    # Two MLflow servers, two volumes, no shared store; the networks keep the writers apart.
    assert base["mlflow"]["volumes"] == ["mlflow-data:/mlflow"] and base["mlflow-dev"]["volumes"] == ["mlflow-dev-data:/mlflow"]
    assert "mlflow-data" not in str(base["mlflow-dev"]) and "5001" in str(base["mlflow-dev"]["ports"])
    assert base["mlflow"]["networks"] == ["prod"] and base["mlflow-dev"]["networks"] == ["bench"]
    for name in ("scheduler", "bootstrap", "prefect-server"):
        assert base[name]["networks"] == ["prod"]
    assert "prod" not in base["api"]["networks"] and "bench" not in base["scheduler"]["networks"]
    assert base["api"]["environment"]["MLFLOW_TRACKING_URI"] == "http://mlflow-dev:5000"
    assert base["scheduler"]["environment"]["MLFLOW_TRACKING_URI"] == "http://mlflow:5000"
    for name in ("bootstrap", "scheduler"):  # step timings of each night reach the Prefect run log
        assert base[name]["environment"]["PREFECT_LOGGING_EXTRA_LOGGERS"] == "bloodcast"
    # Nothing the base file needs comes from the overlay.
    assert "BLOODCAST_DEMO_CONTROLS" not in json.dumps(base)


def test_demo_script_help_lists_every_operation_in_vietnamese():
    assert subprocess.run(["bash", "-n", str(ROOT / "demo")], check=False).returncode == 0
    out = subprocess.run(["bash", str(ROOT / "demo")], capture_output=True, text=True, cwd=ROOT, check=False)
    assert out.returncode == 0
    commands = ("up", "open", "status", "pause", "resume", "rollback", "propose", "logs", "speed",
                "study", "export", "verify", "backup", "restore", "key", "check", "down", "reset")
    for command in commands:
        assert re.search(rf"^  {command}\b", out.stdout, re.MULTILINE), command
    assert "Bảo trì Production" in out.stdout and "--yes" in out.stdout
    assert not re.search(r"^  night\b", out.stdout, re.MULTILINE)  # Production advances only on its schedule
    assert subprocess.run(["bash", str(ROOT / "demo"), "nonsense"], capture_output=True, cwd=ROOT, check=False).returncode == 2


# --- Night log ---------------------------------------------------------------------------------------------------


def _night_context(store, tmp_path):
    """A night stores its data file as a DVC version before it forecasts, so it needs a real file."""
    data = tmp_path / "data.csv"
    data.write_text("a\n1\n")
    return SimpleNamespace(store=store, pcfg={"source": {"path": str(data)}},
                           identity={"data_sha256": hashlib.sha256(data.read_bytes()).hexdigest()})


def test_night_log_records_each_attempt_outside_the_nights_own_transaction(tmp_path, monkeypatch):
    path = tmp_path / "ops.db"
    store = Store(path)
    ctx = _night_context(store, tmp_path)
    monkeypatch.setattr(flows, "run_day", lambda ctx, day: {"date": day})
    assert flows.night.fn(ctx, "2019-01-01") == {"date": "2019-01-01"}

    def broken(ctx, day):
        raise ValueError("model file unreadable\nsecond line is not kept")

    monkeypatch.setattr(flows, "run_day", broken)
    with pytest.raises(ValueError, match="unreadable"):
        flows.night.fn(ctx, "2019-01-02")
    # A killed night: the start was written, the end never is. A newer attempt makes it "interrupted".
    killed = store_mod.night_started(path, "2019-01-02")
    assert killed[0]
    monkeypatch.setattr(flows, "run_day", lambda ctx, day: {"date": day})
    flows.night.fn(ctx, "2019-01-02")
    rows = store.query(store_mod.NIGHT_RUNS_SQL)
    assert [(r["forecast_date"], r["status"]) for r in rows] == [
        ("2019-01-01", "ok"), ("2019-01-02", "failed"), ("2019-01-02", "interrupted"), ("2019-01-02", "ok"),
    ]
    failed = rows[1]
    assert failed["error_class"] == "ValueError" and failed["error_message"] == "model file unreadable"
    assert rows[0]["seconds"] >= 0 and rows[0]["started_at"] <= rows[0]["finished_at"]
    assert rows[2]["finished_at"] is None
    store.close()


def test_a_process_killed_after_the_commit_leaves_a_success_without_an_end(tmp_path):
    path = tmp_path / "ops.db"
    store = Store(path)
    attempt = store_mod.night_started(path, "2019-01-01", "flow-1")
    with store.write():
        store_mod.night_committed(store, attempt)
    unlogged = ("late", "2026-01-01T00:00:00+00:00", "2019-01-02", "flow-1", 0.0)  # its start row was never written
    with store.write():
        store_mod.night_committed(store, unlogged)
    assert store_mod.close_stale_attempts(path) == 0
    rows = store.query("SELECT * FROM night_runs ORDER BY rowid")
    assert [(r["status"], r["finished_at"], r["flow_run_id"]) for r in rows] == [("ok", None, "flow-1")] * 2
    assert all("end not recorded" in r["error_message"] for r in rows)
    store_mod.night_finished(path, attempt)
    done = store.query("SELECT * FROM night_runs ORDER BY rowid")[0]
    assert done["status"] == "ok" and done["finished_at"] and done["error_message"] is None
    store.close()


def test_night_log_never_hides_the_original_error_or_fails_a_good_night(tmp_path, monkeypatch):
    store = Store(tmp_path / "ops.db")
    ctx = _night_context(store, tmp_path)
    monkeypatch.setattr(store_mod.sqlite3, "connect", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    monkeypatch.setattr(flows, "run_day", lambda ctx, day: {"date": day})
    assert flows.night.fn(ctx, "2019-01-01") == {"date": "2019-01-01"}  # a good night survives a broken log

    def broken(ctx, day):
        raise KeyError("original")

    monkeypatch.setattr(flows, "run_day", broken)
    with pytest.raises(KeyError, match="original"):
        flows.night.fn(ctx, "2019-01-02")


def test_old_stores_open_read_only_and_gain_the_table_on_the_next_write(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT)")
    conn.commit()
    conn.close()
    reader = Store(path, readonly=True)  # opens; the table is simply absent
    assert reader.get_state() == {}
    with pytest.raises(sqlite3.OperationalError):
        reader.query("SELECT * FROM night_runs")
    reader.conn.close()
    assert store_mod.night_started(path, "2019-01-01")[0]
    reader = Store(path, readonly=True)
    assert len(reader.query("SELECT * FROM night_runs")) == 1
    reader.conn.close()


def test_a_night_that_cannot_even_write_its_start_row_still_shows_when_it_fails(tmp_path, monkeypatch):
    path = tmp_path / "ops.db"
    store = Store(path)
    store.conn.commit()
    monkeypatch.setattr(store_mod, "NIGHT_LOG_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(store_mod, "NIGHT_LOG_END_TIMEOUT_SECONDS", 20)
    holder = sqlite3.connect(path, timeout=1, check_same_thread=False)
    holder.execute("BEGIN IMMEDIATE")  # another writer holds the store
    threading.Timer(1.0, holder.rollback).start()
    ctx = _night_context(store, tmp_path)

    def lock_timeout(ctx, day):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(flows, "run_day", lock_timeout)
    with pytest.raises(sqlite3.OperationalError):
        flows.night.fn(ctx, "2019-01-05")
    rows = Store(path, readonly=True).query(store_mod.NIGHT_RUNS_SQL)
    assert [(r["forecast_date"], r["status"], r["error_class"]) for r in rows] == [
        ("2019-01-05", "failed", "OperationalError")
    ]


def test_the_scheduler_offers_no_job_that_can_reset_the_store(monkeypatch):
    """`bootstrap` with if_empty=false deletes the history; it runs only as its own one-off service."""
    import prefect

    from bloodcast import flows

    served = []
    monkeypatch.setattr(prefect, "serve", lambda *deployments, **_: served.extend(deployments))
    monkeypatch.setattr(flows, "_store_schedule", lambda *_: None)
    monkeypatch.setattr(flows, "_before_serving", lambda: True)
    monkeypatch.setattr("sys.argv", ["flows", "serve", "--config", str(PROD), "--mode", "demo"])
    flows.main()
    assert {d.name for d in served} == {"nightly-replay", "challenger", "rollback", "pause", "resume", "trace-retention"}
    assert {d.name: d.paused for d in served}["nightly-replay"] is True
    assert "bootstrap" not in flows.DEPLOYMENTS

    calls = []
    monkeypatch.setattr(flows.verify_flow, "serve", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr("sys.argv", ["flows", "serve-verify"])
    flows.main()
    assert len(calls) == 1 and calls[0]["name"] == "verify" and calls[0]["limit"] == 1
    assert not flows.verify_flow.parameters.properties


def test_the_fine_tuning_option_differs_from_production_only_in_the_way_lightgbm_is_updated():
    """The studies, AWS and ./demo fit all seven models again. Fine-tuning is chosen by PROD_CONFIG in a history of its own."""
    local, prod = _load(PROD.with_name("ops_zenodo_finetune2019.yaml")), _load(PROD)
    assert local["policy"].pop("finetune") == {"lightgbm": 10} and local == prod and "finetune" not in prod["policy"]
    assert 'config = "configs/public/ops_zenodo_auto2019.yaml"' in (ROOT / "infra/ecs/task/main.tf").read_text() and "finetune2019" not in (ROOT / "infra/ecs/make-history.sh").read_text()
    assert (ROOT / "demo").read_text().count("DEFAULT_PROD_CONFIG=${PROD_CONFIG:-configs/public/ops_zenodo_prod2019.yaml}") == 1


def test_the_rehearsal_is_production_on_another_year():
    rehearsal = _load(PROD.with_name("ops_zenodo_rehearsal2018.yaml"))
    prod = _load(PROD)
    assert set(_diff(prod, rehearsal, set())) == {
        "display.data_source", "source_nrows", "initial_validation.start", "initial_validation.end",
        "simulation.start", "simulation.end", "simulation.answers", "store_name", "output_dir",
        "mlflow_tracking_uri",
    }
    assert "answers" not in rehearsal["simulation"]  # 2018 lacks no day
    assert rehearsal["source_nrows"] == 1096  # cannot read 2019


def test_staging_is_a_separate_stack_on_the_rehearsal_year(tmp_path):
    """`./demo staging ...` shares no project, image, port or settings file with the real stack."""
    def settings(*words, **variables):
        work = tmp_path / ("staging" if words else "chosen" if variables else "real")
        work.mkdir()
        script = (ROOT / "demo").read_text(encoding="utf-8")
        head = script[: script.index("\ncheck_prod_config() {")]
        head = head.replace('cd "$(dirname "${BASH_SOURCE[0]}")"', f'cd "{work}"')
        tail = 'free() { return 0; }\nwrite_settings\necho "$PROJECT $SETTINGS"\n'
        run = work / "head.sh"
        run.write_text(head + "\n" + tail, encoding="utf-8")
        out = subprocess.run(["bash", str(run), *words, "up"], capture_output=True, text=True, check=True, env={**{k: v for k, v in os.environ.items() if k != "PROD_CONFIG"}, **variables}).stdout.split()
        lines = (work / out[1]).read_text(encoding="utf-8").splitlines()
        return out, dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))

    (real, real_env), (staging, staging_env) = settings(), settings("staging")
    assert real == ["bloodcast-demo", ".env.demo"] and staging == ["bloodcast-staging", ".env.staging"]
    assert real_env["PROD_CONFIG"].endswith("ops_zenodo_prod2019.yaml")
    assert staging_env["PROD_CONFIG"].endswith("ops_zenodo_rehearsal2018.yaml")
    option = "configs/public/ops_zenodo_finetune2019.yaml"  # docs/van-hanh.md: how fine-tuning is chosen
    assert settings(PROD_CONFIG=option)[1]["PROD_CONFIG"] == option
    for key in ("BLOODCAST_IMAGE", "BLOODCAST_GRAFANA_IMAGE", *(k for k in real_env if k.endswith("_PORT"))):
        assert real_env[key] != staging_env[key], key


def test_pausing_drops_overdue_ticks_but_waits_for_real_work(monkeypatch):
    """After an outage the queue holds many overdue nightly ticks. A tick carries no data (the store says which night
    is next), so a pause drops them; it still waits for a running night and for anything an operator submitted."""
    from contextlib import nullcontext
    from types import SimpleNamespace as NS

    from bloodcast import flows

    past = datetime.now(UTC) - timedelta(minutes=5)

    def run(name, state, auto, deployment="n"):
        return NS(id=name, name=name, state=NS(type=NS(name=state)), auto_scheduled=auto, deployment_id=deployment,
                  expected_start_time=past, infrastructure_pid=None)

    class Client:
        runs = [run("late1", "SCHEDULED", True), run("late2", "SCHEDULED", True), run("night", "RUNNING", True),
                run("rollback", "SCHEDULED", False, "r"), run("submitted", "SCHEDULED", False)]
        paused = False

        def pause_deployment(self, _):
            self.paused = True

        def create_variable(self, variable):
            assert not self.paused and variable.name == flows.HOLD  # a restart must find the pause on record
            self.held = True

        def read_flow_runs(self, **_):
            return list(self.runs)

        def delete_flow_run(self, id):
            assert self.paused
            self.runs = [r for r in self.runs if r.id != id]

    client = Client()
    monkeypatch.setattr(flows, "_client", lambda: nullcontext(client))
    monkeypatch.setattr(flows, "_nightly", lambda *_: NS(id="n"))
    monkeypatch.setattr(flows, "_abandoned", lambda _: False)

    def finish_one(_):
        client.runs = client.runs[1:]

    monkeypatch.setattr(flows.time, "sleep", finish_one)
    assert flows.quiesce("replay", timeout=0) == 2
    assert client.held
    assert [r.name for r in client.runs] == ["night", "rollback", "submitted"]
    client.paused = False
    assert flows.quiesce("replay", timeout=60) == 0 and client.runs == []


def test_pausing_sees_a_night_behind_many_ticks_and_never_ends_a_live_one(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace as NS

    from bloodcast import flows

    started = datetime.now(UTC) - timedelta(days=2)
    monkeypatch.setattr(flows, "_container_started", lambda: started)

    def run(name, state, pid=None, age=timedelta(days=1)):
        stamp = datetime.now(UTC) - age
        return NS(id=name, name=name, state=NS(type=NS(name=state), timestamp=stamp), auto_scheduled=True,
                  deployment_id="n", expected_start_time=stamp, infrastructure_pid=pid)

    class Client:
        runs = [*(run(f"late{n}", "SCHEDULED") for n in range(50)), run("night", "RUNNING")]
        crashed = []

        def pause_deployment(self, _):
            pass

        def create_variable(self, _):
            pass

        def read_flow_runs(self, offset=0, **_):
            return self.runs[offset:offset + 20]

        def delete_flow_run(self, id):
            self.runs = [r for r in self.runs if r.id != id]

        def set_flow_run_state(self, id, *_, **__):
            self.crashed.append(id)
            self.delete_flow_run(id)

    client = Client()
    monkeypatch.setattr(flows, "_client", lambda: nullcontext(client))
    monkeypatch.setattr(flows, "_nightly", lambda *_: NS(id="n"))
    assert flows.quiesce("replay", timeout=0) == 2  # running for a day with no recorded process: still alive
    assert [r.name for r in client.runs] == ["night"] and client.crashed == []

    # Dead for certain: its process is gone, or it last moved before this container started.
    client.runs = [run("gone", "RUNNING", pid="host:999999999"), run("before", "PENDING", age=timedelta(days=3))]
    assert flows.quiesce("replay", timeout=0) == 0 and client.crashed == ["gone", "before"]


def test_container_start_is_in_the_past():
    from bloodcast import flows

    assert datetime(2020, 1, 1, tzinfo=UTC) < flows._container_started() < datetime.now(UTC)


def test_an_operator_command_waits_for_one_night_not_for_every_overdue_tick(monkeypatch):
    """After an outage a rollback used to wait behind every overdue nightly tick. One tick is kept, so the night that is
    due still runs (a live schedule has one a day); ticks due after the command and other operator work are untouched."""
    from contextlib import nullcontext
    from types import SimpleNamespace as NS

    from bloodcast import flows

    now = datetime.now(UTC)

    def run(name, state, minutes, auto=True, deployment="n"):
        due = now + timedelta(minutes=minutes)
        return NS(id=name, name=name, auto_scheduled=auto, deployment_id=deployment, expected_start_time=due,
                  infrastructure_pid=None, start_time=due, end_time=due,
                  state=NS(type=NS(name=state), name=state, message=None, timestamp=now,
                           is_final=lambda: state == "COMPLETED", is_completed=lambda: state == "COMPLETED"))

    class Client:
        def __init__(self, runs):
            self.runs, self.rollback = runs, None

        def read_deployment_by_name(self, _):
            return NS(id="r")

        def create_flow_run_from_deployment(self, *_, **__):
            self.rollback = run("rollback", "SCHEDULED", 0, auto=False, deployment="r")
            self.runs.append(self.rollback)
            return self.rollback

        def read_flow_run(self, _):
            return self.rollback

        def read_flow_runs(self, sort=None, limit=50, **_):
            assert sort is not None  # without an order, 200 future ticks can hide the overdue ones
            return sorted(self.runs, key=lambda r: r.expected_start_time)[:limit]

        def delete_flow_run(self, id):
            self.runs = [r for r in self.runs if r.id != id]

    late = [run(f"late{n:02d}", "SCHEDULED", n - 100) for n in range(60)]
    client = Client([run("night", "RUNNING", -200), *late, run("pause", "SCHEDULED", -50, auto=False, deployment="p"),
                     run("tomorrow", "SCHEDULED", 30)])
    monkeypatch.setattr(flows, "_client", lambda: nullcontext(client))
    monkeypatch.setattr(flows, "_nightly", lambda *_: NS(id="n"))
    monkeypatch.setattr(flows, "_abandoned", lambda _: False)
    monkeypatch.setattr(flows, "_flow_run_logs", lambda *_: [])
    polls = []

    def wait(_):
        polls.append(1)
        if len(polls) == 3:
            client.rollback = run("rollback", "COMPLETED", 0, auto=False, deployment="r")

    monkeypatch.setattr(flows.time, "sleep", wait)
    assert flows.submit("rollback", {}, "demo", timeout=60) == 0
    assert {r.name for r in client.runs} == {"night", "late59", "pause", "tomorrow", "rollback"}


@pytest.mark.parametrize("status, skipped, line, name", [
    (0, 0, "RESULT: COMPLETE: 18 passed", "Completed"),
    (3, 0, "RESULT: INCOMPLETE: 18 passed", "Incomplete"),
    (3, 1, "RESULT: INCOMPLETE: 1 skipped", None),
    (1, 0, "RESULT: FAILED: 17 passed, 1 failed", None),
    (2, 0, "cannot read the Production MLflow", None),
])
def test_verify_runs_the_independent_checker_and_publishes_its_report(monkeypatch, tmp_path, status, skipped, line, name):
    """The job only starts the checker (which shares no code with the system) and never turns its verdict into a pass."""
    from bloodcast.ops.store import Store

    ops = _load(PROD.with_name("ops_zenodo_rehearsal2018.yaml"))
    store = Store(tmp_path / f"{ops['store_name']}.db")
    with store.write():
        store.set_state({"last_run_day": "2018-05-18"})
    store.close()
    checker = tmp_path / "checker.py"
    checker.write_text(
        "import sys, zipfile, json, pathlib\n"
        "args = [arg for arg in sys.argv[1:] if arg != '--refit']\n"
        "a = dict(zip(args[::2], args[1::2]))\n"
        "print(json.loads(zipfile.ZipFile(a['--export']).read('state.json'))['last_run_day'], a['--mlflow-uri'],\n"
        "      a['--source'], a['--git-dir'], '--refit' in sys.argv)\n"
        f"pathlib.Path(a['--report-json']).write_text(json.dumps(dict(skipped={skipped}, nights=1, planned=365)))\n"
        f"print({line!r})\nsys.exit({status})\n"
    )
    reports, logged = [], []
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(tmp_path))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    monkeypatch.setattr(flows, "VERIFIER", str(checker))
    monkeypatch.setattr(flows, "RELEASE_GIT_DIR", str(tmp_path))
    monkeypatch.setattr(flows, "create_markdown_artifact", lambda **kw: reports.append(kw))
    monkeypatch.setattr(flows, "get_run_logger", lambda: SimpleNamespace(
        info=lambda msg, *a: logged.append(msg % a if a else msg)))
    monkeypatch.setenv("OPS_CONFIG", str(PROD.with_name("ops_zenodo_rehearsal2018.yaml")))
    if name is None:
        with pytest.raises(RuntimeError, match=re.escape(line)):
            flows.verify_flow.fn()
    else:
        state = flows.verify_flow.fn()
        assert state.is_completed() and state.name == name
    assert reports[0]["key"] == "verification" and line in reports[0]["markdown"]
    source = _load(ROOT / ops["pipeline_config"])["source"]["path"]
    assert f"2018-05-18 http://mlflow:5000 {source} {tmp_path} True" in reports[0]["markdown"]


@pytest.mark.parametrize("finishes", [True, False])
def test_verify_snapshot_waits_for_published_evidence(monkeypatch, tmp_path, finishes):
    from bloodcast.ops.store import Store, night_finished, night_started

    path = tmp_path / "ops.db"
    store = Store(path)
    day = "2018-05-18"
    with store.write():
        store.set_state({"last_run_day": day, "outcomes_pending": ["1"]})
    attempt = night_started(path, day)
    clock = iter([0, 60] if not finishes else [0, 0, 10])
    waits = []

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 1:
            with store.write():
                store.set_state({"outcomes_pending": []})
        else:
            night_finished(path, attempt)

    monkeypatch.setattr(flows, "time", SimpleNamespace(monotonic=lambda: next(clock), sleep=wait))
    if finishes:
        assert flows._verification_snapshot(str(path)) == flows.export_zip(path)
        assert waits == [2, 2]
    else:
        with pytest.raises(RuntimeError, match="unfinished night or MLflow evidence"):
            flows._verification_snapshot(str(path))
        assert not waits
    store.close()


def test_verify_submit_returns_incomplete_before_prefect_flushes_logs(monkeypatch, capsys):
    from prefect.states import Completed

    state = Completed(name="Incomplete", message="18 passed; 207 of 365 nights")
    run = SimpleNamespace(id="run", state=state, name="verify-run", start_time=None, end_time=None)
    client = SimpleNamespace(
        read_deployment_by_name=lambda name: SimpleNamespace(id=name),
        create_flow_run_from_deployment=lambda deployment_id, parameters: run,
        read_flow_run=lambda id: run,
    )
    monkeypatch.setattr(flows, "_client", lambda: contextlib.nullcontext(client))
    monkeypatch.setattr(flows, "_flow_run_logs", lambda *_: [])
    monkeypatch.setattr(flows, "_nightly", lambda *_: pytest.fail("verify must leave the nightly queue alone"))
    assert flows.submit("verify", {}, "demo", timeout=60) == 3
    out = json.loads(capsys.readouterr().out)
    assert out["deployment"] == "verify/verify"
    assert out["state"] == "Incomplete"
    assert out["result"] == {"verdict": state.message, "exit_status": 3}


def test_the_verifier_can_look_up_release_commits_from_a_read_only_runner():
    overlay = _load(ROOT / "docker-compose.demo.yml")["services"]
    for service in ("scheduler", "verifier"):
        assert "${BLOODCAST_GIT_DIR:-./.git}:/release.git:ro" in overlay[service]["volumes"]
    verifier = _load(ROOT / "docker-compose.yml")["services"]["verifier"]
    assert "ops-data:/ops:ro" in verifier["volumes"]
    assert verifier["networks"] == ["prod"]
    assert flows.RELEASE_GIT_DIR == "/release.git"


def test_the_image_has_git_for_the_release_check():
    """Without git the checker skips the release check, and a full, correct year could never be COMPLETE."""
    runtime = (ROOT / "docker/Dockerfile").read_text(encoding="utf-8").rsplit("\nFROM ", 1)[1]
    assert re.search(r"apt-get install [^&]*\bgit\b", runtime)


def test_a_reviewed_change_needs_no_note_and_any_other_does(tmp_path, monkeypatch):
    """An automatic deployment to AWS has no note, so a change that was reviewed as code is listed beside the configuration."""
    assert (yaml.safe_load((ROOT / flows.ACCEPTED_CHANGES).read_text(encoding="utf-8")) or []) == []  # a change of design is never one of them
    monkeypatch.chdir(tmp_path)
    listed = tmp_path / flows.ACCEPTED_CHANGES
    listed.parent.mkdir(parents=True)
    listed.write_text(yaml.safe_dump([{"from": "a" * 64, "to": "b" * 64, "reason": "only the names changed"}]))
    assert flows._accepted_change("a" * 64, "b" * 64) == "only the names changed"
    assert flows._accepted_change("0" * 64, "b" * 64) == flows._accepted_change("b" * 64, "a" * 64) == flows._accepted_change("b" * 64, "b" * 64) == ""
