"""The ECS deployment, checked offline with invented values: no AWS account, provider, Docker daemon or real data."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import time
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ECS = ROOT / "infra/ecs"
APP = "registry.invalid/bloodcast@sha256:" + "a" * 64
GRAFANA = "registry.invalid/bloodcast@sha256:" + "b" * 64
SHA = "c" * 40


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


@pytest.fixture(scope="module", params=[("prod2019", False), ("rehearsal2018", False), ("prod2019", True)], ids=["prod2019", "rehearsal2018", "with-grafana"])
def task(request, tmp_path_factory):
    run, grafana = request.param
    root = tmp_path_factory.mktemp(run)
    shutil.copytree(ECS / "task", root / "infra/ecs/task", ignore=shutil.ignore_patterns(".terraform*"))
    shutil.copytree(ROOT / "configs/public", root / "configs/public")
    expression = "{containers = local.containers, volumes = local.volumes, store = local.store, ports = local.ports, host_ports = local.host_ports, gateway = local.gateway}"
    out = _evaluate(root / "infra/ecs/task", expression, {
        "run": run, "release": SHA, "app_image": APP, "seconds_per_night": 60, "release_note": "", "region": "test", "log_group": "test",
        **({"grafana_image": GRAFANA, "grafana_password_arn": "arn:test"} if grafana else {}),
    })
    ops = yaml.safe_load((ROOT / f"configs/public/ops_zenodo_{run}.yaml").read_text(encoding="utf-8"))
    return {"run": run, "grafana": grafana, "ops": ops, "by_name": {c["name"]: c for c in out["containers"]}, **out}


@pytest.fixture(scope="module")
def compose(tmp_path_factory, task):
    if not shutil.which("docker") or subprocess.run(["docker", "compose", "version"], capture_output=True, check=False).returncode:
        pytest.skip("needs the docker compose CLI (not the daemon)")
    env_file = tmp_path_factory.mktemp("compose") / "env"
    env_file.write_text(f"GRAFANA_ADMIN_PASSWORD=not-a-real-password\nMLFLOW_PORT=15000\nBLOODCAST_IMAGE={APP}\n", encoding="utf-8")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "DOCKER_CONFIG") if k in os.environ}
    done = subprocess.run(["docker", "compose", "-p", "test", "--env-file", str(env_file), "-f", "docker-compose.yml", "--profile", "grafana", "config", "--format", "json"],
                          capture_output=True, text=True, cwd=ROOT, env=env, check=False)
    assert done.returncode == 0, done.stderr
    return {k: v for k, v in json.loads(done.stdout)["services"].items() if k != "mlflow-dev" and (k != "grafana" or task["grafana"])}


def _env(container):
    return {e["name"]: e["value"] for e in container["environment"]}


def test_every_compose_service_runs_with_the_same_command(task, compose):
    assert set(task["by_name"]) == set(compose)
    config = f"configs/public/ops_zenodo_{task['run']}.yaml"
    for name, service in compose.items():
        expected = service.get("command")
        if expected and expected[0] == "sh":
            text = expected[2].replace("$$", "$").replace("${OPS_MODE:-replay}", "replay").replace("${DEMO_SECONDS_PER_DAY:-20}", "60")
            expected = shlex.split(text.replace("${OPS_CONFIG}", config))
        assert task["by_name"][name].get("command") == expected, name


def test_storage_ports_and_start_order_match_compose(task, compose):
    conditions = {"service_healthy": "HEALTHY", "service_completed_successfully": "SUCCESS", "service_started": "START"}
    covered = {"/etc/prometheus": "/etc/prometheus/", "/etc/grafana/provisioning": "/etc/grafana/provisioning/"}  # folders here, files there
    for name, service in compose.items():
        mine = task["by_name"][name]
        mounts = {m["containerPath"]: m["readOnly"] for m in mine["mountPoints"]}
        for volume in service.get("volumes", []):
            target = next((k for k, prefix in covered.items() if volume["target"].startswith(prefix)), volume["target"])
            if target == "/app/configs":
                continue  # the image holds the configuration of its own commit
            assert mounts[target] == volume.get("read_only", False), (name, target)
        after = {d["containerName"]: d["condition"] for d in mine["dependsOn"]}
        assert after == {k: conditions[v["condition"]] for k, v in service.get("depends_on", {}).items()}, name
        for port in mine["portMappings"]:
            assert port["containerPort"] in {p["target"] for p in service["ports"]}, name


def test_environment_differs_from_compose_only_where_intended(task, compose):
    # Address, year and access settings are this deployment's own; the rest must be the same.
    own = {"OPS_CONFIG", "OPS_MODE", "DEMO_SECONDS_PER_DAY", "BLOODCAST_IMAGE_ID", "BLOODCAST_RELEASE_NOTE", "BLOODCAST_STORE_NAME",
           "BLOODCAST_PERIOD_START", "BLOODCAST_PERIOD_END", "BLOODCAST_MLFLOW_DEV_URL", "BLOODCAST_PREFECT_URL", "BLOODCAST_MLFLOW_URL",
           "BLOODCAST_GRAFANA_URL", "GF_AUTH_ANONYMOUS_ENABLED",
           # Links to ports 8000 and 9090: not set here, so the page hides them, because viewers may not reach those ports.
           "BLOODCAST_OPERATIONS_URL", "BLOODCAST_PROMETHEUS_URL",
           "MLFLOW_SERVER_ENABLE_JOB_EXECUTION"}  # only here is there a memory limit that its unused job processes would reach
    assert _env(task["by_name"]["mlflow"])["MLFLOW_SERVER_ENABLE_JOB_EXECUTION"] == "false"
    # Empty, for the workbench that is not deployed, or (the password) a secret here.
    dropped = {"BLOODCAST_DB", "BLOODCAST_DOCKER_SERVER", "MLFLOW_S3_ENDPOINT_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
               "AWS_DEFAULT_REGION", "GF_SECURITY_ADMIN_PASSWORD", "GF_AUTH_ANONYMOUS_ORG_ROLE"}
    for name, service in compose.items():
        theirs = {k: v for k, v in (service.get("environment") or {}).items() if k not in own | dropped}
        if name in ("api", "dashboard"):
            assert theirs.pop("MLFLOW_TRACKING_URI") == "http://mlflow-dev:5000"
            theirs.pop("PREFECT_API_URL")
        mine = {k: v for k, v in _env(task["by_name"][name]).items() if k not in own}
        assert mine == theirs, name


def test_it_is_a_private_replay_of_the_configured_year(task):
    names = task["by_name"]
    scheduler = _env(names["scheduler"])
    assert scheduler["OPS_MODE"] == "replay" and scheduler["OPS_CONFIG"].endswith(f"{task['run']}.yaml")
    assert task["store"] == task["ops"]["store_name"]
    if task["grafana"]:
        grafana = _env(names["grafana"])
        assert grafana["BLOODCAST_STORE_NAME"] == task["store"]
        assert {"start": grafana["BLOODCAST_PERIOD_START"], "end": grafana["BLOODCAST_PERIOD_END"]} == task["ops"]["simulation"]
        assert grafana["GF_AUTH_ANONYMOUS_ENABLED"] == "false"
        assert [s["name"] for s in names["grafana"]["secrets"]] == ["GF_SECURITY_ADMIN_PASSWORD"]
    assert not any("DEMO_CONTROLS" in e or "PRESENTER" in e or "PASSWORD" in e for c in names.values() for e in _env(c))
    assert "127.0.0.1:15000" in " ".join(names["mlflow"]["command"])  # MLflow refuses unknown Host headers
    assert all("@sha256:" in c["image"] for c in names.values())


def test_without_grafana_nothing_of_it_is_left(task):
    left = {"containers": "grafana" in task["by_name"], "host_ports": "grafana" in task["host_ports"], "ports": "grafana" in task["ports"],
            "volumes": bool({"grafana-data", "provisioning", "dashboards"} & set(task["volumes"])),
            "link": bool(_env(task["by_name"]["dashboard"])["BLOODCAST_GRAFANA_URL"]),
            "secret": any(c["secrets"] for c in task["containers"])}
    assert set(left.values()) == {task["grafana"]}, left
    assert "prometheus" in task["by_name"]
    # Off unless someone gives a digest, and then no image is looked up in the registry.
    main, variables = ((ECS / f).read_text(encoding="utf-8") for f in ("main.tf", "variables.tf"))
    assert re.search(r'variable "grafana_digest" \{[^}]*default\s*=\s*""', variables)
    assert re.search(r'data "aws_ecr_image" "grafana" \{\s*count\s*=\s*local\.grafana \? 1 : 0', main)


def test_the_task_respects_ecs_rules(task):
    containers = task["containers"]
    names = task["by_name"]
    assert len(containers) <= 10  # a quota that AWS does not raise
    # An 8 GB machine offers ECS well under 8192 MiB; leave room for the agent and the operating system.
    assert sum(c["memoryReservation"] for c in containers) <= 6144
    # Even with every service at its ceiling the machine has room, counting the 4 GiB of swap from user-data.sh.
    assert sum(c["memory"] for c in containers if c["name"] != "bootstrap") <= 7168 + 4096
    assert all(c["memory"] > c["memoryReservation"] for c in containers)
    hosts = [p["hostPort"] for c in containers for p in c["portMappings"]]
    assert len(hosts) == len(set(hosts)) and set(hosts) == set(task["host_ports"].values())
    assert not {22, 2375, 2376, *range(51678, 51681)} & set(hosts)  # reserved by the ECS agent
    for c in containers:
        for d in c["dependsOn"]:
            if d["condition"] == "SUCCESS":
                assert not names[d["containerName"]]["essential"]  # ECS refuses SUCCESS on an essential container
            if d["condition"] == "HEALTHY":
                assert names[d["containerName"]]["healthCheck"]
        assert {m["sourceVolume"] for m in c["mountPoints"]} <= set(task["volumes"])
    assert "restartPolicy" not in names["bootstrap"]
    state = [v for k, v in task["volumes"].items() if k in ("ops", "mlflow", "prefect", "prometheus-data", "grafana-data")]
    assert all(v.startswith(f"/srv/bloodcast/state/{task['store']}/") for v in state)  # the rehearsal never touches the demo


def _addresses(container):
    """Every `name:port` of another container that this one calls: its environment and the files mounted into it."""
    text = " ".join(_env(container).values())
    mounted = {"prometheus": ["docker/prometheus/prometheus.yml"],
               "grafana": [str(p.relative_to(ROOT)) for p in (ROOT / "docker/grafana/provisioning").rglob("*.yml")]}
    text += "".join((ROOT / f).read_text(encoding="utf-8") for f in mounted.get(container["name"], []))
    return set(re.findall(r"\b([a-z][a-z-]*):(\d{4,5})\b", text)) - {("localhost", p) for _, p in re.findall(r"(localhost):(\d+)", text)}


def test_containers_call_each_other_through_an_address_that_survives_a_restart(task):
    """A name must lead to the machine and a published port, never to a container's own IP, which changes on restart."""
    names = task["by_name"]
    calls = {}
    for c in task["containers"]:
        assert not c.get("links"), c["name"]
        hosts = {h["hostname"]: h["ipAddress"] for h in c["extraHosts"]}
        used = {name: int(port) for name, port in _addresses(c)}
        assert set(used) == set(hosts) and set(hosts.values()) <= {task["gateway"]}, c["name"]
        for name, port in used.items():
            assert {"containerPort": port, "hostPort": port, "protocol": "tcp"} in names[name]["portMappings"], (c["name"], name)
        if used:
            calls[c["name"]] = set(used)
    flows = {"mlflow", "prefect-server"}
    assert calls == {"bootstrap": flows, "scheduler": flows, "verifier": flows, "dashboard": {"api"}, "prometheus": {"api"},
                     **({"grafana": {"prometheus"}} if task["grafana"] else {})}
    # The machine is checked for the same address before the application may start.
    assert f"GATEWAY={task['gateway']}\n" in (ECS / "bloodcast-host.sh").read_text(encoding="utf-8")


