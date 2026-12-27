"""Starts a built Grafana image without a network and checks what the dashboards need. Used by docker.yml on both CPU types.

    python3 tools/smoke_grafana.py IMAGE

Standard library only, so the runner needs no installation. The store is made here with the real schema and invented rows.
Not covered: what the panels look like, queries to Prometheus (none runs here), and the upgrade of an existing volume.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GRAFANA = ROOT / "docker" / "grafana"
PLUGIN = "frser-sqlite-datasource"
STORES = {"bloodcast-prod": "smoke.db", "bloodcast-dev": "dev_replay_2018.db"}  # data source uid: file under /ops
BOARDS = {"bloodcast": None, "bloodcast-operations": "bloodcast-prod", "bloodcast-operations-dev": "bloodcast-dev"}
FROM_MS, TO_MS = 1_514_764_800_000, 1_577_836_800_000  # 2018-01-01 .. 2020-01-01: panels plot by data date
PASSWORD = "ci-only"  # of a container without a network that is removed at the end; not a secret


def pinned():
    text = (GRAFANA / "Dockerfile").read_text(encoding="utf-8")
    return re.search(r"^FROM grafana/grafana:([\d.]+)@", text, re.M)[1], re.search(r"PLUGIN_VERSION=([\d.]+)", text)[1]


def make_stores(folder):
    """Two stores with the real schema whose last night failed, so that the Pipeline tile has a known answer."""
    sys.path.insert(0, str(ROOT / "src"))
    from bloodcast.ops.store import Store, night_finished, night_started

    for name in STORES.values():
        store = Store(folder / name)
        store.set_state({"last_run_day": "2019-02-11", "policy": {"trigger_rules": ["upper_misses"]}})
        store.close()
        night_finished(folder / name, night_started(folder / name, "2019-02-10"), None)
        night_finished(folder / name, night_started(folder / name, "2019-02-11"), RuntimeError("invented"))
        (folder / name).chmod(0o666)
    folder.chmod(0o777)  # Grafana (uid 472) may write here, so that only the data source settings can stop it


def sqlite_queries(board, uid):
    """(where, query) for every panel, annotation and variable, with the variables filled in as the browser does."""
    fill = lambda sql: sql.replace("${env}", uid).replace("$__from", str(FROM_MS)).replace("$__to", str(TO_MS))
    found = [(p["title"], t) for q in board["panels"] for p in (q, *q.get("panels", [])) for t in p.get("targets", [])]  # also inside a closed row
    found += [(a["name"], a["target"]) for a in board["annotations"]["list"] if a.get("target", {}).get("rawQueryText")]
    found += [(v["name"], {"queryType": "table", "timeColumns": [], "queryText": v["query"]})
              for v in board["templating"]["list"] if v["type"] == "query"]
    return [(where, {**t, "refId": "A", "queryText": fill(t.get("queryText") or t["rawQueryText"]),
                     "rawQueryText": fill(t.get("queryText") or t["rawQueryText"])}) for where, t in found]


def check(call, folder):
    """`call(method, path, body=None, admin=False)` returns (HTTP status, parsed body). Raises AssertionError on the first problem."""
    def ok(method, path, body=None, admin=False):
        status, reply = call(method, path, body, admin)
        assert status == 200, f"{method} {path}: HTTP {status}: {str(reply)[:300]}"
        return reply

    def ask(uid, query):  # without a login, like a viewer
        status, reply = call("POST", "/api/ds/query", {"from": str(FROM_MS), "to": str(TO_MS), "queries": [
            {**query, "refId": "A", "datasource": {"uid": uid, "type": PLUGIN}, "intervalMs": 60000, "maxDataPoints": 500}]})
        result = (reply.get("results") or {}).get("A") or {}
        error = result.get("error") or (None if status == 200 and "frames" in result else f"HTTP {status}: {str(reply)[:300]}")
        values = [f.get("data", {}).get("values") or [] for f in result.get("frames") or []]
        return error, values[0] if values else []

    grafana, plugin = pinned()
    version = ok("GET", "/api/health")["version"]
    assert version == grafana, f"Grafana {version} runs, the Dockerfile names {grafana}"
    found = ok("GET", f"/api/plugins/{PLUGIN}/settings", admin=True)
    assert (found["info"]["version"], found["signature"]) == (plugin, "valid"), f"plugin {found['info']['version']}, signature {found['signature']}"

    count = 0
    for uid, name in STORES.items():
        health = ok("GET", f"/api/datasources/uid/{uid}/health", admin=True)
        assert health.get("status") == "OK", f"{uid}: {health}"
        error, values = ask(uid, {"queryType": "time series", "timeColumns": ["time"], "queryText": "SELECT 1546300800 AS time, 1.5 AS value"})
        assert not error and values == [[1546300800000], [1.5]], f"{uid}: a known point came back as {error or values}"
        before = (folder / name).read_bytes()
        # The second one first takes back `query_only`, which the plugin sets by itself: then only `mode=ro` is left.
        for sql in ("CREATE TABLE written (a)", "PRAGMA query_only=0; CREATE TABLE written (a)"):
            error, _ = ask(uid, {"queryType": "table", "timeColumns": [], "queryText": sql})
            assert (folder / name).read_bytes() == before, f"{uid}: a query could write to the store: {sql}"
            assert error and "readonly" in str(error).lower(), f"{uid}: refused for another reason than being read-only: {error}"

    for board_uid, uid in BOARDS.items():
        board = ok("GET", f"/api/dashboards/uid/{board_uid}")["dashboard"]
        assert board["panels"], f"{board_uid} has no panels"
        if uid is None:
            continue  # its panels ask Prometheus
        for where, query in sqlite_queries(board, uid):
            error, values = ask(uid, query)
            assert not error, f"{board_uid} / {where}: {error}"
            if query["queryType"] == "table":
                with sqlite3.connect(f"file:{folder / STORES[uid]}?mode=ro", uri=True) as con:
                    rows = len(con.execute(query["queryText"]).fetchall())
                got = len(values[0]) if values else 0
                assert got == rows, f"{board_uid} / {where}: {got} rows, SQLite itself gives {rows}"
            if where.startswith("Pipeline"):
                assert values == [["failed"]], f"{board_uid} / {where}: {values}"
            count += 1

    status, _ = call("POST", "/api/dashboards/db", {"dashboard": {"title": "x", "panels": []}, "overwrite": True})
    assert status in (401, 403), f"a viewer could save a dashboard: HTTP {status}"
    return count


def main(image):
    name = f"smoke-grafana-{os.getpid()}"

    def docker(*args, **kw):
        return subprocess.run(["docker", *args], capture_output=True, text=True, **kw)

    def call(method, path, body=None, admin=False):
        login = ["-u", f"admin:{PASSWORD}"] if admin else []
        data = ["-H", "Content-Type: application/json", "--data-binary", "@-"] if body is not None else []
        r = docker("exec", "-i", name, "curl", "-s", "-m", "20", "-X", method, *login, *data, "-w", "\n%{http_code}",
                   f"http://127.0.0.1:3000{path}", input=json.dumps(body) if body is not None else "")
        text, _, status = r.stdout.rpartition("\n")
        try:
            return int(status or 0), json.loads(text or "{}")
        except json.JSONDecodeError:
            return int(status or 0), {"text": text}

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        make_stores(folder)
        mounts = {folder: "/ops", GRAFANA / "dashboards": "/etc/bloodcast/dashboards",
                  GRAFANA / "provisioning": "/etc/grafana/provisioning",
                  GRAFANA / "presenter/datasources/bloodcast-dev.yml": "/etc/grafana/provisioning/datasources/bloodcast-dev.yml"}
        # Docker cannot create the mount point of the last file inside a read-only mount, so provisioning goes in file by file.
        provisioning = mounts.pop(GRAFANA / "provisioning")
        mounts.update({f: f"{provisioning}/{f.relative_to(GRAFANA / 'provisioning')}" for f in (GRAFANA / "provisioning").rglob("*.yml")})
        env = {"GF_SECURITY_ADMIN_PASSWORD": PASSWORD, "GF_AUTH_ANONYMOUS_ENABLED": "true", "GF_AUTH_ANONYMOUS_ORG_ROLE": "Viewer",
               "BLOODCAST_STORE_NAME": Path(STORES["bloodcast-prod"]).stem, "BLOODCAST_DEV_DASHBOARD": "1"}
        try:
            r = docker("run", "-d", "--name", name, "--network", "none", *(a for k, v in env.items() for a in ("-e", f"{k}={v}")),
                       *(a for s, t in mounts.items() for a in ("-v", f"{s}:{t}" if s == folder else f"{s}:{t}:ro")), image)
            assert r.returncode == 0, r.stderr
            for _ in range(45):  # healthy comes before the dashboards are loaded
                status, boards = call("GET", "/api/search?type=dash-db")
                if status == 200 and {b["uid"] for b in boards} == set(BOARDS):
                    break
                time.sleep(2)
            else:
                raise AssertionError(f"the {len(BOARDS)} dashboards did not appear: HTTP {status}: {str(boards)[:300]}")
            for file in STORES.values():  # otherwise the refused writes below would prove nothing
                assert docker("exec", name, "sh", "-c", f"test -w /ops && test -w /ops/{file}").returncode == 0, f"/ops/{file} is not writable"
            count = check(call, folder)
            uid = docker("exec", name, "id", "-u").stdout.strip()
            assert uid == "472", f"Grafana runs as uid {uid}"
            r = docker("logs", name)
            assert "Installing plugin" not in r.stdout + r.stderr, "Grafana tried to download plugins at start"
            print(f"Grafana {pinned()[0]}: {len(BOARDS)} dashboards, {len(STORES)} stores, {count} queries without error")
        except Exception:
            r = docker("logs", "--tail", "80", name)
            print(r.stdout + r.stderr, file=sys.stderr)
            raise
        finally:
            docker("rm", "-f", "-v", name)


if __name__ == "__main__":
    main(sys.argv[1])
