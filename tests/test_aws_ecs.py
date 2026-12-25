"""The ECS deployment, checked offline with invented values: no AWS account, provider, Docker daemon or real data."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ECS = ROOT / "infra/ecs"
APP = "registry.invalid/bloodcast@sha256:" + "a" * 64
GRAFANA = "registry.invalid/bloodcast@sha256:" + "b" * 64
SHA = "c" * 40


def _terraform(folder, *args):
    if not shutil.which("terraform"):
        pytest.skip("needs the terraform CLI")
    # An empty plugin directory: nothing can be downloaded, whatever the configuration asks for.
    (folder / ".none").mkdir(exist_ok=True)
    env = {"PATH": os.environ["PATH"], "HOME": str(folder), "TF_CLI_ARGS_init": f"-plugin-dir={folder / '.none'}", "CHECKPOINT_DISABLE": "1"}
    done = subprocess.run(["terraform", *args], cwd=folder, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def _outputs(folder, variables):
    (folder / "test.tfvars.json").write_text(json.dumps(variables), encoding="utf-8")
    _terraform(folder, "init", "-input=false", "-backend=false")
    _terraform(folder, "plan", "-input=false", "-var-file=test.tfvars.json", "-out=plan")
    return {k: v["value"] for k, v in json.loads(_terraform(folder, "show", "-json", "plan"))["planned_values"]["outputs"].items()}


@pytest.fixture(scope="module", params=["prod2019", "rehearsal2018"])
def task(request, tmp_path_factory):
    root = tmp_path_factory.mktemp(request.param)
    shutil.copytree(ECS / "task", root / "infra/ecs/task", ignore=shutil.ignore_patterns(".terraform*"))
    shutil.copytree(ROOT / "configs/public", root / "configs/public")
    out = _outputs(root / "infra/ecs/task", {
        "run": request.param, "release": SHA, "app_image": APP, "grafana_image": GRAFANA, "seconds_per_night": 60, "release_note": "",
        "region": "test", "log_group": "test", "grafana_password_arn": "arn:test",
    })
    ops = yaml.safe_load((ROOT / f"configs/public/ops_zenodo_{request.param}.yaml").read_text(encoding="utf-8"))
    return {"run": request.param, "ops": ops, "by_name": {c["name"]: c for c in out["containers"]}, **out}


@pytest.fixture(scope="module")
def compose(tmp_path_factory, task):
    if not shutil.which("docker") or subprocess.run(["docker", "compose", "version"], capture_output=True, check=False).returncode:
        pytest.skip("needs the docker compose CLI (not the daemon)")
    env_file = tmp_path_factory.mktemp("compose") / "env"
    env_file.write_text(f"GRAFANA_ADMIN_PASSWORD=not-a-real-password\nMLFLOW_PORT=15000\nBLOODCAST_IMAGE={APP}\n", encoding="utf-8")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "DOCKER_CONFIG") if k in os.environ}
    done = subprocess.run(["docker", "compose", "-p", "test", "--env-file", str(env_file), "-f", "docker-compose.yml", "config", "--format", "json"],
                          capture_output=True, text=True, cwd=ROOT, env=env, check=False)
    assert done.returncode == 0, done.stderr
    return {k: v for k, v in json.loads(done.stdout)["services"].items() if k != "mlflow-dev"}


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
           "BLOODCAST_GRAFANA_URL", "GF_AUTH_ANONYMOUS_ENABLED"}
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
    scheduler, grafana = _env(names["scheduler"]), _env(names["grafana"])
    assert scheduler["OPS_MODE"] == "replay" and scheduler["OPS_CONFIG"].endswith(f"{task['run']}.yaml")
    assert grafana["BLOODCAST_STORE_NAME"] == task["store"] == task["ops"]["store_name"]
    assert {"start": grafana["BLOODCAST_PERIOD_START"], "end": grafana["BLOODCAST_PERIOD_END"]} == task["ops"]["simulation"]
    assert grafana["GF_AUTH_ANONYMOUS_ENABLED"] == "false"
    assert [s["name"] for s in names["grafana"]["secrets"]] == ["GF_SECURITY_ADMIN_PASSWORD"]
    assert not any("DEMO_CONTROLS" in e or "PRESENTER" in e or "PASSWORD" in e for c in names.values() for e in _env(c))
    assert "127.0.0.1:15000" in " ".join(names["mlflow"]["command"])  # MLflow refuses unknown Host headers
    assert all("@sha256:" in c["image"] for c in names.values())


def test_the_task_respects_ecs_rules(task):
    containers = task["containers"]
    names = task["by_name"]
    assert len(containers) <= 10  # a quota that AWS does not raise
    # An 8 GB machine offers ECS well under 8192 MiB; leave room for the agent and the operating system.
    assert sum(c["memoryReservation"] for c in containers) <= 6144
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
    assert calls == {"bootstrap": flows, "scheduler": flows, "verifier": flows, "dashboard": {"api"}, "prometheus": {"api"}, "grafana": {"prometheus"}}
    # The machine is checked for the same address before the application may start.
    assert f"GATEWAY={task['gateway']}\n" in (ECS / "bloodcast-host.sh").read_text(encoding="utf-8")


def test_browser_links_use_the_viewers_ports(task):
    ports, names = task["ports"], task["by_name"]
    for name in ("api", "dashboard", "grafana"):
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


def test_the_boot_script_renders_to_valid_bash(tmp_path):
    for name in ("user-data.sh", "bloodcast-host.sh"):
        shutil.copy(ECS / name, tmp_path)
    (tmp_path / "main.tf").write_text(
        'output "out" { value = templatefile("${path.module}/user-data.sh", { cluster = "demo", volume_id = "vol-0123", region = "test",'
        ' bucket = "files", host_script = file("${path.module}/bloodcast-host.sh") }) }', encoding="utf-8")
    script = _outputs(tmp_path, {})["out"]
    assert len(script.encode()) < 16384  # the EC2 limit
    assert "ECS_CLUSTER=demo" in script and (ECS / "bloodcast-host.sh").read_text(encoding="utf-8") in script
    assert subprocess.run(["bash", "-n"], input=script, text=True, check=False).returncode == 0
    # The agent must be held back before anything that can fail, or containers would write to the system disk.
    assert script.index("ConditionPathIsMountPoint") < script.index("dnf install") < script.index("mount /srv/bloodcast")


# --- The commands on the machine, with stand-ins for aws, docker and curl -----------------------------------------------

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
        "aws": 'case "$1 $2" in "s3 cp") f() { case "$1" in s3://files/*) echo "$T/bucket/${1#s3://files/}";; *) echo "$1";; esac; }; '
               'cp "$(f "$5")" "$(f "$6")";; "ecr get-login-password") echo x;; *) exit 9;; esac',
        "curl": '[ "${@: -1}" = https://data.invalid/d.zip ] && cp "$T/data.zip" "${@: -2:1}"',
        "docker": 'echo "$*" >>"$T/docker.log"; case "$1" in ps) case "$*" in *="$(cat "$T/running" 2>/dev/null || echo none)") echo id;; esac;; '
                  'run) case "$*" in *" backup "*) echo archive;; *) cat >/dev/null; [ ! -e "$T/corrupt" ];; esac;; login) cat >/dev/null;; esac',
        "ip": 'echo "3: docker0    inet $(cat "$T/docker0" 2>/dev/null || echo 172.17.0.1)/16 brd 172.17.255.255 scope global docker0"',
        "install": 'echo "$3:$5 $6" >>"$T/owners"; shift 5; mkdir -p "$@"',  # ownership needs root
    }
    for name, body in stubs.items():
        (bin_ / name).write_text(f"#!/bin/bash\n{body}\n")
        (bin_ / name).chmod(0o755)
    (tmp_path / "host.env").write_text("REGION=test\nBUCKET=files\nCLUSTER=demo\n")
    (root / ".host-ready").touch()
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(tmp_path), "T": str(tmp_path), "BLOODCAST_ROOT": str(root),
           "BLOODCAST_HOST_ENV": str(tmp_path / "host.env")}

    def run(*args):
        return subprocess.run(["bash", str(ECS / "bloodcast-host.sh"), *args], env=env, capture_output=True, text=True, check=False)

    return {"run": run, "sha": sha, "root": root, "tmp": tmp_path, "bucket": bucket}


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
    archive = host["tmp"] / "bad.tar"
    archive.write_text("bad")
    (host["tmp"] / "docker.log").unlink()
    assert host["run"]("restore", "store_prod2019", APP, str(archive)).returncode != 0
    assert "store restore" not in (host["tmp"] / "docker.log").read_text()
