"""./demo với lệnh docker giả: kiểm tra lệnh nào được gọi, không cần Docker và không đụng bản đang chạy."""

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
APP, GRAFANA = "sha256:" + "a" * 64, "sha256:" + "b" * 64

# Đọc trạng thái từ world.json, ghi mọi lời gọi vào calls.log. Chỉ trả lời những câu hỏi mà ./demo hỏi.
FAKE_DOCKER = r'''#!/usr/bin/env python3
import json, os, sys
home = os.environ["FAKE_DOCKER"]
path = home + "/world.json"
world = json.load(open(path))
args = sys.argv[1:]
with open(home + "/calls.log", "a") as log:
    log.write(json.dumps(args) + "\n")

def save():
    json.dump(world, open(path, "w"))

line = " ".join(args)
for pattern in world.get("fail", []):
    if pattern in line:
        sys.exit("fake failure: " + pattern)
if args[:1] == ["compose"]:
    rest = args[1:]
    while rest and rest[0].startswith("-"):
        rest = rest[2:]
    if not rest:
        sys.exit(0)
    cmd, rest = rest[0], rest[1:]
    services = world["services"]
    if cmd == "ps":
        names = [a for a in rest if a in services]
        only_running = "running" in rest and "-a" not in rest
        if "--services" in rest:
            print("\n".join(n for n in services if services[n] != "gone"))
            sys.exit(0)
        for name in names or services:
            if services[name] == "running" or (not only_running and services[name] != "gone"):
                print(world["ids"][name])
    elif cmd == "stop":
        for name in rest:
            services[name] = "exited"
        if "scheduler" in rest:  # Prefect's serve() pauses its schedules when it stops...
            world["paused"] = True
        save()
    elif cmd in ("start", "up"):
        for name in [a for a in rest if a in services] or list(services):
            services[name] = "running"
        world["paused"] = world.get("held", False)
        save()
    elif cmd == "exec":
        if "quiesce" in rest or "--pause" in rest:
            world["paused"] = world["held"] = True
            save()
        elif "--resume" in rest:
            world["paused"] = world["held"] = False
            save()
        elif "ready" in rest:
            ok = world.get("ready", True)
            print(json.dumps({"ready": ok, "missing": [] if ok else ["no trace: 2019-02-03 champion"]}))
            sys.exit(0 if ok else 1)
        elif "schedule" in rest:
            print(json.dumps({"paused": world["paused"], "every_seconds": 60.0}))
    elif cmd == "logs":
        print("log of " + rest[-1])
    elif cmd == "down":
        for name in services:
            services[name] = "gone"
        save()
    elif cmd == "run" and "bloodcast.ops.entry password" in line:
        print(rest[-1] + ":salt:hash-of-" + str(len(sys.stdin.readline().strip())))
    elif cmd == "rm":
        services[rest[-1]] = "gone"
        save()
    elif cmd == "run" and "test -s /ops/prod_zenodo_2018.db" in line:
        sys.exit(1)
elif args[:1] == ["start"]:
    for name, ident in world["ids"].items():
        if ident in args[1:]:
            world["services"][name] = "running"
            if name == "scheduler":  # ... and registers them as active again, unless the pause is on record
                world["paused"] = world.get("held", False)
    save()
elif args[:2] == ["image", "inspect"]:
    image = world["images"].get(args[-1])
    if image is None:
        sys.exit("No such image")
    template = args[args.index("--format") + 1]
    print(image["id"] if ".Id" in template else "\n".join(image["env"]))
elif args[:1] == ["tag"]:
    world["images"][args[2]] = world["images"][args[1]]
    save()
elif args[:1] == ["inspect"]:
    print("0 false 2026-12-22T00:00:00Z 2026-12-22T01:00:00Z" if "ExitCode" in line else "healthy")
elif args[:1] == ["save"]:
    print("image " + args[-1])
elif args[:1] == ["run"] and "make_bundle.py" in line:
    open(home + "/stdin.txt", "w").write(sys.stdin.read())
elif args[:1] == ["version"]:
    print("29.0.0")
'''


