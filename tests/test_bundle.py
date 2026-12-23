"""One sealed bundle from a synthetic Ridge history stored the way the Production servers store it."""

import json
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from test_production_2019 import ridge_history  # noqa: F401  (module fixture)

from bloodcast.ops.store import create_backup
from bloodcast.tracking import environment_snapshot
from bloodcast.artifacts import json_bytes

ROOT = Path(__file__).resolve().parents[1]
HEAD = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
MODEL = "platelet_total_forecast_x"
SECRET = "a-presenter-key-nobody-may-see"


def _sql(path, *statements):
    with sqlite3.connect(path) as con:
        for statement, args in statements:
            con.execute(statement, args)
    con.close()


def _volumes(history, root):  # noqa: F811
    """The three Production volumes as a clean release leaves them: proxied artifact addresses, one release, one row a night."""
    ops, tracking, prefect = root / "ops", root / "mlflow", root / "prefect"
    for folder in (ops, tracking, prefect / "prefect"):
        folder.mkdir(parents=True)
    shutil.copy(history["tmp"] / "ops" / "t.db", ops / "t.db")
    config = Path(history["cfg"]).read_bytes() + (history["tmp"] / "pipe.yaml").read_bytes()
    release = {"commit": HEAD, "dirty": False, "config_bundle_sha256": sha256(config).hexdigest(),
               "data_sha256": sha256((history["tmp"] / "fake.csv").read_bytes()).hexdigest(), "image_id": "sha256:" + "a" * 64,
               "environment_sha256": sha256(json_bytes(environment_snapshot())).hexdigest()}
    with sqlite3.connect(ops / "t.db") as con:
        con.execute("UPDATE forecasts SET flow_run_id = 'flow-' || target_date, git_head = ?", (HEAD,))
        con.execute("INSERT INTO night_runs (attempt_id, forecast_date, started_at, finished_at, status, flow_run_id)"
                    " SELECT 'a-' || target_date, target_date, MIN(issued_at), MAX(issued_at), 'ok', flow_run_id"
                    " FROM forecasts GROUP BY target_date ORDER BY target_date")
        nights = [run for (run,) in con.execute("SELECT flow_run_id FROM night_runs ORDER BY forecast_date")]
        for key, value in {"release": release, "releases": [release]}.items():
            con.execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (key, json.dumps(value)))
    con.close()
    shutil.copy(history["tmp"] / "mlflow.db", tracking / "mlflow.db")
    with sqlite3.connect(tracking / "mlflow.db") as con:
        con.execute("UPDATE params SET value = 'false' WHERE key = 'git_dirty'")
        con.execute("UPDATE params SET value = ? WHERE key = 'git_head'", (HEAD,))
        # longest first: `…/1` is also the start of `…/1-evaluations`
        for exp, location in con.execute("SELECT experiment_id, artifact_location FROM experiments"
                                         " ORDER BY length(artifact_location) DESC").fetchall():
            here = Path(location.removeprefix("file://"))
            if here.exists():
                shutil.copytree(here, tracking / "artifacts" / str(exp))
            for table, column in (("runs", "artifact_uri"), ("logged_models", "artifact_location"),
                                  ("model_versions", "storage_location"), ("experiments", "artifact_location")):
                con.execute(f"UPDATE {table} SET {column} = replace({column}, ?, ?)", (location, f"mlflow-artifacts:/{exp}"))
    con.close()
    with sqlite3.connect(prefect / "prefect" / "prefect.db") as con:
        con.execute("PRAGMA journal_mode = wal")  # as a real Prefect server leaves it
        con.execute("CREATE TABLE flow (id, name)")
        con.execute("CREATE TABLE flow_run (id, name, flow_id, state_type, state_name, expected_start_time, start_time,"
                    " end_time, parameters)")
        con.execute("CREATE TABLE log (timestamp, level, name, flow_run_id, task_run_id, message)")
        con.execute("INSERT INTO flow VALUES ('f', 'nightly')")
        for i, run in enumerate(nights):
            con.execute("INSERT INTO flow_run VALUES (?, ?, 'f', 'COMPLETED', 'Completed', 't', 't', 't', '{}')", (run, f"n{i}"))
        con.execute("INSERT INTO flow_run VALUES ('later', 'tick', 'f', 'SCHEDULED', 'Scheduled', 't', NULL, NULL, '{}')")
        con.execute("INSERT INTO log VALUES ('t', 20, 'prefect', ?, NULL, 'first night')", (nights[0],))
    con.close()
    return {"ops": ops, "mlflow": tracking, "prefect": prefect}


