"""Where the operational store lives: a SQLite file, or one schema of a PostgreSQL database.

The store and everything that reads it are written against Python's `sqlite3` connection. `connect` returns such a
connection for a file. For PostgreSQL it returns `Postgres`, which offers the part of that interface the project uses
and behaves the same where the two databases differ:

- one writer at a time per SQLite file: the store and the entry log have separate advisory locks;
- `rowid`: an identity column of that name, hidden from `SELECT *`. Its values may have gaps after a rollback;
- values: a number compared with a text column is compared as text; NaN is stored as NULL; true and false are 1 and 0;
- errors: raised as the `sqlite3` classes, so a caller handles one family.

One statement that fails inside a transaction spoils the whole transaction in PostgreSQL. Only the caller can roll back.

A PostgreSQL store is named by a string: `postgresql://host/database#schema`. Leave the user and password out of it:
libpq reads PGUSER, PGPASSWORD, PGHOST and PGSSLMODE from the environment, so no secret reaches a log or a state row.
"""

from __future__ import annotations

import math
import os
import re
import sqlite3
from pathlib import Path

LOCK = 0x626C6F6F  # "bloo": one advisory lock per schema, see Postgres._begin
ENTRY_LOCK = 0x656E7472  # saves and the short read before a forecast
READER = "bloodcast_reader"  # the API and Grafana sign in with this role; it can only read the operational store
NIGHT_LOCK = 0x6E696768  # one session for the entire night
WRITES = re.compile(r"\s*(INSERT|UPDATE|DELETE)\b", re.IGNORECASE)
STAR = re.compile(r"SELECT\s+\*", re.IGNORECASE)
SCHEMA_NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}")


def is_postgres(location) -> bool:
    return isinstance(location, str) and location.startswith(("postgresql://", "postgres://"))


def location(url: str, store_name: str) -> str:
    """The store named `store_name` in the database at `url`: each store has its own schema."""
    schema = store_name.lower()
    if not is_postgres(url) or "#" in url:
        raise ValueError("BLOODCAST_STORE_URL must be postgresql://host/database, without #")
    if not SCHEMA_NAME.fullmatch(schema):
        raise ValueError(f"store_name {store_name!r} cannot name a PostgreSQL schema")
    return f"{url}#{schema}"


def configured(ops: dict):
    """The store of an operational configuration: BLOODCAST_STORE_URL when set, else its file in the store folder."""
    if url := os.environ.get("BLOODCAST_STORE_URL", "").strip():
        return location(url, ops["store_name"])
    return Path(os.environ.get("BLOODCAST_STORE_DIR", ops["store_dir"])) / f"{ops['store_name']}.db"


def exists(place) -> bool:
    """Whether there is a store to read. An unreachable database raises: it is not the same as an empty one."""
    if not is_postgres(place):
        return Path(place).exists()
    conn = connect(place, timeout=10, readonly=True)
    try:
        return conn.has_table("state")
    finally:
        conn.close()


def connect(place, timeout: float, readonly: bool = False):
    if is_postgres(place):
        return Postgres(place, timeout, readonly)
    if readonly:
        return sqlite3.connect(f"file:{Path(place).resolve()}?mode=ro", uri=True, timeout=timeout)
    return sqlite3.connect(place, timeout=timeout)


def _value(value):
    """A number goes as an untyped literal, so PostgreSQL reads it as the type of the column it meets."""
    if hasattr(value, "item") and not isinstance(value, (bytes, str)):  # a numpy scalar
        value = value.item()
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, float):
        return None if math.isnan(value) else repr(value)
    return str(value) if isinstance(value, int) else value


def translate(sql: str, params) -> str:
    """`?` and `:name` placeholders to the ones of psycopg. Without parameters the text is sent as it is."""
    sql = re.sub(r"json_extract\((\w+), '\$\.(\w+)'\)", r"(\1::jsonb ->> '\2')", sql)
    sql = sql.replace("date(e.used_from, '-1 day')", "to_char(e.used_from::date - 1, 'YYYY-MM-DD')")
    if not params:
        return sql
    sql = sql.replace("%", "%%")
    if isinstance(params, dict):
        return re.sub(r"(?<!:):([a-z_]+)", r"%(\1)s", sql)
    return sql.replace("?", "%s")


class Cursor:
    def __init__(self, cursor, hidden: bool):
        self.rowcount = cursor.rowcount
        names = [column.name for column in cursor.description or []]
        rows = cursor.fetchall() if cursor.description else []
        if hidden and "rowid" in names:
            at = names.index("rowid")
            names.pop(at)
            rows = [row[:at] + row[at + 1:] for row in rows]
        self.description = [(name,) for name in names]
        self._rows = iter(rows)

    def fetchone(self):
        return next(self._rows, None)

    def fetchall(self) -> list[tuple]:
        return list(self._rows)

    def __iter__(self):
        return self._rows


def query(conn, sql: str, params=()) -> list[dict]:
    cur = conn.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur]


