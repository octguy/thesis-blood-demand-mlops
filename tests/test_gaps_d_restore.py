"""Synthetic negative controls for the G14 inventory, independent of Docker or O2."""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gaps_d_restore as audit


def test_equal_counts_can_hide_changed_duplicates_nulls_and_schema(tmp_path):
    db = tmp_path / "ops.db"
    with sqlite3.connect(db) as c:
        c.executescript("CREATE TABLE x(v); INSERT INTO x VALUES(NULL),(NULL),('None'); CREATE TABLE empty(n);")
        before = audit.read_tables(c)
        c.executescript("UPDATE x SET v='None' WHERE rowid=1; ALTER TABLE empty RENAME COLUMN n TO m; CREATE TABLE new(n);")
        after = audit.read_tables(c)
    c.close()

    def snap(tables):
        return {"tables": {"ops": tables}, "files": {}, "links": {}}

    rows = {r["table"]: r for r in audit.compare(snap(before), snap(after))["tables"]}
    assert rows["x"]["source"] == rows["x"]["restored"] == 3
    assert rows["x"]["missing"] == rows["x"]["extra"] == 1
    assert not rows["empty"]["same_columns"] and not rows["new"]["same_columns"]


def test_committed_wal_is_part_of_the_database(tmp_path):
    path = tmp_path / "history.db"
    c = sqlite3.connect(path)
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("CREATE TABLE x(n); INSERT INTO x VALUES(7);")
        assert (tmp_path / "history.db-wal").stat().st_size > 0
        with audit.sqlite(path) as reader:
            assert audit.read_tables(reader)["x"]["rows"] == audit.fingerprint([(7,)])
        assert set(audit.files(tmp_path)) == {"history.db"}
    finally:
        c.close()


def test_inventory_checks_both_path_and_bytes(tmp_path):
    def snap():
        return {"tables": {}, "files": audit.files(tmp_path), "links": {}}

    (tmp_path / "a").write_bytes(b"old")
    (tmp_path / "b").write_bytes(b"keep")
    before = snap()
    (tmp_path / "a").write_bytes(b"new")
    (tmp_path / "b").rename(tmp_path / "c")
    rows = audit.compare(before, snap())["files"]
    assert sum(r["missing"] for r in rows) == sum(r["extra"] for r in rows) == 2


def test_replay_requires_all_ten_matches(monkeypatch, tmp_path):
    import pytest

    path = tmp_path / "agreement.csv"
    monkeypatch.setattr(audit, "OUT", tmp_path)
    rows = [f"{audit.LOCK},{year},{policy},365,1e-8\n"
            for year in (2018, 2019) for policy in ("A", "S1", "S2", "B", "C")]
    header = "lock,year,policy,days,max_abs_error\n"
    path.write_text(header + "".join(rows))
    audit.require_replay()
    for invalid in [rows[:-1], rows[:-1] + [rows[0]], [row.replace("1e-8", "nan") for row in rows]]:
        path.write_text(header + "".join(invalid))
        with pytest.raises(SystemExit, match="Replay not verified"):
            audit.require_replay()