class Demo:
    def __init__(self, tmp: Path):
        self.root, self.home = tmp / "repo", tmp / "fake"
        self.root.mkdir()
        (self.home / "bin").mkdir(parents=True)
        script = (ROOT / "demo").read_text(encoding="utf-8")
        csv = self.root / "data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv"
        csv.parent.mkdir(parents=True)
        csv.write_text("fake")
        script = re.sub(r"^CSV_SHA256=.*$", "CSV_SHA256=" + hashlib.sha256(b"fake").hexdigest(), script, flags=re.M)
        (self.root / "demo").write_text(script, encoding="utf-8")
        shutil.copytree(ROOT / "configs/public", self.root / "configs/public")
        (self.root / ".gitignore").write_text("data/\n.env*\n")
        for cmd in (["init", "-q"], ["-c", "user.email=t@example.org", "-c", "user.name=t", "commit", "--allow-empty", "-qm", "older"],
                    ["add", "."], ["-c", "user.email=t@example.org", "-c", "user.name=t", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(self.root), *cmd], check=True)
        self.head = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], capture_output=True, text=True,
                                   check=True).stdout.strip()
        docker = self.home / "bin/docker"
        docker.write_text(FAKE_DOCKER)
        docker.chmod(0o755)
        sleep = self.home / "bin/sleep"  # no waiting in tests
        sleep.write_text("#!/bin/sh\n")
        sleep.chmod(0o755)
        names = ["dashboard", "api", "scheduler", "verifier", "mlflow", "mlflow-dev", "prefect-server", "grafana", "prometheus"]
        self.write({"services": {n: "running" for n in names}, "ids": {n: f"id-{n}" for n in names}, "paused": False,
                    "images": {APP: {"id": APP, "env": [f"BLOODCAST_SOURCE_REVISION={self.head}"]},
                               GRAFANA: {"id": GRAFANA, "env": []}}, "fail": []})

    def write(self, world):
        (self.home / "world.json").write_text(json.dumps(world))

    @property
    def world(self):
        return json.loads((self.home / "world.json").read_text())

    def settings(self, **values):
        defaults = {"BLOODCAST_IMAGE": "bloodcast:demo", "BLOODCAST_GRAFANA_IMAGE": "bloodcast-grafana:demo",
                    "PROD_CONFIG": "configs/public/ops_zenodo_prod2019.yaml", "MLFLOW_PORT": "5000", "MLFLOW_DEV_PORT": "5001",
                    "API_PORT": "8000", "DEMO_SECONDS_PER_DAY": "60"}
        (self.root / ".env.demo").write_text("".join(f"{k}={v}\n" for k, v in {**defaults, **values}.items()))

    def setting(self, key):
        return dict(x.split("=", 1) for x in (self.root / ".env.demo").read_text().splitlines() if "=" in x).get(key)

    def run(self, *args, typed=None):
        env = {**os.environ, "PATH": f"{self.home / 'bin'}:{os.environ['PATH']}", "FAKE_DOCKER": str(self.home)}
        return subprocess.run(["bash", str(self.root / "demo"), *args], capture_output=True, text=True, env=env,
                              **({"input": typed} if typed else {"stdin": subprocess.DEVNULL}), check=False)

    @property
    def calls(self):
        log = self.home / "calls.log"
        return [" ".join(json.loads(x)) for x in log.read_text().splitlines()] if log.exists() else []


@pytest.fixture
def demo(tmp_path):
    return Demo(tmp_path)


def test_up_with_an_image_starts_that_image_without_building(demo):
    demo.settings()
    r = demo.run("up", "--image", APP, "--grafana-image", GRAFANA, "--seconds", "20")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not [c for c in demo.calls if " build" in c and "--no-build" not in c]
    assert demo.world["images"]["bloodcast:demo"]["id"] == APP
    assert demo.world["images"]["bloodcast-grafana:demo"]["id"] == GRAFANA
    assert demo.setting("BLOODCAST_IMAGE_ID") == APP and demo.setting("BLOODCAST_DOCKER_SERVER") == "29.0.0"
    assert demo.setting("DEMO_SECONDS_PER_DAY") == "20"
    assert [c for c in demo.calls if c.endswith("up -d --no-build")]


