"""Starts the stock Grafana, Prometheus and nginx of the AWS deployment against a real PostgreSQL and asks every dashboard query,
then reads Grafana as a visitor of the public address does: through the navigation bar, without a Grafana password.

    python tools/smoke_aws_pages.py postgresql://postgres@127.0.0.1:PORT/postgres NETWORK

Needs Docker and an empty throwaway PostgreSQL without a password, which is called `db` in the Docker network NETWORK; creates the
database `bloodcast` in it. Grafana and Prometheus join that network and are reachable only from this machine, on free ports.
The images, commands and variables come from infra/ecs/task/main.tf, the settings from docker/grafana/aws/render.sh, the rows are invented.
Not covered: what the panels look like, and AWS itself.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from base64 import b64encode
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
import smoke_grafana as smoke  # noqa: E402

from bloodcast import cloud  # noqa: E402
from bloodcast.ops import database  # noqa: E402
from bloodcast.ops.store import Store, copy_to_postgres  # noqa: E402

ORIGIN_KEY = "ci-only-origin"
PASSWORD = "ci-only"  # of containers and a database that are thrown away; not a secret
STORE = "prod_zenodo_2019"


def docker(*args):
    done = subprocess.run(["docker", *args], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout + done.stderr


def http(url, body=None, key=None):
    """As the administrator of Grafana, or with `key` as a visitor whose request came through CloudFront."""
    who = {"Authorization": "Basic " + b64encode(f"admin:{PASSWORD}".encode()).decode()} if key is None else {"X-Bloodcast-Origin": key}
    request = urllib.request.Request(url, headers={"Content-Type": "application/json", **who},
                                     data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            return reply.status, json.loads(reply.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, {"text": error.read().decode(errors="replace")[:500]}
    except (OSError, ValueError) as error:
        return 0, {"text": str(error)}


def wait(what, ready, seconds=90):
    end = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < end, f"{what} did not become ready"
        time.sleep(2)


def queries(board):
    """(where, SQL, format) for every panel, annotation and variable, filled in as the browser does."""
    fill = lambda sql: sql.replace("${env}", "bloodcast-prod").replace("$__from", str(smoke.FROM_MS)).replace("$__to", str(smoke.TO_MS))
    for panel in [p for q in board["panels"] for p in (q, *q.get("panels", []))]:  # also inside a closed row
        yield from ((panel["title"], fill(t["rawSql"]), t["format"]) for t in panel.get("targets", []))
    yield from ((a["name"], fill(a["target"]["rawSql"]), "table") for a in board["annotations"]["list"] if a.get("target", {}).get("rawSql"))
    yield from ((v["name"], fill(v["query"]), "table") for v in board["templating"]["list"] if v["type"] == "query")


def main(admin_url, network):
    conn = database.connect(admin_url, 10)
    conn.script("CREATE DATABASE bloodcast")
    conn.close()
    place = f"{admin_url.rpartition('/')[0]}/bloodcast#{STORE}"
    images = dict(re.findall(r'(\w+)_image\s+= "([^"]+)"', (ROOT / "infra/ecs/task/main.tf").read_text(encoding="utf-8")))
    names = (f"{network}-grafana", f"{network}-prometheus", f"{network}-navbar")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        smoke.make_stores(work)
        copy_to_postgres(work / smoke.STORES["bloodcast-prod"], place)
        os.environ["BLOODCAST_READER_PASSWORD"] = PASSWORD
        cloud._grant_reader(place)
        config = work / "config"
        config.mkdir()
        subprocess.run(["sh", "docker/grafana/aws/render.sh", str(config)], cwd=ROOT, check=True,
                       env={**os.environ, "BLOODCAST_PERIOD_START": "2019-01-01", "BLOODCAST_PERIOD_END": "2019-12-31"})
        for file in (*config.rglob("*.yml"), *config.rglob("*.template")):  # rendered for this folder, but mounted at /config
            file.write_text(file.read_text(encoding="utf-8").replace(str(config), "/config"), encoding="utf-8")
        for path in (config, *config.rglob("*")):  # the containers run as other users
            path.chmod(path.stat().st_mode | (0o555 if path.is_dir() else 0o444))
        common = ["-d", "--network", network, "-v", f"{config}:/config:ro"]
        env = {"BLOODCAST_DB_HOST": "db", "BLOODCAST_DB_SSLMODE": "disable", "GF_PATHS_PROVISIONING": "/config/provisioning",
               "GF_SECURITY_ADMIN_PASSWORD": PASSWORD, "BLOODCAST_READER_PASSWORD": PASSWORD, "GF_PLUGINS_PREINSTALL_DISABLED": "true",
               "GF_ANALYTICS_REPORTING_ENABLED": "false", "GF_ANALYTICS_CHECK_FOR_UPDATES": "false", "GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES": "false",
               "GF_AUTH_ANONYMOUS_ENABLED": "true", "GF_AUTH_ANONYMOUS_ORG_ROLE": "Viewer", "GF_SERVER_ROOT_URL": "https://demo.invalid/grafana/",
               "GF_SERVER_SERVE_FROM_SUB_PATH": "true"}
        bar_env = {"NGINX_ENVSUBST_FILTER": "^BLOODCAST_BAR_", "NGINX_ENVSUBST_TEMPLATE_DIR": "/config/navbar/templates", "BLOODCAST_BAR_ORIGIN_KEY": ORIGIN_KEY,
                   "BLOODCAST_BAR_GRAFANA": f"{names[0]}:3000", "BLOODCAST_BAR_RUNS": "[]",
                   **{f"BLOODCAST_BAR_{n}": "" for n in ("FORECAST", "MLFLOW", "MLFLOW_DEV", "DASHBOARD", "MODEL", "DECISIONS", "CREDIT")}}
        try:
            docker("run", "--name", names[0], "-m", "512m", "-p", "127.0.0.1::3000", *common, *(a for k, v in env.items() for a in ("-e", f"{k}={v}")), images["grafana"])
            docker("run", "--name", names[1], "-m", "384m", "-p", "127.0.0.1::9090", "--network-alias", "prometheus", *common, images["prometheus"], "--config.file=/config/prometheus/prometheus.yml",
                   "--storage.tsdb.path=/prometheus", "--storage.tsdb.retention.time=90d", "--storage.tsdb.retention.size=2GB")
            docker("run", "--name", names[2], "-m", "128m", "-p", "127.0.0.1::8080", *common, *(a for k, v in bar_env.items() for a in ("-e", f"{k}={v}")), images["navbar"])
            base = "http://" + docker("port", names[0], "3000/tcp").strip() + "/grafana"
            bar = "http://" + docker("port", names[2], "8080/tcp").strip()
            prometheus = "http://" + docker("port", names[1], "9090/tcp").strip()
            wait("Grafana", lambda: {b["uid"] for b in http(f"{base}/api/search?type=dash-db")[1] if isinstance(b, dict)} == {"bloodcast", "bloodcast-operations"})
            wait("Prometheus", lambda: len(http(f"{prometheus}/api/v1/rules")[1].get("data", {}).get("groups", [])) == 1)
            for uid in ("bloodcast-prod", "prometheus"):
                status, health = http(f"{base}/api/datasources/uid/{uid}/health")
                assert status == 200 and health.get("status") == "OK", f"{uid}: {health}"

            def ask(sql, form="table"):
                status, reply = http(f"{base}/api/ds/query", {"from": str(smoke.FROM_MS), "to": str(smoke.TO_MS), "queries": [{
                    "refId": "A", "datasource": {"uid": "bloodcast-prod"}, "rawSql": sql, "rawQuery": True, "format": form, "intervalMs": 60000, "maxDataPoints": 500}]})
                result = (reply.get("results") or {}).get("A") or {}
                error = result.get("error") or (None if status == 200 and "frames" in result else f"HTTP {status}: {str(reply)[:300]}")
                values = [f.get("data", {}).get("values") or [] for f in result.get("frames") or []]
                return error, values[0] if values else []

            error, values = ask("SELECT 1546300800 AS time, 1.5::float8 AS value", "time_series")
            assert not error and values == [[1546300800000], [1.5]], f"a known point came back as {error or values}"
            error, _ = ask(f"DELETE FROM {STORE}.night_runs")
            assert error, "Grafana could write to the store"
            reader = Store(place, readonly=True)
            assert reader.query("SELECT COUNT(*) AS n FROM night_runs")[0]["n"] == 2
            board, count = http(f"{base}/api/dashboards/uid/bloodcast-operations")[1]["dashboard"], 0
            for where, sql, form in queries(board):
                error, values = ask(sql, form)
                assert not error, f"{where}: {error}"
                rows = len(reader.query(sql))
                got = len(values[0]) if values else 0
                assert got == rows, f"{where}: Grafana shows {got} rows, PostgreSQL gives {rows}"
                if where.startswith("Pipeline"):
                    assert values == [["failed"]], f"{where}: {values}"
                count += 1
            reader.conn.close()
            assert count > 15, f"only {count} queries were asked"
            print(f"{count} queries without error on the stock Grafana")

            question = {"from": str(smoke.FROM_MS), "to": str(smoke.TO_MS), "queries": [{"refId": "A", "datasource": {"uid": "bloodcast-prod"}, "rawSql": "SELECT 1 AS one", "rawQuery": True, "format": "table"}]}
            wait("The bar", lambda: http(f"{bar}/bar/config.json", key=ORIGIN_KEY)[0] == 200)
            assert http(f"{bar}/grafana/api/health", key=ORIGIN_KEY)[0] == 200
            opened = f"{bar}/grafana/apis/dashboard.grafana.app/v1beta1/namespaces/default/dashboards/bloodcast-operations/dto"
            assert http(opened, key=ORIGIN_KEY)[0] == 200, "the browser could not open the dashboard"
            status, reply = http(f"{bar}/grafana/api/ds/query", question, key=ORIGIN_KEY)
            assert status == 200 and reply["results"]["A"]["frames"][0]["data"]["values"] == [[1]], f"a visitor gets {status}: {reply}"
            for path in ("/", "/bar/config.json", "/grafana/api/health", "/healthz"):
                for wrong in ("", "another"):
                    assert http(bar + path, key=wrong)[0] == 403, f"{path} answers without the key of CloudFront"
            for path, body in {"/grafana/api/dashboards/db": {}, "/grafana/api/datasources": None, "/grafana/api/admin/settings": None, "/grafana/login": {}}.items():
                assert http(bar + path, body, key=ORIGIN_KEY)[0] == 403, f"a visitor reaches {path}"
            assert http(f"{base}/api/dashboards/db", {"dashboard": {"title": "x"}}, key="none")[0] in (401, 403), "a visitor could write"
            print("the bar shows Grafana to a visitor, and changes nothing")
            print(docker("stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}", *names))
        except Exception:
            for name in names:
                print(subprocess.run(["docker", "logs", "--tail", "60", name], capture_output=True, text=True, check=False), file=sys.stderr)
            raise
        finally:
            subprocess.run(["docker", "rm", "-f", "-v", *names], capture_output=True, check=False)


if __name__ == "__main__":
    main(*sys.argv[1:])
