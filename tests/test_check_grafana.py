"""./demo up must really run the panel queries: a dashboard whose store is a variable used to give 0 queries and pass."""

import importlib.util
import json

import httpx
import pytest

spec = importlib.util.spec_from_file_location("check_demo", "tools/check_demo.py")
check_demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_demo)
STORES = [{"uid": u, "name": u, "type": check_demo.SQLITE} for u in ("bloodcast-prod", "bloodcast-dev")]


def _client(panels, asked, broken=None):
    def reply(request):
        path = request.url.path
        if path == "/api/datasources":
            return httpx.Response(200, json=STORES)
        if path.endswith("/health"):
            return httpx.Response(200, json={"status": "OK"})
        if path == "/api/search":
            return httpx.Response(200, json=[{"uid": "ops"}])
        if path.startswith("/api/dashboards"):
            return httpx.Response(200, json={"dashboard": {"title": "Operations", "panels": panels}})
        query = json.loads(request.content)["queries"][0]
        asked.append((query["datasource"]["uid"], query["queryText"]))
        bad = query["datasource"]["uid"] == broken
        return httpx.Response(200, json={"results": {"A": {"error": "no such table"} if bad else {}}})

    return httpx.Client(transport=httpx.MockTransport(reply))


PANEL = {"title": "Champion", "datasource": {"uid": "${env}", "type": check_demo.SQLITE}, "targets": [{"queryText": "SELECT 1"}]}


def test_a_panel_with_a_store_variable_is_run_on_every_store():
    asked = []
    check_demo.verify_grafana(_client([PANEL], asked), "http://g", "p")
    assert asked == [("bloodcast-prod", "SELECT 1"), ("bloodcast-dev", "SELECT 1")]
    with pytest.raises(ValueError, match="Champion"):
        check_demo.verify_grafana(_client([PANEL], [], broken="bloodcast-dev"), "http://g", "p")


def test_running_no_query_at_all_is_an_error():
    with pytest.raises(ValueError, match="no panel quer"):
        check_demo.verify_grafana(_client([], []), "http://g", "p")
