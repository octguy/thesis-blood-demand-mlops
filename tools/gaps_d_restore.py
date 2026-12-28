"""G14. Restore the public O2 history in isolation. See docs/ket-qua-bo-sung-D.md."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch

from gaps_d import LOCK, OUT, ROOT, write

PROD = "prod_zenodo_2019"
CONFIG = "configs/public/ops_zenodo_prod2019.yaml"
DATA = "All16-19_feature+demand.csv"
PARTS = ("ops", "mlflow", "mlflow-dev", "prefect")
PG_IMAGE = "postgres:18-alpine@sha256:8b91ad9fee480dd9c050dd82285299bd6922db2a7cf19afb00fdb936ec561ce5"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare(home, history):
    from bloodcast.ops.store import verify_backup

    if any(os.environ.get(key) for key in ("BLOODCAST_STORE_URL", "BLOODCAST_READER_PASSWORD", "MLFLOW_TRACKING_URI",
                                          "PREFECT_API_URL", "PREFECT_API_DATABASE_CONNECTION_URL",
                                          "PREFECT_SERVER_DATABASE_CONNECTION_URL")):
        raise SystemExit("Unset external service settings before this local drill")
    if digest((history / "MANIFEST.json").read_bytes()) != "19372a07333bbc8023508236bc78c30ae51fc9797f712855382c9a4241733847":
        raise ValueError("Expected the O2 public history through November 2019")
    verify_backup(history)
    os.chdir(home)
    Path("configs").symlink_to(ROOT / "configs")
    Path("reports").symlink_to(ROOT / "reports")
    folder = Path("data/external/zenodo_procurement/extracted/data+code")
    folder.mkdir(parents=True)
    (folder / DATA).symlink_to(history / "source" / DATA)
    os.environ.update(OPS_CONFIG=CONFIG, BLOODCAST_STORE_DIR=str(home / "ops"), PREFECT_HOME=str(home / "prefect"),
                      PREFECT_SERVER_ANALYTICS_ENABLED="false", MLFLOW_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1")


def correction():
    from bloodcast.ops.entry import save

    row = save(CONFIG, "2019-11-30", 15, 65, by="simulation", reason="typing")
    assert row["action"] == "correct" and row["used_from"] == "2019-12-01"


def demo_source(home, history):
    from init_demo_env import init_demo_env
    from prefect import flow

    for part in ("ops", "mlflow"):
        shutil.copytree(history / part, home / part)
    correction()
    dev = home / "mlflow-dev"
    dev.mkdir()
    os.environ.update(MLFLOW_TRACKING_URI=f"sqlite:///{dev}/mlflow.db", _MLFLOW_SERVER_ARTIFACT_ROOT=str(dev / "artifacts"))
    flow(init_demo_env, name="g14-dev", persist_result=False)("configs/public/ops_zenodo_dev2018.yaml", home / "ops",
                                                            dev_milestone="2018-01-01")


def build_demo(work, history):
    # Wait for the ephemeral Prefect server and all logging threads to exit before taking the snapshot.
    ready = work / "seed.txt"
    if not ready.exists():
        stage = Path(tempfile.mkdtemp(dir=work))
        subprocess.run([sys.executable, __file__, "seed", str(stage)], check=True)
        ready.write_text(stage.name)
    return work / ready.read_text()


def fingerprint(rows):
    return sorted(digest(repr(row).encode()) for row in rows)


def read_tables(conn, schema=None, rowids=False):
    if schema:
        names = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s", (schema,)).fetchall()
        conn.execute(f'SET search_path TO "{schema}"')
    else:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        names = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    result = {}
    for name, in names:
        quoted = '"' + name.replace('"', '""') + '"'
        cursor = conn.execute(f"SELECT {'rowid, ' if rowids else ''}* FROM {quoted}")
        columns = [(d[0], d[1]) for d in cursor.description]
        if not schema:
            columns = [r[1:3] for r in conn.execute(f"PRAGMA table_xinfo({quoted})")]
        result[name] = {"columns": columns, "rows": fingerprint(cursor)}
    return result


def files(root):
    return {p.relative_to(root).as_posix(): digest(p.read_bytes()) for p in root.rglob("*")
            if p.is_file() and not p.name.endswith(("-wal", "-shm", "-journal"))}


def links(ops, log, tracking, versions, artifacts):
    runs = {r for r, in tracking.execute("SELECT run_uuid FROM runs")}
    versions_by_id = dict(tracking.execute("SELECT model_id, artifact_location FROM logged_models"))
    models = {}
    for version, source, run in tracking.execute("SELECT version, source, run_id FROM model_versions"):
        assert str(version) not in models  # One registered model per registry in O2 and Dev.
        path = versions_by_id.get(source.removeprefix("models:/"), "")
        relative = path.removeprefix("mlflow-artifacts:/").split("/mlflow-dev/artifacts/")[-1]
        models[str(version)] = bool(run in runs and relative and all(
            f"{relative}/{f}" in artifacts for f in ("MLmodel", "python_model.pkl")))
    result = {"models": list(models.values())}
    if ops is None:
        return result
    traces = dict(tracking.execute("SELECT request_id, value FROM trace_tags WHERE key='mlflow.artifactLocation'"))
    ids = {i for i, in tracking.execute("SELECT request_id FROM trace_info")}
    locations = dict(tracking.execute("SELECT request_id, value FROM trace_tags WHERE key='mlflow.trace.spansLocation'"))
    spans = Counter(i for i, content in tracking.execute(
        "SELECT trace_id, content FROM spans WHERE name='forecast inference' AND status='OK'") if json.loads(content))
    result["database_spans"] = [locations.get(i) == "TRACKING_STORE" and spans[i] == 1 for i in sorted(ids)]
    result["separate_json"] = [traces.get(i, "").removeprefix("mlflow-artifacts:/") + "/traces.json" in artifacts
                               for i in sorted(ids)]
    forecasts = ops.execute("SELECT trace_id, model_version FROM forecasts").fetchall()
    result["forecast_trace"] = [i in ids for i, _ in forecasts]
    result["forecast_model"] = [models.get(v, False) for _, v in forecasts]
    params = {(run, key): value for run, key, value in tracking.execute("SELECT run_uuid, key, value FROM params")}
    for name, conn, table in [("night", ops, "data_versions"), ("entry", log, "entries")]:
        result[name + "_dvc"] = [
            versions.get(f".dvc/cache/files/md5/{md5[:2]}/{md5[2:]}") == sha
            for md5, sha in conn.execute(f"SELECT dvc_md5, file_sha256 FROM {table}")]
    result["night_recipe"], result["night_mlflow"] = [], []
    for run, text, md5, sha in ops.execute("SELECT mlflow_run_id, recipe, dvc_md5, file_sha256 FROM data_versions"):
        key = digest(text.encode())
        result["night_recipe"].append(versions.get(f"nights/{key}.json") == key)
        result["night_mlflow"].append(run in runs and params.get((run, "night_recipe_sha256")) == key
                                      and params.get((run, "data_dvc_md5")) == md5 and params.get((run, "data_sha256")) == sha)
    return result


def sqlite(path):
    return closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True))


def inventory_demo(root):
    tables, regular = {}, {}
    for part in PARTS:
        for name, sha in files(root / part).items():
            path = root / part / name
            if path.suffix in (".db", ".sqlite", ".sqlite3"):
                with sqlite(path) as db:
                    tables[f"{part}/{name}"] = read_tables(db, rowids=part == "ops" and "/" not in name)
            else:
                regular[f"{part}/{name}"] = sha
    versions = root / "ops" / f"{PROD}-data"
    with sqlite(root / "ops" / f"{PROD}.db") as ops, sqlite(versions / "entries.db") as log, \
            sqlite(root / "mlflow/mlflow.db") as tracking, sqlite(root / "mlflow-dev/mlflow.db") as dev:
        checks = links(ops, log, tracking, files(versions), files(root / "mlflow/artifacts"))
        checks["dev_models"] = links(None, None, dev, {}, files(root / "mlflow-dev/artifacts"))["models"]
    return {"tables": tables, "files": regular, "links": checks}


@contextmanager
def postgres():
    import psycopg

    name = "gap-d-pg-" + secrets.token_hex(4)
    network = name + "-net"
    subprocess.run(["docker", "network", "create", network], check=True)
    try:
        container = subprocess.check_output([
            "docker", "run", "-d", "--rm", "--network", network, "--name", name, "--cpus", "0.75",
            "--memory", "1g", "--tmpfs", "/var/lib/postgresql:rw,size=512m", "-p", "127.0.0.1::5432",
            "-e", "POSTGRES_HOST_AUTH_METHOD=trust", PG_IMAGE], text=True).strip()
        try:
            address = subprocess.check_output(["docker", "port", container, "5432/tcp"], text=True).strip()
            assert address.startswith("127.0.0.1:")
            url = f"postgresql://postgres@{address}/"
            for wait in (1, 2, 4, 8, 16):
                time.sleep(wait)
                try:
                    with psycopg.connect(url + "postgres", autocommit=True) as admin:
                        admin.execute("CREATE DATABASE before_restore")
                        admin.execute("CREATE DATABASE after_restore")
                    break
                except psycopg.OperationalError:
                    continue
            else:
                raise RuntimeError("PostgreSQL did not start")
            yield url
        finally:
            subprocess.run(["docker", "stop", container], check=True)
    finally:
        subprocess.run(["docker", "network", "rm", network], check=True)


def inventory_pg(url, bucket, local):
    import psycopg

    regular = files(bucket)
    for path, sha in files(local).items():
        if path != "night.lock" and not path.startswith(".dvc/tmp/"):
            regular["versions/" + path] = sha
    versions = {k.removeprefix("versions/"): v for k, v in regular.items() if k.startswith("versions/")}
    with psycopg.connect(url) as ops, psycopg.connect(url) as tracking:
        tables = {"ops": read_tables(ops, PROD), "mlflow": read_tables(tracking, "public")}
        checks = links(ops, ops, tracking, versions, files(bucket / "mlflow/artifacts"))
    return {"tables": tables, "files": regular, "links": checks}


def demo(work, history):
    from bloodcast.ops.store import create_backup, restore_backup

    root = build_demo(work, history)
    run = Path(tempfile.mkdtemp(dir=work))
    before = inventory_demo(root)
    create_backup({p: root / p for p in PARTS}, run / "backup")
    parts = {p: run / "restored" / p for p in PARTS}
    for folder in parts.values():
        folder.mkdir(parents=True)
    restore_backup(run / "backup", parts)
    return before, inventory_demo(run / "restored")


def cloud_copy(work, history):
    import psycopg

    from bloodcast import cloud
    from bloodcast.ops import database

    sys.path.insert(0, str(ROOT / "tests"))
    from test_postgres_store import FolderS3

    run = Path(tempfile.mkdtemp(dir=work))
    prepare(run, history)
    with patch.object(cloud, "_s3", return_value=FolderS3(run)), postgres() as url:
        for phase in ("before_restore", "after_restore"):
            db = url + phase
            os.environ.update(BLOODCAST_STORE_URL=db, MLFLOW_BACKEND_STORE_URI=db.replace("postgresql:", "postgresql+psycopg:"),
                              BLOODCAST_FILES="s3://" + phase, BLOODCAST_STORE_DIR=str(run / (phase + "-cache")))
            bucket, local = run / phase, cloud._versions(database.configured(cloud._ops()))
            with psycopg.connect(db) as conn:
                assert not read_tables(conn, "public") and not read_tables(conn, PROD)
            assert not bucket.exists() and not local.exists()
            if phase == "before_restore":
                archive = Path(os.environ["O2_ARCHIVE"])
                assert digest(archive.read_bytes()) == "f4d99ccef4f7a4271bcc19832442db77155a639fa097aead0d3cc7902cd40906"
                cloud.load(str(archive))
                correction()
                before = inventory_pg(db, bucket, local)
                archive = bucket / cloud.save().removeprefix("s3://before_restore/")
            else:
                cloud.load(str(archive))
                return before, inventory_pg(db, bucket, local)


def file_groups(files):
    groups = defaultdict(list)
    for name, sha in files.items():
        part = name.split("/")[0]
        if "/models/" in name:
            part += "/models"
        elif "/traces/" in name:
            part += "/traces"
        elif "/nights/" in name:
            part += "/recipes"
        elif "/.dvc/cache/" in name:
            part += "/dvc"
        groups[part].append((name, sha))
    return {group: sorted(items) for group, items in groups.items()}


def difference(a, b):
    left, right = Counter(a), Counter(b)
    return {"source": len(a), "restored": len(b), "missing": (left-right).total(), "extra": (right-left).total(),
                "source_sha256": digest(repr(a).encode()), "restored_sha256": digest(repr(b).encode())}


def compare(before, after):
    tables, files, links = [], [], []
    for db in sorted(before["tables"].keys() | after["tables"].keys()):
        a, b = (item["tables"].get(db, {}) for item in (before, after))
        label = "dvc/" + db.split("/.dvc/tmp/")[1].split("/", 3)[-1] if "/.dvc/tmp/" in db else db
        for t in sorted(a.keys() | b.keys()):
            tables.append(dict(database=label, table=t, same_columns=t in a and t in b and a[t]["columns"] == b[t]["columns"],
                               **difference(a.get(t, {}).get("rows", []), b.get(t, {}).get("rows", []))))
    left, right = file_groups(before["files"]), file_groups(after["files"])
    for group in sorted(left.keys() | right.keys()):
        files.append(dict(group=group, **difference(left.get(group, []), right.get(group, []))))
    for name in sorted(before["links"].keys() | after["links"].keys()):
        a, b = (item["links"].get(name, []) for item in (before, after))
        links.append({"check": name, "source_total": len(a), "source_present": sum(a), "restored_total": len(b), "restored_present": sum(b)})
    return {"tables": tables, "files": files, "links": links}


def require_replay():
    with (OUT / "agreement.csv").open() as f:
        rows = list(csv.DictReader(f))
    expected = {(str(year), policy) for year in (2018, 2019) for policy in ("A", "S1", "S2", "B", "C")}
    if (len(rows) != len(expected) or {(r["year"], r["policy"]) for r in rows} != expected
            or any(r["lock"] != LOCK or r["days"] != "365" or not 0 <= float(r["max_abs_error"]) <= 1e-8 for r in rows)):
        raise SystemExit("Replay not verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["demo", "postgres"])
    args = parser.parse_args()
    require_replay()
    work = Path(os.environ["SCRATCH"]).resolve() / args.mode
    work.mkdir(exist_ok=True)
    before, after = (demo if args.mode == "demo" else cloud_copy)(work, history)
    for name, snapshot in [("before", before), ("after", after)]:
        (work / f"{name}.json").write_text(json.dumps(snapshot, sort_keys=True))
    for name, rows in compare(before, after).items():
        write(f"g14_{args.mode}_{name}", f"python tools/gaps_d_restore.py {args.mode}",
              [dict(sample="simulated_entry", **row) for row in rows])
    if before != after:
        raise SystemExit("Different content. See the comparison tables.")
    if any(not values or not all(values) for key, values in before["links"].items() if key != "separate_json"):
        raise SystemExit("Source lacks required evidence. See the link table.")


if __name__ == "__main__":
    history = Path(os.environ["HISTORY"]).resolve()
    if sys.argv[1:2] == ["seed"]:
        home = Path(sys.argv[2])
        prepare(home, history)
        demo_source(home, history)
    else:
        main()
