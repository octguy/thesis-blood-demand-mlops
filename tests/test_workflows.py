"""The CI/CD workflows keep the promises that nothing else would notice when broken."""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


def _load(name):
    flow = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    return flow, flow[True]  # YAML 1.1 reads the key `on` as true


def _script(job):
    return next(s["run"] for s in _load("ci.yml")[0]["jobs"][job]["steps"] if "run" in s)


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                    *args], check=True, capture_output=True)


def _image_needed(repo, event="pull_request", ref="refs/pull/1/merge"):
    out = repo.parent / "output"
    out.write_text("")
    r = subprocess.run(["bash", "-e", "-c", _script("changes")], cwd=repo, capture_output=True, text=True,
                       env={**os.environ, "GITHUB_EVENT_NAME": event, "GITHUB_REF": ref, "GITHUB_OUTPUT": str(out)})
    return r.returncode, out.read_text().strip()


@pytest.fixture
def pull_request(tmp_path):
    """A merge commit like the one GitHub checks out, for a change made by `edit(repo)`."""
    def make(edit):
        repo = tmp_path / "repo"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        for f in ("src/a.py", "docs/a.md", "README.md"):
            (repo / f).parent.mkdir(exist_ok=True)
            (repo / f).write_text(f"{f}\n" * 20)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "base")
        _git(repo, "checkout", "-qb", "topic")
        edit(repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "change")
        _git(repo, "checkout", "-q", "main")
        (repo / "src/on_main.py").write_text("merged by someone else\n")  # not a change of this pull request
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "main moved")
        _git(repo, "-c", "merge.directoryRenames=false", "merge", "-q", "--no-ff", "-m", "merge", "topic")
        return repo
    return make


def _write(name):
    def edit(repo):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("changed\n")
    return edit


