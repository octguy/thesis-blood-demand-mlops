"""The public address: the script that sets up the Cloudflare Tunnel (infra/ecs/tunnel.sh), run against stand-ins for Cloudflare and AWS."""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ECS = ROOT / "infra/ecs"
HOST = "a.example.com"
APP = {"domain": HOST, "aud": "our-app"}
TUNNEL = {"id": "t1", "name": "bloodcast-aws", "status": "healthy"}

# Every call and what it sent are written to a log. Nothing here reaches the network.
AWS = r"""#!/usr/bin/env bash
line="$*" value=""
while [ $# -gt 0 ]; do case "$1" in --value) value=$(cat "${2#file://}") ;; --cli-input-json) echo "Invalid JSON received" >&2; exit 252 ;; esac; shift; done
jq -nc --arg c "$line" --arg v "$value" '{aws: $c, value: $v}' >> "$LOG"
"""
CURL = r"""#!/usr/bin/env bash
method="" sent=null url="${*: -1}" all="$*"
while [ $# -gt 0 ]; do case "$1" in -X) method=$2 ;; -K) grep -q 'Bearer made-up-token' "$2" || exit 9 ;; --data-binary) sent=$(cat) ;; esac; shift; done
jq -nc --arg m "$method" --arg u "${url#https://api.cloudflare.com/client/v4}" --arg a "$all" --argjson b "$sent" '{method: $m, url: $u, line: $a, body: $b}' >> "$LOG"
case "$method $url" in
  "GET "*"/cfd_tunnel?"*) r=$TUNNELS ;;
  "GET "*/token) r='"the-made-up-tunnel-key"' ;;
  "GET "*"/access/apps?"*) r=$APPS ;;
  "GET "*/access/organizations) r='{"auth_domain": "team.cloudflareaccess.com"}' ;;
  "GET "*"/zones?"*) r='[{"id": "z0", "name": "ample.com"}, {"id": "z1", "name": "example.com"}]' ;;
  "GET "*"/dns_records?"*) r=$RECORDS ;;
  "POST "*/cfd_tunnel) r='{"id": "t2"}' ;;
  *) r='{}' ;;
esac
jq -nc --argjson r "$r" --argjson ok "${OK:-true}" '{success: $ok, errors: [], result: $r}'
"""


def _run(folder, *args, tunnels=(), apps=(APP,), records=(), ok="true"):
    for name, text in {"aws": AWS, "curl": CURL}.items():
        (folder / name).write_text(text)
        (folder / name).chmod(0o755)
    log = folder / "log"
    log.write_text("")
    env = {"PATH": f"{folder}:{os.environ['PATH']}", "LOG": str(log), "OK": ok, "APPS": json.dumps(apps), "TUNNELS": json.dumps(tunnels), "RECORDS": json.dumps(records),
           "CLOUDFLARE_API_TOKEN": "made-up-token", "CLOUDFLARE_ACCOUNT_ID": "acc"}
    done = subprocess.run(["bash", str(ECS / "tunnel.sh"), *args], env=env, capture_output=True, text=True, check=False)
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert "made-up-token" not in json.dumps(calls) and "made-up-token" not in done.stdout + done.stderr  # never on a command line
    return done, [c for c in calls if c.get("method") != "GET"]


@pytest.mark.parametrize(("tunnels", "used"), [([], "t2"), ([TUNNEL], "t1"), ([{**TUNNEL, "id": "t9", "name": "bloodcast-aws-old"}], "t2")])
def test_setup_makes_one_tunnel_that_wants_a_login_and_stores_its_key(tmp_path, tunnels, used):
    done, changes = _run(tmp_path, "setup", HOST, tunnels=tunnels)
    assert done.returncode == 0, done.stderr
    assert [c["method"] for c in changes if "method" in c] == (["PUT"] if used == "t1" else ["POST", "PUT"])
    route, key = changes[-2], changes[-1]
    assert route["url"] == f"/accounts/acc/cfd_tunnel/{used}/configurations"
    first, last = route["body"]["config"]["ingress"]
    assert first["hostname"] == HOST and first["originRequest"]["access"] == {"required": True, "teamName": "team", "audTag": ["our-app"]}
    assert last == {"service": "http_status:404"}
    assert key["value"] == "the-made-up-tunnel-key" and key["aws"].startswith("ssm put-parameter --name /bloodcast/tunnel-token --type SecureString --overwrite ")
    assert "the-made-up-tunnel-key" not in key["aws"] + done.stdout + done.stderr


