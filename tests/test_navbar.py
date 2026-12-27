"""The navigation bar (docker/navbar): what its proxy lets through, and where its links lead."""

import hashlib
import json
import re
from pathlib import Path

import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).parents[1]
BAR = ROOT / "docker/navbar"
CONF = (BAR / "default.conf.template").read_text(encoding="utf-8")
SCRIPT = (BAR / "shell/bar/bar.js").read_text(encoding="utf-8")

# The only requests other than GET that may reach MLflow: searches, and the read-only GraphQL of the run page.
SEARCHES = {
    "/ajax-api/2.0/mlflow/experiments/search", "/ajax-api/2.0/mlflow/runs/search", "/ajax-api/2.0/mlflow/logged-models/search",
    "/ajax-api/2.0/mlflow/experiments/search-datasets", "/ajax-api/2.0mlflow/experiments/search-datasets",
    "/ajax-api/2.0/mlflow/registered-models/get-latest-versions", "/ajax-api/3.0/mlflow/traces/search",
    "/ajax-api/3.0/mlflow/traces/metrics", "/ajax-api/3.0/mlflow/datasets/search", "/graphql",
}


def _allowed(name):
    """The nginx map `name` as a function of method and path."""
    block = re.search(r"map \S+ \$" + name + r" \{(.*?)\n\}", CONF, re.S).group(1)
    assert "default 0;" in block  # an allow-list: what is not named is refused
    rules = [re.compile(rule) for rule in re.findall(r'"~(.+?)" 1;', block)]
    assert rules and all(rule.pattern.startswith("^") and rule.pattern.endswith("$") for rule in rules)
    return lambda method, path: any(rule.search(f"{method}:{path}") for rule in rules)


@pytest.mark.parametrize("prefix", ["/mlflow", "/mlflow-dev"])
def test_every_mlflow_route_that_writes_is_refused(prefix):
    from mlflow.server import app

    allowed, passed = _allowed("mlflow_allowed"), set()
    for rule in app.url_map.iter_rules():
        path = re.sub(r"<[^>]+>", "x1", str(rule))
        for method in rule.methods - {"HEAD", "OPTIONS", "GET"}:
            if allowed(method, prefix + path):
                passed.add((method, path))
    assert passed == {("POST", path) for path in SEARCHES}
    for method in ("PUT", "PATCH", "DELETE", "OPTIONS"):
        for path in ("/", *SEARCHES, "/ajax-api/2.0/mlflow/runs/get"):
            assert not allowed(method, prefix + path)


def test_mlflow_graphql_changes_nothing():
    """/graphql is let through whole, so a version that adds a real mutation must be noticed here."""
    from mlflow.server.graphql.graphql_schema_extensions import schema

    assert set(schema.graphql_schema.mutation_type.fields) == {"testMutation", "mlflowSearchRuns", "mlflowSearchDatasets"}


def test_the_file_viewer_is_told_to_read_files_the_usual_way():
    """Files kept in a folder: the viewer asks for a direct address first and falls back to /get-artifact only after a 501."""
    block = re.search(r"location ~ (\S*presigned-download-url\$) \{(.*?)\n    \}", CONF, re.S)
    assert re.search(block.group(1), "/mlflow/ajax-api/2.0/mlflow/artifacts/presigned-download-url")
    assert not re.search(block.group(1), "/mlflow/ajax-api/2.0/mlflow/artifacts/presigned-upload-url")
    assert "return 501" in block.group(2) and "proxy_pass" not in block.group(2)  # answered here: no such address is ever made
    allowed = _allowed("mlflow_allowed")
    assert allowed("GET", "/mlflow/get-artifact") and not allowed("POST", "/mlflow/ajax-api/2.0/mlflow/artifacts/presigned-download-url")


@pytest.mark.parametrize("path", [
    "/mlflow/api/2.0/mlflow/runs/search", "/mlflow/ajax-api/2.0/mlflow/gateway-proxy", "/mlflow/ajax-api/3.0/mlflow/assistant/config",
    "/mlflow/ajax-api/2.0/mlflow-artifacts/artifacts", "/mlflow/api/2.0/mlflow-artifacts/artifacts/x", "/mlflow/ajax-api/2.0/mlflow/runs/get/../delete", "/mlflow/metrics", "/mlflowx/",
])
def test_reads_the_screens_do_not_need_are_refused_too(path):
    assert not _allowed("mlflow_allowed")("GET", path)


def test_ready_made_answers_are_for_reading_only():
    blocks = re.findall(r"location ~ \^/mlflow\(-dev\)\?/ajax-api/\S+ \{.*?return 200", CONF, re.S)
    assert len(blocks) == 3 and all("if ($request_method != GET) { return 403; }" in block for block in blocks)


