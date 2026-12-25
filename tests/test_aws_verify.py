"""The judge of the ECS evidence, with invented measurements. This proves the judging, nothing about a real deployment."""

from __future__ import annotations

import copy
import http.client
import importlib.util
import json
import threading
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("ecs_verify", Path(__file__).resolve().parents[1] / "infra/ecs/verify.py")
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)
APP, GRAFANA = "sha256:" + "a" * 64, "sha256:" + "b" * 64
MIB = 1024 * 1024


def _snap(day, boot="one", **extra):
    state = {k: "same" for k in verify.KEPT} | {"last_run_day": day}
    containers = {n: {"status": "running", "health": "healthy", "exit_code": 0} for n in verify.SERVICES}
    containers["bootstrap"] = {"status": "exited", "health": None, "exit_code": 0}
    return {"instance_id": "i-0", "boot_id": boot, "containers": containers, "status": {"state": state, "prefect": {"every_seconds": 60}},
            "alerts": [], "targets": ["up"], "reach": {"dashboard -> api": True}, **extra}


@pytest.fixture
def evidence():
    return _evidence(verify.SERVICES)


def _evidence(services):
    names = (*services, "bootstrap")
    rows = [{"instance_id": "i-0", "at": 60.0 * i, "available_mib": 2000, "swap_mib": 10, "disk": {"/": 0.4, "/srv/bloodcast": 0.1},
             "ram": {n: {"id": "x", "used": 500 * MIB, "limit": 1000 * MIB, "oom_kills": 0} for n in names}, "oom_killed": [],
             "forecast_day": f"2018-{1 + i // 28:02}-{1 + i % 28:02}" if i < 56 else f"2018-03-{i - 55:02}", "calls": [[50, True]] * 20}
            for i in range(62)]
    alert = [{"state": "firing", "labels": {"alertname": "NightlyRunMissing"}}]
    data = {
        "samples": rows,
        "task": {"tasks": [{"pullStartedAt": "2026-12-26T10:00:00+07:00", "pullStoppedAt": "2026-12-26T10:03:00.5+07:00",
                            "containers": [{"name": n, "image": f"r/x@{GRAFANA if n == 'grafana' else APP}"} for n in services]}]},
        "logs": {"logStreams": [{"logStreamName": f"store/{n}/1", "lastEventTimestamp": 1} for n in names]},
        "snapshot-start": _snap("2018-01-01"), "snapshot-alert": _snap("2018-04-01", alerts=alert), "snapshot-alert-cleared": _snap("2018-04-02"),
        "snapshot-before-stop": _snap("2018-04-03"), "snapshot-after-stop": _snap("2018-04-03", boot="two"),
        "snapshot-backup": _snap("2018-04-10"), "snapshot-drift": _snap("2018-04-13"),
        "snapshot-restored": _snap("2018-04-10"), "snapshot-resumed": _snap("2018-04-12"),
    }
    for n in services:
        data[f"restart-{n}"] = {"instance_id": "i-0", "recovered_seconds": 70, "same_task": True, "users": {}, "address": ["a", "b"]}
    return data