def _backup(volumes, root):
    create_backup(volumes, root / "copy")
    with tarfile.open(root / "backup.tar", "w") as archive:
        archive.add(root / "copy", arcname=".")
    return root / "backup.tar"


def _host_side(out):
    """What ./demo puts in the folder before the tool runs."""
    for name, text in (("logs/scheduler.log", "log"), ("images/bloodcast.tar.gz", "image"), ("images/images.txt", "bloodcast.tar.gz sha256:" + "a" * 64)):
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(text)
    subprocess.run(["git", "clone", "-q", "--bare", "--depth", "1", f"file://{ROOT}", str(out / "source.git")], check=True)


def _seal(history, backup, out, *extra, secrets=SECRET):  # noqa: F811
    wheel = out.parent / "dist"
    wheel.mkdir(exist_ok=True)
    (wheel / "bloodcast-0.1.0-py3-none-any.whl").write_text("wheel")
    return subprocess.run(
        [sys.executable, str(ROOT / "tools/make_bundle.py"), "--backup", str(backup), "--config", history["cfg"],
         "--out", str(out), "--wheels", str(wheel), *extra], input=secrets, capture_output=True, text=True, check=False)


@pytest.fixture(scope="module")
def sealed(ridge_history, tmp_path_factory):  # noqa: F811
    root = tmp_path_factory.mktemp("sealed")
    volumes = _volumes(ridge_history, root / "volumes")
    backup = _backup(volumes, root)
    out = root / "bundle"
    _host_side(out)
    done = _seal(ridge_history, backup, out)
    assert done.returncode == 0, done.stdout + done.stderr
    return {"history": ridge_history, "volumes": volumes, "backup": backup, "out": out, "stdout": done.stdout}


@pytest.fixture
def bundle(sealed, tmp_path):
    return shutil.copytree(sealed["out"], tmp_path / "bundle")


def _reproduce(*args):
    return subprocess.run([sys.executable, str(ROOT / "tools/reproduce_run.py"), *map(str, args)],
                          capture_output=True, text=True, check=False)


def test_a_complete_history_makes_a_complete_bundle(sealed):
    out = sealed["out"]
    for name in ("export.zip", "mlflow/mlflow.db", "prefect/flow_runs.json", "prefect/logs.json", "logs/scheduler.log",
                 "environment.json", "wheel/bloodcast-0.1.0-py3-none-any.whl", "images/bloodcast.tar.gz", "source.git/HEAD",
                 "runs.json", "verify.txt", "verify.json", "evaluation/summary.csv", "README.md", "SHA256SUMS"):
        assert (out / name).is_file(), name
    assert "RESULT: COMPLETE" in (out / "verify.txt").read_text()
    readme = (out / "README.md").read_text()
    assert "Trạng thái: ĐỦ BẰNG CHỨNG" in readme and "KHÔNG" not in readme.split("\n## ")[0]
    assert sha256(sealed["backup"].read_bytes()).hexdigest() in readme and "CC BY 4.0" in readme
    with sqlite3.connect(sealed["volumes"]["ops"] / "t.db") as con:
        (nights,) = con.execute("SELECT COUNT(*) FROM night_runs").fetchone()
    con.close()
    assert len(json.loads((out / "prefect/flow_runs.json").read_text())) == nights  # not the tick that never ran
    runs = json.loads((out / "runs.json").read_text())
    assert runs["export_sha256"] == sha256((out / "export.zip").read_bytes()).hexdigest() and len(runs["runs"]) > 5
    assert not list(out.rglob("prefect.db")) and not list(out.rglob("backup.tar"))