def test_browser_links_use_the_viewers_ports(task):
    ports, names = task["ports"], task["by_name"]
    for name in ("api", "dashboard", *(["grafana"] if task["grafana"] else [])):
        env = _env(names[name])
        assert env["BLOODCAST_MLFLOW_URL"] == f"http://127.0.0.1:{ports['mlflow']}" and env["BLOODCAST_PREFECT_URL"] == f"http://127.0.0.1:{ports['prefect']}"
    assert f"127.0.0.1:{ports['mlflow']}" in " ".join(names["mlflow"]["command"])


def test_the_service_never_runs_two_writers_and_takes_no_inbound_traffic():
    main = (ECS / "main.tf").read_text(encoding="utf-8")
    assert re.search(r"deployment_minimum_healthy_percent\s*=\s*0\b", main) and re.search(r"deployment_maximum_percent\s*=\s*100\b", main)
    assert not re.search(r"\bingress\b|security_group_ingress_rule|key_name|aws_lb|nat_gateway", main)
    assert re.search(r"http_put_response_hop_limit\s*=\s*1\b", main) and re.search(r'http_tokens\s*=\s*"required"', main)
    # The registry and the default VPC exist outside this configuration: read only, never created, changed or deleted.
    assert not re.search(r'resource\s+"aws_(ecr_|default_|ssm_parameter|secretsmanager)', main)


