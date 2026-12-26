#!/usr/bin/env python3
"""Collect runtime evidence on the ECS machine and judge it against limits fixed beforehand (docs: KIEM-CHUNG.md).

On the machine, as root (standard library only; already there as part of the release bundle):
    verify.py snapshot DIR NAME          state of the store, the containers, the alerts and the machine
    verify.py sample   DIR --minutes 60  RAM, OOM kills, disk, progress and API latency every 5 s, with 5 simulated viewers
    verify.py restart  DIR CONTAINER     KILL one container, then time its recovery and check that its users reach it again
Anywhere:
    verify.py judge    DIR               0 every criterion met, 1 one failed, 2 evidence missing, 3 not from an EC2 machine

`judge` reports PASS only for evidence collected on EC2: a local rehearsal or a test fixture can never pass.
"""

from __future__ import annotations

import argparse
import http.client
import json
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import date
from pathlib import Path

# The limits, chosen before any measurement. Change one only with a written reason, never to make a run pass.
LIMITS = {
    "sample_minutes": 60,
    "ram_share_of_limit": 0.80,
    "host_available_mib": 512,
    "swap_used_mib": 1024,
    "disk_used_share": 0.80,
    "api_p95_ms": 1000,
    "api_error_share": 0.01,
    "progress_share": 0.90,
    "recovery_seconds": 180,
    "pull_seconds": 900,
}
SERVICES = ("mlflow", "prefect-server", "scheduler", "verifier", "api", "dashboard", "prometheus")  # and grafana, when it is switched on
URLS = {
    "mlflow": (5000, "/health"), "prefect-server": (4200, "/api/health"), "api": (8000, "/health"),
    "dashboard": (8501, "/_stcore/health"), "prometheus": (9090, "/-/ready"), "grafana": (3000, "/api/health"),
}
USERS = {
    "mlflow": ("scheduler", "verifier"), "prefect-server": ("scheduler", "verifier"), "api": ("dashboard", "prometheus"),
    "prometheus": ("grafana",),
}
KEPT = ("ops_start", "last_run_day", "champion", "challenger", "shadow_start", "shadow_scored_days", "active_alerts",
        "automation_paused", "registered_model", "reference_score", "release")


def _run(*args, check=True):
    return subprocess.run(args, capture_output=True, text=True, check=check, timeout=300)


def _containers():
    """The task's containers by name. Includes stopped ones; the newest wins."""
    ids = _run("docker", "ps", "-aq", "--filter", "label=com.amazonaws.ecs.container-name").stdout.split()
    if not ids:
        return {}
    found = {}
    # A container removed in between makes inspect fail; it still prints the others.
    for c in sorted(json.loads(_run("docker", "inspect", *ids, check=False).stdout or "[]"), key=lambda c: c["Created"]):
        labels = c["Config"]["Labels"]
        ip = c["NetworkSettings"].get("IPAddress") or next((n["IPAddress"] for n in c["NetworkSettings"]["Networks"].values()), "")
        found[labels["com.amazonaws.ecs.container-name"]] = {
            "id": c["Id"], "task": labels.get("com.amazonaws.ecs.task-arn"), "image": c["Config"]["Image"], "ip": ip,
            "pid": c["State"]["Pid"], "status": c["State"]["Status"], "exit_code": c["State"]["ExitCode"], "oom_killed": c["State"]["OOMKilled"],
            "health": (c["State"].get("Health") or {}).get("Status"), "started_at": c["State"]["StartedAt"],
            "limit": c["HostConfig"]["Memory"],
        }
    return found


def _get(url, timeout=10):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.read()


def _url(containers, name):
    port, path = URLS[name]
    return f"http://{containers[name]['ip']}:{port}{path}"


