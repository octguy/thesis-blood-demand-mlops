"""The AWS deployment (infra/ecs), checked offline with invented values: no AWS account, provider, Docker daemon or real data."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from bloodcast import cloud
from bloodcast.ops import database

ROOT = Path(__file__).resolve().parents[1]
ECS = ROOT / "infra/ecs"
APP = "registry.invalid/bloodcast@sha256:" + "a" * 64
MAIN = (ECS / "main.tf").read_text(encoding="utf-8")


def _evaluate(folder, expression, variables):
    """The value of a Terraform expression inside a module without providers. Uses `console`: no plan, no state, no download."""
    if not shutil.which("terraform"):
        pytest.skip("needs the terraform CLI")
    (folder / ".none").mkdir(exist_ok=True)
    (folder / "test.tfvars.json").write_text(json.dumps(variables), encoding="utf-8")
    env = {"PATH": os.environ["PATH"], "HOME": str(folder), "CHECKPOINT_DISABLE": "1"}
    init = ["terraform", "init", "-input=false", "-backend=false", f"-plugin-dir={folder / '.none'}"]
    subprocess.run(init, cwd=folder, env=env, capture_output=True, check=True)
    done = subprocess.run(["terraform", "console", "-var-file=test.tfvars.json"], cwd=folder, env=env, capture_output=True, text=True, check=False,
                          input=f"base64encode(jsonencode({expression}))\n")  # base64: the console escapes ${ in strings
    # The console reports a refused variable on stdout and still exits with 0.
    assert done.returncode == 0 and done.stdout.isascii(), done.stdout + done.stderr
    return json.loads(base64.b64decode(done.stdout.strip().strip('"')))


def _task(root, web):
    shutil.copytree(ECS / "task", root / "infra/ecs/task", ignore=shutil.ignore_patterns(".terraform*"))
    shutil.copytree(ROOT / "configs/public", root / "configs/public")
    out = _evaluate(root / "infra/ecs/task", "{containers = local.containers, ports = local.ports, host_ports = local.host_ports, config = local.config}", {
        "app_image": APP, "release_note": "", "region": "test-1", "log_group": "/ecs/demo", "bucket": "demo-files", "db_host": "db.invalid",
        "host_ip": "10.40.0.10", "secrets": {"writer": "arn:writer", "reader": "arn:reader", "grafana": "arn:grafana", "tunnel": "arn:tunnel"},
        "address": "demo.invalid" if web else ""})
    return {**out, "service": {c["name"]: c for c in out["containers"]["service"]}, "nightly": out["containers"]["nightly"][0]}


@pytest.fixture(scope="module")
def task(tmp_path_factory):
    return _task(tmp_path_factory.mktemp("task"), web=False)


@pytest.fixture(scope="module")
def public(tmp_path_factory):
    """The same with the public address turned on."""
    return _task(tmp_path_factory.mktemp("public"), web=True)


def _env(container):
    return {e["name"]: e["value"] for e in container["environment"]}


def _secrets(container):
    return {s["name"]: s["valueFrom"] for s in container["secrets"]}


# --- What runs where ------------------------------------------------------------------------------------------------------

def test_the_machine_runs_the_pages_and_fargate_runs_the_night(task):
    assert set(task["service"]) == {"config", "mlflow", "api", "dashboard", "prometheus", "grafana"}
    assert [c["name"] for c in task["containers"]["nightly"]] == ["nightly"]
    assert task["nightly"]["command"] == ["python", "-m", "bloodcast.cloud", "night"]
    assert "restartPolicy" not in task["nightly"]  # a failed night is reported, not repeated blindly
    everything = json.dumps(task["containers"])
    assert "prefect server" not in everything and "PREFECT_API_URL" not in everything and "sqlite" not in everything
    assert all("@sha256:" in c["image"] for c in [*task["service"].values(), task["nightly"]])


def test_stock_images_are_the_ones_tested_elsewhere(task):
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    assert task["service"]["prometheus"]["image"] == compose["prometheus"]["image"]
    assert f"FROM {task['service']['grafana']['image']}\n" in (ROOT / "docker/grafana/Dockerfile").read_text(encoding="utf-8")


def test_only_mlflow_and_the_night_can_write_the_database(task):
    who = {c["name"]: _secrets(c) for c in [*task["service"].values(), task["nightly"]] if c["secrets"]}
    assert who == {
        "mlflow": {"PGPASSWORD": "arn:writer"}, "api": {"PGPASSWORD": "arn:reader"},
        "grafana": {"GF_SECURITY_ADMIN_PASSWORD": "arn:grafana", "BLOODCAST_READER_PASSWORD": "arn:reader"},
        "nightly": {"PGPASSWORD": "arn:writer", "BLOODCAST_READER_PASSWORD": "arn:reader"}}
    assert _env(task["service"]["api"])["BLOODCAST_STORE_URL"] == f"postgresql://{database.READER}@db.invalid:5432/bloodcast"
    for c in [*task["service"].values(), task["nightly"]]:
        assert not any(re.search(r"PASSWORD|SECRET|KEY", k) for k in _env(c)), c["name"]
        assert "://bloodcast:" not in json.dumps(c)  # an address with a password in it
        if any(k.endswith(("STORE_URL", "STORE_URI")) for k in _env(c)) or c["name"] == "mlflow":
            assert _env(c)["PGSSLMODE"] == "require"
    datasource = yaml.safe_load((ROOT / "docker/grafana/aws/datasources.yml").read_text(encoding="utf-8"))["datasources"][0]
    assert datasource["user"] == database.READER and _env(task["service"]["grafana"])["BLOODCAST_DB_SSLMODE"] == "require"
    assert _env(task["service"]["grafana"])["GF_AUTH_ANONYMOUS_ENABLED"] == "false"


def test_the_night_has_every_variable_the_program_reads(task):
    text = (ROOT / "src/bloodcast/cloud.py").read_text(encoding="utf-8")
    needed = set(re.findall(r'os\.environ\["(\w+)"\]', text)) | {"BLOODCAST_STORE_URL"}
    env = _env(task["nightly"])
    assert needed <= set(env) and env["BLOODCAST_FILES"] == "s3://demo-files"
    assert env["MLFLOW_TRACKING_URI"] == "http://10.40.0.10:5000"
    mlflow = task["service"]["mlflow"]["command"]
    assert mlflow[mlflow.index("--artifacts-destination") + 1] == f"s3://demo-files/{cloud.ARTIFACTS}"
    hosts = mlflow[mlflow.index("--allowed-hosts") + 1].split(",")  # MLflow refuses unknown Host headers
    assert {"10.40.0.10:5000", "localhost:5000", "127.0.0.1:15000"} <= set(hosts)
    assert 'host_ip   = "10.40.0.10"' in MAIN and re.search(r"private_ip\s+= local.host_ip", MAIN)


def test_the_task_respects_ecs_rules(task):
    # t4g.small: 2048 MB on the label, about 1870 seen by Linux; user-data.sh keeps 384 of it for the system.
    assert sum(c["memoryReservation"] for c in task["service"].values()) <= 1870 - 384
    assert "ECS_RESERVED_MEMORY=384" in (ECS / "user-data.sh").read_text(encoding="utf-8")
    assert task["nightly"]["memory"] <= int(re.search(r"\n\s+memory\s+= (\d+)", MAIN)[1])
    names = set(task["service"])
    for c in [*task["service"].values(), task["nightly"]]:
        assert c["memoryReservation"] <= c["memory"] and 0 < c["stopTimeout"] <= 120
        assert all(d["containerName"] in names for d in c["dependsOn"])
        if h := c.get("healthCheck"):
            assert h["startPeriod"] <= 300 and 5 <= h["interval"] <= 300 and h["retries"] <= 10
        if "restartPolicy" in c:
            assert c["restartPolicy"]["restartAttemptPeriod"] >= 60
    assert {n for n, c in task["service"].items() if c["essential"]} == {"mlflow", "api"}
    assert "extraHosts" not in task["nightly"] and not task["nightly"]["mountPoints"]  # Fargate allows neither here
    ports = [p["hostPort"] for c in task["service"].values() for p in c["portMappings"]]
    assert sorted(ports) == sorted(p for n, p in task["host_ports"].items() if n != "navbar") and len(set(ports)) == len(ports)


def test_the_public_address_adds_two_containers_and_changes_only_grafana_and_links(task, public):
    assert set(public["service"]) == {*task["service"], "navbar", "tunnel"} and public["nightly"] == task["nightly"]
    assert sum(c["memoryReservation"] for c in public["service"].values()) <= 1870 - 384
    bar, env = public["service"]["navbar"], _env(public["service"]["navbar"])
    compose = yaml.safe_load((ROOT / "docker-compose.navbar.yml").read_text(encoding="utf-8"))["services"]["navbar"]
    assert bar["image"] == compose["image"] and not bar["essential"] and not _secrets(bar)
    tunnel = public["service"]["tunnel"]
    assert _secrets(tunnel) == {"TUNNEL_TOKEN": "arn:tunnel"} and not tunnel["portMappings"] and not tunnel["essential"]
    assert re.fullmatch(r"cloudflare/cloudflared:[\d.]+@sha256:[0-9a-f]{64}", tunnel["image"]) and tunnel["command"] == ["tunnel", "run"]
    assert {*env, "NGINX_ENVSUBST_TEMPLATE_DIR"} == {*compose["environment"], "NGINX_ENVSUBST_TEMPLATE_DIR"}
    ports = public["host_ports"]
    assert (env["BLOODCAST_BAR_FORECAST"], env["BLOODCAST_BAR_GRAFANA"], env["BLOODCAST_BAR_MLFLOW"]) == tuple(f"10.40.0.10:{ports[n]}" for n in ("dashboard", "grafana", "mlflow"))
    mlflow = public["service"]["mlflow"]["command"]
    assert env["BLOODCAST_BAR_MLFLOW"] in mlflow[mlflow.index("--allowed-hosts") + 1].split(",")  # nginx sends this name
    ops = yaml.safe_load((ROOT / public["config"]).read_text(encoding="utf-8"))
    assert env["BLOODCAST_BAR_MODEL"] == ops["registered_model"] and env["BLOODCAST_BAR_DECISIONS"] == f"{ops['experiment']}-production"
    assert "mlflow_experiments" not in ops  # it could name that experiment otherwise (records.experiment_name)
    grafana = _env(public["service"]["grafana"])
    # Cloudflare has asked for a login; a visitor is a Viewer, and the bar lets no other request through.
    assert grafana["GF_AUTH_ANONYMOUS_ENABLED"] == "true" and grafana["GF_AUTH_ANONYMOUS_ORG_ROLE"] == "Viewer"
    assert grafana["GF_SERVER_ROOT_URL"] == "https://demo.invalid/grafana/" and grafana["GF_SERVER_SERVE_FROM_SUB_PATH"] == "true"
    assert _env(public["service"]["config"])["BLOODCAST_MLFLOW_URL"] == "https://demo.invalid/mlflow"
    changed = {n for n in task["service"] if task["service"][n] != public["service"][n]}
    assert changed == {"config", "api", "dashboard", "grafana"}


def test_containers_call_each_other_through_the_fixed_address(task):
    for name, calls in {"dashboard": ["api"], "prometheus": ["api"], "grafana": ["prometheus"]}.items():
        assert task["service"][name]["extraHosts"] == [{"hostname": c, "ipAddress": "10.40.0.10"} for c in calls]
    assert _env(task["service"]["dashboard"])["BLOODCAST_API_URL"] == f"http://api:{task['host_ports']['api']}"
    assert f"http://prometheus:{task['host_ports']['prometheus']}" in (ROOT / "docker/grafana/aws/datasources.yml").read_text(encoding="utf-8")


def test_browser_links_use_the_viewers_ports(task):
    env = _env(task["service"]["api"])
    assert env["BLOODCAST_MLFLOW_URL"] == "http://127.0.0.1:15000" and env["BLOODCAST_GRAFANA_URL"] == "http://127.0.0.1:3300"
    assert "BLOODCAST_PREFECT_URL" not in env


def test_the_settings_of_grafana_and_prometheus_are_made_from_the_image(task, tmp_path):
    out = tmp_path / "config"
    out.mkdir()
    (out / "old").touch()
    env = {**os.environ, **_env(task["service"]["config"])}
    subprocess.run(["sh", "docker/grafana/aws/render.sh", str(out)], cwd=ROOT, env=env, check=True)
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "dashboards/bloodcast.json", "dashboards/operations.json", "navbar/bar-headers.conf",
        *sorted("navbar/" + p.relative_to(ROOT / "docker/navbar").as_posix() for p in (ROOT / "docker/navbar/shell").rglob("*") if p.is_file()),
        "navbar/templates/default.conf.template", "prometheus/alerts.yml", "prometheus/prometheus.yml",
        "provisioning/dashboards/bloodcast.yml", "provisioning/datasources/datasources.yml"]
    board = (out / "dashboards/operations.json").read_text(encoding="utf-8")
    assert "grafana-postgresql-datasource" in board and "sqlite" not in board and "2019-01-01T00:00:00" in board and "127.0.0.1:15000" in board
    bar = (out / "navbar/templates/default.conf.template").read_text(encoding="utf-8")
    assert "/etc/nginx" not in bar and "/usr/share" not in bar and f"root {out}/navbar/shell;" in bar and f"include {out}/navbar/bar-headers.conf;" in bar
    prometheus = yaml.safe_load((out / "prometheus/prometheus.yml").read_text(encoding="utf-8"))
    assert prometheus["rule_files"] == [f"{out}/prometheus/alerts.yml"]
    assert yaml.safe_load((out / "provisioning/dashboards/bloodcast.yml").read_text(encoding="utf-8"))["providers"][0]["options"]["path"] == f"{out}/dashboards"
    grafana, server = _env(task["service"]["grafana"]), task["service"]["prometheus"]["command"]
    assert grafana["GF_PATHS_PROVISIONING"] == "/config/provisioning" and "--config.file=/config/prometheus/prometheus.yml" in server


@pytest.mark.parametrize(("revision", "shown"), [("0a1b2c3" + "d" * 33, "bản 0a1b2c3"), ("", None), ("0a1b2c3-dirty", None), ("<b>x</b>", None)])
def test_the_bar_names_the_commit_of_the_image_that_runs(task, tmp_path, revision, shown):
    env = {**os.environ, **_env(task["service"]["config"]), "BLOODCAST_SOURCE_REVISION": revision}
    subprocess.run(["sh", "docker/grafana/aws/render.sh", str(tmp_path / "config")], cwd=ROOT, env=env, check=True)
    page = (tmp_path / "config/navbar/shell/index.html").read_text(encoding="utf-8")
    original = (ROOT / "docker/navbar/shell/index.html").read_text(encoding="utf-8")
    assert original.count('<span class="version" hidden></span>') == 1  # without a known commit nothing is shown
    assert re.findall(r'<span class="version" title="[^"]+">(.*?)</span>', page) == ([shown] if shown else [])
    assert shown or page == original


# --- Network, database, schedule and alarms: the text of main.tf ----------------------------------------------------------

def test_nothing_accepts_a_connection_from_the_internet():
    """Not even with the public address on: the machine connects to Cloudflare, not the other way round."""
    assert "ingress" not in "".join(p.read_text(encoding="utf-8") for p in ECS.rglob("*.tf") if p != ECS / "main.tf" and ".terraform" not in p.parts)
    ingress = re.findall(r'resource "aws_vpc_security_group_ingress_rule" "(\w+)" \{(.*?)\n\}', MAIN, re.S)
    assert [name for name, _ in ingress] == ["inside"] and "cidr" not in ingress[0][1]
    flows = re.findall(r'\{ from = "(\w+)", to = "(\w+)", port = ([\w.]+) \}', MAIN)
    assert flows == [("nightly", "host", "module.task.host_ports.mlflow"), ("host", "database", "5432"), ("nightly", "database", "5432")]
    assert re.search(r"publicly_accessible\s+= false", MAIN) and "ingress {" not in MAIN and "aws_lb" not in MAIN and "nat_gateway" not in MAIN


def test_the_database_is_encrypted_protected_and_its_password_stays_out_of_the_state():
    block = MAIN[MAIN.index('resource "aws_db_instance"'):]
    block = block[:block.index("\n}\n")]
    assert re.search(r"storage_encrypted\s+= true", block) and re.search(r"skip_final_snapshot\s+= false", block)
    assert re.search(r"password_wo\s+= ephemeral\.", block) and not re.search(r"\n\s+password\s", block)
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert re.search(r'engine_version\s+= "(\d+)"', block)[1] == re.search(r"postgres:(\d+)-", ci)[1]


def test_the_night_starts_at_eight_and_its_failure_or_absence_is_reported():
    assert 'schedule_expression          = "cron(0 20 * * ? *)"' in MAIN and '"Asia/Ho_Chi_Minh"' in MAIN
    source = (ROOT / "src/bloodcast/cloud.py").read_text(encoding="utf-8")
    assert re.search(r'pattern\s+= "\\"NIGHT OK\\""', MAIN) and 'f"NIGHT OK' in source
    alarm = MAIN[MAIN.index('"night_missing"'):]
    assert re.search(r"period\s+= 3600\n\s+evaluation_periods\s+= 26", alarm) and 'treat_missing_data  = "breaching"' in alarm
    assert "exitCode = [{ anything-but = [0] }, { exists = false }]" in MAIN


@pytest.mark.parametrize(("name", "value", "accepted"), [
    ("backup_days", 90, True), ("backup_days", 89, False), ("alert_email", "a@example.invalid", True), ("alert_email", "", False),
    ("db_backup_days", 0, False), ("app_digest", "latest", False)])
def test_unsafe_values_are_refused(tmp_path, name, value, accepted):
    shutil.copy(ECS / "variables.tf", tmp_path)
    values = {"app_digest": "sha256:" + "a" * 64, "alert_email": "a@example.invalid", name: value}
    if accepted:
        assert _evaluate(tmp_path, f"var.{name}", values) == value
    else:
        with pytest.raises(AssertionError):
            _evaluate(tmp_path, f"var.{name}", values)


def test_nothing_starts_or_loses_its_protection_by_default(tmp_path):
    shutil.copy(ECS / "variables.tf", tmp_path)
    values = {"app_digest": "sha256:" + "a" * 64, "alert_email": "a@example.invalid"}
    assert _evaluate(tmp_path, "[var.service_enabled, var.nightly_enabled, var.web_domain, var.db_protected, var.db_multi_az]", values) == [False, False, "", True, False]


def test_the_boot_script_renders_to_valid_bash(tmp_path):
    shutil.copy(ECS / "user-data.sh", tmp_path)
    script = _evaluate(tmp_path, 'templatefile("user-data.sh", { cluster = "demo" })', {})
    assert "ECS_CLUSTER=demo" in script and subprocess.run(["bash", "-n"], input=script, text=True, check=False).returncode == 0
    # Without it the log driver on EC2 uses the machine's role, which may not write logs.
    assert "ECS_ENABLE_AWSLOGS_EXECUTIONROLE_OVERRIDE=true" in script


# --- Permissions: the text of every policy, before AWS sees it ------------------------------------------------------------

@pytest.fixture(scope="module")
def iam(tmp_path_factory):
    return _iam(tmp_path_factory.mktemp("iam"))


def _iam(folder, **more):
    shutil.copy(ECS / "iam/main.tf", folder)
    return _evaluate(folder, "{trust = local.trust, policies = local.policies, document = local.viewer_document, parameters = local.parameters}", {
        "account": "111122223333", "region": "test-1", "name": "demo", "repository": "images", "bucket": "demo-files", "log_group": "/ecs/demo",
        "secrets_prefix": "/demo", "viewer_ports": [8501, 3300], **more})


def _list(value):
    return value if isinstance(value, list) else [value]


def _allowed(policy):
    return {(action, resource) for s in policy["Statement"] for action in _list(s["Action"]) for resource in _list(s["Resource"])}


def test_a_wildcard_resource_appears_only_where_aws_documents_it(iam):
    unscoped = {"ecs:DiscoverPollEndpoint", "ecr:GetAuthorizationToken", "ssm:UpdateInstanceInformation", "ssmmessages:CreateControlChannel",
                "ssmmessages:CreateDataChannel", "ssmmessages:OpenControlChannel", "ssmmessages:OpenDataChannel",
                "ecs:DescribeTaskDefinition", "ecs:ListTasks"}
    listing = next(s for s in iam["policies"]["deploy"]["Statement"] if s["Action"] == "ecs:ListTasks")
    assert listing["Condition"] == {"ArnEquals": {"ecs:cluster": "arn:aws:ecs:test-1:111122223333:cluster/demo"}}
    for name, policy in iam["policies"].items():
        assert all(s["Effect"] == "Allow" for s in policy["Statement"]), name
        assert not any("*" in action for action, _ in _allowed(policy)), name
        assert {action for action, resource in _allowed(policy) if resource == "*"} <= unscoped, name


def _actions(iam, name):
    return {a for a, _ in _allowed(iam["policies"][name])}


def test_no_role_can_delete_files_or_change_permissions(iam):
    for name in iam["trust"]:
        bad = {a for a in _actions(iam, name) if "Delete" in a or a.split(":")[0] in ("sts", "kms", "secretsmanager", "ec2", "rds")}
        assert not bad and not {a for a in _actions(iam, name) if a.startswith("iam:")} - ({"iam:PassRole"} if name == "scheduler" else set()), name


def test_the_machine_has_no_access_to_files_or_passwords(iam):
    actions = _actions(iam, "host")
    assert not {a for a in actions if a.split(":")[0] in ("s3", "ecr", "sns", "logs")} and not actions & {"ssm:GetParameter", "ssm:GetParameters"}
    # What the ECS agent and SSM agent need to work at all.
    assert {"ecs:RegisterContainerInstance", "ecs:Poll", "ecs:DiscoverPollEndpoint", "ecs:StartTelemetrySession", "ecs:SubmitTaskStateChange",
            "ecs:SubmitContainerStateChange", "ssm:UpdateInstanceInformation", "ssmmessages:OpenControlChannel"} <= actions


def test_the_night_can_do_what_the_program_does_and_mlflow_only_its_own_files(iam):
    def on(name, action):
        return {r.removeprefix("arn:aws:s3:::demo-files") for a, r in _allowed(iam["policies"][name]) if a == action}

    assert on("nightly", "s3:PutObject") == {f"/{p}/*" for p in ("mlflow", cloud.SOURCE, cloud.VERSIONS, cloud.BACKUPS)}
    assert on("nightly", "s3:GetObject") == {f"/{p}/*" for p in ("mlflow", cloud.SOURCE, cloud.VERSIONS, "history", cloud.BACKUPS)}
    listed = next(s for s in iam["policies"]["nightly"]["Statement"] if s["Action"] == "s3:ListBucket")["Condition"]["StringLike"]["s3:prefix"]
    assert set(listed) == {f"{p}/*" for p in ("mlflow", cloud.SOURCE, cloud.VERSIONS)}  # download() and _keep_versions() list these
    # The first load on AWS failed on a folder that only the program knew. Every folder named there must be in the list above.
    line = next(x for x in (ROOT / "src/bloodcast/cloud.py").read_text(encoding="utf-8").splitlines() if x.startswith("ARTIFACTS, "))
    assert line.split(" = ")[0].split(", ") == ["ARTIFACTS", "SOURCE", "VERSIONS", "BACKUPS"]
    assert on("service", "s3:PutObject") == on("service", "s3:GetObject") == {"/mlflow/*"}


def test_the_execution_role_writes_one_log_and_reads_the_passwords_and_the_tunnel_key(iam):
    logs = "arn:aws:logs:test-1:111122223333:log-group:/ecs/demo:log-stream:*"
    pull = {(a, "arn:aws:ecr:test-1:111122223333:repository/images") for a in ("ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer")}
    secrets = {f"arn:aws:ssm:test-1:111122223333:parameter/demo/{n}" for n in ("db-password", "db-reader-password", "grafana-password", "tunnel-token")}
    assert set(iam["parameters"].values()) == secrets
    assert _allowed(iam["policies"]["execution"]) == pull | {("ssm:GetParameters", s) for s in secrets} | {
        ("ecr:GetAuthorizationToken", "*"), ("logs:CreateLogStream", logs), ("logs:PutLogEvents", logs)}


def test_the_schedule_can_start_the_night_and_nothing_else(iam):
    role = "arn:aws:iam::111122223333:role/demo-"
    assert _allowed(iam["policies"]["scheduler"]) == {
        ("ecs:RunTask", "arn:aws:ecs:test-1:111122223333:task-definition/demo-nightly:*"),
        ("iam:PassRole", role + "execution"), ("iam:PassRole", role + "nightly")}
    assert 'family                   = "${var.name}-nightly"' in MAIN


def test_each_role_can_be_used_only_by_its_service(iam):
    trusted = {k: v["Statement"][0]["Principal"]["Service"].removesuffix(".amazonaws.com") for k, v in iam["trust"].items()}
    assert trusted == {"host": "ec2", "execution": "ecs-tasks", "service": "ecs-tasks", "nightly": "ecs-tasks", "scheduler": "scheduler"}
    assert all(len(v["Statement"]) == 1 for v in iam["trust"].values())
    passed = {(r.rsplit("demo-")[-1], s["Condition"]["StringEquals"]["iam:PassedToService"].removesuffix(".amazonaws.com"))
              for s in iam["policies"]["pass_role"]["Statement"] if s["Action"] == "iam:PassRole" for r in _list(s["Resource"])}
    assert passed == set(trusted.items())


def test_github_can_change_the_version_and_nothing_else(iam, tmp_path):
    assert "deploy" not in iam["trust"]  # off by default
    subject = "repo:me@1/app@2:ref:refs/heads/main"
    trust = _iam(tmp_path, github_subject=subject)["trust"]["deploy"]["Statement"]
    assert len(trust) == 1 and trust[0]["Action"] == "sts:AssumeRoleWithWebIdentity"
    assert trust[0]["Condition"] == {"StringEquals": {"token.actions.githubusercontent.com:aud": "sts.amazonaws.com", "token.actions.githubusercontent.com:sub": subject}}
    allowed, here = _allowed(iam["policies"]["deploy"]), "test-1:111122223333"
    assert {(a, r) for a, r in allowed if not a.startswith("ecr:")} == {
        ("ecs:DescribeTaskDefinition", "*"), ("ecs:ListTasks", "*"), ("ecs:DescribeTasks", f"arn:aws:ecs:{here}:task/demo/*"),
        *(("ecs:RegisterTaskDefinition", f"arn:aws:ecs:{here}:task-definition/demo-{n}:*") for n in ("service", "nightly")),
        *((f"ecs:{a}", f"arn:aws:ecs:{here}:service/demo/demo") for a in ("DescribeServices", "UpdateService")),
        *(("iam:PassRole", f"arn:aws:iam::111122223333:role/demo-{r}") for r in ("execution", "service", "nightly")),
        ("ssm:PutParameter", f"arn:aws:ssm:{here}:parameter/demo/app-digest")}
    images = {(a, r) for a, r in allowed if a.startswith("ecr:")}
    assert {a for a, r in images if r != f"arn:aws:ecr:{here}:repository/images"} == {"ecr:GetAuthorizationToken"} and not any("Delete" in a for a, _ in images)


@pytest.mark.parametrize(("subject", "accepted"), [
    ("", True), ("repo:me@1/app@2:ref:refs/heads/main", True), ("repo:me/*:ref:refs/heads/main", False), ("repo:me/app:pull_request", False), ("repo:me/app:ref:refs/heads/other", False)])
def test_only_main_of_one_repository_can_be_trusted(tmp_path, subject, accepted):
    shutil.copy(ECS / "variables.tf", tmp_path)
    values = {"app_digest": "sha256:" + "a" * 64, "alert_email": "a@example.invalid", "github_subject": subject}
    if accepted:
        assert _evaluate(tmp_path, "var.github_subject", values) == subject
    else:
        with pytest.raises(AssertionError):
            _evaluate(tmp_path, "var.github_subject", values)


def test_a_version_deployed_by_github_survives_the_next_apply():
    assert re.search(r'"app_digest" \{.*?ignore_changes = \[insecure_value\]', MAIN, re.S) and MAIN.count("var.app_digest") == 1
    assert len(re.findall(r"track_latest +?= true", MAIN)) == 2 and "aws_ecs_task_definition.nightly.arn_without_revision #" in MAIN


def test_only_the_two_alarm_services_can_send_mail(iam):
    assert {s["Principal"]["Service"] for s in iam["policies"]["topic"]["Statement"]} == {"cloudwatch.amazonaws.com", "events.amazonaws.com"}


def test_a_viewer_reaches_only_the_viewer_pages_and_no_shell(iam):
    document, policy = iam["document"], iam["policies"]["viewer"]
    pattern = re.compile(document["parameters"]["portNumber"]["allowedPattern"])
    assert [p for p in range(65536) if pattern.search(str(p))] == [3300, 8501]
    assert not any(pattern.search(p) for p in ("", " 8501", "8501 ", "85010", "4200,8501", "8501;4200", "localhost:8501", "0x2135"))
    # The port on the machine comes from the checked parameter alone, and nothing names another host.
    assert document["sessionType"] == "Port" and set(document["parameters"]) == {"portNumber", "localPortNumber"}
    assert document["properties"] == {"portNumber": "{{ portNumber }}", "type": "LocalPortForwarding", "localPortNumber": "{{ localPortNumber }}"}
    starts = {s["Sid"]: s for s in policy["Statement"] if s["Action"] == "ssm:StartSession"}
    assert set(starts) == {"OpenToThisMachine", "OnlyTheViewerPorts"}
    assert starts["OnlyTheViewerPorts"]["Resource"] == "arn:aws:ssm:test-1:111122223333:document/demo-viewer"
    assert starts["OpenToThisMachine"]["Condition"] == {"StringEquals": {"ssm:resourceTag/Name": "demo"}, "Bool": {"ssm:SessionDocumentAccessCheck": "true"}}
    own = next(s for s in policy["Statement"] if s["Sid"] == "OwnSessions")
    assert own["Condition"] == {"StringEquals": {"ssm:resourceTag/aws:ssmmessages:session-id": "${aws:userid}"}}
    assert {a for a, _ in _allowed(policy)} == {"ssm:StartSession", "ssm:TerminateSession", "ssm:ResumeSession", "ssmmessages:OpenDataChannel"}


def test_terraform_attaches_only_these_policies():
    assert not re.search(r"policy_attachment|managed_policy_arns|iam::aws:policy|aws_iam_user", MAIN)
    assert set(re.findall(r'module\.iam\.policies\["(\w+)"\]', MAIN)) == {"viewer", "topic"}  # pass_role is documentation only
    assert "for_each = module.iam.trust\n" in MAIN and "policy   = module.iam.policies[each.key]" in MAIN


# --- job.sh, with stand-ins for terraform and aws -------------------------------------------------------------------------

@pytest.fixture
def job(tmp_path):
    if not shutil.which("jq"):
        pytest.skip("needs jq")
    outputs = {k: {"value": k} for k in ("cluster", "nightly_task", "subnet", "nightly_security_group", "log_group")}
    (tmp_path / "outputs.json").write_text(json.dumps(outputs))
    (tmp_path / "terraform").write_text(f"#!/bin/sh\ncat '{tmp_path}/outputs.json'\n")
    (tmp_path / "aws").write_text(f"""#!/bin/sh