def test_the_machine_can_reach_out_although_nothing_can_reach_in():
    """SSM is the only way in and needs a way out. Without a public address there would have to be a NAT gateway or endpoints."""
    main = (ECS / "main.tf").read_text(encoding="utf-8")
    assert re.search(r"associate_public_ip_address\s*=\s*true\b", main) and "aws_vpc_endpoint" not in main
    assert re.search(r'cidr_block\s*=\s*"0\.0\.0\.0/0"\s*\n\s*gateway_id\s*=\s*aws_internet_gateway\.main\.id', main)
    egress = re.search(r"egress \{(.*?)\n  \}", main, re.DOTALL).group(1)
    assert main.count("egress {") == 1 and re.search(r"from_port\s*=\s*443\b", egress) and re.search(r"to_port\s*=\s*443\b", egress)
    # The boot script needs the network at once, so the route must exist before the machine.
    machine = main[main.index('resource "aws_instance" "host"'):]
    assert "aws_route_table_association.public" in machine[:machine.index("\n}")]


@pytest.mark.parametrize("name, value, accepted", [
    ("backup_days", 90, True), ("backup_days", 30, False), ("alert_email", "someone@example.invalid", True), ("alert_email", "", False)])
def test_short_retention_and_a_missing_address_are_refused(tmp_path, name, value, accepted):
    shutil.copy(ECS / "variables.tf", tmp_path)
    values = {"release": SHA, "app_digest": "sha256:" + "a" * 64, "alert_email": "a@example.invalid", name: value}
    if accepted:
        assert _evaluate(tmp_path, f"var.{name}", values) == value
        assert _evaluate(tmp_path, "var.backup_days", values) >= 90  # the default too
    else:
        with pytest.raises(AssertionError, match="90 ngày|email"):
            _evaluate(tmp_path, f"var.{name}", values)


def test_the_boot_script_renders_to_valid_bash(tmp_path):
    for name in ("user-data.sh", "bloodcast-host.sh"):
        shutil.copy(ECS / name, tmp_path)
    script = _evaluate(tmp_path, 'templatefile("user-data.sh", { cluster = "demo", volume_id = "vol-0123", region = "test", bucket = "files",'
                       ' topic = "arn:topic", host_script = base64gzip(file("bloodcast-host.sh")) })', {})
    assert len(script.encode()) < 16384  # the EC2 limit
    assert "ECS_CLUSTER=demo" in script
    # Run the very lines that unpack the host script, with another destination.
    unpack = script[script.index("base64 -d <<"):script.index("chmod 0755")].replace("/usr/local/bin/bloodcast-host", shlex.quote(str(tmp_path / "out")))
    subprocess.run(["bash", "-c", unpack], check=True)
    assert (tmp_path / "out").read_bytes() == (ECS / "bloodcast-host.sh").read_bytes()
    assert subprocess.run(["bash", "-n"], input=script, text=True, check=False).returncode == 0
    # Without it the log driver on EC2 uses the machine's role, which may not write logs.
    assert "ECS_ENABLE_AWSLOGS_EXECUTIONROLE_OVERRIDE=true" in script
    assert "TOPIC=arn:topic" in script and "enable --now bloodcast-watch.timer bloodcast-backup.timer" in script
    # The agent must be held back before anything that can fail, or containers would write to the system disk.
    assert script.index("ConditionPathIsMountPoint") < script.index("dnf install") < script.index("mount /srv/bloodcast")


# --- Permissions: the text of every policy, before AWS sees it ------------------------------------------------------------

@pytest.fixture(scope="module", params=[False, True], ids=["no-grafana", "with-grafana"])
def iam(request, tmp_path_factory):
    folder = tmp_path_factory.mktemp("iam")
    shutil.copy(ECS / "iam/main.tf", folder)
    out = _evaluate(folder, "{trust = local.trust, policies = local.policies, document = local.viewer_document}", {
        "account": "111122223333", "region": "test-1", "name": "demo", "repository": "images", "bucket": "demo-files", "log_group": "/ecs/demo",
        "password_parameter": "/demo/password" if request.param else "", "viewer_ports": [8501, 3300] if request.param else [8501]})
    return {**out, "grafana": request.param}


def _list(value):
    return value if isinstance(value, list) else [value]


def _allowed(policy):
    return {(action, resource) for s in policy["Statement"] for action in _list(s["Action"]) for resource in _list(s["Resource"])}


def test_a_wildcard_resource_appears_only_where_aws_documents_it(iam):
    unscoped = {"ecs:DiscoverPollEndpoint", "ecr:GetAuthorizationToken", "ssm:UpdateInstanceInformation", "ssmmessages:CreateControlChannel",
                "ssmmessages:CreateDataChannel", "ssmmessages:OpenControlChannel", "ssmmessages:OpenDataChannel"}
    for name, policy in iam["policies"].items():
        assert all(s["Effect"] == "Allow" for s in policy["Statement"]), name
        assert not any("*" in action for action, _ in _allowed(policy)), name
        assert {action for action, resource in _allowed(policy) if resource == "*"} <= unscoped, name