def _instance_id():
    """From the EC2 metadata service. None anywhere else, and then nothing collected counts as runtime evidence."""
    try:
        ask = urllib.request.Request("http://169.254.169.254/latest/api/token", method="PUT", headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"})
        with urllib.request.urlopen(ask, timeout=2) as response:
            token = response.read().decode()
        ask = urllib.request.Request("http://169.254.169.254/latest/meta-data/instance-id", headers={"X-aws-ec2-metadata-token": token})
        with urllib.request.urlopen(ask, timeout=2) as response:
            return response.read().decode()
    except OSError:
        return None


def _stamp():
    boot = Path("/proc/sys/kernel/random/boot_id")
    return {"at": time.time(), "instance_id": _instance_id(), "boot_id": boot.read_text().strip() if boot.exists() else None}


def _save(folder, name, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(folder / f"{name}.json")


def snapshot(folder, name):
    containers = _containers()
    done = _run("docker", "exec", containers["scheduler"]["id"], "python", "-m", "bloodcast.flows", "status")
    base = f"http://{containers['prometheus']['ip']}:9090/api/v1"
    _save(folder, f"snapshot-{name}", {
        **_stamp(), "containers": containers, "status": json.loads(done.stdout.strip().splitlines()[-1]),
        "alerts": json.loads(_get(f"{base}/alerts"))["data"]["alerts"],
        "reach": {f"{u} -> {t}": _reaches(containers, u, t) for t in USERS for u in _users(containers, t)},
        "targets": [t["health"] for t in json.loads(_get(f"{base}/targets"))["data"]["activeTargets"]],
    })


def _memory(pid):
    """Bytes in use the way `docker stats` counts them (without reclaimable file cache), and the kernel's OOM kill count."""
    path = Path("/sys/fs/cgroup") / Path(f"/proc/{pid}/cgroup").read_text().strip().split("::")[1].lstrip("/")
    stat = dict(line.split() for line in (path / "memory.stat").read_text().splitlines())
    events = dict(line.split() for line in (path / "memory.events").read_text().splitlines())
    return int((path / "memory.current").read_text()) - int(stat["inactive_file"]), int(events["oom_kill"])


def _viewer(current, stop, calls, lock, every=1):
    """One simulated viewer. Until the API first runs there is nothing to call; after that, an API that is gone is a failed call."""
    while not stop.wait(every):
        if not (base := current["api"]):
            continue
        start = time.monotonic()
        try:
            _get(f"{base}/forecasts/latest")
            ok = True
        except (OSError, http.client.HTTPException):
            ok = False
        with lock:
            calls.append([round((time.monotonic() - start) * 1000), ok])


def sample(folder, minutes, viewers, every=5):
    folder.mkdir(parents=True, exist_ok=True)
    stop, calls, lock = threading.Event(), [], threading.Lock()
    current = {"api": None}
    threads = [threading.Thread(target=_viewer, args=(current, stop, calls, lock), daemon=True) for _ in range(viewers)]
    for t in threads:
        t.start()
    end = time.monotonic() + minutes * 60
    stamp = _stamp()
    with (folder / f"samples-{int(time.time())}.jsonl").open("w", encoding="utf-8") as out:
        while time.monotonic() < end:
            containers = _containers()
            meminfo = {k: int(v.split()[0]) // 1024 for k, v in (line.split(":") for line in Path("/proc/meminfo").read_text().splitlines())}
            row = {**stamp, "at": time.time(), "available_mib": meminfo["MemAvailable"], "swap_mib": meminfo["SwapTotal"] - meminfo["SwapFree"], "ram": {}}
            row["disk"] = {p: _disk(p) for p in ("/", "/srv/bloodcast")}
            for name, c in containers.items():
                if c["status"] == "running":
                    try:
                        used, kills = _memory(c["pid"])
                    except (OSError, KeyError, IndexError):
                        continue  # stopped while being read
                    row["ram"][name] = {"id": c["id"][:12], "used": used, "limit": c["limit"], "oom_kills": kills}
            row["oom_killed"] = [n for n, c in containers.items() if c["oom_killed"]]
            running = containers.get("api", {}).get("status") == "running"
            if running:  # otherwise keep the last address: the viewers must notice the outage
                current["api"] = f"http://{containers['api']['ip']}:8000"
            try:
                row["forecast_day"] = json.loads(_get(_url(containers, "api")))["latest_forecast_date"] if running else None
            except (OSError, http.client.HTTPException):
                row["forecast_day"] = None
            with lock:
                row["calls"], calls[:] = list(calls), []
            out.write(json.dumps(row) + "\n")
            out.flush()
            time.sleep(every)
    stop.set()


def _disk(path):
    line = _run("df", "-Pk", path).stdout.splitlines()[-1].split()
    return int(line[2]) / (int(line[2]) + int(line[3]))


def _users(containers, target):
    """Who calls `target`. Only Grafana may be absent; any other missing container counts as one that cannot reach it."""
    return [u for u in USERS.get(target, ()) if u != "grafana" or u in containers]


def _reaches(containers, user, target):
    """Through the name the application uses, from inside the container that uses it."""
    if user not in containers:
        return False
    port, path = URLS[target]
    url = f"http://{target}:{port}{path}"
    probe = (["wget", "-q", "-T", "5", "-O", "/dev/null", url] if user in ("prometheus", "grafana")
             else ["python", "-c", f"import urllib.request; urllib.request.urlopen('{url}', timeout=5)"])
    return _run("docker", "exec", containers[user]["id"], *probe, check=False).returncode == 0


def restart(folder, name, patience=600):
    before = _containers()
    record = {**_stamp(), "container": name, "task": before[name]["task"], "recovered_seconds": None}
    _run("docker", "kill", before[name]["id"])
    start = time.monotonic()
    while time.monotonic() - start < patience:
        time.sleep(2)
        now = _containers()
        if now.get(name, {}).get("status") != "running" or now[name]["started_at"] == before[name]["started_at"]:
            continue
        try:
            if name in URLS:
                _get(_url(now, name), timeout=5)
        except OSError:
            continue
        record["users"] = {u: _reaches(now, u, name) for u in _users(before, name)}
        if all(record["users"].values()):
            record["recovered_seconds"] = round(time.monotonic() - start, 1)
            break
    after = _containers().get(name, {})
    record["same_task"] = after.get("task") == record["task"]
    record["address"] = [before[name]["ip"], after.get("ip")]  # a changed address is the harder case
    _save(folder, f"restart-{name}", record)


# --- Judging ------------------------------------------------------------------------------------------------------------

def _read(folder, name):
    path = folder / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _state(snap):
    return {k: snap["status"]["state"][k] for k in KEPT}


def judge(folder, app_digest=None, grafana_digest=None):
    """[(criterion, True / False / None when evidence is missing, what was seen)]"""
    out = []
    services = (*SERVICES, "grafana") if grafana_digest else SERVICES

    def add(name, needed, check):
        if any(n is None or n == [] for n in needed):
            out.append((name, None, "chưa có bằng chứng"))
            return
        try:
            ok, seen = check()
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            ok, seen = None, f"bằng chứng không đọc được: {exc!r}"
        out.append((name, ok, seen))

    files = sorted(folder.glob("samples-*.jsonl"))
    runs = [[json.loads(line) for line in f.read_text(encoding="utf-8").splitlines()] for f in files]
    rows = [r for run in runs for r in run]
    snaps = {n: _read(folder, f"snapshot-{n}") for n in
             ("start", "alert", "alert-cleared", "before-stop", "after-stop", "backup", "drift", "restored", "resumed")}
    task, logs = _read(folder, "task"), _read(folder, "logs")

    def pulled():
        t = task["tasks"][0]
        by_name = {c["name"]: c for c in t["containers"]}
        wrong = sorted(set(by_name) - {*services, "bootstrap"})  # an undeclared container is wrong too
        wrong += [n for n in services if n != "prometheus" and not by_name[n]["image"].endswith("@" + (grafana_digest if n == "grafana" else app_digest))]
        seconds = _seconds(t["pullStoppedAt"]) - _seconds(t["pullStartedAt"])
        return not wrong and seconds <= LIMITS["pull_seconds"], f"kéo image {seconds:.0f} giây; sai digest: {wrong or 'không'}"
    add("image đúng digest, kéo được từ ECR", [task, app_digest], pulled)

    def healthy():
        c = snaps["start"]["containers"]
        down = [n for n in services if c[n]["status"] != "running" or c[n]["health"] not in (None, "healthy")]
        boot = c["bootstrap"]["status"] == "exited" and c["bootstrap"]["exit_code"] == 0
        up = snaps["start"]["targets"] and set(snaps["start"]["targets"]) == {"up"}
        cut = [k for k, ok in snaps["start"]["reach"].items() if not ok]
        seen = f"chưa khỏe: {down or 'không'}; bootstrap xong: {boot}; Prometheus đọc được API: {bool(up)}; không gọi được nhau: {cut or 'không'}"
        return bool(not down and boot and up and snaps["start"]["reach"] and not cut), seen
    add("mọi dịch vụ khỏe", [snaps["start"]], healthy)

    def ram():
        minutes = sum((run[-1]["at"] - run[0]["at"]) / 60 for run in runs)
        peak = {}
        for r in rows:
            for n, m in r["ram"].items():
                peak[n] = max(peak.get(n, 0), m["used"] / m["limit"])
        unseen = [n for n in (*services, "bootstrap") if n not in peak]
        top = max(peak, key=peak.get)
        ok = minutes >= LIMITS["sample_minutes"] and not unseen and peak[top] <= LIMITS["ram_share_of_limit"]
        return ok, f"{minutes:.0f} phút đo; cao nhất {top} {peak[top]:.0%} mức trần; chưa đo: {unseen or 'không'}"
    add("RAM từng container", [rows], ram)
    add("không container nào bị dừng vì hết RAM", [rows], lambda: (
        not any(r["oom_killed"] or any(m["oom_kills"] for m in r["ram"].values()) for r in rows),
        f"{sorted({n for r in rows for n in [*r['oom_killed'], *(k for k, m in r['ram'].items() if m['oom_kills'])]}) or 'không có'}"))

    def machine():
        low, swap = min(r["available_mib"] for r in rows), max(r["swap_mib"] for r in rows)
        disk = max(v for r in rows for v in r["disk"].values())
        ok = low >= LIMITS["host_available_mib"] and swap <= LIMITS["swap_used_mib"] and disk <= LIMITS["disk_used_share"]
        return ok, f"RAM trống thấp nhất {low} MiB; swap cao nhất {swap} MiB; ổ đĩa đầy nhất {disk:.0%}"
    add("RAM, swap, ổ đĩa của máy", [rows], machine)

    def api():
        calls = [c for r in rows for c in r["calls"]]
        times = sorted(c[0] for c in calls)
        p95, bad = times[int(0.95 * (len(times) - 1))], sum(not c[1] for c in calls) / len(calls)
        return p95 <= LIMITS["api_p95_ms"] and bad <= LIMITS["api_error_share"], f"{len(calls)} lượt gọi; p95 {p95} ms; lỗi {bad:.1%}"
    add("API khi có người xem", [rows], api)

    def progress():
        done = expected = 0
        every = snaps["start"]["status"]["prefect"]["every_seconds"]
        for run in runs:
            seen = [(r["at"], date.fromisoformat(r["forecast_day"])) for r in run if r["forecast_day"]]
            if len(seen) > 1:
                done += (seen[-1][1] - seen[0][1]).days
                expected += (seen[-1][0] - seen[0][0]) / every
        return expected > 0 and done >= LIMITS["progress_share"] * expected, f"{done} đêm, theo lịch phải khoảng {expected:.0f}"
    add("chạy kịp lịch mỗi đêm", [rows, snaps["start"]], progress)

    drills = {n: _read(folder, f"restart-{n}") for n in services}
    missing = [n for n, d in drills.items() if d is None]

    def restarts():
        bad = [n for n, d in drills.items() if d["recovered_seconds"] is None or d["recovered_seconds"] > LIMITS["recovery_seconds"] or not d["same_task"]]
        slow = max((d["recovered_seconds"] or 0) for d in drills.values())
        moved = [n for n, d in drills.items() if d["address"][0] != d["address"][1]]
        return not bad, f"không đạt: {bad or 'không'}; lâu nhất {slow:.0f} giây; đổi IP: {moved or 'không'}"
    add(f"tự phục hồi khi container chết{' (thiếu: ' + ', '.join(missing) + ')' if missing else ''}", list(drills.values()), restarts)

    def reboot():
        a, b = snaps["before-stop"], snaps["after-stop"]
        grew = b["status"]["state"]["last_run_day"] >= a["status"]["state"]["last_run_day"]
        same = all(_state(a)[k] == _state(b)[k] for k in ("ops_start", "registered_model", "reference_score", "release"))
        return a["boot_id"] != b["boot_id"] and grew and same, f"máy đã khởi động lại: {a['boot_id'] != b['boot_id']}; giữ lịch sử: {grew and same}"
    add("tắt rồi bật máy không mất dữ liệu", [snaps["before-stop"], snaps["after-stop"]], reboot)

    def logged():
        names = {s["logStreamName"].split("/")[1] for s in logs["logStreams"] if s.get("lastEventTimestamp")}
        absent = {*services, "bootstrap"} - names
        return not absent, f"không có nhật ký: {sorted(absent) or 'không'}"
    add("nhật ký của mọi container có trên CloudWatch", [logs], logged)

    def alert():
        def firing(s):
            return {a["labels"]["alertname"] for a in s["alerts"] if a["state"] == "firing"}
        on, off = firing(snaps["alert"]), firing(snaps["alert-cleared"])
        return "NightlyRunMissing" in on and "NightlyRunMissing" not in off, f"khi ngừng lịch: {sorted(on)}; sau khi chạy lại: {sorted(off)}"
    add("cảnh báo bật khi ngừng chạy và tắt khi chạy lại", [snaps["alert"], snaps["alert-cleared"]], alert)

    def restored():
        a, d, b, after = (snaps[n] for n in ("backup", "drift", "restored", "resumed"))
        moved = d["status"]["state"]["last_run_day"] > a["status"]["state"]["last_run_day"]
        wrong = [k for k in KEPT if _state(a)[k] != _state(b)[k]]
        goes_on = after["status"]["state"]["last_run_day"] > b["status"]["state"]["last_run_day"]
        return moved and not wrong and goes_on, f"kho đã đổi trước khi khôi phục: {moved}; khác bản sao lưu: {wrong or 'không'}; chạy tiếp được: {goes_on}"
    add("khôi phục đúng bản sao lưu và chạy tiếp", [snaps[n] for n in ("backup", "drift", "restored", "resumed")], restored)

    collected = [*rows, *(s for s in snaps.values() if s), *(d for d in drills.values() if d)]
    return out, bool(collected) and all(str(e.get("instance_id") or "").startswith("i-") for e in collected)


def _seconds(value):
    """AWS CLI timestamps: ISO 8601 text or epoch seconds."""
    from datetime import datetime
    return float(value) if isinstance(value, (int, float)) else datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("snapshot", "sample", "restart", "judge"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "snapshot":
            p.add_argument("name")
        if name == "restart":
            p.add_argument("container", choices=(*SERVICES, "grafana"))
        if name == "sample":
            p.add_argument("--minutes", type=float, default=60)
            p.add_argument("--viewers", type=int, default=5)
        if name == "judge":
            p.add_argument("--app-digest")
            p.add_argument("--grafana-digest", help="only when Grafana is switched on")
    a = parser.parse_args(argv)
    if a.command == "snapshot":
        snapshot(a.folder, a.name)
    elif a.command == "sample":
        sample(a.folder, a.minutes, a.viewers)
    elif a.command == "restart":
        restart(a.folder, a.container)
    else:
        results, runtime = judge(a.folder, a.app_digest, a.grafana_digest)
        words = {True: "PASS" if runtime else "GIẢ LẬP", False: "FAIL", None: "THIẾU"}
        for name, ok, seen in results:
            print(f"{words[ok]:8} {name}: {seen}")
        if any(ok is False for _, ok, _ in results):
            return 1
        if any(ok is None for _, ok, _ in results):
            return 2
        if not runtime:
            print("Bằng chứng không được thu trên máy EC2: chưa chứng minh được gì về bản chạy trên AWS.")
            return 3
        print(f"Đạt cả {len(results)} tiêu chí.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
