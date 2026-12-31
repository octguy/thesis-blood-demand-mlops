"""One-off jobs of the AWS deployment (infra/ecs). Each runs in its own container, does its work and exits.

    python -m bloodcast.cloud load s3://bucket/history/2019.tar   # once: fill the empty database and artifact store
    python -m bloodcast.cloud night                               # every evening: one night, then a backup
    python -m bloodcast.cloud run rollback --reason "..." --by "..."  # a command of bloodcast.flows, then a backup
    python -m bloodcast.cloud answer add --day ... --unknown --by NAME  # what a night that stopped asked about, then a backup
    python -m bloodcast.cloud upgrade                             # a store of an older version gets the columns the pages read
    python -m bloodcast.cloud save                                # a backup now

A backup and a history to load are the same thing: the archive of `python -m bloodcast.ops.store backup` with the parts
`ops` (the operational store as SQLite, and the data version and recipe of every night), `mlflow` (mlflow.db and artifacts/) and, here, `source` (the public input data).
So a history made on a laptop loads on AWS, and a backup made on AWS opens on a laptop.

Environment: OPS_CONFIG, BLOODCAST_STORE_URL and MLFLOW_BACKEND_STORE_URI (PostgreSQL, without a password: libpq reads
PGPASSWORD), MLFLOW_TRACKING_URI (the MLflow server), BLOODCAST_FILES (s3://bucket: artifacts, source data and backups).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit

import yaml

from .ops import database, design
from .ops.store import ENTRY_TABLES, KEYS_AND_LOGS, BackupError, Store, copy_from_postgres, copy_to_postgres, create_backup, has_table, verify_backup

ARTIFACTS, SOURCE, VERSIONS, BACKUPS = "mlflow/artifacts", "source", "versions", "backups"
CLAIM = "scheduled_night_at"
CLAIM_START = "scheduled_night_start"
RETRY_AFTER = timedelta(minutes=15)
ONE_NIGHT_PER = timedelta(hours=12)  # the scheduler may deliver one tick twice; a second night would skip a day ahead


class CloudError(RuntimeError):
    """The job cannot go on. The message is for the person who reads the log."""


def _say(message: str) -> None:
    print(message, flush=True)


def _ops() -> dict:
    ops = yaml.safe_load(Path(os.environ["OPS_CONFIG"]).read_text(encoding="utf-8"))
    from . import privacy

    source = yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8")).get("source") or {}
    if privacy.is_private(source, os.environ["OPS_CONFIG"], ops["pipeline_config"]):
        raise CloudError("Hospital data must not leave this machine")
    return ops | {"source_path": source["path"]}


# --- files in S3 -----------------------------------------------------------------------------------------------------

def _s3():
    import boto3

    return boto3.client("s3")


def _split(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    if parts.scheme != "s3" or not parts.netloc:
        raise CloudError(f"Not an S3 address: {url}")
    return parts.netloc, parts.path.strip("/")


def _files_bucket() -> str:
    return _split(os.environ["BLOODCAST_FILES"])[0]


def download(s3, bucket: str, prefix: str, target: Path) -> int:
    count = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix + "/"):
        for item in page.get("Contents", []):
            path = target / item["Key"].removeprefix(prefix + "/")
            if not path.resolve().is_relative_to(target.resolve()):
                raise CloudError(f"Unexpected object name {item['Key']}")
            path.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(bucket, item["Key"], str(path))
            count += 1
    return count


def upload(s3, source: Path, bucket: str, prefix: str, but: frozenset = frozenset()) -> int:
    """`but`: names to leave out, relative to `source`."""
    names = {p.relative_to(source).as_posix(): p for p in sorted(source.rglob("*")) if p.is_file()}
    wanted = [name for name in names if name not in but]
    for name in wanted:
        s3.upload_file(str(names[name]), bucket, f"{prefix}/{name}")
    return len(wanted)


def _versions(store) -> Path:
    from .ops.received import folder  # loads the whole pipeline, which a test of the AWS files does without

    return folder(store)


def _keep_versions(s3, bucket: str, home: Path) -> int:
    """The data versions (DVC) and recipes of the nights this machine ran. The machine is gone after the night, so they
    are added to those of earlier nights in S3. One that is there already has the same content: its name is its hash."""
    if not home.is_dir():
        return 0
    there = {item["Key"].removeprefix(VERSIONS + "/") for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=VERSIONS + "/")
             for item in page.get("Contents", [])}
    # The entry log travels with the store. A copy from here would replace the entries of a backup with older ones.
    passing = {"night.lock", "entries.db", "entries.db-journal", "entries.db-wal", "entries.db-shm", *(p.relative_to(home).as_posix() for p in (home / ".dvc" / "tmp").rglob("*"))}
    return upload(s3, home, bucket, VERSIONS, frozenset({n for n in there if n.startswith((".dvc/cache/", "nights/"))} | passing))


# --- MLflow's database -----------------------------------------------------------------------------------------------

def _mlflow_tables():
    import mlflow.store.model_registry.dbmodels.models
    import mlflow.store.tracking.dbmodels.models  # noqa: F401 - both register their tables
    from mlflow.store.db.base_sql_model import Base

    return Base.metadata


@contextmanager
def _engine(uri: str):
    import sqlalchemy

    engine = sqlalchemy.create_engine(uri, hide_parameters=True)  # an error must not print rows into the log
    try:
        yield engine
    finally:
        engine.dispose()


def _alembic(conn) -> list:
    import sqlalchemy

    return sorted(conn.execute(sqlalchemy.text("SELECT version_num FROM alembic_version")).scalars())


def copy_mlflow(source: str, target: str, replace: bool = False) -> dict[str, int]:
    """Copy every row of one MLflow database into another without runs. MLflow's own table definitions convert the types."""
    import sqlalchemy
    from mlflow.store.db.utils import _safe_initialize_tables

    tables = _mlflow_tables().sorted_tables
    counts = {}
    with _engine(source) as old, _engine(target) as new:
        _safe_initialize_tables(new)
        with old.connect() as reader, new.begin() as writer:
            if old.dialect.name == "postgresql":  # one snapshot for all tables
                reader = reader.execution_options(isolation_level="REPEATABLE READ")
            if _alembic(reader) != _alembic(writer):
                raise CloudError("The two MLflow databases have different schema versions; use the image that wrote the history")
            unknown = [name for name in set(sqlalchemy.inspect(old).get_table_names()) - {t.name for t in tables} - {"alembic_version"}
                       if reader.execute(sqlalchemy.text(f'SELECT 1 FROM "{name}" LIMIT 1')).first()]
            if unknown:
                raise CloudError(f"MLflow tables this version does not know: {', '.join(sorted(unknown))}")
            if not replace and writer.execute(sqlalchemy.text("SELECT 1 FROM runs LIMIT 1")).first():
                raise CloudError("The target MLflow already has runs; nothing was loaded")
            for table in reversed(tables):  # a new server has already written its default experiment
                writer.execute(table.delete())
            present = set(sqlalchemy.inspect(old).get_table_names())
            for table in tables:
                if table.name not in present:
                    continue
                done = 0
                columns = [c for c in table.columns if c.computed is None]  # the database fills computed columns itself
                for block in reader.execute(sqlalchemy.select(*columns), execution_options={"yield_per": 1000}).mappings().partitions():
                    writer.execute(table.insert(), [dict(row) for row in block])
                    done += len(block)
                if done != writer.execute(sqlalchemy.select(sqlalchemy.func.count()).select_from(table)).scalar():
                    raise CloudError(f"{table.name}: the row count differs after copying")
                if done:
                    counts[table.name] = done
                if new.dialect.name == "postgresql":
                    _restart_sequence(writer, table)
    return counts