def test_the_machine_can_neither_read_the_password_nor_delete_nor_change_iam(iam):
    host = _allowed(iam["policies"]["host"])
    actions = {a for a, _ in host}
    assert not {a for a in actions if a.split(":")[0] in ("iam", "sts", "kms", "secretsmanager", "logs", "ec2") or "Delete" in a or "Create" in a} - {
        "ssmmessages:CreateControlChannel", "ssmmessages:CreateDataChannel"}
    assert not actions & {"ssm:GetParameter", "ssm:GetParameters", "s3:ListBucket", "ecs:CreateCluster", "ecr:PutImage"}
    assert {r for a, r in host if a == "s3:PutObject"} == {"arn:aws:s3:::demo-files/backups/*"}
    # What the ECS agent and SSM agent need to work at all.
    assert {"ecs:RegisterContainerInstance", "ecs:Poll", "ecs:DiscoverPollEndpoint", "ecs:StartTelemetrySession", "ecs:SubmitTaskStateChange",
            "ecs:SubmitContainerStateChange", "ssm:UpdateInstanceInformation", "ssmmessages:OpenControlChannel"} <= actions


def test_the_execution_role_writes_one_log_and_reads_the_password_only_for_grafana(iam):
    logs = "arn:aws:logs:test-1:111122223333:log-group:/ecs/demo:log-stream:*"
    pull = {(a, "arn:aws:ecr:test-1:111122223333:repository/images") for a in ("ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer")}
    assert _allowed(iam["policies"]["execution"]) == pull | {
        ("ecr:GetAuthorizationToken", "*"), ("logs:CreateLogStream", logs), ("logs:PutLogEvents", logs)} | (
        {("ssm:GetParameters", "arn:aws:ssm:test-1:111122223333:parameter/demo/password")} if iam["grafana"] else set())


def test_each_role_can_be_used_only_by_its_service(iam):
    trusted = {k: [s["Principal"] for s in v["Statement"]] for k, v in iam["trust"].items()}
    assert trusted == {"host": [{"Service": "ec2.amazonaws.com"}], "execution": [{"Service": "ecs-tasks.amazonaws.com"}]}
    passed = {s["Resource"]: s["Condition"]["StringEquals"].get("iam:PassedToService") for s in iam["policies"]["pass_role"]["Statement"] if s["Action"] == "iam:PassRole"}
    assert passed == {"arn:aws:iam::111122223333:role/demo-host": "ec2.amazonaws.com", "arn:aws:iam::111122223333:role/demo-execution": "ecs-tasks.amazonaws.com"}


def test_a_viewer_reaches_only_the_viewer_pages_and_no_shell(iam):
    document, policy = iam["document"], iam["policies"]["viewer"]
    pattern = re.compile(document["parameters"]["portNumber"]["allowedPattern"])
    assert [p for p in range(65536) if pattern.search(str(p))] == ([3300, 8501] if iam["grafana"] else [8501])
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
    main = (ECS / "main.tf").read_text(encoding="utf-8")
    assert not re.search(r"policy_attachment|managed_policy_arns|iam::aws:policy|aws_iam_user|task_role_arn", main)
    assert set(re.findall(r'module\.iam\.policies\["(\w+)"\]', main)) == {"host", "execution", "viewer"}  # pass_role is documentation only
    # Silence means the machine is dead, so missing data must raise this alarm.
    alarm = main[main.index('"service_silent"'):main.index('"host_failed"')]
    assert re.search(r'treat_missing_data\s*=\s*"breaching"', alarm) and "aws_sns_topic.alerts.arn" in alarm


# --- The commands on the machine, with stand-ins for aws, docker and curl -----------------------------------------------

# Prefect as flows.py uses it: `paused` is the deployment, `hold` the variable that a restarted scheduler reads. A model, not Prefect.
FAKE_DOCKER = r"""
import json, os, pathlib, signal, sqlite3, sys, time
T, a = pathlib.Path(os.environ["T"]), sys.argv[1:]
with (T / "docker.log").open("a") as f: f.write(" ".join(a) + "\n")
running = (T / "running").read_text().split() if (T / "running").exists() else []
paused, hold = T / "paused", T / "hold"

def reach(point):  # "<action> <before|mid|after>": die here with the whole process group, or wait here for the test
    if (T / "kill").exists() and (T / "kill").read_text() == point:
        (T / "kill").unlink(); sys.stdout.flush(); os.killpg(0, signal.SIGKILL)
    if (T / "gate").exists() and (T / "gate").read_text() == point:
        (T / "gate").rename(T / "waiting")
        end = time.monotonic() + 30
        while (T / "waiting").exists() and time.monotonic() < end: time.sleep(0.02)

if a[0] == "ps":
    f = a[a.index("--filter") + 1]
    if f == "health=unhealthy": print("id" if (T / "unhealthy").exists() else "", end="")
    elif f == "label=bloodcast.store-tool": print("id" if (T / "orphan").exists() else "", end="")
    elif f.split("=")[-1] in running: print("id")
elif a[0] == "inspect":
    print("app@sha256:x" if "Image" in a[2] else os.environ["BLOODCAST_ROOT"] + "/state/store_prod2019/ops")
elif a[0] == "exec":
    command = " ".join(a[a.index("bloodcast.flows") + 1:])
    if command.startswith("quiesce"): command = "quiesce"
    reach(command + " before")
    if command == "status":
        print(json.dumps({"prefect": {"reachable": False} if (T / "prefect-down").exists() else {"schedule_paused": paused.exists()}}))
    if command in ("quiesce", "schedule --pause"):
        hold.touch(); reach(command + " mid"); paused.touch()
        if command == "quiesce" and (T / "busy").exists(): sys.exit(2)
    if command == "schedule --resume":
        if (T / "resume-fails").exists(): sys.exit(1)
        hold.unlink(missing_ok=True); reach(command + " mid"); paused.unlink(missing_ok=True)
    reach(command + " after")
elif a[0] == "run":
    if "backup" in a:
        print("arch", end="", flush=True); reach("backup mid"); print("ive"); sys.stdout.flush(); reach("backup after")
    else:
        text = sys.stdin.read()
        if (T / "corrupt").exists() or "archive" not in text: sys.exit(1)
        reach(("restore" if "restore" in a else "verify") + " after")
        if "restore" in a and not (T / "empty").exists():
            for v in [a[i + 1].split(":")[0] for i, x in enumerate(a) if x == "-v"]:
                db = sqlite3.connect(v + "/x.db"); db.execute("CREATE TABLE IF NOT EXISTS t (a)"); db.commit(); db.close()
elif a[0] == "login": sys.stdin.read()
"""