class Postgres:
    write_lock = LOCK

    def __init__(self, place: str, timeout: float, readonly: bool = False):
        import psycopg

        url, _, self.schema = place.partition("#")
        self.readonly = readonly
        milliseconds = max(1, int(timeout * 1000))
        with _Translated():
            self._conn = psycopg.connect(
                url, autocommit=True, connect_timeout=max(2, min(int(timeout), 30)), application_name="bloodcast",
                options=f"-c search_path={self.schema or 'public'} -c lock_timeout={milliseconds} -c TimeZone=UTC"
                        + (" -c default_transaction_read_only=on" if readonly else ""),
            )
            self._conn.adapters.register_loader("bool", _bool_loader())
            self._conn.adapters.register_loader("numeric", _number_loader())

    @property
    def in_transaction(self) -> bool:
        from psycopg.pq import TransactionStatus

        return self._conn.info.transaction_status != TransactionStatus.IDLE

    def _begin(self, write: bool) -> None:
        if write and self.readonly:  # refuse at once instead of waiting for the lock first
            raise sqlite3.OperationalError("attempt to write a readonly database")
        self._conn.execute("BEGIN" if write else "BEGIN ISOLATION LEVEL REPEATABLE READ")
        if write:
            try:
                self.lock(self.write_lock)
            except Exception:
                self._conn.rollback()
                raise

    def lock(self, key: int) -> None:
        """Held until the end of the transaction; taking it again in the same transaction does nothing new."""
        with _Translated():
            self._conn.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (key, self.schema))

    def execute(self, sql: str, params=()) -> Cursor:
        verb = sql.strip().upper()
        with _Translated():
            if verb.startswith("BEGIN"):
                if self.in_transaction:
                    raise sqlite3.OperationalError("cannot start a transaction within a transaction")
                self._begin(write="IMMEDIATE" in verb)
                return Cursor(self._conn.cursor(), False)
            if WRITES.match(sql):
                if not self.in_transaction:
                    self._begin(write=True)
                else:
                    self.lock(self.write_lock)
            values = {k: _value(v) for k, v in params.items()} if isinstance(params, dict) else [_value(v) for v in params]
            return Cursor(self._conn.execute(translate(sql, params), values or None), bool(STAR.search(sql)))

    def script(self, sql: str) -> None:
        with _Translated():
            self._conn.execute(sql)

    def has_table(self, name: str) -> bool:
        """Also when this role may not read it: a backup must then fail, not leave the table out (information_schema hides it)."""
        return bool(self.execute(
            "SELECT 1 FROM pg_catalog.pg_tables WHERE schemaname = ? AND tablename = ?",
            (self.schema or "public", name)).fetchall())

    def columns(self, table: str) -> set[str]:
        return {r[0] for r in self.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = ? AND table_name = ?",
            (self.schema or "public", table))}

    def commit(self) -> None:
        with _Translated():
            self._conn.commit()

    def rollback(self) -> None:
        with _Translated():
            self._conn.rollback()

    def close(self) -> None:
        self._conn.close()  # an open transaction is rolled back

    def __enter__(self):
        return self

    def __exit__(self, kind, *_) -> None:
        """Like sqlite3: commit or roll back, and stay open."""
        self.rollback() if kind else self.commit()


class _Translated:
    """Raise the `sqlite3` class that means the same. psycopg is imported here only when something went wrong."""

    def __enter__(self):
        return self

    def __exit__(self, kind, error, _):
        if kind is None or issubclass(kind, sqlite3.Error):
            return False
        import psycopg

        if issubclass(kind, psycopg.IntegrityError):
            raise sqlite3.IntegrityError(str(error)) from error
        if issubclass(kind, psycopg.Error):
            raise sqlite3.OperationalError(str(error).strip() or kind.__name__) from error
        return False


def _bool_loader():
    from psycopg.adapt import Loader

    class Bool(Loader):
        def load(self, data):
            return int(bytes(data) == b"t")

    return Bool


def _number_loader():
    """SUM and AVG of whole numbers are `numeric` in PostgreSQL; SQLite gives an int or a float."""
    from psycopg.adapt import Loader

    class Number(Loader):
        def load(self, data):
            text = bytes(data).decode()
            return int(text) if text.lstrip("-").isdigit() else float(text)

    return Number


def postgres_schema(sqlite_schema: str) -> str:
    """The same tables for PostgreSQL. REAL has 8 bytes in SQLite but 4 in PostgreSQL; text sorts by byte in SQLite."""
    out = re.sub(r"\bREAL\b", "DOUBLE PRECISION", sqlite_schema)
    out = re.sub(r"\bTEXT\b", 'TEXT COLLATE "C"', out)
    out = re.sub(r"\bINTEGER\b", "BIGINT", out)
    out = re.sub(r"\bBLOB\b", "BYTEA", out)
    return re.sub(r"(CREATE TABLE IF NOT EXISTS \w+ \()", r"\1\n    rowid BIGINT GENERATED BY DEFAULT AS IDENTITY,", out)