case "$2" in
  run-task) for a; do printf '%s\\n' "$a"; done >'{tmp_path}/asked'; echo '{{"tasks":[{{"taskArn":"arn:x/demo/abc"}}]}}' ;;
  describe-tasks) cat '{tmp_path}/state' ;;
  get-log-events) echo '["line one","NIGHT OK"]' ;;
esac
""")
    for name in ("terraform", "aws"):
        (tmp_path / name).chmod(0o755)

    def run(state, *args):
        (tmp_path / "state").write_text(json.dumps({"tasks": [state]}))
        env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "HOME": str(tmp_path)}
        done = subprocess.run(["bash", str(ECS / "job.sh"), *args], env=env, capture_output=True, text=True, check=False)
        asked = (tmp_path / "asked").read_text().splitlines() if (tmp_path / "asked").exists() else []
        return done, asked

    return run


def test_a_job_passes_its_words_unchanged_and_returns_the_exit_code(job):
    ended = {"lastStatus": "STOPPED", "containers": [{"exitCode": 3}]}
    done, asked = job(ended, "run", "rollback", "--reason", 'two  "words" $HOME', "--by", "me")
    assert done.returncode == 3 and done.stdout == "line one\nNIGHT OK\n", done.stderr
    override = json.loads(asked[asked.index("--overrides") + 1])["containerOverrides"]
    assert override == [{"name": "nightly", "command": ["python", "-m", "bloodcast.cloud", "run", "rollback", "--reason", 'two  "words" $HOME', "--by", "me"]}]
    assert job({**ended, "containers": [{"exitCode": 0}]}, "night")[0].returncode == 0


def test_a_job_that_never_started_is_a_failure(job):
    done, _ = job({"lastStatus": "STOPPED", "stoppedReason": "CannotPullContainerError", "containers": [{}]}, "save")
    assert done.returncode == 1 and "CannotPullContainerError" in done.stderr


def test_an_unknown_job_starts_nothing(job):
    done, asked = job({}, "delete-everything")
    assert done.returncode == 2 and not asked