def _restart_sequence(conn, table) -> None:
    import sqlalchemy

    for column in table.primary_key.columns:
        if not isinstance(column.type, sqlalchemy.Integer):
            continue
        name = conn.execute(sqlalchemy.text("SELECT pg_get_serial_sequence(:t, :c)"), {"t": table.name, "c": column.name}).scalar()
        if name:
            conn.execute(sqlalchemy.text(
                f'SELECT setval(:s, (SELECT COALESCE(MAX("{column.name}"), 0) + 1 FROM "{table.name}"), false)'), {"s": name})


# --- load, save ------------------------------------------------------------------------------------------------------

def _wait_for_mlflow(seconds: int = 300) -> None:
    url = os.environ["MLFLOW_TRACKING_URI"].rstrip("/") + "/health"
    end = time.monotonic() + seconds
    while True:
        try:
            with urllib.request.urlopen(url, timeout=10):
                return
        except OSError as exc:
            if time.monotonic() > end:
                raise CloudError(f"MLflow does not answer at {url}: {exc}") from exc
            time.sleep(5)


def _grant_reader(place: str) -> None:
    """The role of the API and Grafana. The password comes from the environment and is sent as a literal, never logged."""
    from psycopg import sql

    password = os.environ.get("BLOODCAST_READER_PASSWORD", "")
    if not password:
        return
    conn = database.connect(place, 60)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            verb = "ALTER" if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = ?", (database.READER,)).fetchone() else "CREATE"
            schema, role = sql.Identifier(conn.schema), sql.Identifier(database.READER)
            tables = sql.SQL(", ").join(sql.Identifier(conn.schema, table) for table in KEYS_AND_LOGS)
            for text in ("{verb} ROLE {role} LOGIN PASSWORD {password}", "ALTER ROLE {role} SET default_transaction_read_only = on",
                         "ALTER ROLE {role} SET search_path = {schema}",  # Grafana cannot name a schema itself
                         "GRANT USAGE ON SCHEMA {schema} TO {role}", "GRANT SELECT ON {tables} TO {role}",
                         # and on the tables a later version adds (store._ensure_schema), except the entry log (store.ensure_entry_schema)
                         "ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT SELECT ON TABLES TO {role}"):
                conn.script(sql.SQL(text).format(verb=sql.SQL(verb), role=role, schema=schema, tables=tables, password=sql.Literal(password)))
    finally:
        conn.close()