@pytest.fixture
def host(tmp_path):
    """A source repository, its release bundle in a pretend bucket, and a pretend machine."""
    repo, bucket, root, bin_ = (tmp_path / n for n in ("repo", "bucket", "srv", "bin"))
    for folder in (repo / "infra/ecs", repo / "configs/public", bucket / "releases", bucket / "backups", root, bin_):
        folder.mkdir(parents=True)
    csv = b"date,demand\n2019-01-01,1\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("data+code/fake.csv", csv)
    (tmp_path / "data.zip").write_bytes(buffer.getvalue())
    sums = [hashlib.sha256(b).hexdigest() for b in (buffer.getvalue(), csv)]
    (repo / "demo").write_text(f'DATA=data/external/x\nCSV="$DATA/extracted/data+code/fake.csv"\nURL="https://data.invalid/d.zip"\nZIP_SHA256={sums[0]}\nCSV_SHA256={sums[1]}\n')
    for run in ("prod2019", "rehearsal2018"):
        (repo / f"configs/public/ops_zenodo_{run}.yaml").write_text(f"store_name: store_{run}   # note\n")
    shutil.copy(ECS / "make-release.sh", repo / "infra/ecs")
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "one"], ["commit", "-qm", "two", "--allow-empty"]):
        subprocess.run([*git, *args], check=True)
    sha = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["bash", str(repo / "infra/ecs/make-release.sh"), "HEAD", str(bucket / "releases")], check=True, capture_output=True)
    stubs = {
        "aws": 'case "$1 $2" in "s3 cp") [ ! -e "$T/kill-upload" ] || { rm "$T/kill-upload"; kill -9 0; }; f() { case "$1" in s3://files/*) echo "$T/bucket/${1#s3://files/}";; *) echo "$1";; esac; }; '
               'cp "$(f "$5")" "$(f "$6")";; "ecr get-login-password") echo x;; '
               '"sns publish") [ ! -e "$T/sns-down" ] && echo "${10}" >>"$T/mail";; *) exit 9;; esac',
        "curl": 'case "${@: -1}" in http://127.0.0.1:9090/*) cat "$T/alerts";; esac; [ "${@: -1}" = https://data.invalid/d.zip ] && cp "$T/data.zip" "${@: -2:1}" || case "${@: -1}" in http:*) ;; *) exit 1;; esac',
        "ip": 'echo "3: docker0    inet $(cat "$T/docker0" 2>/dev/null || echo 172.17.0.1)/16 brd 172.17.255.255 scope global docker0"',
        "systemctl": '[ -e "$T/backup-failed" ]',
        # Never the disk of the computer that runs the tests: on GitHub it is over 80% full.
        "df": 'used=40; case "$2" in "$(cat "$T/full" 2>/dev/null)") used=85;; esac; echo header; echo "disk 100 $used $((100 - used)) $used% $2"',
        "install": 'echo "$3:$5 $6" >>"$T/owners"; shift 5; mkdir -p "$@"',  # ownership needs root
    }
    for name, body in stubs.items():
        (bin_ / name).write_text(f"#!/bin/bash\n{body}\n")
        (bin_ / name).chmod(0o755)
    (bin_ / "docker").write_text(f"#!/usr/bin/env python3\n{FAKE_DOCKER}")
    (bin_ / "docker").chmod(0o755)
    (tmp_path / "host.env").write_text("REGION=test\nBUCKET=files\nCLUSTER=demo\nTOPIC=arn:topic\n")
    (tmp_path / "alerts").write_text(json.dumps({"data": {"alerts": []}}))
    (tmp_path / "meminfo").write_text("MemAvailable:    4000000 kB\n")
    (root / ".host-ready").touch()
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(tmp_path), "T": str(tmp_path), "BLOODCAST_ROOT": str(root),
           "BLOODCAST_HOST_ENV": str(tmp_path / "host.env"), "MEMINFO": str(tmp_path / "meminfo")}

    command = ["bash", str(ECS / "bloodcast-host.sh")]

    def run(*args):  # its own process group, so that a planted kill -9 takes the script and its children and nothing else
        return subprocess.run([*command, *args], env=env, capture_output=True, text=True, check=False, start_new_session=True)

    def start(*args):
        return subprocess.Popen([*command, *args], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)

    return {"run": run, "start": start, "sha": sha, "root": root, "tmp": tmp_path, "bucket": bucket}


def test_install_checks_the_commit_and_the_data_and_can_be_repeated(host):
    for _ in range(2):
        done = host["run"]("install", host["sha"])
        assert done.returncode == 0, done.stderr
    release = host["root"] / "releases" / host["sha"]
    log = subprocess.run(["git", "--git-dir", str(release / "release.git"), "log", "--format=%H"], capture_output=True, text=True, check=True).stdout
    assert log.split() == [host["sha"]]  # one commit, no history
    assert (release / "app/demo").is_file()
    assert (host["root"] / "zenodo/extracted/data+code/fake.csv").is_file()
    for run in ("prod2019", "rehearsal2018"):
        assert {p.name for p in (host["root"] / f"state/store_{run}").iterdir()} == {"ops", "mlflow", "prefect", "grafana", "prometheus"}
    assert not list(host["root"].glob("*/.new.*"))