def test_the_tunnel_leads_to_the_navigation_bar():
    address = re.search(r'host_ip += "([\d.]+)"', (ECS / "main.tf").read_text(encoding="utf-8")).group(1)
    port = re.search(r"host_ports = \{.*navbar = (\d+)", (ECS / "task/main.tf").read_text(encoding="utf-8")).group(1)
    assert f"bar=http://{address}:{port} " in (ECS / "tunnel.sh").read_text(encoding="utf-8")


@pytest.mark.parametrize("apps", [[], [{"domain": "b.example.com", "aud": "x"}]])
def test_without_a_login_in_front_nothing_is_changed(tmp_path, apps):
    done, changes = _run(tmp_path, "setup", HOST, apps=apps)
    assert done.returncode != 0 and changes == []


OLD = {"id": "r1", "type": "CNAME", "content": "old.example.net", "proxied": True}


@pytest.mark.parametrize(("records", "method", "url"), [([], "POST", "/zones/z1/dns_records"), ([OLD, {"id": "r2", "type": "TXT", "content": "x"}], "PUT", "/zones/z1/dns_records/r1")])
def test_point_changes_one_record_and_says_what_it_was(tmp_path, records, method, url):
    done, changes = _run(tmp_path, "point", HOST, tunnels=[TUNNEL], records=records)
    assert done.returncode == 0, done.stderr
    assert [(c["method"], c["url"]) for c in changes] == [(method, url)]
    assert changes[0]["body"] == {"type": "CNAME", "name": HOST, "content": "t1.cfargotunnel.com", "proxied": True, "ttl": 1}
    assert ("CNAME old.example.net proxied=true" in done.stdout) == bool(records)


@pytest.mark.parametrize("wrong", [
    {"tunnels": []}, {"tunnels": [{**TUNNEL, "status": "down"}]}, {"tunnels": [TUNNEL], "records": [OLD, {**OLD, "id": "r2", "type": "AAAA"}]}, {"tunnels": [TUNNEL], "ok": "false"}])
def test_point_changes_nothing_when_it_could_break_the_address(tmp_path, wrong):
    done, changes = _run(tmp_path, "point", HOST, **wrong)
    assert done.returncode != 0 and changes == []


@pytest.mark.parametrize("args", [[], ["other", HOST], ["setup"], ["setup", "https://a.example.com"], ["setup", "a.example.com/x"], ["point", "a.example.org"]])
def test_wrong_arguments_change_nothing(tmp_path, args):
    done, changes = _run(tmp_path, *args, tunnels=[TUNNEL])
    assert done.returncode != 0 and changes == []


def test_the_machine_reaches_only_the_addresses_of_the_tunnel():
    main = (ECS / "main.tf").read_text(encoding="utf-8")
    rule = re.search(r'egress_rule" "tunnel" \{(.*?)\n\}', main, re.S).group(1)
    assert re.findall(r'"([\d./]+)"', rule) == ["198.41.192.0/24", "198.41.200.0/24"] and re.findall(r"_port += (\d+)", rule) == ["7844", "7844"]
    assert 'var.web_domain == "" ? []' in rule


def test_the_bar_asks_for_a_login_again_when_the_session_ends():
    script = (ROOT / "docker/navbar/shell/bar/bar.js").read_text(encoding="utf-8")
    assert '"X-Requested-With": "XMLHttpRequest"' in script and "location.reload()" in script
