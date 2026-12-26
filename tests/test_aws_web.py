"""The public address (infra/ecs/web.tf): who gets past the login at the edge, checked by running that program with a stand-in store."""

import json
import os
import re
import shutil
import subprocess
from base64 import b64encode
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ECS = ROOT / "infra/ecs"
WEB = (ECS / "web.tf").read_text(encoding="utf-8")
LOGIN = (ECS / "web/login.js").read_text(encoding="utf-8")
CONF = (ROOT / "docker/navbar/default.conf.template").read_text(encoding="utf-8")
PASSWORD = "made-up-for-this-test"
COOKIE = "__Host-bloodcast"

# Runs a list of steps. {"cookie": n} uses the cookie that step n got; {"store": {...}} changes the store; {"clock": s} moves the time.
RUNNER = r"""
const crypto = require('crypto');
const steps = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const data = {}; let ahead = 0; const real = Date.now; Date.now = () => real() + ahead * 1000;
const cf = { kvs: () => ({ exists: async (k) => k in data, get: async (k) => { if (!(k in data)) throw new Error('KeyNotFound'); return data[k]; } }) };
PROGRAM
(async () => {
  const out = [];
  for (const step of steps) {
    if (step.store) for (const k in step.store) { if (step.store[k] === null) delete data[k]; else data[k] = step.store[k]; }
    if (step.clock) ahead += step.clock;
    if (!step.uri) { out.push(null); continue; }
    const cookies = {};
    if (step.cookie !== undefined) cookies['__Host-bloodcast'] = { value: typeof step.cookie === 'number' ? out[step.cookie].cookies['__Host-bloodcast'].value : step.cookie };
    if (step.forge) cookies['__Host-bloodcast'].value = cookies['__Host-bloodcast'].value.replace(new RegExp(step.forge[0]), step.forge[1]);
    const headers = {}; for (const k in step.headers || {}) headers[k] = { value: step.headers[k] };
    out.push(await handler({ request: { method: step.method || 'GET', uri: step.uri, querystring: {}, headers, cookies } }));
  }
  console.log(JSON.stringify(out));
})();
"""


def _record(password=PASSWORD, salt="0a1b"):
    import hashlib

    return f"{salt}:{hashlib.sha256((salt + password).encode()).hexdigest()}"


READY = {"store": {"origin-key": "the-origin-key", "session-key": "the-session-key", "user.an": _record()}}