@pytest.mark.parametrize("change, message", [
    ({"env": ["BLOODCAST_SOURCE_REVISION=" + "0" * 40]}, "commit"),
    ({"env": []}, "commit"),
    ({"id": "sha256:" + "c" * 64}, "ID"),
    (None, "image"),
])
def test_up_refuses_an_image_that_is_not_this_release(demo, change, message):
    demo.settings()
    world = demo.world
    if change is None:
        del world["images"][APP]
    else:
        world["images"][APP].update(change)
    demo.write(world)
    r = demo.run("up", "--image", APP, "--grafana-image", GRAFANA)
    assert r.returncode == 1 and message in r.stderr
    assert not [c for c in demo.calls if " up " in c or "bootstrap" in c or " run " in c or c.startswith("tag")]


def test_up_with_one_image_only_is_refused(demo):
    demo.settings()
    r = demo.run("up", "--image", APP)
    assert r.returncode == 1 and "--grafana-image" in r.stderr
    assert not [c for c in demo.calls if " up " in c]


def test_up_records_the_image_it_built(demo):
    demo.settings()
    world = demo.world
    world["images"]["bloodcast:demo"] = {"id": APP, "env": []}
    demo.write(world)
    assert demo.run("up").returncode == 0
    assert demo.setting("BLOODCAST_IMAGE_ID") == APP
    assert [c for c in demo.calls if " build" in c]


# --- Sao lưu ------------------------------------------------------------------------------------------------------


def _stopped(demo, *names, paused=False):
    demo.settings()
    world = demo.world
    for name in names:
        world["services"][name] = "exited"
    world["paused"] = paused
    demo.write(world)
    return world["services"], paused


def _unchanged(demo, before):
    assert demo.world["services"] == before[0]
    assert demo.world["paused"] == before[1]
    assert not [c for c in demo.calls if c.startswith("compose") and " up " in f"{c} "]


def test_backup_leaves_a_stopped_scheduler_stopped(demo):
    before = _stopped(demo, "scheduler", "verifier")
    r = demo.run("backup")
    assert r.returncode == 0, r.stdout + r.stderr
    _unchanged(demo, before)
    assert not [c for c in demo.calls if "--resume" in c]
    assert len(list((demo.root / "data/backups").glob("*.tar"))) == 1


def test_backup_leaves_a_paused_schedule_paused(demo):
    before = _stopped(demo, paused=True)
    assert demo.run("backup").returncode == 0
    _unchanged(demo, before)
    assert not [c for c in demo.calls if "--resume" in c]


def test_backup_resumes_a_schedule_that_was_running(demo):
    before = _stopped(demo)
    assert demo.run("backup").returncode == 0
    _unchanged(demo, before)
    assert [c for c in demo.calls if "--resume" in c]


@pytest.mark.parametrize("stopped, paused", [((), False), ((), True), (("scheduler",), False)])
def test_a_failed_backup_puts_everything_back(demo, stopped, paused):
    before = _stopped(demo, *stopped, paused=paused)
    world = demo.world
    world["fail"] = ["bloodcast.ops.store backup"]
    demo.write(world)
    r = demo.run("backup")
    assert r.returncode == 1 and "Sao lưu thất bại" in r.stderr
    _unchanged(demo, before)
    assert not list((demo.root / "data/backups").glob("*"))


def test_a_container_that_does_not_come_back_is_reported_not_recreated(demo):
    _stopped(demo)
    world = demo.world
    world["fail"] = ["start id-scheduler"]
    demo.write(world)
    r = demo.run("backup")
    assert r.returncode != 0 and "scheduler" in r.stderr
    assert not [c for c in demo.calls if c.startswith("compose") and " up " in f"{c} "]


def test_a_failed_restore_puts_back_only_what_was_running(demo):
    before = _stopped(demo, "scheduler")
    world = demo.world
    world["fail"] = ["bloodcast.ops.store restore"]
    demo.write(world)
    file = demo.root / "old.tar"
    file.write_text("x")
    r = demo.run("restore", str(file), "--yes")
    assert r.returncode == 1 and "Khôi phục thất bại" in r.stderr
    _unchanged(demo, before)