def test_install_replaces_the_empty_folders_docker_made_but_no_files(host):
    """A task started before the release was installed makes Docker create the mounted folders."""
    release = host["root"] / "releases" / host["sha"]
    for folder in ("release.git", "app/docker/prometheus"):
        (release / folder).mkdir(parents=True)
    done = host["run"]("install", host["sha"])
    assert done.returncode == 0 and "chạy lại task" in done.stdout, done.stderr
    assert (release / "app/demo").is_file()
    (release / "app/demo").unlink()
    done = host["run"]("install", host["sha"])
    assert done.returncode == 1 and "dở dang" in done.stderr and (release / "release.git/HEAD").is_file()


def test_install_refuses_another_commit_and_altered_data(host):
    other = "d" * 40
    shutil.copy(host["bucket"] / f"releases/release-{host['sha']}.tar.gz", host["bucket"] / f"releases/release-{other}.tar.gz")
    assert host["run"]("install", other).returncode != 0 and not (host["root"] / "releases" / other).exists()
    assert host["run"]("install", "main").returncode != 0
    with (host["tmp"] / "data.zip").open("ab") as f:
        f.write(b"x")
    assert host["run"]("install", host["sha"]).returncode != 0
    assert not list(host["root"].rglob("*.csv")) and not list(host["root"].glob("*/.new.*"))


def test_install_refuses_a_machine_with_another_bridge_address(host):
    (host["tmp"] / "docker0").write_text("172.18.0.1")
    done = host["run"]("install", host["sha"])
    assert done.returncode != 0 and "172.17.0.1" in done.stderr
    assert not (host["root"] / "releases").exists()


def test_backup_and_restore_need_a_stopped_service(host):
    assert host["run"]("install", host["sha"]).returncode == 0
    for name in ("scheduler", "mlflow", "prefect-server", "bootstrap"):
        (host["tmp"] / "running").write_text(name)
        for args in (("backup", "store_prod2019", APP), ("restore", "store_prod2019", APP, "x.tar")):
            done = host["run"](*args)
            assert done.returncode != 0 and name in done.stderr
    assert " run " not in (host["tmp"] / "docker.log").read_text() and not list((host["bucket"] / "backups").iterdir())
    (host["tmp"] / "running").unlink()
    done = host["run"]("backup", "store_prod2019", APP)
    assert done.returncode == 0, done.stderr
    assert len(list((host["bucket"] / "backups").iterdir())) == 1


def test_a_damaged_backup_is_neither_uploaded_nor_restored(host):
    assert host["run"]("install", host["sha"]).returncode == 0
    (host["tmp"] / "corrupt").touch()
    assert host["run"]("backup", "store_prod2019", APP).returncode != 0
    assert not list((host["bucket"] / "backups").iterdir())
    archive = host["tmp"] / "store_prod2019-bad.tar"
    archive.write_text("bad")
    (host["tmp"] / "docker.log").unlink()
    assert host["run"]("restore", "store_prod2019", APP, str(archive)).returncode != 0
    assert "store restore" not in (host["tmp"] / "docker.log").read_text() and "store verify" in _log(host)


def test_a_backup_of_the_other_year_is_not_restored(host):
    assert host["run"]("install", host["sha"]).returncode == 0
    assert host["run"]("backup", "store_rehearsal2018", APP).returncode == 0
    archive = next((host["bucket"] / "backups").iterdir())
    (host["tmp"] / "docker.log").unlink()
    done = host["run"]("restore", "store_prod2019", APP, str(archive))
    assert done.returncode == 1 and "store_prod2019" in done.stderr and " run " not in f" {_log(host)}"
    assert host["run"]("restore", "store_rehearsal2018", APP, str(archive)).returncode == 0
    assert "store restore" in _log(host)


def _log(host):
    return (host["tmp"] / "docker.log").read_text()


@pytest.fixture
def live(host):
    assert host["run"]("install", host["sha"]).returncode == 0
    (host["tmp"] / "running").write_text("bootstrap scheduler mlflow prefect-server verifier api dashboard prometheus")
    return host


def test_a_live_backup_pauses_the_schedule_and_always_resumes_it(live):
    done = live["run"]("backup-live")
    assert done.returncode == 0, done.stderr
    log = _log(live)
    order = ("schedule --pause", "flows quiesce", "store backup", "store verify", "schedule --resume")
    assert [log.index(step) for step in order] == sorted(log.index(step) for step in order)
    assert log.count("--log-driver none") == log.count("ops.store")  # the archive goes through stdout, which Docker would keep
    assert _schedule(live) == "active, no mark"
    assert len(list((live["bucket"] / "backups").iterdir())) == 1
    for fault in ("busy", "corrupt"):  # a night that does not end; an archive that does not verify
        (live["tmp"] / fault).touch()
        (live["tmp"] / "docker.log").write_text("")
        assert live["run"]("backup-live").returncode != 0
        assert "schedule --resume" in _log(live), fault
        assert _schedule(live) == "active, no mark"
        assert ("store backup" in _log(live)) is (fault == "corrupt")
        (live["tmp"] / fault).unlink()
    assert len(list((live["bucket"] / "backups").iterdir())) == 1


def test_a_live_backup_leaves_an_operators_pause_alone(live):
    assert live["run"]("flows", "schedule", "--pause").returncode == 0
    assert live["run"]("backup-live").returncode == 0
    assert "schedule --resume" not in _log(live)
    assert _schedule(live) == "paused, no mark"


def test_only_old_local_copies_of_the_same_store_are_removed(live):
    folder = live["root"] / "backups"
    folder.mkdir()
    for name in ("store_prod2019-1", "store_prod2019-2", "store_prod2019-3", "store_rehearsal2018-1"):
        (folder / f"{name}.tar").touch()
    assert live["run"]("backup-live").returncode == 0
    kept = {p.name for p in folder.glob("*.tar")}
    assert len(kept) == 4 and "store_prod2019-1.tar" not in kept and "store_rehearsal2018-1.tar" in kept


def test_a_trial_restore_uses_the_copy_on_s3_and_never_the_live_state(live):
    (live["bucket"] / "backups/b.tar").write_text("archive")
    done = live["run"]("restore-check", APP, "b.tar")
    assert done.returncode == 0, done.stderr
    assert "/state/" not in "".join(line for line in _log(live).splitlines() if line.startswith("run"))
    assert not list(live["root"].glob(".restore-check.*"))
    for fault in ("corrupt", "empty"):
        (live["tmp"] / fault).touch()
        assert live["run"]("restore-check", APP, "b.tar").returncode != 0, fault
        (live["tmp"] / fault).unlink()
    assert live["run"]("restore-check", APP, "../releases/x.tar").returncode != 0