def test_what_the_mlflow_screens_read_is_allowed():
    allowed = _allowed("mlflow_allowed")
    for path in ("/", "/static-files/static/js/main.00d66947.js", "/get-artifact", "/ajax-api/2.0/mlflow-artifacts/artifacts/1/0a1b/artifacts/model.json", "/ajax-api/2.0/mlflow/registered-models/get",
                 "/ajax-api/2.0/mlflow/experiments/get-by-name", "/ajax-api/2.0/mlflow/logged-models/m-0a1b", "/ajax-api/3.0/mlflow/server-info"):
        assert allowed("GET", "/mlflow" + path), path
    for path in SEARCHES:
        assert allowed("POST", "/mlflow" + path), path


def test_grafana_only_shows_dashboards():
    allowed = _allowed("grafana_allowed")
    dto = "/grafana/apis/dashboard.grafana.app/v1beta1/namespaces/default/dashboards/bloodcast-operations/dto"
    assert allowed("GET", dto)
    assert allowed("GET", dto.replace("/v1beta1/", "/v2/")) and not allowed("GET", dto.replace("/v1beta1/", "/v1/../"))  # the version is Grafana's own choice
    assert not allowed("GET", dto.replace("/default/", "/other/"))
    for method in ("PUT", "POST", "PATCH", "DELETE"):
        assert not allowed(method, dto)
    assert allowed("GET", "/grafana/d/bloodcast-operations/operations") and allowed("POST", "/grafana/api/ds/query")
    opened = dto.removesuffix("/dto")
    for method, path in [
        ("GET", opened), ("PUT", opened), ("DELETE", opened), ("GET", opened.rsplit("/", 1)[0]),
        ("GET", "/grafana/login"), ("POST", "/grafana/login"), ("GET", "/grafana/api/admin/settings"), ("POST", "/grafana/api/dashboards/db"),
        ("DELETE", "/grafana/api/dashboards/uid/bloodcast-operations"), ("POST", "/grafana/api/annotations"), ("PUT", "/grafana/api/user/password"),
        ("GET", "/grafana/api/datasources"), ("POST", "/grafana/api/snapshots"), ("GET", "/grafana/explore"), ("GET", "/grafana/api/live/ws"),
        ("POST", "/grafana/api/folders/x"), ("POST", "/grafana/api/plugins/x/settings"),
    ]:
        assert not allowed(method, path), (method, path)


def test_the_bar_credits_the_public_data_as_its_licence_asks():
    credit = re.search(r'<span class="credit">(.*?)</span>', (BAR / "shell/index.html").read_text(encoding="utf-8")).group(1)
    assert "Liang" in credit and "https://doi.org/10.5281/zenodo.14651033" in credit
    assert "CC BY 4.0" in credit and "https://creativecommons.org/licenses/by/4.0/" in credit
    assert credit.count("<a ") == credit.count('target="_blank" rel="noopener')  # these leave the bar, so they open a new tab
    assert "link.origin !== location.origin" in SCRIPT  # the bar does not take them for its own parts


@pytest.mark.parametrize("name", ["bar.js", "bar.css", "mlflow.css", "mlflow.js"])
def test_a_changed_file_of_the_bar_gets_a_new_address(name):
    """Cloudflare tells browsers to keep these files for hours, whatever nginx says: an old script on the new page
    left the selector of runs hidden. The page itself is always asked for again, so it carries the version."""
    version = hashlib.md5((BAR / "shell/bar" / name).read_bytes()).hexdigest()[:8]
    target = CONF if name.startswith("mlflow.") else (BAR / "shell/index.html").read_text(encoding="utf-8")
    assert f'"/bar/{name}?v={version}"' in target


def test_the_selector_of_runs_is_empty_until_it_is_configured():
    """The names and addresses of the runs come from the deployment, so no private run is named in the repository."""
    bar = yaml.safe_load((ROOT / "docker-compose.navbar.yml").read_text(encoding="utf-8"))["services"]["navbar"]
    assert bar["environment"]["BLOODCAST_BAR_RUNS"] == "${BLOODCAST_BAR_RUNS:-[]}"
    page = (BAR / "shell/index.html").read_text(encoding="utf-8")
    assert re.search(r'<select class="runs" aria-label="[^"]+" hidden></select>', page)
    answer = re.search(r"location = /bar/config\.json \{.*?return 200 '(.*?)';", CONF, re.S).group(1)
    filled = re.sub(r'\$\{BLOODCAST_BAR_RUNS\}', '[{"name":"A","url":"https://a.example"}]', answer)
    assert json.loads(re.sub(r"\$\{\w+\}", "x", filled))["runs"] == [{"name": "A", "url": "https://a.example"}]