# --- Nhật ký -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("args, before", [
    (("up",), " build"), (("speed", "20"), "up -d --no-build --no-deps"), (("down",), "compose|down"),
    (("reset", "--yes"), "down --volumes"),
])
def test_logs_are_saved_before_containers_are_replaced(demo, args, before):
    demo.settings()
    r = demo.run(*args)
    assert r.returncode == 0, r.stdout + r.stderr
    saved = list((demo.root / "data/exports/logs").glob("bloodcast-demo-*"))
    assert len(saved) == 1
    assert "log of scheduler" in (saved[0] / "scheduler.log").read_text()
    assert (saved[0] / "containers.txt").read_text().count("2026-12-22T01:00:00Z") == 9  # every service of the project
    logs = [i for i, c in enumerate(demo.calls) if " logs " in c]
    replaced = [i for i, c in enumerate(demo.calls) if all(x in c for x in before.split("|"))]
    assert max(logs) < min(replaced)
    assert all("--no-color --timestamps" in demo.calls[i] and "--tail" not in demo.calls[i] for i in logs)


def test_the_first_start_has_no_logs_to_save(demo):
    demo.settings()
    world = demo.world
    world["services"] = {k: "gone" for k in world["services"]}
    demo.write(world)
    assert demo.run("up").returncode == 0
    assert not (demo.root / "data/exports/logs").exists()


def test_containers_keep_enough_log():
    import yaml

    base = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    for name, service in base["services"].items():
        assert service["logging"] == {"driver": "json-file", "options": {"max-size": "50m", "max-file": "10"}}, name


def test_up_clears_a_pause_left_by_an_interrupted_stop(demo):
    demo.settings()
    demo.write({**demo.world, "paused": True, "held": True})
    r = demo.run("up", "--image", APP, "--grafana-image", GRAFANA)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not demo.world["paused"] and not demo.world["held"]


# --- Niêm phong ---------------------------------------------------------------------------------------------------


def _sealable(demo, **world):
    """A finished replay: the schedule has stopped by itself, and the running image was built from this checkout."""
    demo.settings(BLOODCAST_IMAGE_ID=APP, BLOODCAST_PRESENTER_KEY="presenter-key-value", GRAFANA_ADMIN_PASSWORD="grafana-password")
    demo.write({**demo.world, "paused": True, **world})
    images = demo.world["images"]
    images.update({"bloodcast:demo": images[APP], "bloodcast-grafana:demo": images[GRAFANA]})
    demo.write({**demo.world, "images": images})


def _at(demo, text):
    (i,) = [i for i, c in enumerate(demo.calls) if text in c]
    return i


def test_seal_backs_up_once_and_bundles_that_backup(demo):
    _sealable(demo)
    subprocess.run(["git", "-C", str(demo.root), "tag", "sealed-tag"], check=True)
    before = demo.world["services"]
    r = demo.run("seal", "sealed")
    assert r.returncode == 0, r.stdout + r.stderr
    ready, backup, bundle = _at(demo, "bloodcast.flows ready"), _at(demo, "bloodcast.ops.store backup"), _at(demo, "make_bundle.py")
    assert ready < min(i for i, c in enumerate(demo.calls) if " logs " in c) < backup < bundle
    (tar,) = (demo.root / "data/backups").glob("*.tar")
    recorded = Path(f"{tar}.sha256").read_text().split()[0]
    assert recorded == hashlib.sha256(tar.read_bytes()).hexdigest()
    assert tar.name in demo.calls[bundle] and "--network none" in demo.calls[bundle]
    out = demo.root / "sealed"
    assert "log of scheduler" in (out / "logs/scheduler.log").read_text() and (out / "logs/containers.txt").is_file()
    assert (out / "images/bloodcast.tar.gz").stat().st_size and (out / "images/bloodcast-grafana.tar.gz").stat().st_size
    assert APP in (out / "images/images.txt").read_text() and GRAFANA in (out / "images/images.txt").read_text()
    def git(*args):
        return subprocess.run(["git", "-C", str(out / "source.git"), *args], capture_output=True, text=True, check=True).stdout

    # This commit under its own name and tags, and nothing older: earlier commits hold files that must not be shared.
    assert git("rev-list", "--all").split() == [demo.head] and git("tag").split() == ["sealed-tag"]
    assert not git("fsck") and str(demo.root) not in (out / "source.git/config").read_text()
    assert not list(out.rglob("*.tar"))  # the backup stays outside
    assert demo.world["services"] == before and demo.world["paused"]  # nothing is left stopped, the schedule stays off
    sent = (demo.home / "stdin.txt").read_text().splitlines()
    assert {"presenter-key-value", "grafana-password"} == set(sent)
    assert "presenter-key-value" not in "".join(demo.calls) + r.stdout + r.stderr