def test_a_moved_bundle_still_reproduces(sealed, bundle, tmp_path):
    moved = tmp_path / "ban sao khac"
    shutil.move(bundle, moved)
    before = (moved / "mlflow/mlflow.db").read_bytes()
    r = _reproduce("--bundle", moved, "--model", MODEL, "--version", "1")
    assert r.returncode == 0 and "RESULT: REPRODUCED" in r.stdout, r.stdout + r.stderr
    con = sqlite3.connect(moved / "mlflow/mlflow.db")
    (gate,) = con.execute("SELECT run_uuid FROM tags WHERE key = 'phase' AND value = 'quality_gate' LIMIT 1").fetchone()
    con.close()
    r = _reproduce("--bundle", moved, "--run-id", gate)
    assert r.returncode == 0 and "RESULT: REPRODUCED" in r.stdout, r.stdout + r.stderr
    assert (moved / "mlflow/mlflow.db").read_bytes() == before  # reading a bundle never changes it


def test_a_missing_file_is_named(bundle):
    state = json.loads(__import__("zipfile").ZipFile(bundle / "export.zip").read("state.json"))
    run_id = state["runs"]["1"]["run_id"]
    (gone,) = bundle.glob(f"mlflow/artifacts/*/{run_id}/artifacts/training.csv")
    gone.unlink()
    r = _reproduce("--bundle", bundle, "--model", MODEL, "--version", "1")
    assert r.returncode == 2 and "training.csv" in r.stdout and "not found in the bundle" in r.stdout, r.stdout + r.stderr
    shutil.rmtree(gone.parent)
    r = _reproduce("--bundle", bundle, "--model", MODEL, "--version", "1")
    assert r.returncode == 2 and "not found in the bundle" in r.stdout, r.stdout + r.stderr


def test_checksums_cover_every_file(bundle):
    def check():
        return subprocess.run(["sha256sum", "-c", "--quiet", "SHA256SUMS"], cwd=bundle, capture_output=True, text=True, check=False)

    listed = {line.split("  ", 1)[1] for line in (bundle / "SHA256SUMS").read_text().splitlines()}
    assert listed == {str(p.relative_to(bundle)) for p in bundle.rglob("*") if p.is_file()} - {"SHA256SUMS"}
    assert check().returncode == 0
    data = bytearray((bundle / "export.zip").read_bytes())
    data[100] ^= 1
    (bundle / "export.zip").write_bytes(data)
    assert check().returncode != 0 and "export.zip" in check().stdout


def test_a_clone_of_the_sealed_source_verifies(sealed, bundle, tmp_path):
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(bundle / "source.git"), str(clone)], check=True)
    r = subprocess.run([sys.executable, "tools/verify_production.py", "--export", str(bundle / "export.zip"), "--source",
                        str(next(bundle.glob("data/**/fake.csv"))), "--config", sealed["history"]["cfg"], "--mlflow-uri",
                        f"sqlite:///{bundle}/mlflow/mlflow.db", "--refit"], cwd=clone, capture_output=True, text=True, check=False)
    assert r.returncode == 0 and "RESULT: COMPLETE" in r.stdout, r.stdout + r.stderr


def test_a_setting_value_in_a_file_is_reported_without_showing_it(sealed, tmp_path):
    assert SECRET not in sealed["stdout"]
    assert not [p for p in sealed["out"].rglob("*") if p.is_file() and SECRET.encode() in p.read_bytes()]
    out = tmp_path / "bundle"
    _host_side(out)
    (out / "logs/api.log").write_text(f"key={SECRET}")
    r = _seal(sealed["history"], sealed["backup"], out)
    assert r.returncode == 1 and "logs/api.log" in r.stdout and SECRET not in r.stdout + r.stderr
    assert "KHÔNG ĐỦ BẰNG CHỨNG" in (out / "README.md").read_text()


