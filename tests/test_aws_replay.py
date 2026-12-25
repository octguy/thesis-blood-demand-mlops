"""The private replay demo on AWS: checked offline, with invented values. No Docker daemon, AWS account or real data."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

from bloodcast.ops import daily

ROOT = Path(__file__).resolve().parents[1]
AWS = ROOT / "infra/aws"
FAKE = {
    "BLOODCAST_IMAGE": "registry.invalid/bloodcast@sha256:" + "a" * 64,
    "BLOODCAST_IMAGE_ID": "sha256:" + "b" * 64,
    "GRAFANA_ADMIN_PASSWORD": "not-a-real-password",
}


def _settings() -> dict[str, str]:
    lines = (AWS / "replay.settings.example").read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


def _compose(tmp_path, settings, *options, **shell):
    if not shutil.which("docker") or subprocess.run(["docker", "compose", "version"], capture_output=True, check=False).returncode:
        pytest.skip("needs the docker compose CLI (not the daemon)")
    env_file = tmp_path / "replay.settings"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in settings.items()), encoding="utf-8")
    # A clean environment: the developer's own variables must not decide what is tested.
    env = {k: os.environ[k] for k in ("PATH", "HOME", "DOCKER_CONFIG") if k in os.environ}
    return subprocess.run(
        ["docker", "compose", "-p", "test", "--env-file", str(env_file), "-f", "docker-compose.yml",
         "-f", "docker-compose.aws.yml", *options, "config", "--format", "json"],
        capture_output=True, text=True, cwd=ROOT, env={**env, **shell}, check=False,
    )


@pytest.mark.parametrize("grafana", [False, True])
def test_the_merged_stack_is_a_private_replay(tmp_path, grafana):
    options = ["--profile", "grafana"] if grafana else []
    done = _compose(tmp_path, {**_settings(), **FAKE}, *options, OPS_MODE="live")  # even a stray OPS_MODE=live changes nothing
    assert done.returncode == 0, done.stderr
    services = json.loads(done.stdout)["services"]
    assert "mlflow-dev" not in services and "maintenance" not in services
    for name, service in services.items():
        assert all(port["host_ip"] == "127.0.0.1" for port in service.get("ports", [])), name
        assert service.get("mem_limit"), name
        assert "BLOODCAST_DEMO_CONTROLS" not in service.get("environment", {}), name
    assert services["scheduler"]["environment"]["OPS_MODE"] == "replay"
    assert services["scheduler"]["environment"]["DEMO_SECONDS_PER_DAY"] == "60"
    assert ("grafana" in services) is grafana
    if grafana:
        assert services["grafana"]["environment"]["GF_AUTH_ANONYMOUS_ENABLED"] == "false"
    for name in ("bootstrap", "scheduler", "verifier", "api"):
        assert services[name]["environment"]["OPS_CONFIG"].endswith("ops_zenodo_prod2019.yaml"), name
        assert services[name]["image"] == FAKE["BLOODCAST_IMAGE"], name
    for name in ("bootstrap", "scheduler"):
        assert "BLOODCAST_RELEASE_NOTE" in services[name]["environment"], name
    git = [v for v in services["verifier"]["volumes"] if v["target"] == "/release.git"]
    assert len(git) == 1 and git[0]["read_only"] is True
    assert "localhost:15000" in " ".join(services["mlflow"]["command"])  # MLflow refuses unknown Host headers


@pytest.mark.parametrize("name", [
    "BLOODCAST_IMAGE", "OPS_CONFIG", "BLOODCAST_STORE_NAME", "BLOODCAST_GIT_DIR",
])
def test_a_missing_setting_stops_the_stack(tmp_path, name):
    done = _compose(tmp_path, {**_settings(), **FAKE, name: ""})
    assert done.returncode != 0 and name in done.stderr


def test_the_settings_template_matches_its_configuration_and_holds_no_secret():
    settings = _settings()
    assert all(settings[k] == "" for k in FAKE)
    assert "OPS_MODE" not in settings
    ops = yaml.safe_load((ROOT / settings["OPS_CONFIG"]).read_text(encoding="utf-8"))
    assert settings["BLOODCAST_STORE_NAME"] == ops["store_name"]
    period = {"start": settings["BLOODCAST_PERIOD_START"], "end": settings["BLOODCAST_PERIOD_END"]}
    assert period == ops["simulation"]
    assert int(settings["DEMO_SECONDS_PER_DAY"]) < 900


def test_the_host_accepts_no_inbound_traffic_and_keeps_its_role_from_containers():
    main = (AWS / "main.tf").read_text(encoding="utf-8")
    assert not re.search(r"\bingress\b|security_group_ingress_rule|key_name", main)
    assert re.search(r"http_put_response_hop_limit\s*=\s*1\b", main) and re.search(r'http_tokens\s*=\s*"required"', main)
    assert subprocess.run(["bash", "-n", str(AWS / "user-data.sh")], check=False).returncode == 0


def test_live_mode_cannot_go_past_the_end_of_a_finished_source():
    """Why the demo is a replay: the last day that can be forecast is the day after the last row."""
    ctx = SimpleNamespace(
        store=SimpleNamespace(get_state=lambda: {"ops_start": "2019-01-01", "last_run_day": "2020-01-01"}),
        frame=pd.DataFrame({"y": 1.0}, index=pd.date_range("2019-12-01", "2020-01-01")),
    )
    with pytest.raises(ValueError, match="2020-01-02"):
        daily._run_day(ctx, "2020-01-02")
