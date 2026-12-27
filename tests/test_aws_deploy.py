"""infra/ecs/deploy.py, run for real in a made-up repository against stand-ins for GitHub, AWS and Docker. Every test runs it
twice: in one go, as from a laptop, and as the jobs of deploy-aws.yml."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ECR = "111122223333.dkr.ecr.test-1.amazonaws.com/images"
OLD, NEW = "sha256:" + "a" * 64, "sha256:" + "b" * 64
ARN = "arn:aws:ecs:test-1:111122223333:task-definition/bloodcast-"

# One program for all three: it keeps what "AWS" knows in a file and writes every call to a log.
FAKE = r'''
import json, os, sys
from pathlib import Path
home, tool, a = Path(os.environ["FAKE"]), sys.argv[1], sys.argv[2:]
world = json.loads((home / "world.json").read_text())
def option(name): return a[a.index(name) + 1]
def done(reply=None):
    (home / "world.json").write_text(json.dumps(world))
    if reply is not None: print(reply if isinstance(reply, str) else json.dumps(reply))
    sys.exit(0)
with open(home / "log", "a") as log: log.write(json.dumps([tool, *a]) + "\n")
if tool == "gh":
    if a[0] == "api":
        assert "event=push" in a[1] and "branch=main" in a[1]
        done({"workflow_runs": [{"id": 7}] if world["released"] else []})
    Path(option("--dir"), "release.env").write_text(world["released"]); done()
if tool == "docker":
    if a[0] == "login": assert sys.stdin.read().strip().startswith("made-up")
    if a[0] == "buildx" and world["broken_uploads"] > 0:
        world["broken_uploads"] -= 1; (home / "world.json").write_text(json.dumps(world)); sys.exit("stream error")
    if a[0] == "buildx": world["images"][world["arrives"]] = [option("--tag").split(":")[1]]
    done()
call = a[1]
if call == "describe-images":
    digest = option("--image-ids").split("=")[1]
    if digest not in world["images"]: sys.exit("An error occurred (ImageNotFoundException) when calling DescribeImages")
    done({"imageDetails": [{"imageTags": world["images"][digest]}]})
if call == "get-login-password": done("made-up-password")
if call == "describe-task-definition":
    name = option("--task-definition")
    done({"taskDefinition": world["tasks"][name] if name in world["tasks"] else world["tasks"][world["newest"]]})
if call == "register-task-definition":
    task = json.loads(Path(option("--cli-input-json").removeprefix("file://")).read_text())
    arn = f"arn:aws:ecs:test-1:111122223333:task-definition/{task['family']}:9"
    world["tasks"][arn] = task; done({"taskDefinition": {"taskDefinitionArn": arn}})
if call == "describe-services":
    s = world["service"]; done({"services": [{"status": "ACTIVE", "desiredCount": world["wanted"], "taskDefinition": s, "deployments": [{"taskDefinition": s, "rolloutState": world["rollout"]}]}]})
if call == "update-service":
    world["service"] = option("--task-definition"); world["rollout"] = world["after"]; done({})
if call == "list-tasks":
    if "--family" in a:
        busy = world["nights"] > 0; world["nights"] -= 1; done({"taskArns": ["night"] if busy else []})
    done({"taskArns": ["pages"]})
if call == "describe-tasks": done({"tasks": [{"containers": world["containers"]}]})
if call == "put-parameter": world["recorded"] = option("--value"); done({})
sys.exit(f"unexpected call {a}")
'''


def _task(family, containers):
    return {"family": f"bloodcast-{family}", "networkMode": "bridge", "revision": 3, "status": "ACTIVE", "taskDefinitionArn": f"{ARN}{family}:3",
            "registeredBy": "someone", "executionRoleArn": "arn:execution", "containerDefinitions": containers}


def _jobs():
    return yaml.safe_load((ROOT / ".github/workflows/deploy-aws.yml").read_text(encoding="utf-8"))["jobs"]


def _as_jobs(commit, args, repo, env):
    """What GitHub does with deploy-aws.yml: the real command of every job, in order, until one fails or there is nothing to deploy."""
    note = args[args.index("--note") + 1] if "--note" in args else ""
    env = {**env, "PATH": f"{env['PATH']}:{Path(sys.executable).parent}:/usr/bin:/bin", "GITHUB_REPOSITORY": "Me/App", "COMMIT": commit, "NOTE": note, "ONLY": "--only-if-changed" if "--only-if-changed" in args else ""}
    out, digest = "", ""
    for name, job in _jobs().items():
        output = Path(env["HOME"]) / f"output-{name}"
        output.write_text("")
        command = job["steps"][-1]["run"].replace("python3 ", f"'{sys.executable}' ", 1)
        done = subprocess.run(["bash", "-e", "-c", command], cwd=repo, env={**env, "DIGEST": digest, "GITHUB_OUTPUT": str(output)}, capture_output=True, text=True, check=False)
        assert "Traceback" not in done.stderr, done.stderr
        out += done.stdout
        if name == "check":
            digest = output.read_text().strip().removeprefix("digest=")
            assert ECR.split(".")[0] not in output.read_text()  # GitHub drops an output that holds the masked account number
        if done.returncode or not digest:
            break
    return subprocess.CompletedProcess([], done.returncode, out, done.stderr)


@pytest.fixture(params=["in one go", "as jobs"])
def cloud(tmp_path, request):
    repo, home = tmp_path / "repo", tmp_path / "bin"
    home.mkdir()
    (home / "fake.py").write_text(FAKE)
    (home / "git").symlink_to(shutil.which("git"))
    for name in ("aws", "gh", "docker"):  # not "#!python": that fails when the path has a space, and the real program would run
        (home / name).write_text(f'#!/bin/sh\nexec "{sys.executable}" -IS "{home}/fake.py" {name} "$@"\n')
        (home / name).chmod(0o755)

    def git(*args):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(name):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(f"{name} {len(list(repo.rglob('*')))}\n")
        git("add", "-A")
        git("commit", "-qm", name)
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        return git("rev-parse", "HEAD")

    (repo / "infra/ecs").mkdir(parents=True)
    (repo / "docker").mkdir()
    shutil.copy(ROOT / "infra/ecs/deploy.py", repo / "infra/ecs/deploy.py")
    (repo / "docker/Dockerfile").write_text("COPY --from=build /x /x\nCOPY pyproject.toml \\\n  src ./\n")
    git("init", "-q", "-b", "main")
    first = commit("src/app.py")
    stock = {"name": "grafana", "image": "grafana/grafana:1@sha256:" + "c" * 64, "environment": []}
    world = {
        "released": "", "arrives": NEW, "images": {OLD: [first]}, "service": f"{ARN}service:3", "wanted": 1, "rollout": "COMPLETED", "after": "COMPLETED", "nights": 0, "broken_uploads": 0, "recorded": None, "newest": f"{ARN}nightly:3",
        "containers": [{"name": "api", "lastStatus": "RUNNING"}, {"name": "config", "lastStatus": "STOPPED", "exitCode": 0}],
        "tasks": {f"{ARN}service:3": _task("service", [{"name": "api", "image": f"{ECR}@{OLD}", "secrets": [{"name": "PGPASSWORD", "valueFrom": "arn:reader"}]}, stock]),
                  f"{ARN}nightly:3": _task("nightly", [{"name": "nightly", "image": f"{ECR}@{OLD}", "environment": [
                      {"name": "BLOODCAST_IMAGE_ID", "value": OLD}, {"name": "BLOODCAST_RELEASE_NOTE", "value": "an old reason"}, {"name": "OTHER", "value": "kept"}]}])}}

    def deploy(target, *args, released=None, **changes):
        world.update(changes)
        world["released"] = f"# Commit {target}, app only\nBLOODCAST_IMAGE=ghcr.io/me/app@{NEW}\n" if released is None else released
        (home / "world.json").write_text(json.dumps(world))
        (home / "log").write_text("")
        env = {"PATH": str(home), "HOME": str(tmp_path), "FAKE": str(home), "DEPLOY_POLL": "0"}
        if request.param == "as jobs" and "--step" not in args:
            done = _as_jobs(target, args, repo, env)
        else:
            done = subprocess.run([sys.executable, "infra/ecs/deploy.py", "--repo", "Me/App", "--commit", target, *args], cwd=repo, env=env, capture_output=True, text=True, check=False)
        assert "Traceback" not in done.stderr, done.stderr
        calls = [json.loads(line) for line in (home / "log").read_text().splitlines()]
        assert "made-up-password" not in json.dumps(calls) + done.stdout
        changing = [c[2] if c[0] == "aws" else c[1] for c in calls if c[0] == "docker" or c[2] in ("register-task-definition", "update-service", "put-parameter")]
        return done, changing, json.loads((home / "world.json").read_text())

    deploy.commit = commit
    return deploy


def test_the_pages_change_first_and_the_nights_after_them(cloud):
    done, changing, world = cloud(cloud.commit("src/new.py"), "--note", "a reason")
    assert done.returncode == 0, done.stdout
    assert changing == ["login", "buildx", "register-task-definition", "update-service", "register-task-definition", "put-parameter"]
    pages, night = (world["tasks"][f"{ARN}{n}:9"] for n in ("service", "nightly"))
    assert world["service"] == f"{ARN}service:9" and world["recorded"] == NEW
    before = world["tasks"][f"{ARN}service:3"]["containerDefinitions"]
    assert pages["containerDefinitions"] == [{**before[0], "image": f"{ECR}@{NEW}"}, before[1]]  # the stock image and the passwords stay
    assert set(pages) == {"family", "networkMode", "executionRoleArn", "containerDefinitions"}  # AWS refuses what only describes the old one
    assert {e["name"]: e["value"] for e in night["containerDefinitions"][0]["environment"]} == {"BLOODCAST_IMAGE_ID": NEW, "BLOODCAST_RELEASE_NOTE": "a reason", "OTHER": "kept"}


def test_a_version_that_does_not_start_leaves_the_nights_and_the_record_alone(cloud):
    done, changing, world = cloud(cloud.commit("src/new.py"), after="FAILED")
    assert done.returncode == 1 and "went back" in done.stdout
    assert changing[-1] == "update-service" and world["recorded"] is None and f"{ARN}nightly:9" not in world["tasks"]


def test_documentation_does_not_restart_the_pages_unless_asked_by_hand(cloud):
    target = cloud.commit("docs/a.md")
    done, changing, _ = cloud(target, "--only-if-changed")
    assert done.returncode == 0 and "Not deployed" in done.stdout and changing == []
    assert cloud(target)[1][-1] == "put-parameter"


@pytest.mark.parametrize("name", ["src/new.py", "docker/Dockerfile", "pyproject.toml", ".dockerignore"])
def test_whatever_goes_into_the_image_is_deployed(cloud, name):
    assert cloud(cloud.commit(name), "--only-if-changed")[1][-1] == "put-parameter"


def test_documentation_after_a_skipped_change_is_compared_with_what_runs(cloud):
    cloud.commit("src/new.py")  # its own deployment never ran
    assert cloud(cloud.commit("docs/a.md"), "--only-if-changed")[1][-1] == "put-parameter"


def test_the_same_version_again_changes_nothing(cloud):
    target = cloud.commit("src/new.py")
    running = {f"{ARN}{n}:3": _task(n, [{"name": n, "image": f"{ECR}@{NEW}"}]) for n in ("service", "nightly")}
    done, changing, _ = cloud(target, tasks=running)
    assert done.returncode == 0 and "Already running" in done.stdout and changing == []


def test_an_interrupted_deployment_is_finished_without_restarting_the_pages(cloud):
    target = cloud.commit("src/new.py")
    half = {f"{ARN}{n}:3": _task(n, [{"name": n, "image": f"{ECR}@{d}"}]) for n, d in (("service", NEW), ("nightly", OLD))}
    _, changing, _ = cloud(target, "--only-if-changed", tasks=half, images={OLD: [], NEW: [target]})
    assert changing == ["register-task-definition", "put-parameter"]


def test_the_nights_never_get_a_version_that_the_pages_do_not_run(cloud):
    """A job of an old run that is started again after a newer deployment."""
    done, changing, _ = cloud(cloud.commit("src/new.py"), "--step", "night", "--digest", NEW)
    assert done.returncode == 1 and changing == [] and "the pages run another version" in done.stdout


@pytest.mark.parametrize("step", ["copy", "pages", "night", "verify"])
def test_a_later_step_does_nothing_without_the_digest_of_the_check(cloud, step):
    done, changing, _ = cloud(cloud.commit("src/new.py"), "--step", step)
    assert done.returncode == 1 and changing == []


def test_every_step_is_one_job_and_each_waits_for_the_one_before():
    jobs = _jobs()
    assert list(jobs) == ["check", "copy", "pages", "night", "verify"]
    assert [j.get("needs") for j in jobs.values()] == [None, ["check"], ["check", "copy"], ["check", "pages"], ["check", "night"]]
    assert jobs["copy"]["if"] == "needs.check.outputs.digest != ''" and not any("if" in jobs[j] for j in ("pages", "night", "verify"))  # skipped or failed: the rest does not start
    assert all(f"--step {name} " in job["steps"][-1]["run"] for name, job in jobs.items())


def test_it_waits_for_a_running_night(cloud):
    done, changing, world = cloud(cloud.commit("src/new.py"), nights=3)
    assert done.returncode == 0 and world["nights"] == -1 and changing[-1] == "put-parameter"


def test_a_change_of_the_infrastructure_is_announced(cloud):
    assert "::warning::infra/ecs changed" in cloud(cloud.commit("infra/ecs/main.tf"))[0].stdout


def test_a_container_that_is_down_makes_the_run_red(cloud):
    done, _, _ = cloud(cloud.commit("src/new.py"), containers=[{"name": "tunnel", "lastStatus": "STOPPED", "exitCode": 1}])
    assert done.returncode == 1 and "not running: tunnel" in done.stdout


@pytest.mark.parametrize("wrong", [
    {"released": ""}, {"released": f"# Commit {'0' * 40}, app only\nBLOODCAST_IMAGE=ghcr.io/me/app@{NEW}\n"}, {"released": f"BLOODCAST_IMAGE=ghcr.io/other/app@{NEW}\n"}, {"wanted": 0}])
def test_without_a_release_or_running_pages_nothing_is_changed(cloud, wrong):
    done, changing, _ = cloud(cloud.commit("src/new.py"), **wrong)
    assert done.returncode == 1 and changing == [] and "::error::" in done.stdout


@pytest.mark.parametrize(("times", "code"), [(2, 0), (3, 1)])
def test_an_upload_that_breaks_off_is_tried_again(cloud, times, code):
    done, changing, world = cloud(cloud.commit("src/new.py"), broken_uploads=times)
    assert done.returncode == code and changing[:4] == ["login", "buildx", "buildx", "buildx"] and (world["recorded"] == NEW) == (code == 0)


def test_a_copy_with_another_digest_is_not_used(cloud):
    done, changing, _ = cloud(cloud.commit("src/new.py"), arrives="sha256:" + "d" * 64)
    assert done.returncode == 1 and changing == ["login", "buildx"]


@pytest.mark.parametrize("target", ["main", "abc1234", "0" * 40])
def test_only_a_commit_on_main_can_be_deployed(cloud, target):
    done, changing, _ = cloud(target)
    assert done.returncode == 1 and changing == []
