"""The CI/CD workflows keep the promises that nothing else would notice when broken."""

import fnmatch
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


def _load(name):
    flow = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    return flow, flow[True]  # YAML 1.1 reads the key `on` as true


def test_every_file_copied_into_an_image_triggers_an_image_build():
    paths = _load("docker-check.yml")[1]["pull_request"]["paths"]
    text = (ROOT / "docker/Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
    copied = [src for line in re.findall(r"^COPY (?!--from)(.+)$", text, re.M) for src in line.split()[:-1]]
    assert "tools/verify_production.py" in copied
    files = [str(f.relative_to(ROOT)) for src in copied for f in ([ROOT / src] if (ROOT / src).is_file() else (ROOT / src).rglob("*.*"))]
    assert files and [f for f in files if not any(fnmatch.fnmatch(f, p) for p in paths)] == []


def test_third_party_code_is_pinned():
    for file in WORKFLOWS.glob("*.yml"):
        text = file.read_text(encoding="utf-8")
        for used in re.findall(r"uses: (\S+)", text):
            assert used.startswith("./") or re.search(r"@[0-9a-f]{40}$", used), f"{file.name}: {used}"
        for image in re.findall(r"(?:prom|rhysd|zricethezav)/[\w-]+:\S+", text):
            assert "@sha256:" in image, f"{file.name}: {image}"


def test_images_are_published_only_after_every_check_on_main():
    jobs = _load("ci.yml")[0]["jobs"]
    assert set(jobs["passed"]["needs"]) == set(jobs) - {"passed", "publish"}
    assert jobs["publish"]["needs"] == ["passed"] and "refs/heads/main" in jobs["publish"]["if"]
    flow, on = _load("docker.yml")
    assert set(on) == {"workflow_call"}
    pushing = [s for s in flow["jobs"]["image"]["steps"] if "docker push" in s.get("run", "") or "login-action" in s.get("uses", "")]
    assert len(pushing) == 2
    for step in [*pushing, flow["jobs"]["manifest"]]:
        assert step["if"] == "inputs.publish && github.ref == 'refs/heads/main'"


def test_only_the_publishing_job_can_write_packages():
    """docker.yml sets no permissions, so a pull request build gets the read-only token of docker-check.yml."""
    docker, check, ci = (_load(f)[0] for f in ("docker.yml", "docker-check.yml", "ci.yml"))
    assert "permissions" not in docker and not any("permissions" in j for j in docker["jobs"].values())
    assert check["permissions"] == ci["permissions"] == {"contents": "read"}
    assert check["jobs"]["images"]["with"] == {"publish": False} and "permissions" not in check["jobs"]["images"]
    assert {n: j["permissions"] for n, j in ci["jobs"].items() if "permissions" in j} == {
        "publish": {"contents": "read", "packages": "write"}}


def test_every_test_group_exists():
    job = _load("ci.yml")[0]["jobs"]["test"]
    groups = job["strategy"]["matrix"]["group"]
    assert set(groups) == {*job["env"], "rest"}
    for files in job["env"].values():
        assert all((ROOT / f).is_file() for f in files.split())