def test_a_new_kernel_and_a_night_that_died_after_its_commit_still_seal(sealed, tmp_path):
    volumes = {k: Path(shutil.copytree(v, tmp_path / "volumes" / k)) for k, v in sealed["volumes"].items()}
    with sqlite3.connect(volumes["ops"] / "t.db") as con:
        (first,) = json.loads(con.execute("SELECT value FROM state WHERE key = 'releases'").fetchone()[0])
        later = {**first, "environment_sha256": "0" * 64}
        for key, value in {"release": later, "releases": [first, {**later, "at": "2026-12-24T01:02:03+00:00"}]}.items():
            con.execute("UPDATE state SET value = ? WHERE key = ?", (json.dumps(value), key))
    con.close()
    _sql(volumes["prefect"] / "prefect/prefect.db",
         ("UPDATE flow_run SET state_type = 'CRASHED' WHERE name IN ('n3', 'n9')", ()))
    out = tmp_path / "bundle"
    _host_side(out)
    r = _seal(sealed["history"], _backup(volumes, tmp_path), out)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "2026-12-24T01:02:03+00:00" in (out / "README.md").read_text()  # the change of host is said, not hidden


def test_a_history_known_to_be_incomplete_is_never_called_complete(sealed, tmp_path):
    out = tmp_path / "bundle"
    _host_side(out)
    (out / "missing.txt").write_text("no trace: 2019-02-03 champion\n")
    r = _seal(sealed["history"], sealed["backup"], out)
    readme = (out / "README.md").read_text()
    assert r.returncode == 1 and "KHÔNG ĐỦ BẰNG CHỨNG" in readme and "no trace: 2019-02-03 champion" in readme


@pytest.mark.parametrize("damage, says", [
    ("UPDATE forecasts SET forecast = forecast + 1 WHERE target_date = '2019-02-01'", "Kiểm chứng độc lập"),
    ("INSERT INTO night_runs (attempt_id, forecast_date, status) SELECT 'x' || forecast_date, forecast_date, 'ok' FROM night_runs",
     "Prefect"),
    ("UPDATE state SET value = replace(value, 'sha256:aaaa', 'sha256:bbbb') WHERE key IN ('release', 'releases')", "Đủ nhật ký, image"),
])
def test_a_failed_step_is_incomplete_and_nothing_is_compared(sealed, tmp_path, damage, says):
    volumes = {k: Path(shutil.copytree(v, tmp_path / "volumes" / k)) for k, v in sealed["volumes"].items()}
    _sql(volumes["ops"] / "t.db", (damage, ()))
    out = tmp_path / "bundle"
    _host_side(out)
    r = _seal(sealed["history"], _backup(volumes, tmp_path), out)
    assert r.returncode == 1 and any(line.startswith("LỖI") and says in line for line in r.stdout.splitlines()), r.stdout
    assert "Trạng thái: KHÔNG ĐỦ BẰNG CHỨNG" in (out / "README.md").read_text()
    assert not (out / "evaluation").exists() and (out / "SHA256SUMS").is_file()


def test_an_altered_backup_or_a_private_source_makes_no_bundle(sealed, tmp_path):
    out = tmp_path / "bundle"
    broken = tmp_path / "broken"
    shutil.copytree(sealed["backup"].parent / "copy", broken)
    (broken / "ops/t.db").write_bytes(b"x")
    with tarfile.open(tmp_path / "broken.tar", "w") as archive:
        archive.add(broken, arcname=".")
    r = _seal(sealed["history"], tmp_path / "broken.tar", out)
    assert r.returncode == 2 and "checksum differs" in r.stderr and not out.exists()

    ops = yaml.safe_load(Path(sealed["history"]["cfg"]).read_text())
    private = tmp_path / "hospital_ops.yaml"
    private.write_text(yaml.safe_dump(ops))
    r = _seal({**sealed["history"], "cfg": str(private)}, sealed["backup"], out)
    assert r.returncode == 2 and not out.exists()