def load(address: str, replace: bool = False) -> None:
    """Fill an empty deployment from an archive in S3 or on disk. Refuses when anything is already there.

    `replace` goes back to a backup: everything is checked and the present state saved before anything is removed.
    """
    ops, bucket, s3 = _ops(), _files_bucket(), _s3()
    place = database.configured(ops)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        archive = Path(address)
        if address.startswith("s3://"):
            archive = work / "history.tar"
            s3.download_file(*_split(address), str(archive))
        with tarfile.open(archive) as tar:
            tar.extractall(work / "history", filter="data")
        manifest = verify_backup(work / "history")
        store, mlflow_db = work / "history/ops" / f"{ops['store_name']}.db", work / "history/mlflow/mlflow.db"
        source = work / "history/source"
        for path in (store, mlflow_db, source / Path(ops["source_path"]).name):
            if not path.is_file():
                raise CloudError(f"The archive has no {path.relative_to(work / 'history')}")
        design.check(store, ops, "The history in the archive")
        _check_source(ops, store, source / Path(ops["source_path"]).name)
        if database.exists(place) and _has_rows(place):
            if not replace:
                raise CloudError("The operational store already has a history; nothing was loaded")
            _say("replacing the present history; it is saved first")
            current = Store(place)
            try:
                with current.write():
                    # A save between the backup and the reset would be lost from both histories.
                    current.conn.lock(database.ENTRY_LOCK)
                    save()
                    current.conn.script(f'DROP SCHEMA "{current.conn.schema}" CASCADE')
            finally:
                current.close()
        # Files first: a database that points at missing files would look complete.
        _say(f"archive of {manifest['created_at']}, {len(manifest['files'])} files, checksums match")
        _say(f"artifacts: {upload(s3, work / 'history/mlflow/artifacts', bucket, ARTIFACTS)} files")
        _say(f"source data: {upload(s3, source, bucket, SOURCE)} files")
        _say(f"data versions and recipes: {_keep_versions(s3, bucket, _versions(store))} files")
        _say(f"MLflow: {copy_mlflow(f'sqlite:///{mlflow_db}', os.environ['MLFLOW_BACKEND_STORE_URI'], replace)}")
        _say(f"store: {copy_to_postgres(store, place)}")  # last: its state marks the deployment as loaded
    _grant_reader(place)
    _say(f"LOADED, last night {_state(place).get('last_run_day')}")


def _state(place) -> dict:
    store = Store(place, readonly=True)
    try:
        return store.get_state()
    finally:
        store.conn.close()


def _has_rows(place: str) -> bool:
    """A replay started over leaves an empty state beside the numbers people entered; those are a history too."""
    store = Store(place, readonly=True)
    try:
        return any(has_table(store.conn, name) and store.query(f"SELECT 1 FROM {name} LIMIT 1") for name in (*KEYS_AND_LOGS, *ENTRY_TABLES))
    finally:
        store.conn.close()