def _run(*steps):
    if not shutil.which("node"):
        assert not os.environ.get("CI"), "CI must run the login"
        pytest.skip("needs node")
    program = LOGIN.replace("import cf from 'cloudfront';\n", "").replace("const crypto = require('crypto');\n", "")
    assert "import " not in program and "require(" not in program
    done = subprocess.run(["node", "-e", RUNNER.replace("PROGRAM", program)], input=json.dumps(steps), capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _basic(name="an", password=PASSWORD):
    return {"uri": "/bar/login", "method": "POST", "headers": {"authorization": "Basic " + b64encode(f"{name}:{password}".encode()).decode()}}


def _passed(answer):
    return "uri" in answer  # the request itself goes on to the machine; anything else is an answer of the edge


@pytest.mark.parametrize("uri", ["/bar/login.html", "/bar/login.css", "/bar/login.js", "/bar/icon.svg"])
def test_only_the_login_page_is_open(uri):
    answer = _run(READY, {"uri": uri})[1]
    assert _passed(answer) and answer["headers"]["x-bloodcast-origin"]["value"] == "the-origin-key"
    page = (ROOT / "docker/navbar/shell/bar/login.html").read_text(encoding="utf-8")
    assert set(re.findall(r'(?:href|src)="([^"]+)"', page)) == {"/bar/icon.svg", "/bar/login.css", "/bar/login.js"}  # it needs nothing else


@pytest.mark.parametrize("uri", [
    "/", "/forecast/", "/forecast/_stcore/stream", "/forecast/static/js/index.CbQtRkVt.js", "/healthz", "/bar/bar.js", "/bar/config.json", "/bar/", "/bar/login.html/", "/bar/loginxhtml",
    "/van-hanh", "/mo-hinh", "/mo-hinh/quyet-dinh", "/grafana/d/bloodcast-operations/operations", "/grafana/api/ds/query", "/mlflow/", "/mlflow/graphql", "/mlflow-dev/", "/unknown",
    # nginx would turn these into /grafana/ or /mlflow/ after the check
    "/bar/../grafana/api/health", "/bar/%2e%2e/grafana/api/health", "/forecast/%2E%2E/mlflow/", "/forecast/..%2fmlflow/", "//grafana/", "/bar//../mlflow/", "/forecast/..", "/bar/..\\mlflow/",
    "/BAR/x", "/forecast", "/forecastx/", "/bar/login/../../mlflow/"])
def test_everything_else_needs_a_login(uri):
    answers = _run(READY, {"uri": uri}, {"uri": uri, "method": "POST"}, {"uri": uri, "headers": {"sec-fetch-dest": "document"}})[1:]
    assert not any(_passed(a) for a in answers)
    assert [a["statusCode"] for a in answers] == [401, 401, 302]
    assert "the-origin-key" not in json.dumps(answers)


def test_a_login_opens_the_rest_and_nothing_secret_goes_on():
    _, reply, page = _run(READY, _basic(), {"uri": "/grafana/api/ds/query", "method": "POST", "cookie": 1, "headers": {"authorization": "Basic abc"}})
    assert reply["statusCode"] == 200 and "Max-Age" not in reply["cookies"][COOKIE]["attributes"]
    assert {"Secure", "HttpOnly", "SameSite=Lax", "Path=/"} == set(reply["cookies"][COOKIE]["attributes"].split("; "))
    assert _passed(page) and COOKIE not in page["cookies"] and "authorization" not in page["headers"]
    assert PASSWORD not in json.dumps(reply)


@pytest.mark.parametrize("attempt", [
    _basic(password="wrong"), _basic(password=""), _basic(name="nobody"), _basic(name=""), _basic(name="AN"), _basic(name="an:x"), {**_basic(), "method": "GET"},
    {"uri": "/bar/login", "method": "POST"}, {"uri": "/bar/login", "method": "POST", "headers": {"authorization": "Bearer x"}},
    {"uri": "/bar/login", "method": "POST", "headers": {"authorization": "Basic %%%"}},
    # the names of the other entries in the store are not users
    _basic(name="session-key", password="x"), _basic(name="../origin-key", password="x")])
def test_a_wrong_login_is_refused(attempt):
    answer = _run(READY, attempt)[1]
    assert answer["statusCode"] == 401 and "cookies" not in answer


@pytest.mark.parametrize("cookie", ["", "an", "an.9999999999.", "an.9999999999." + "0" * 64, "an.9999999999.x.y", "nobody.9999999999." + "0" * 64])
def test_an_invented_cookie_is_refused(cookie):
    assert _run(READY, {"uri": "/mlflow/", "cookie": cookie})[1]["statusCode"] == 401


@pytest.mark.parametrize("change", [[r"^an\.", "binh."], [r"\.\d{10}\.", ".9999999999."], [r"^", " "], [r".$", ""]])
def test_a_changed_cookie_is_refused(change):
    both = {"store": {**READY["store"], "user.binh": _record("other", "ff")}}
    answers = _run(both, _basic(), {"uri": "/mlflow/", "cookie": 1}, {"uri": "/mlflow/", "cookie": 1, "forge": change})
    assert _passed(answers[2]) and answers[3]["statusCode"] == 401


@pytest.mark.parametrize("change", [{"clock": 12 * 3600 + 5}, {"store": {"user.an": None}}, {"store": {"user.an": _record("a new one", "77")}}, {"store": {"session-key": "another"}}])
def test_a_session_ends_after_its_time_or_when_the_user_changes(change):
    answers = _run(READY, _basic(), {"uri": "/mlflow/", "cookie": 1}, change, {"uri": "/mlflow/", "cookie": 1})
    assert _passed(answers[2]) and answers[4]["statusCode"] == 401


def test_an_empty_store_closes_everything():
    """Right after the first apply, before web-user.sh has run."""
    assert [a["statusCode"] for a in _run({"uri": "/bar/login.html"}, {"uri": "/"}, {"uri": "/mlflow/"}, _basic())] == [503, 401, 401, 401]


@pytest.mark.parametrize(("asked", "next_page"), [("/", "/"), ("/van-hanh", "/van-hanh"), ("/mo-hinh/quyet-dinh", "/mo-hinh/quyet-dinh"), ("//evil.example", "/"), ("/a:b", "/")])
def test_after_the_login_the_browser_stays_on_this_site(asked, next_page):
    from urllib.parse import quote

    answer = _run(READY, {"uri": asked, "headers": {"sec-fetch-dest": "document"}})[1]
    assert answer["headers"]["location"]["value"] == "/bar/login.html?next=" + quote(next_page, safe="")
    page = (ROOT / "docker/navbar/shell/bar/login.js").read_text(encoding="utf-8")
    assert r'/^\/[\w/-]*$/.test(wanted) && !wanted.includes("//")' in page


def test_the_program_fits_the_limits_of_the_edge():
    assert len(LOGIN.encode()) < 10 * 1024
    assert not re.search(r"\?\.|\?\?|setTimeout|fetch\(|class ", LOGIN)  # not in runtime 2.0
    assert 'runtime                      = "cloudfront-js-2.0"' in WEB


def test_the_machine_answers_only_cloudfront_and_only_with_the_key():
    assert "cidr" not in WEB and re.search(r"prefix_list_id\s+= data.aws_ec2_managed_prefix_list.cloudfront.id", WEB)
    assert set(re.findall(r"(?:from|to)_port\s+= (\S+)", WEB)) == {"module.task.host_ports.navbar"}
    server = CONF[CONF.index("server {"):]
    assert "if ($http_x_bloodcast_origin != $origin_key) { return 403; }" in server[:server.index("location")]
    assert 'viewer_protocol_policy   = "redirect-to-https"' in WEB


def test_every_part_of_the_address_exists_only_when_it_is_turned_on():
    for kind, body in re.findall(r'resource "(\w+)" "\w+" \{(.*?)\n\}', WEB, re.S):
        assert re.search(r"count\s+= local\.(web|domain)\n", body), kind
    assert "var.web_enabled ? 1 : 0" in WEB and 'var.web_enabled && var.web_domain != "" ? 1 : 0' in WEB


@pytest.mark.parametrize(("domain", "accepted"), [("", True), ("bloodcast.example.io.vn", True), ("https://a.example.com", False), ("a.example.com/", False), ("example", False), ("*.example.com", False)])
def test_only_a_bare_name_is_a_domain(tmp_path, domain, accepted):
    from test_aws_ecs import _evaluate

    shutil.copy(ECS / "variables.tf", tmp_path)
    values = {"app_digest": "sha256:" + "a" * 64, "alert_email": "a@example.invalid", "web_domain": domain}
    if accepted:
        assert _evaluate(tmp_path, "var.web_domain", values) == domain
    else:
        with pytest.raises(AssertionError):
            _evaluate(tmp_path, "var.web_domain", values)


def test_no_password_or_key_is_written_down():
    script = (ECS / "web-user.sh").read_text(encoding="utf-8")
    assert "origin-key" not in WEB and "custom_header" not in WEB  # both would put the key into the state
    assert "file:///dev/stdin" in script and not re.search(r'--(?:value|puts)\b', script)  # nor on a command line