def _mail(host):
    return (host["tmp"] / "mail").read_text() if (host["tmp"] / "mail").exists() else ""


def test_the_machine_reports_a_change_once_and_retries_a_failed_mail(live):
    assert live["run"]("watch").returncode == 0 and _mail(live) == ""  # healthy from the start: silence
    (live["tmp"] / "alerts").write_text(json.dumps({"data": {"alerts": [{"state": "firing", "labels": {"alertname": "NightlyRunMissing"}},
                                                                        {"state": "pending", "labels": {"alertname": "ApiDown"}}]}}))
    (live["tmp"] / "sns-down").touch()
    assert live["run"]("watch").returncode != 0 and _mail(live) == ""
    (live["tmp"] / "sns-down").unlink()
    for _ in range(3):
        assert live["run"]("watch").returncode == 0
    assert _mail(live) == "Prometheus: NightlyRunMissing\n"
    (live["tmp"] / "alerts").write_text(json.dumps({"data": {"alerts": []}}))
    assert live["run"]("watch").returncode == 0
    assert _mail(live).count("\n") == 2


def test_a_stopped_application_is_not_reported_as_all_clear(live):
    (live["root"] / "state/store_prod2019/ops").mkdir(parents=True, exist_ok=True)
    (live["root"] / "state/store_prod2019/ops/store_prod2019.db").touch()
    (live["tmp"] / "unhealthy").touch()
    assert live["run"]("watch").returncode == 0
    (live["tmp"] / "running").write_text("mlflow prefect-server bootstrap")  # starting: bootstrap has not finished yet
    (live["tmp"] / "unhealthy").unlink()
    assert live["run"]("watch").returncode == 0
    before = _mail(live)
    for running in ("mlflow prefect-server verifier api dashboard prometheus", ""):  # the scheduler alone, then everything
        (live["tmp"] / "running").write_text(running)
        assert live["run"]("watch").returncode == 0
        assert _mail(live).removeprefix(before) == "scheduler không chạy: ứng dụng đã dừng hoặc task đang được thay\n"


def test_a_machine_that_never_made_a_backup_says_so(live):
    old = time.time() - 27 * 3600
    os.utime(live["root"] / ".host-ready", (old, old))
    assert live["run"]("watch").returncode == 0 and "26 giờ" in _mail(live)
    assert live["run"]("backup-live").returncode == 0
    assert live["run"]("watch").returncode == 0 and _mail(live).endswith("Không còn vấn đề nào.\n")


@pytest.mark.parametrize("fault, text", [
    ("memory", "RAM"), ("container", "verifier"), ("unhealthy", "không khỏe"), ("backup-failed", "sao lưu tự động"), ("prometheus", "Prometheus"),
    ("system disk", "ổ đĩa / đầy"), ("data disk", "/srv đầy")])
def test_each_problem_on_the_machine_is_reported(live, fault, text):
    if fault == "memory":
        (live["tmp"] / "meminfo").write_text("MemAvailable:    100000 kB\n")
    elif fault == "container":
        (live["tmp"] / "running").write_text("bootstrap scheduler mlflow prefect-server api dashboard prometheus")
    elif fault.endswith("disk"):
        (live["tmp"] / "full").write_text("/" if fault == "system disk" else str(live["root"]))
    elif fault == "prometheus":
        (live["tmp"] / "alerts").write_text("not json")
    else:
        (live["tmp"] / fault).touch()
    assert live["run"]("watch").returncode == 0
    assert text in _mail(live) and _mail(live).count("\n") == 1  # that problem and no other


# --- A backup that is cut off. These drive the real script with kill -9 and real kernel locks, but Docker, Prefect and the
# reboot are models: they show the logic, not what a machine on AWS does.

def _schedule(host):
    mark = (host["root"] / "state/store_prod2019/.backup-hold").exists()
    return f"{'paused' if (host['tmp'] / 'paused').exists() else 'active'}, {'mark' if mark else 'no mark'}"


def _reboot(host):
    """What serve() does when the scheduler starts again: the deployment is paused exactly when the hold variable exists."""
    (host["tmp"] / "paused").unlink(missing_ok=True)
    if (host["tmp"] / "hold").exists():
        (host["tmp"] / "paused").touch()


def _usable(host):
    return [p for folder in (host["root"] / "backups", host["bucket"] / "backups") for p in folder.glob("*.tar")]


KILLS = ["status before", "status after", "schedule --pause before", "schedule --pause mid", "schedule --pause after", "quiesce after",
         "backup mid", "backup after", "verify after", "schedule --resume before", "schedule --resume mid", "schedule --resume after"]


@pytest.mark.parametrize("point", [*KILLS, "upload"])
def test_after_a_power_cut_the_schedule_waits_for_a_person_and_no_partial_backup_is_used(live, point):
    if point == "upload":
        (live["tmp"] / "kill-upload").touch()
    else:
        (live["tmp"] / "kill").write_text(point)
    assert live["run"]("backup-live").returncode == -9
    assert all(p.read_text() == "archive\n" for p in _usable(live))
    assert not list((live["bucket"] / "backups").iterdir())
    _reboot(live)
    state = _schedule(live)
    # Never paused without a trace. Without the mark, nothing was left undone.
    assert state in ("active, no mark", "paused, mark", "active, mark")
    assert (state == "active, no mark") is (point in ("status before", "status after", "upload"))

    assert live["run"]("watch").returncode == 0
    assert ("bị ngắt" in _mail(live)) is ("no mark" not in state)
    again = live["run"]("backup-live")  # the timer
    if state == "active, no mark":
        assert again.returncode == 0 and _schedule(live) == state
    else:
        assert _schedule(live) == state  # neither resumed nor forgotten
        assert (again.returncode == 0) is (state == "paused, mark")
        assert live["run"]("flows", "schedule", "--resume").returncode == 0
        assert _schedule(live) == "active, no mark"
        _reboot(live)
        assert live["run"]("watch").returncode == 0 and _mail(live).endswith("Không còn vấn đề nào.\n")
        assert live["run"]("backup-live").returncode == 0
    assert not list((live["root"] / "backups").glob("*.part"))