def _check_source(ops: dict, store: Path, data: Path) -> None:
    """A history with a daily feed names the shorter file it began with, so there every day it received is compared."""
    from .ops.store import _sha256

    state = _state(store)
    expected = (state.get("release") or {}).get("data_sha256")
    if not expected or expected == _sha256(data):
        return
    if ops.get("daily_feed"):
        from . import sources
        from .ops import received

        source = yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8"))["source"]
        received.limit_rows(ops, source)
        source["path"] = str(data)
        night, not_used = state.get("last_run_day") or state.get("ops_start"), set()
        if night and (received.folder(store) / "entries.db").exists():
            with received.log_for(store) as log:
                entries = received.latest_entries(log, night)
            if not state.get("last_run_day"):  # saved before the first night: the history may have begun without them
                not_used = set(entries)
            content = received.file_until(source, entries, night)
            inputs = received.read(source, content)
        else:
            inputs = sources.load(source)
        history = Store(store, readonly=True)
        try:
            found = received.changes(history, received.day_digests(inputs))
        finally:
            history.conn.close()
        if found is not None and not {*found["changed"], *found["removed"]} - not_used:
            return
    raise CloudError("The source data in the archive is not the data this history was made from")


def save() -> str:
    """Write one archive with everything needed to continue elsewhere, check it, and return its address."""
    ops, bucket, s3 = _ops(), _files_bucket(), _s3()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        parts = {name: work / name for name in ("ops", "mlflow", "source")}
        for path in parts.values():
            path.mkdir()
        copy_from_postgres(database.configured(ops), parts["ops"] / f"{ops['store_name']}.db")
        copy_mlflow(os.environ["MLFLOW_BACKEND_STORE_URI"], f"sqlite:///{parts['mlflow'] / 'mlflow.db'}")
        download(s3, bucket, ARTIFACTS, parts["mlflow"] / "artifacts")
        download(s3, bucket, SOURCE, parts["source"])
        _keep_versions(s3, bucket, _versions(database.configured(ops)))
        download(s3, bucket, VERSIONS, _versions(parts["ops"] / f"{ops['store_name']}.db"))
        manifest = create_backup(parts, work / "backup")
        verify_backup(work / "backup")
        now = datetime.now(UTC)
        key = f"{BACKUPS}/{now:%Y-%m-%d}/{now:%H%M%S-%f}.tar"
        with tarfile.open(work / "backup.tar", "w") as tar:
            tar.add(work / "backup", arcname=".")
        s3.upload_file(str(work / "backup.tar"), bucket, key)
    _say(f"BACKUP OK s3://{bucket}/{key} ({len(manifest['files'])} files)")
    return f"s3://{bucket}/{key}"


# --- nights and operator commands ------------------------------------------------------------------------------------

def _prepare(ops: dict) -> None:
    target = Path(ops["source_path"]).parent
    target.mkdir(parents=True, exist_ok=True)
    if not download(_s3(), _files_bucket(), SOURCE, target):
        raise CloudError("No source data in S3; load a history first")
    _wait_for_mlflow()


def upgrade() -> None:
    """Give a store of an older version the columns this one reads, and work out its decision records, so that the pages show it
    whole. Also a store of another design, which no night continues. Nothing in MLflow is touched."""
    from .ops import decisions, received

    place = database.configured(_ops())
    if not (database.exists(place) and _state(place)):
        raise CloudError("The operational store is empty; load a history first")
    with received.owned(place) as mine:
        if not mine:
            raise CloudError("A night is running on this store. Wait until it ends")
        store = Store(place)  # opening it for writing adds the columns
        try:
            with store.write():
                decisions.store_records(store)
        finally:
            store.close()
    _say("The store has the columns and the decision records of this version")


def _release_claim(place: str, claimed_at: datetime) -> None:
    with closing(Store(place)) as store, store.write():
        if store.get_state().get(CLAIM) == claimed_at.isoformat(timespec="seconds"):
            store.set_state({CLAIM: None, CLAIM_START: None})


def _claim(place: str, now: datetime) -> bool:
    """Retry a lost worker only if the forecast and last_run_day have not committed."""
    from .ops import received

    with closing(Store(place)) as store, store.write():
        state = store.get_state()
        earlier, day = state.get(CLAIM), state.get("last_run_day")
        if earlier and (age := now - datetime.fromisoformat(earlier)) < ONE_NIGHT_PER:
            # Older images write only the timestamp. Never reuse a snapshot from a different claim.
            start = {"at": earlier, "last_run_day": day}
            if age < RETRY_AFTER or state.get(CLAIM_START) != start or state.get("replay_completed"):
                return False
        with received.owned(place) as mine:
            if not mine:
                return False
            stamp = now.isoformat(timespec="seconds")
            store.set_state({CLAIM: stamp, CLAIM_START: {"at": stamp, "last_run_day": day}})
            return True