def _copied():
    text = (ROOT / "docker/Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
    sources = [src for line in re.findall(r"^COPY (?!--from)(.+)$", text, re.M) for src in line.split()[:-1]]
    return [src if (ROOT / src).is_file() else f"{src}/new_file.py" for src in sources]


@pytest.mark.parametrize("name", [*_copied(), "docker/Dockerfile", "docker/grafana/entrypoint.sh", ".dockerignore",
                                  ".github/workflows/ci.yml", ".github/workflows/docker.yml"])
def test_a_changed_image_input_needs_the_image_check(pull_request, name):
    assert _image_needed(pull_request(_write(name))) == (0, "image=true")


@pytest.mark.parametrize("name", ["docs/b.md", "README.md", "tests/test_x.py", "notebooks/eda.ipynb", "report/src/a.tex"])
def test_an_unrelated_change_skips_the_image_check(pull_request, name):
    assert _image_needed(pull_request(_write(name))) == (0, "image=false")


@pytest.mark.parametrize("edit", [lambda repo: (repo / "src/a.py").unlink(), lambda repo: (repo / "src/a.py").rename(repo / "docs/a.py")])
def test_removing_or_moving_away_an_image_input_needs_the_image_check(pull_request, edit):
    assert _image_needed(pull_request(edit)) == (0, "image=true")


def test_a_manual_run_checks_the_images_and_main_leaves_them_to_the_publish_job(pull_request):
    repo = pull_request(_write("docs/b.md"))
    assert _image_needed(repo, "workflow_dispatch", "refs/heads/topic") == (0, "image=true")
    for event in ("push", "workflow_dispatch"):
        assert _image_needed(repo, event, "refs/heads/main") == (0, "image=false")


def test_a_comparison_that_cannot_be_made_is_an_error(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "only one")  # too shallow: no first parent
    code, output = _image_needed(repo)
    assert code != 0 and output == ""


def _gate(image="true", **results):
    needs = {job: {"result": "success", "outputs": {}} for job in _load("ci.yml")[0]["jobs"]["passed"]["needs"]}
    needs["changes"]["outputs"] = {"image": image} if image is not None else {}
    for job, result in results.items():
        needs[job]["result"] = result
    return subprocess.run(["bash", "-e", "-c", _script("passed")], capture_output=True, env={**os.environ, "RESULTS": json.dumps(needs)}).returncode == 0


@pytest.mark.parametrize("image, result, ok", [
    ("true", "success", True), ("true", "failure", False), ("true", "cancelled", False), ("true", "skipped", False),
    ("false", "skipped", True), ("false", "failure", False), ("false", "cancelled", False),
    (None, "skipped", False), ("", "skipped", False)])
def test_the_gate_accepts_a_skipped_image_check_only_when_nothing_changed(image, result, ok):
    assert _gate(image, images=result) is ok


@pytest.mark.parametrize("job", ["privacy", "secrets", "lint", "test", "changes"])
@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_the_gate_needs_every_other_job(job, result):
    assert not _gate("false", images="skipped", **{job: result})
    assert not _gate("true", **{job: result})


def test_third_party_code_is_pinned():
    for file in WORKFLOWS.glob("*.yml"):
        text = file.read_text(encoding="utf-8")
        for used in re.findall(r"uses: (\S+)", text):
            assert used.startswith("./") or re.search(r"@[0-9a-f]{40}$", used), f"{file.name}: {used}"
        for image in re.findall(r"(?:prom|rhysd|zricethezav)/[\w-]+:\S+", text):
            assert "@sha256:" in image, f"{file.name}: {image}"


def test_images_are_published_only_after_every_check_on_main():
    jobs = _load("ci.yml")[0]["jobs"]
    assert jobs["passed"]["if"] == "always()"  # a skipped required check counts as passed on GitHub
    assert set(jobs["passed"]["needs"]) == set(jobs) - {"passed", "publish"}
    # `images` is skipped on main, and GitHub skips whatever depends on a skipped job, even indirectly.
    assert set(jobs["publish"]["needs"]) == set(jobs["passed"]["needs"]) - {"changes", "images"}
    assert not any("if" in jobs[j] for j in jobs["publish"]["needs"])
    assert jobs["publish"]["if"] == "github.event_name != 'pull_request' && github.ref == 'refs/heads/main'"
    flow, on = _load("docker.yml")
    assert set(on) == {"workflow_call"}
    pushing = [s for s in flow["jobs"]["image"]["steps"] if "docker push" in s.get("run", "") or "login-action" in s.get("uses", "")]
    assert len(pushing) == 2
    for step in [*pushing, flow["jobs"]["manifest"]]:
        assert step["if"] == "inputs.publish && github.ref == 'refs/heads/main'"


def test_only_the_publishing_job_can_write_packages():
    """docker.yml sets no permissions, so it gets exactly the token of the job that calls it."""
    docker, check, ci = (_load(f)[0] for f in ("docker.yml", "docker-check.yml", "ci.yml"))
    assert "permissions" not in docker and not any("permissions" in j for j in docker["jobs"].values())
    assert check["permissions"] == ci["permissions"] == {"contents": "read"}
    assert "permissions" not in check["jobs"]["images"]
    assert {n: j["permissions"] for n, j in ci["jobs"].items() if "permissions" in j} == {
        "images": {"contents": "read"}, "publish": {"contents": "read", "packages": "write"}}
    assert [j["with"]["publish"] for j in (check["jobs"]["images"], ci["jobs"]["images"], ci["jobs"]["publish"])] == [False, False, True]


def test_a_pull_request_builds_the_images_once():
    started = [f.name for f in WORKFLOWS.glob("*.yml") if "pull_request" in _load(f.name)[1]]
    assert started == ["ci.yml"]


def test_every_test_group_exists():
    job = _load("ci.yml")[0]["jobs"]["test"]
    groups = job["strategy"]["matrix"]["group"]
    assert set(groups) == {*job["env"], "rest"}
    for files in job["env"].values():
        assert all((ROOT / f).is_file() for f in files.split())
