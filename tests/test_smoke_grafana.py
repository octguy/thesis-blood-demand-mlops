"""The check of the built Grafana image, run here against an imitation that answers from the same SQLite files.

It shows that the check accepts right answers and notices wrong ones. Only docker.yml runs it against the real Grafana.
"""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("smoke_grafana", ROOT / "tools/smoke_grafana.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    made = tmp_path_factory.mktemp("ops")
    smoke.make_stores(made)
    return made


def grafana(folder, change=lambda path, body, reply: reply, mode="ro"):
    version, plugin = smoke.pinned()
    boards = {b["uid"]: b for b in (json.loads(p.read_text(encoding="utf-8")) for p in (smoke.GRAFANA / "dashboards").glob("*.json")
                                  if p.name != "operations-postgres.json")}  # it has the uid of operations.json, for the stock Grafana on AWS

    def answer(path, body):
        if path == "/api/health":
            return 200, {"version": version}
        if path.startswith("/api/plugins/"):
            return 200, {"info": {"version": plugin}, "signature": "valid"}
        if path.endswith("/health"):
            return 200, {"status": "OK"}
        if path == "/api/dashboards/db":
            return 403, {}
        if path.startswith("/api/dashboards/uid/"):
            return 200, {"dashboard": boards[path.rsplit("/", 1)[1]]}
        query = body["queries"][0]
        try:
            with sqlite3.connect(f"file:{folder / smoke.STORES[query['datasource']['uid']]}?mode={mode}", uri=True) as con:
                con.execute("PRAGMA query_only=1")
                *first, last = query["queryText"].split("; ") if query["queryText"].startswith("PRAGMA") else [query["queryText"]]
                for sql in first:
                    con.execute(sql)
                columns = [list(c) for c in zip(*con.execute(last).fetchall(), strict=True)]
        except sqlite3.Error as e:
            return 400, {"results": {"A": {"error": str(e)}}}
        if query["queryType"] == "time series" and columns:
            columns[0] = [t * 1000 for t in columns[0]]
        return 200, {"results": {"A": {"frames": [{"data": {"values": columns}}]}}}

    return lambda method, path, body=None, admin=False: change(path, body, answer(path, body))


def test_every_panel_annotation_and_variable_is_asked(folder):
    asked = []
    count = smoke.check(grafana(folder, lambda path, body, reply: (asked.append(body), reply)[1]), folder)
    boards = [json.loads((smoke.GRAFANA / "dashboards" / f).read_text()) for f in ("operations.json", "operations-dev.json")]
    assert count == sum(len(p.get("targets", [])) for b in boards for q in b["panels"] for p in (q, *q.get("panels", []))) + sum(
        len(b["annotations"]["list"]) + sum(v["type"] == "query" for v in b["templating"]["list"]) for b in boards) == 84
    sent = json.dumps([b for b in asked if b and "queries" in b])
    assert "${env}" not in sent and "$__from" not in sent and "$__to" not in sent


def test_the_dashboards_are_the_ones_in_the_repository():
    assert {json.loads(p.read_text())["uid"] for p in (smoke.GRAFANA / "dashboards").glob("*.json")} == set(smoke.BOARDS)


def _query(body, text):
    return bool(body) and "queries" in body and text in body["queries"][0]["queryText"]


EMPTY = (200, {"results": {"A": {"frames": [{"data": {"values": []}}]}}})


@pytest.mark.parametrize("change, says", [
    (lambda p, b, r: (200, {"version": "11.3.1"}) if p == "/api/health" else r, "Grafana 11.3.1 runs"),
    (lambda p, b, r: (200, {**r[1], "signature": "modified"}) if p.startswith("/api/plugins") else r, "signature modified"),
    (lambda p, b, r: (404, {}) if p.startswith("/api/plugins") else r, "HTTP 404"),
    (lambda p, b, r: (200, {"status": "ERROR"}) if p.endswith("prod/health") else r, "bloodcast-prod"),
    (lambda p, b, r: EMPTY if _query(b, "1546300800") else r, "a known point"),
    (lambda p, b, r: EMPTY if _query(b, "CREATE TABLE") else r, "another reason"),
    (lambda p, b, r: (400, {"results": {"A": {"error": "syntax error"}}}) if _query(b, "PRAGMA") else r, "another reason"),
    (lambda p, b, r: (500, {"message": "boom"}) if _query(b, "night_runs") else r, "HTTP 500"),
    (lambda p, b, r: EMPTY if _query(b, "night_runs") else r, "rows, SQLite itself gives"),
    (lambda p, b, r: (200, {}) if p == "/api/dashboards/db" else r, "a viewer could save"),
])
def test_a_wrong_answer_is_noticed(folder, change, says):
    with pytest.raises(AssertionError, match=says):
        smoke.check(grafana(folder, change), folder)


def test_a_data_source_without_mode_ro_is_noticed(tmp_path):
    """`query_only` alone refuses the plain write, but a query can take it back."""
    smoke.make_stores(tmp_path)
    with pytest.raises(AssertionError, match="could write to the store: PRAGMA query_only=0"):
        smoke.check(grafana(tmp_path, mode="rw"), tmp_path)


def test_the_store_is_writable_for_grafana_so_that_the_refusal_means_something(folder):
    assert folder.stat().st_mode & 0o777 == 0o777
    assert all((folder / f).stat().st_mode & 0o777 == 0o666 for f in smoke.STORES.values())