def test_seal_stops_before_anything_when_the_history_is_not_ready(demo):
    _sealable(demo, ready=False)
    r = demo.run("seal", "sealed")
    assert r.returncode == 1 and "no trace: 2019-02-03 champion" in r.stderr
    assert not [c for c in demo.calls if "store backup" in c or " logs " in c or " stop " in c]
    assert not (demo.root / "sealed").exists()


def test_seal_incomplete_packs_the_history_with_what_it_lacks(demo):
    _sealable(demo, ready=False)
    r = demo.run("seal", "--incomplete", "sealed")
    assert "no trace: 2019-02-03 champion" in (demo.root / "sealed/missing.txt").read_text(), r.stdout + r.stderr
    assert _at(demo, "bloodcast.ops.store backup") < _at(demo, "make_bundle.py")


def test_a_new_installation_runs_at_the_pace_of_the_protocol(demo):
    assert "DEMO_SECONDS_PER_DAY=20\n" in (ROOT / "demo").read_text()
    for service in yaml.safe_load((ROOT / "docker-compose.demo.yml").read_text())["services"].values():
        assert service.get("environment", {}).get("DEMO_SECONDS_PER_DAY", "${DEMO_SECONDS_PER_DAY:-20}") == "${DEMO_SECONDS_PER_DAY:-20}"


def test_seal_refuses_another_checkout_or_an_existing_folder(demo):
    _sealable(demo)
    (demo.root / "sealed").mkdir()
    r = demo.run("seal", "sealed")
    assert r.returncode == 1 and "sealed" in r.stderr
    world = demo.world
    world["images"][APP]["env"] = ["BLOODCAST_SOURCE_REVISION=" + "0" * 40]
    demo.write(world)
    r = demo.run("seal", "other")
    assert r.returncode == 1 and "commit" in r.stderr
    assert not [c for c in demo.calls if "store backup" in c or " stop " in c]


def test_a_failed_check_makes_seal_fail_and_keeps_the_backup(demo):
    _sealable(demo, fail=["make_bundle.py"])
    r = demo.run("seal", "sealed")
    assert r.returncode == 1 and "KHÔNG ĐỦ BẰNG CHỨNG" in r.stderr
    assert len(list((demo.root / "data/backups").glob("*.tar"))) == 1 and (demo.root / "sealed").is_dir()


def test_the_entry_page_is_off_until_it_is_switched_on_and_off_again(demo):
    demo.settings()
    demo.write({**demo.world, "services": {**demo.world["services"], "entry": "gone"}, "ids": {**demo.world["ids"], "entry": "id-entry"}})
    r = demo.run("check")
    assert not [c for c in demo.calls if "--profile" in c], r.stdout + r.stderr
    r = demo.run("entry", "on", "lan", typed="only-for-this-test\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert demo.setting("BLOODCAST_ENTRY_USERS") == "lan:salt:hash-of-18" and demo.setting("ENTRY_PORT") == "8600"
    assert demo.world["services"]["entry"] == "running" and "http://127.0.0.1:8600" in r.stdout
    assert demo.setting("BLOODCAST_ENTRY_URL") == "http://127.0.0.1:8600"
    assert demo.setting("BLOODCAST_FORECAST_URL") == "http://127.0.0.1:8501"
    assert demo.calls[-1].endswith("up -d --no-build --no-deps dashboard")
    assert not [c for c in demo.calls if "only-for-this-test" in c]  # never on a command line
    assert "only-for-this-test" not in r.stdout + r.stderr
    r = demo.run("entry", "off")
    assert r.returncode == 0, r.stdout + r.stderr
    assert demo.setting("BLOODCAST_ENTRY_URL") == demo.setting("BLOODCAST_FORECAST_URL") == ""
    assert demo.calls[-1].endswith("up -d --no-build --no-deps dashboard")
    assert demo.setting("BLOODCAST_ENTRY_USERS") == "" and demo.world["services"]["entry"] == "gone"
    before = len(demo.calls)
    demo.run("check")
    assert not [c for c in demo.calls[before:] if "--profile" in c]