def _who_runs() -> dict[str, str]:
    """This ECS task and its log stream, for `night_runs`. The container agent answers on the machine itself (a link-local
    address), so no AWS service is asked. Without an answer the night goes on and only says less about itself."""
    address = os.environ.get("ECS_CONTAINER_METADATA_URI_V4", "")
    if not address:
        return {}
    try:
        with urllib.request.urlopen(address, timeout=2) as reply:
            about = json.loads(reply.read())
        said = {"BLOODCAST_RUNNER": "ECS task", "BLOODCAST_RUNNER_ID": about["Labels"]["com.amazonaws.ecs.task-arn"].rsplit("/", 1)[1]}
        log = about.get("LogOptions") or {}
        group, stream, region = (log.get(f"awslogs-{k}") for k in ("group", "stream", "region"))
        if group and stream and region:
            code = lambda text: quote(quote(text, safe=""), safe="").replace("%", "$")  # noqa: E731 - as the console writes it
            said["BLOODCAST_RUNNER_LOG"] = f"https://{region}.console.aws.amazon.com/cloudwatch/home?region={region}#logsV2:log-groups/log-group/{code(group)}/log-events/{code(stream)}"
        return said
    except Exception as exc:  # noqa: BLE001 - a night never depends on what it says about itself
        _say(f"The task does not know its own name ({type(exc).__name__}); the night goes on")
        return {}


def _flows(*arguments: str) -> int:
    """In a process of its own, so its memory is free again before the backup starts."""
    env = {**os.environ, **_who_runs(), "BLOODCAST_DIRECT": "1"}
    return subprocess.run([sys.executable, "-m", "bloodcast.flows", *arguments], check=False, env=env).returncode


def night(cron: str) -> int:
    ops = _ops()
    place = database.configured(ops)
    if not (database.exists(place) and _state(place)):
        raise CloudError("The operational store is empty; load a history first")
    design.check(place, ops)
    _prepare(ops)
    before = _state(place).get("last_run_day")
    claimed_at = datetime.now(UTC)
    if not _claim(place, claimed_at):
        _say("A night is running or already claimed; this tick does nothing")
        return 0
    if code := _flows("night", "--mode", "replay", "--cron", cron, "--store-schedule"):
        saved = _state(place).get("last_run_day")
        if saved == before:
            _release_claim(place, claimed_at)  # so the night can be started again by hand today
            _say(f"NIGHT FAILED, exit code {code}")
        else:  # the forecast of this evening is there: started again today, the command would go on to the next day
            _say(f"NIGHT FAILED after the forecast of {saved} was saved, exit code {code}; do not start it again today")
            save()
        return code
    state = _state(place)
    # The metric filter in infra/ecs/main.tf counts this line; without it for 26 hours an alarm goes out.
    _say(f"NIGHT OK, last forecast {state.get('last_run_day')}{', no nights left' if state.get('replay_completed') else ''}")
    save()
    return 0


def run(arguments: list[str]) -> int:
    ops = _ops()
    design.check(database.configured(ops), ops)
    _prepare(ops)
    code = _flows(*arguments)
    if code == 0:
        save()
    return code


def answer(arguments: list[str]) -> int:
    """What a person says to a night that stopped to ask about its data: the command of ops/entry.py on this deployment."""
    ops = _ops()
    design.check(database.configured(ops), ops)
    _prepare(ops)
    from .ops import entry

    verb, *rest = arguments or ["--help"]
    code = entry.main([verb, "--config", os.environ["OPS_CONFIG"], *rest] if verb in ("add", "confirm", "settle", "history") else ["--help"])
    if code == 0 and verb != "history":
        save()
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bloodcast.cloud", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    loading = commands.add_parser("load")
    loading.add_argument("address")
    loading.add_argument("--replace", action="store_true", help="save the present history, then replace it")
    commands.add_parser("save")
    commands.add_parser("upgrade", help="add what the pages of this version read to a store of an older one, then a backup")
    commands.add_parser("night").add_argument("--cron", default="0 20 * * *", help="stored for the pages; it schedules nothing")
    commands.add_parser("run").add_argument("arguments", nargs=argparse.REMAINDER)
    commands.add_parser("answer").add_argument("arguments", nargs=argparse.REMAINDER, help="add, confirm or history, as in bloodcast.ops.entry")
    args = parser.parse_args(argv)
    try:
        if args.command == "load":
            load(args.address, args.replace)
        elif args.command == "upgrade":
            upgrade()
            save()
        elif args.command == "save":
            save()
        elif args.command == "night":
            return night(args.cron)
        elif args.command == "answer":
            return answer(args.arguments)
        else:
            return run(args.arguments)
    except (CloudError, BackupError, OSError, RuntimeError) as exc:
        _say(f"FAILED: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