@pytest.mark.parametrize("point", ["quiesce after", "backup mid", "verify after"])
def test_after_a_power_cut_an_operators_pause_is_still_a_pause(live, point):
    assert live["run"]("flows", "schedule", "--pause").returncode == 0
    (live["tmp"] / "kill").write_text(point)
    assert live["run"]("backup-live").returncode == -9
    _reboot(live)
    assert _schedule(live) == "paused, no mark"
    assert live["run"]("backup-live").returncode == 0
    assert _schedule(live) == "paused, no mark"


def test_the_operator_can_also_decide_to_stay_paused(live):
    (live["tmp"] / "kill").write_text("backup mid")
    live["run"]("backup-live")
    assert live["run"]("flows", "schedule", "--pause").returncode == 0
    assert _schedule(live) == "paused, no mark"


def _held(host, point, *command):
    """Start a command and return once it stands still at `point`."""
    (host["tmp"] / "gate").write_text(point)
    process = host["start"](*command)
    end = time.monotonic() + 20
    while not (host["tmp"] / "waiting").exists():
        assert process.poll() is None and time.monotonic() < end, process.communicate()[0]
        time.sleep(0.02)
    return process


def _release(host, process):
    (host["tmp"] / "waiting").unlink()
    output, _ = process.communicate(timeout=30)
    return process.returncode, output


def test_during_a_backup_nothing_else_may_touch_the_state(live):
    backup = _held(live, "backup mid", "backup-live")
    others = {args: live["start"](*args) for args in [("backup-live",), ("flows", "schedule", "--resume"), ("flows", "submit", "nightly"),
                                                    ("backup", "store_prod2019", APP), ("restore", "store_prod2019", APP, "x")]}
    for args, process in others.items():
        output = process.communicate(timeout=30)[0]
        assert process.returncode == 1 and "đợi nó xong" in output, args
    assert live["run"]("flows", "status").returncode == 0
    assert live["run"]("watch").returncode == 0 and _mail(live) == ""  # a running backup is not an interrupted one
    assert _release(live, backup)[0] == 0
    assert _schedule(live) == "active, no mark" and len(list((live["bucket"] / "backups").iterdir())) == 1


@pytest.mark.parametrize("command", [("flows", "schedule", "--pause"), ("flows", "quiesce", "--timeout", "900")])
def test_a_pause_during_a_backup_outlives_it(live, command):
    backup = _held(live, "backup mid", "backup-live")
    assert live["run"](*command).returncode == 0
    assert _release(live, backup)[0] == 0
    assert _schedule(live) == "paused, no mark" and len(list((live["bucket"] / "backups").iterdir())) == 1


@pytest.mark.parametrize("point", ["status after", "schedule --pause before", "schedule --resume before"])
def test_a_pause_at_the_moment_the_backup_changes_the_schedule_wins(live, point):
    backup = _held(live, point, "backup-live")
    pause = live["start"]("flows", "schedule", "--pause")
    time.sleep(0.5)
    assert pause.poll() is None  # it waits for the backup's short step instead of slipping in between
    assert _release(live, backup)[0] == 0
    assert pause.communicate(timeout=30) and pause.returncode == 0
    assert _schedule(live) == "paused, no mark"


def test_an_unknown_schedule_is_left_alone(live):
    (live["tmp"] / "prefect-down").touch()
    assert live["run"]("backup-live").returncode != 0
    assert "schedule --pause" not in _log(live) and not _usable(live)
    (live["tmp"] / "prefect-down").unlink()
    # Prefect stops answering while the backup runs, or the resume itself fails.
    for fault in ("prefect-down", "resume-fails"):
        backup = _held(live, "verify after", "backup-live")
        (live["tmp"] / fault).touch()
        assert _release(live, backup)[0] == 1
        assert _schedule(live) == "paused, mark", fault
        (live["tmp"] / fault).unlink()
        assert live["run"]("flows", "schedule", "--resume").returncode == 0


def test_a_schedule_started_behind_the_scripts_back_spoils_the_backup(live):
    backup = _held(live, "verify after", "backup-live")
    (live["tmp"] / "paused").unlink()  # the switch in the Prefect UI
    code, output = _release(live, backup)
    assert code == 1 and "lịch bị bật" in output
    assert not _usable(live) and _schedule(live) == "active, mark"


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGHUP])
def test_a_shutdown_or_a_lost_terminal_gives_the_schedule_back(live, signum):
    backup = _held(live, "backup mid", "backup-live")
    os.killpg(backup.pid, signum)
    backup.communicate(timeout=30)
    assert backup.returncode != 0 and _schedule(live) == "active, no mark" and not _usable(live)


def test_a_container_left_by_a_killed_command_blocks_the_next_one(live):
    (live["tmp"] / "orphan").touch()
    for args in (("backup-live",), ("flows", "schedule", "--resume")):
        done = live["run"](*args)
        assert done.returncode == 1 and "còn chạy" in done.stderr
    assert _schedule(live) == "active, no mark"


def test_an_interrupted_restore_stops_backups_and_is_reported(live):
    (live["root"] / "state/store_prod2019/mlflow/.restore-old").mkdir(parents=True)
    assert live["run"]("backup-live").returncode != 0
    assert live["run"]("watch").returncode == 0 and "khôi phục" in _mail(live)
    (live["tmp"] / "running").unlink()
    for args in (("backup", "store_prod2019", APP), ("restore", "store_prod2019", APP, "x")):
        assert "bị ngắt" in live["run"](*args).stderr
    assert not _usable(live) and "ops.store" not in _log(live)


@pytest.mark.parametrize("args", [(), ("--mode", "replay", "schedule", "--resume"), ("schedule", "--res"), ("schedule", "--pause", "--resume"),
                                  ("schedule", "--resume", "--mode", "live")])
def test_a_schedule_command_the_script_cannot_follow_is_refused(live, args):
    assert live["run"]("flows", *args).returncode == 1
    assert "bloodcast.flows" not in _log(live)