def test_every_link_of_the_bar_is_an_address_that_can_be_opened():
    page = (BAR / "shell/index.html").read_text(encoding="utf-8")
    links = {link for link in re.findall(r'<a href="([^"]+)"', page) if not link.startswith("https://")}
    assert links == {"/", "/van-hanh", "/mo-hinh", "/mo-hinh/quyet-dinh", "/thu-nghiem"}
    parts = SCRIPT[SCRIPT.index("const PARTS"):SCRIPT.index("const main")]
    assert set(re.findall(r'^  "(/[^"]*)": \{', parts, re.M)) == links
    served = re.compile(re.search(r"location ~ (\S+) \{ try_files /index", CONF).group(1))
    assert all(served.search(link) for link in links - {"/thu-nghiem"})
    # The workbench has no address of its own until it is configured.
    assert re.search(r'location = /thu-nghiem \{\s+if \(\$mlflow_dev_upstream = ""\) \{ return 404; \}', CONF)
    assert 'href="/thu-nghiem" hidden' in page


def test_mlflow_is_opened_by_name_in_training_mode():
    assert 'TRAINING = "workflowType=machine_learning"' in SCRIPT
    assert not re.search(r"experiments/\d", SCRIPT)  # never a fixed number: another store has others
    assert "experiments/get-by-name?experiment_name=" in SCRIPT and "registered-models/search?" in SCRIPT
    # This one turns off the registry page that shows aliases; the advert has its own setting.
    assert "dismiss_next_model_registry_ui" not in SCRIPT and "_mlflow_model_registry_promo_modal_dismissed_v1" in SCRIPT


def test_the_overlay_adds_the_bar_and_changes_only_grafana():
    overlay = yaml.safe_load((ROOT / "docker-compose.navbar.yml").read_text(encoding="utf-8"))
    base = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    assert set(overlay) == {"services"} and set(overlay["services"]) == {"navbar", "grafana"}
    assert set(overlay["services"]["grafana"]) == {"environment"}
    bar = overlay["services"]["navbar"]
    assert all(port.startswith("127.0.0.1:") for port in bar["ports"]) and all(volume.endswith(":ro") for volume in bar["volumes"])
    assert "@sha256:" in bar["image"]
    for name in ("FORECAST", "GRAFANA", "MLFLOW"):
        service = bar["environment"][f"BLOODCAST_BAR_{name}"].split(":")[0]
        assert set(base["services"][service]["networks"]) & set(bar["networks"])
    wanted = set(re.findall(r"\$\{(BLOODCAST_BAR_\w+)\}", CONF))
    assert wanted == {key for key in bar["environment"] if key.startswith("BLOODCAST_BAR_")}


@pytest.mark.parametrize("environments", [["prod"], ["prod", "dev"]])
def test_the_replay_control_under_the_bar(monkeypatch, environments):
    from streamlit.testing.v1 import AppTest

    from bloodcast import dashboard, replay_player

    state = {"target_series": "platelet_total", "run_mode": "demo", "ops_end": "2018-12-31", "last_run_day": "2018-10-01",
             "display": {"data_source": "Zenodo 14651033"}}
    forecast = {"d": "2018-10-01", "f": 70, "lo": 60, "hi": 80}
    recording = {"meta": {"target_series": "platelet_total", "data_source": "Zenodo 14651033"}, "forecasts": [{**forecast, "d": "2018-09-30"}, forecast],
                 "monitoring": [], "alerts": []}
    answers = {"/state": state, "/replay/bundle": recording,
               "/snapshot": {"state": state, "latest": {"target_date": "2018-10-01", "forecast": 70, "lower": 60, "upper": 80}}}
    monkeypatch.setattr(dashboard, "get", lambda path, **kw: answers[path])
    monkeypatch.setattr(replay_player, "_fetch_envs", lambda get: {"environments": [{"id": name} for name in environments]})
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    monkeypatch.setenv("BLOODCAST_GRAFANA_URL", "https://grafana.example")
    app = AppTest.from_string("from bloodcast.dashboard import page\npage()").run()
    assert app.expander[0].label == "Xem ngày khác"
    app.session_state["bc_clock"] = True
    app.run()
    app.date_input[0].set_value(pd.Timestamp("2018-09-30").date()).run()
    assert not app.exception
    where = "Prod tại " if len(environments) > 1 else ""
    assert f"Đang xem lại {where}dự báo ngày 30/09/2018." in [info.value for info in app.info]
    shown = " ".join(text.value for text in [*app.markdown, *app.caption])
    assert "Vận hành" not in shown and "Zenodo" not in shown