def _judge(folder, data, capsys, *more):
    for name, value in data.items():
        if name == "samples":
            (folder / "samples-1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in value))
        else:
            (folder / f"{name}.json").write_text(json.dumps(value))
    code = verify.main(["judge", str(folder), "--app-digest", APP, *more])
    return code, capsys.readouterr().out


def test_complete_evidence_from_ec2_passes(tmp_path, evidence, capsys):
    code, text = _judge(tmp_path, evidence, capsys)
    assert code == 0, text
    assert text.count("PASS") == 12


def test_grafana_is_judged_exactly_when_it_was_declared(tmp_path, evidence, capsys):
    data = _evidence((*verify.SERVICES, "grafana"))
    data["snapshot-start"]["containers"]["grafana"] = {"status": "running", "health": None, "exit_code": 0}
    code, text = _judge(tmp_path, data, capsys, "--grafana-digest", GRAFANA)
    assert code == 0, text
    assert _judge(tmp_path, data, capsys)[0] == 1  # running although nobody approved its image
    evidence["restart-grafana"] = None
    assert _judge(tmp_path, evidence, capsys, "--grafana-digest", GRAFANA)[0] != 0  # declared but missing


@pytest.mark.parametrize("where", ["samples", "snapshot-start", "restart-api"])
def test_evidence_from_anywhere_else_never_passes(tmp_path, evidence, capsys, where):
    target = evidence[where][5] if where == "samples" else evidence[where]
    target["instance_id"] = None
    code, text = _judge(tmp_path, evidence, capsys)
    assert code == 3 and "PASS" not in text


def test_no_evidence_is_not_a_pass(tmp_path, evidence, capsys):
    assert _judge(tmp_path, {}, capsys)[0] == 2


def test_each_missing_file_is_reported(tmp_path, evidence, capsys):
    for i, name in enumerate(evidence):
        folder = tmp_path / str(i)
        folder.mkdir()
        code, text = _judge(folder, {k: v for k, v in evidence.items() if k != name}, capsys)
        assert code == 2 and "THIẾU" in text, name


def _set(*path, to):
    def change(data):
        for key in path[:-1]:
            data = data[key]
        data[path[-1]] = to
    return change


@pytest.mark.parametrize("change, criterion", [
    (_set("task", "tasks", 0, "containers", 0, "image", to="r/x@sha256:other"), "image"),
    (_set("task", "tasks", 0, "pullStoppedAt", to="2026-12-26T10:30:00+07:00"), "image"),
    (_set("snapshot-start", "containers", "api", "health", to="unhealthy"), "khỏe"),
    (_set("snapshot-start", "containers", "bootstrap", "exit_code", to=1), "khỏe"),
    (_set("snapshot-start", "targets", to=["down"]), "khỏe"),
    (_set("snapshot-start", "reach", "dashboard -> api", to=False), "khỏe"),
    (_set("snapshot-start", "reach", to={}), "khỏe"),
    (_set("samples", 3, "ram", "mlflow", "used", to=900 * MIB), "RAM từng"),
    (_set("samples", slice(30, None), to=[]), "RAM từng"),  # under an hour
    (_set("samples", 3, "ram", "mlflow", "oom_kills", to=1), "hết RAM"),
    (_set("samples", 3, "oom_killed", to=["bootstrap"]), "hết RAM"),
    (_set("samples", 3, "available_mib", to=100), "của máy"),
    (_set("samples", 3, "swap_mib", to=3000), "của máy"),
    (_set("samples", 3, "disk", "/", to=0.95), "của máy"),
    (_set("samples", 3, "calls", to=[[9000, True]] * 200), "API"),
    (_set("samples", 3, "calls", to=[[10, False]] * 50), "API"),
    (_set("samples", -1, "forecast_day", to="2018-01-20"), "kịp lịch"),
    (_set("restart-mlflow", "recovered_seconds", to=None), "phục hồi"),
    (_set("restart-mlflow", "recovered_seconds", to=400), "phục hồi"),
    (_set("restart-mlflow", "same_task", to=False), "phục hồi"),
    (_set("snapshot-after-stop", "boot_id", to="one"), "bật máy"),
    (_set("snapshot-after-stop", "status", "state", "last_run_day", to="2018-01-01"), "bật máy"),
    (_set("logs", "logStreams", to=[]), "nhật ký"),
    (_set("snapshot-alert", "alerts", to=[]), "cảnh báo"),
    (_set("snapshot-alert-cleared", "alerts", to=[{"state": "firing", "labels": {"alertname": "NightlyRunMissing"}}]), "cảnh báo"),
    (_set("snapshot-restored", "status", "state", "champion", to="other"), "khôi phục"),
    (_set("snapshot-drift", "status", "state", "last_run_day", to="2018-04-10"), "khôi phục"),  # nothing to restore
    (_set("snapshot-resumed", "status", "state", "last_run_day", to="2018-04-10"), "khôi phục"),
])
def test_each_unmet_criterion_fails(tmp_path, evidence, capsys, change, criterion):
    data = copy.deepcopy(evidence)
    change(data)
    code, text = _judge(tmp_path, data, capsys)
    assert code == 1
    assert any(line.startswith("FAIL") and criterion in line for line in text.splitlines()), text


def _docker(started, ip="172.17.0.5", status="running"):
    return {"Id": "new" if started == "2" else "old", "Created": started, "Config": {"Labels": {
        "com.amazonaws.ecs.container-name": "api", "com.amazonaws.ecs.task-arn": "task"}, "Image": "x"},
        "NetworkSettings": {"IPAddress": ip, "Networks": {}}, "HostConfig": {"Memory": 1},
        "State": {"Pid": 1, "Status": status, "ExitCode": 0, "OOMKilled": False, "StartedAt": started}}


@pytest.mark.parametrize("reached", [True, False])
def test_recovery_counts_only_when_its_users_reach_it_again(tmp_path, monkeypatch, reached):
    """A container that runs again but that the others cannot find (a stale address) has not recovered."""
    killed = []
    clock = iter(range(0, 10_000, 5))

    def run(*args, check=True):
        class Done:
            returncode, stdout = 0, ""
        if args[1] == "kill":
            killed.append(args[2])
        elif args[1] == "ps":
            Done.stdout = "id"
        elif args[1] == "inspect":
            Done.stdout = json.dumps([_docker("2", ip="172.17.0.9") if killed else _docker("1")])
        return Done

    monkeypatch.setattr(verify, "_run", run)
    monkeypatch.setattr(verify, "_get", lambda *a, **k: b"")
    monkeypatch.setattr(verify, "_instance_id", lambda: None)
    monkeypatch.setattr(verify, "_reaches", lambda now, user, target: reached or user != "prometheus")
    monkeypatch.setattr(verify.time, "sleep", lambda s: None)
    monkeypatch.setattr(verify.time, "monotonic", lambda: next(clock))
    verify.restart(tmp_path, "api", patience=100)
    record = json.loads((tmp_path / "restart-api.json").read_text())
    assert killed == ["old"] and record["same_task"] is True and record["address"] == ["172.17.0.5", "172.17.0.9"]
    assert (record["recovered_seconds"] is not None) is reached


@pytest.mark.parametrize("error", [ConnectionRefusedError(), http.client.IncompleteRead(b"")])
def test_an_api_that_disappears_counts_as_failed_calls(monkeypatch, error):
    current, stop, calls = {"api": None}, threading.Event(), []

    def step():  # nothing to call, then an answer, then an outage
        turns.append(1)
        current["api"] = None if len(turns) == 1 else "http://x"
        return len(turns) > 3

    def get(url):
        if len(turns) == 3:
            raise error

    turns = []
    monkeypatch.setattr(stop, "wait", lambda every: step())
    monkeypatch.setattr(verify, "_get", get)
    verify._viewer(current, stop, calls, threading.Lock())
    assert [ok for _, ok in calls] == [True, False]


def test_only_grafana_may_be_absent():
    assert verify._users({}, "api") == ["dashboard", "prometheus"] and not verify._reaches({}, "dashboard", "api")
    assert verify._users({}, "prometheus") == [] and verify._users({"grafana": {}}, "prometheus") == ["grafana"]
