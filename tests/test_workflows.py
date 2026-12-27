"""The CI/CD workflows keep the promises that nothing else would notice when broken."""

import json
import os
import re
import subprocess
import sys
import zipfile
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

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


def _sha(repo, rev):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", rev], capture_output=True, text=True).stdout.strip()


def _changes(repo, event="pull_request", ref="refs/pull/1/merge", base="main", head=None, base_sha=None, green=""):
    """Runs the real script of the job `changes`. `green`: what GitHub answers for the last green run of main; None: no answer."""
    out = repo.parent / "output"
    out.write_text("")
    _fake(repo.parent / "bin", "gh", "exit 1" if green is None else f"echo '{green}'")
    r = subprocess.run(["bash", "-e", "-c", _script("changes")], cwd=repo, capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{repo.parent / 'bin'}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r",
                            "GITHUB_EVENT_NAME": event, "GITHUB_REF": ref, "GITHUB_OUTPUT": str(out),
                            "BASE_REF": base, "HEAD_SHA": head or _sha(repo, "HEAD^2"),
                            "BASE_SHA": _sha(repo, f"refs/remotes/origin/{base}") if base_sha is None else base_sha})
    return r.returncode, dict(line.split("=") for line in out.read_text().split())


def _image_needed(*args, **kwargs):
    code, output = _changes(*args, **kwargs)
    return code, f"image={output['image']}" if output else ""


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
        _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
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


@pytest.mark.parametrize("name, code", [
    ("docs/b.md", "false"), ("docs/figures/a.png", "false"), ("README.md", "false"), ("report/src/a.tex", "false"), ("infra/ecs/CD.md", "false"),
    ("docs/ci-cd.md", "true"), ("docs/giao-thuc-nguong.md", "true"),  # read by a test, or by a study script
    ("infra/ecs/pages.tf", "true"), ("infra/ecs/task/a.md", "true"), ("tests/test_x.py", "true"), ("src/b.md", "true"),
    (".github/workflows/ci.yml", "true"), ("requirements.txt", "true"), ("demo", "true"), ("a-new-kind-of-file", "true")])
def test_only_a_change_of_documents_skips_the_tests(pull_request, name, code):
    repo = pull_request(_write(name))
    assert _changes(repo)[1]["code"] == code
    assert _changes(repo, "push", MAIN, green=_sha(repo, "HEAD^1"))[1] == {"code": code, "image": "false"}
    assert _changes(repo, "workflow_dispatch", MAIN)[1] == {"code": "true", "image": "true"}


def test_a_document_next_to_code_or_code_moved_into_docs_runs_the_tests(pull_request):
    def edit(repo):
        _write("docs/b.md")(repo)
        (repo / "src/a.py").rename(repo / "docs/a.py")
    assert _changes(pull_request(edit))[1]["code"] == "true"


def test_a_document_merged_after_code_that_never_got_green_still_tests_and_releases_that_code(pull_request):
    """The run of the code was cancelled by the merge of the document, or failed: GitHub names an older green commit."""
    repo = pull_request(_write("docs/b.md"))  # HEAD^1 changed src/, HEAD^1^1 is the commit before
    assert _changes(repo, "push", MAIN, green=_sha(repo, "HEAD^1"))[1]["code"] == "false"
    assert _changes(repo, "push", MAIN, green=_sha(repo, "HEAD^1^1"))[1]["code"] == "true"


def test_without_a_green_run_to_compare_with_everything_runs(pull_request):
    repo = pull_request(_write("docs/b.md"))
    _git(repo, "checkout", "-q", "--orphan", "elsewhere")
    _git(repo, "commit", "-qm", "not in the history of main")
    foreign = _sha(repo, "HEAD")
    _git(repo, "checkout", "-q", "main")
    for green in (None, "", "0" * 40, foreign):
        assert _changes(repo, "push", MAIN, green=green) == (0, {"code": "true", "image": "false"})
    script = _script("changes")
    assert "branch=main&event=push&status=success&per_page=1" in script  # a green pull request or manual run releases nothing


NO_IMAGES = {"app-image": "skipped"}  # no image input changed
MAIN, TOPIC = "refs/heads/main", "refs/heads/topic"


def _publishes(event, ref, publish=True):
    """Evaluates the real `if` conditions: the publish job of ci.yml, then everything in docker.yml that leads to a push."""
    context = {"github": SimpleNamespace(event_name=event, ref=ref), "inputs": SimpleNamespace(publish=publish)}
    docker = _load("docker.yml")[0]["jobs"]
    caller, *inner = (bool(eval(job["if"].replace("&&", "and"), {}, context))
                      for job in (_load("ci.yml")[0]["jobs"]["publish-app"], docker["push"], docker["release"]))
    assert len(set(inner)) == 1
    return caller, inner[0]


@pytest.mark.parametrize("event, ref, image_check, publishes", [
    ("push", MAIN, "image=false", True),  # the publish job builds, tests and scans them
    ("workflow_dispatch", MAIN, "image=true", False),
    ("workflow_dispatch", TOPIC, "image=true", False),
    ("pull_request", "refs/pull/1/merge", "image=false", False),  # documentation only
])
def test_only_a_push_to_main_publishes_and_a_manual_run_checks_the_images(pull_request, event, ref, image_check, publishes):
    assert _image_needed(pull_request(_write("docs/b.md")), event, ref) == (0, image_check)
    assert _publishes(event, ref) == (publishes, publishes)


@pytest.mark.parametrize("event, ref, publish", [("schedule", MAIN, True), ("push", TOPIC, True), ("push", MAIN, False)])
def test_docker_yml_refuses_to_push_even_when_a_caller_asks_wrongly(event, ref, publish):
    assert _publishes(event, ref, publish)[1] is False


def test_a_manual_run_cannot_replace_or_cancel_a_waiting_release():
    flow, on = _load("ci.yml")
    assert on["push"] == {"branches": ["main"]}
    assert flow["concurrency"] == {"group": "ci-${{ github.event_name }}-${{ github.ref }}",
                                   "cancel-in-progress": True}
    # A newer commit may cut off the release of an older one, because the tag `main` moves last.
    assert "Move the tag main" in _load("docker.yml")[0]["jobs"]["release"]["steps"][-1]["name"]


@pytest.fixture
def stacked(tmp_path):
    """A documentation change on top of branch `stacked`, which itself changes src/. `merge(base)` checks out what GitHub would."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    for branch, name in (("main", "README.md"), ("stacked", "src/a.py"), ("topic", "docs/a.md")):
        if branch != "main":
            _git(repo, "checkout", "-qb", branch)
        _write(name)(repo)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", branch)
    for branch in ("main", "stacked"):
        _git(repo, "update-ref", f"refs/remotes/origin/{branch}", branch)

    def merge(base):
        _git(repo, "checkout", "-q", "--detach", base)
        _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "topic")
        return repo
    return merge


def test_the_same_commit_gets_another_answer_for_another_target(stacked):
    assert _image_needed(stacked("stacked"), base="stacked") == (0, "image=false")
    assert _image_needed(stacked("main"), base="main") == (0, "image=true")


def _advance(repo, branch, name):
    """One more commit on a branch and on its remote copy; the checked-out merge stays. Returns the new tip."""
    merge = _sha(repo, "HEAD")
    _git(repo, "checkout", "-q", branch)
    _write(name)(repo)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", name)
    _git(repo, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")
    tip = _sha(repo, "HEAD")
    _git(repo, "checkout", "-q", "--detach", merge)
    return tip


def test_the_merge_with_an_old_target_ahead_of_the_new_one_fails(stacked):
    code, output = _image_needed(stacked("stacked"), base="main")
    assert code != 0 and output == ""


def test_the_merge_with_an_old_target_behind_the_new_one_fails(stacked):
    """main is an ancestor of `stacked`: the old merge has nothing foreign in it, but it misses commits of the new target."""
    repo = stacked("main")
    assert subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", "HEAD^1", "refs/remotes/origin/stacked"]).returncode == 0
    code, output = _image_needed(repo, base="stacked")
    assert code != 0 and output == ""


def test_the_merge_with_an_old_target_at_the_same_commit_is_the_right_merge(stacked):
    repo = stacked("main")
    _git(repo, "update-ref", "refs/remotes/origin/release", "main")
    assert _image_needed(repo, base="release") == (0, "image=true")


def test_a_target_that_advances_after_the_event_does_not_fail_the_run(stacked):
    repo = stacked("main")
    event = _sha(repo, "main")
    _advance(repo, "main", "docs/later.md")
    assert _image_needed(repo, base="main", base_sha=event) == (0, "image=true")


def test_a_merge_newer_than_the_event_is_accepted_between_event_and_tip(stacked):
    repo = stacked("main")
    event = _sha(repo, "main")
    _advance(repo, "main", "docs/one.md")
    stacked("main")
    _advance(repo, "main", "docs/two.md")
    assert event != _sha(repo, "HEAD^1") != _sha(repo, "main")
    assert _image_needed(repo, base="main", base_sha=event) == (0, "image=true")


def test_a_rewritten_target_fails(stacked):
    repo = stacked("main")
    event = _sha(repo, "main")
    _git(repo, "checkout", "-q", "--orphan", "rewritten")
    _git(repo, "commit", "-qm", "rewritten")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    stacked("main")
    code, output = _image_needed(repo, base="main", base_sha=event)
    assert code != 0 and output == ""


@pytest.mark.parametrize("base_sha", ["", "0" * 40])
def test_an_event_target_that_is_missing_or_unknown_fails(stacked, base_sha):
    code, output = _image_needed(stacked("main"), base="main", base_sha=base_sha)
    assert code != 0 and output == ""


def test_a_run_that_got_the_merge_of_an_older_commit_fails(stacked):
    repo = stacked("main")
    code, output = _image_needed(repo, base="main", head=_sha(repo, "HEAD^1"))
    assert code != 0 and output == ""


def test_an_unknown_target_branch_is_an_error(stacked):
    repo = stacked("main")
    code, output = _image_needed(repo, base="deleted", base_sha=_sha(repo, "main"))
    assert code != 0 and output == ""


REQUIRED = "merge checks passed for main"  # what docs/ci-cd.md tells to require


def _reported_name(event, base=""):
    """The real `name` expression of the gate job, evaluated for an event."""
    expression = re.fullmatch(r"\$\{\{ (.+) \}\}", _load("ci.yml")[0]["jobs"]["passed"]["name"])[1]
    return eval(expression.replace("&&", "and").replace("||", "or"), {"format": lambda text, *a: text.format(*a)},
                {"github": SimpleNamespace(event_name=event, base_ref=base)})


class _Commit:
    """The checks of one head commit, under GitHub's documented rules: only the newest run of a workflow counts, whatever
    started it, and `skipped` counts as success. This is a model; docs/ci-cd.md lists what must be seen on GitHub itself."""

    def __init__(self):
        self.checks = {}

    def run(self, event, base="", image="true", action="synchronize", **results):
        if event == "pull_request" and action not in _load("ci.yml")[1]["pull_request"]["types"]:
            return
        assert _load("ci.yml")[0]["jobs"]["passed"]["if"] == "always()"
        self.checks = {_reported_name(event, base): "success" if _gate(image, **results) else "failure"}

    @property
    def may_merge(self):
        return self.checks.get(REQUIRED) in ("success", "skipped", "neutral")


def test_a_result_for_the_old_target_does_not_count_after_a_change_of_target():
    commit = _Commit()
    commit.run("pull_request", "stacked", "false", **NO_IMAGES)
    assert commit.checks == {"merge checks passed for stacked": "success"} and not commit.may_merge
    commit.run("pull_request", "main", "true", action="synchronize", **{"app-image": "failure"})
    assert not commit.may_merge
    commit.run("pull_request", "main", "true", action="synchronize")
    assert commit.may_merge


def test_a_manual_or_push_run_never_reports_the_required_name():
    for event in ("workflow_dispatch", "push"):
        commit = _Commit()
        commit.run(event, image="true")
        assert "success" in commit.checks.values() and not commit.may_merge
        failed = _Commit()
        failed.run("pull_request", "main", **{"app-image": "failure"})
        failed.run(event)
        assert not failed.may_merge
        passed = _Commit()
        passed.run("pull_request", "main")
        assert passed.may_merge
        passed.run(event)  # hides the pull request run: blocks until that is started again, and never allows
        assert not passed.may_merge
    assert "A manual run on the commit of an open pull request" in (ROOT / "docs/ci-cd.md").read_text(encoding="utf-8")


def test_a_title_edit_starts_nothing_and_skipped_jobs_cannot_turn_a_failure_into_a_pass():
    commit = _Commit()
    commit.run("pull_request", "main", test="failure")
    commit.run("pull_request", "main", action="edited")
    assert not commit.may_merge  # the failure stays
    commit.run("pull_request", "main", action="synchronize", **{j: "skipped" for j in ("privacy", "secrets", "lint", "test", "changes", *NO_IMAGES)})
    assert not commit.may_merge
    # No job may look at why the run started: skipping work for some reason is what would make a false pass possible.
    text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert "github.event.action" not in text and "github.event.changes" not in text


def test_only_a_new_pull_request_and_a_new_commit_start_a_run():
    assert set(_load("ci.yml")[1]["pull_request"]) == {"types"}  # a branch or path filter would leave the check pending
    assert set(_load("ci.yml")[1]["pull_request"]["types"]) == {"opened", "synchronize", "reopened"}  # not a new title, a merge or a close


def test_no_other_job_can_report_the_required_name():
    names = [job.get("name", key) for f in WORKFLOWS.glob("*.yml") for key, job in _load(f.name)[0]["jobs"].items()]
    assert sum("merge checks passed" in n for n in names) == 1
    assert _reported_name("pull_request", "main") == REQUIRED
    assert f"`{REQUIRED}`" in (ROOT / "docs/ci-cd.md").read_text(encoding="utf-8")


def test_a_comparison_that_cannot_be_made_is_an_error(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "only one")  # too shallow: no first parent
    code, output = _image_needed(repo)
    assert code != 0 and output == ""


def _gate(image="true", code="true", **results):
    needs = {job: {"result": "success", "outputs": {}} for job in _load("ci.yml")[0]["jobs"]["passed"]["needs"]}
    needs["changes"]["outputs"] = {k: v for k, v in (("image", image), ("code", code)) if v is not None}
    for job, result in results.items():
        needs[job]["result"] = result
    return subprocess.run(["bash", "-e", "-c", _script("passed")], capture_output=True, env={**os.environ, "RESULTS": json.dumps(needs)}).returncode == 0


@pytest.mark.parametrize("image, result, ok", [
    ("true", "success", True), ("true", "failure", False), ("true", "cancelled", False), ("true", "skipped", False),
    ("false", "skipped", True), ("false", "failure", False), ("false", "cancelled", False),
    (None, "skipped", False), ("", "skipped", False)])
def test_the_gate_accepts_a_skipped_image_check_only_when_nothing_changed(image, result, ok):
    assert _gate(image, **{"app-image": result}) is ok


@pytest.mark.parametrize("code, result, ok", [
    ("true", "success", True), ("true", "failure", False), ("true", "cancelled", False), ("true", "skipped", False),
    ("false", "skipped", True), ("false", "failure", False), ("false", "cancelled", False),
    (None, "skipped", False), ("", "skipped", False), (None, "success", False)])
def test_the_gate_accepts_skipped_tests_only_when_documents_alone_changed(code, result, ok):
    assert _gate("false", code, test=result, **NO_IMAGES) is ok


def test_grafana_takes_no_part_in_ci_and_is_still_checked_every_week():
    jobs = _load("ci.yml")[0]["jobs"]
    assert [j["with"]["image"] for j in jobs.values() if "docker.yml" in j.get("uses", "")] == ["app", "app"]
    weekly = _load("docker-check.yml")[0]["jobs"]
    assert {n: j["with"] for n, j in weekly.items()} == {"app": {"image": "app"}, "grafana": {"image": "grafana"}}
    assert not any("continue-on-error" in j for j in (*jobs.values(), *weekly.values()))


def test_no_caller_can_switch_off_the_scan_or_the_smoke_test_of_grafana():
    """Whoever releases Grafana again gets the same gate: the only choices are the image and whether to publish it."""
    assert set(_load("docker.yml")[1]["workflow_call"]["inputs"]) == {"image", "publish"}
    assert _step("image", "Smoke test Grafana")["if"] == "inputs.image == 'grafana'"
    assert "inputs" not in _step("image", "trivy-action")["if"]
    assert _load("docker.yml")[0]["jobs"]["push"]["needs"] == ["image"] and _load("docker.yml")[0]["jobs"]["release"]["needs"] == ["push"]


@pytest.mark.parametrize("job", ["privacy", "secrets", "lint", "test", "changes"])
@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_the_gate_needs_every_other_job(job, result):
    assert not _gate("false", **NO_IMAGES, **{job: result})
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
    assert set(jobs["passed"]["needs"]) == set(jobs) - {"passed", "publish-app", "deploy-app"}
    # The image jobs are skipped on main, and GitHub skips whatever depends on a skipped job, even indirectly.
    assert set(jobs["publish-app"]["needs"]) == set(jobs["passed"]["needs"]) - {"changes", *NO_IMAGES}
    # Only the tests may be skipped, for documents, and then nothing is published: no status function overrides that.
    assert {j: jobs[j]["if"] for j in jobs["publish-app"]["needs"] if "if" in jobs[j]} == {"test": "needs.changes.outputs.code == 'true'"}
    assert "changes" in jobs["test"]["needs"] and not any(f in jobs["publish-app"]["if"] for f in ("always()", "cancelled()", "failure()"))
    assert set(_load("docker.yml")[1]) == {"workflow_call"}


def _step(job, part):
    return next(s for s in _load("docker.yml")[0]["jobs"][job]["steps"] if part in s.get("name", "") + s.get("uses", ""))


def test_a_fixable_vulnerability_in_either_image_stops_the_release():
    scan = _step("image", "trivy-action")
    assert {k: v for k, v in scan["with"].items() if k != "version"} == {
        "image-ref": "${{ env.IMAGE }}", "severity": "CRITICAL,HIGH", "ignore-unfixed": True, "exit-code": "1"}
    assert scan["env"] == {"TRIVY_EXIT_ON_EOL": "1"}
    assert not list(ROOT.glob(".trivyignore*")) and not (ROOT / "trivy.yaml").exists()  # Trivy reads these by itself


def test_a_failed_smoke_test_does_not_hide_the_scan_and_still_fails_the_build():
    steps = _load("docker.yml")[0]["jobs"]["image"]["steps"]
    assert not any("continue-on-error" in s for s in steps)
    assert _step("image", "trivy-action")["if"] == "${{ !cancelled() && steps.build.outcome == 'success' }}"
    # Without a status function a condition holds only if every earlier step succeeded: so it is for what is handed over.
    kept = [s for s in steps if "docker save" in s.get("run", "") or "upload-artifact" in s.get("uses", "")]
    assert len(kept) == 2 and kept == steps[-2:]
    assert not any(f in s["if"] for s in kept for f in ("always()", "cancelled()", "failure()"))


def _fake(folder, name, body):
    folder.mkdir(exist_ok=True)
    (folder / name).write_text("#!/bin/bash\n" + body)
    (folder / name).chmod(0o755)


@pytest.mark.parametrize("trivy, ok", [
    ("""echo '{"Metadata":{"OS":{"Family":"alpine","Name":"3.24.4"}}}' > report.json""", True),
    ("""echo '{"Metadata":{"OS":{"Family":"alpine","Name":"3.99.0"}}}' > report.json; echo 'WARN This OS version is not on the EOL list' >&2""", False),
    ("""echo '{"Metadata":{}}' > report.json""", False),  # no OS found, so its packages were not checked
    ("echo boom >&2; exit 1", False)])
def test_an_os_that_the_scanner_does_not_know_fails(tmp_path, trivy, ok):
    _fake(tmp_path / "bin", "trivy", trivy)
    r = subprocess.run(["bash", "-e", "-c", _step("image", "must know this OS")["run"]], cwd=tmp_path, capture_output=True,
                       env={**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "GITHUB_WORKSPACE": str(tmp_path), "IMAGE": "x"})
    assert (r.returncode == 0) is ok


@pytest.mark.parametrize("found, ok", [("arm64", True), ("amd64", False), ("", False)])
@pytest.mark.parametrize("image, suffix", [("app", ""), ("grafana", "-grafana")])
def test_only_the_checked_image_is_pushed(tmp_path, image, suffix, found, ok):
    _fake(tmp_path / "bin", "docker", f"""case "$*" in load) cat > /dev/null;; *inspect*) echo "{found}"; [ -n "{found}" ];; *) echo "$@" >> pushed;; esac""")
    _fake(tmp_path / "bin", "zstd", 'cat "$2"')
    (tmp_path / "image.tar.zst").write_text("image")
    r = subprocess.run(["bash", "-e", "-c", _step("push", "Push the checked image")["run"]], cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "Owner/Repo", "GITHUB_SHA": "abc", "IMAGE_KIND": image, "ARCH": "arm64"})
    name = f"ghcr.io/owner/repo{suffix}:abc-arm64"
    assert (r.returncode == 0) is ok
    assert (tmp_path / "pushed").exists() is ok and (not ok or (tmp_path / "pushed").read_text() == f"push {name}\n")


@pytest.mark.parametrize("image, suffix, variable", [("app", "", "BLOODCAST_IMAGE"), ("grafana", "-grafana", "BLOODCAST_GRAFANA_IMAGE")])
@pytest.mark.parametrize("platforms", ["amd64 arm64", "amd64"])
def test_a_release_joins_only_its_own_image_and_not_yet_main(tmp_path, image, suffix, variable, platforms):
    index = json.dumps({"digest": "sha256:1", "manifests": [{"platform": {"os": "linux", "architecture": a}} for a in platforms.split()]})
    _fake(tmp_path / "bin", "docker", f"""case "$*" in *inspect*) echo '{index}';; *) echo "$@" >> pushed;; esac""")
    r = subprocess.run(["bash", "-e", "-c", _step("release", "Join both images")["run"]], cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "Owner/Repo", "GITHUB_SHA": "abc",
                            "IMAGE_KIND": image, "GITHUB_OUTPUT": str(tmp_path / "output")})
    img = f"ghcr.io/owner/repo{suffix}"
    assert (tmp_path / "pushed").read_text() == f"buildx imagetools create -t {img}:abc {img}:abc-amd64 {img}:abc-arm64\n"
    if platforms == "amd64":
        assert r.returncode == 1 and not (tmp_path / "output").exists() and not (tmp_path / "release.env").exists()
        return
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "output").read_text() == f"img={img}\n"
    assert (tmp_path / "release.env").read_text() == f"# Commit abc, {image} only\n{variable}={img}@sha256:1\n"


@pytest.mark.parametrize("name, ok", [("app", True), ("grafana", True), ("grafna", False), ("", False), ("App", False)])
def test_an_unknown_image_stops_before_anything_is_built(tmp_path, name, ok):
    first = _load("docker.yml")[0]["jobs"]["image"]["steps"][0]
    assert first["env"] == {"IMAGE_KIND": "${{ inputs.image }}"} and "if" not in first
    r = subprocess.run(["bash", "-e", "-c", first["run"]], capture_output=True, text=True, env={**os.environ, "IMAGE_KIND": name})
    assert (r.returncode == 0) is ok and ("::error::" in r.stdout) is not ok


def test_main_moves_last_and_only_after_release_env_is_saved(tmp_path):
    steps = _load("docker.yml")[0]["jobs"]["release"]["steps"]
    join, save, move = steps[-3:]
    assert join["id"] == "join" and save["with"]["path"] == "release.env" and save["with"]["if-no-files-found"] == "error"
    assert not any("if" in s or "continue-on-error" in s for s in steps)  # each step needs every earlier one
    assert [":main" in s.get("run", "") for s in steps] == [False] * (len(steps) - 1) + [True]
    assert move["env"] == {"IMAGE_KIND": "${{ inputs.image }}", "IMG": "${{ steps.join.outputs.img }}"}
    (tmp_path / "release.env").write_text("X=1\n")
    for code in (0, 1):
        _fake(tmp_path / "bin", "docker", f'echo "$@" >> pushed; exit {code}')
        (tmp_path / "summary").unlink(missing_ok=True)
        r = subprocess.run(["bash", "-e", "-c", move["run"]], cwd=tmp_path, capture_output=True, text=True, env={
            **os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "GITHUB_SHA": "abc", "IMAGE_KIND": "app", "IMG": "ghcr.io/o/r",
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")})
        assert r.returncode == code and (tmp_path / "summary").exists() is (code == 0)  # no "Published" after a failure
    assert set((tmp_path / "pushed").read_text().splitlines()) == {"buildx imagetools create -t ghcr.io/o/r:main ghcr.io/o/r:abc"}


def test_only_the_jobs_after_all_builds_touch_the_registry():
    jobs = _load("docker.yml")[0]["jobs"]
    assert set(jobs) == {"image", "push", "release"} and jobs["push"]["needs"] == ["image"] and jobs["release"]["needs"] == ["push"]
    text = json.dumps(jobs["image"])
    assert "docker push" not in text and "login-action" not in text and "imagetools" not in text and "push" not in _step("image", "build-push-action")["with"]


def test_no_job_runs_on_a_server_of_ours():
    """The repository is public: a pull request can change a workflow, so whatever a runner can do, a stranger could do."""
    for file in WORKFLOWS.glob("*.yml"):
        assert "self-hosted" not in file.read_text(encoding="utf-8")
        for name, job in _load(file.name)[0]["jobs"].items():
            if name in ("image", "push"):
                assert job["runs-on"] == "${{ matrix.runner }}"
                assert job["strategy"]["matrix"] == {"include": [{"arch": "amd64", "runner": "ubuntu-24.04"}, {"arch": "arm64", "runner": "ubuntu-24.04-arm"}]}
            elif "uses" not in job:
                assert job["runs-on"] == "ubuntu-24.04", f"{file.name}: {name}"


def test_a_stranger_cannot_start_a_run_with_the_rights_of_this_repository():
    for file in WORKFLOWS.glob("*.yml"):
        on = _load(file.name)[1]
        assert not {"pull_request_target", "workflow_run", "issue_comment", "issues"} & set(on), file.name


def test_only_the_publishing_job_can_write_packages():
    """The builds in docker.yml are read-only; its release job gets exactly the token of the job that calls it."""
    docker, check, ci = (_load(f)[0] for f in ("docker.yml", "docker-check.yml", "ci.yml"))
    assert "permissions" not in docker and not any("permissions" in docker["jobs"][j] for j in ("push", "release"))
    assert docker["jobs"]["image"]["permissions"] == {"contents": "read"}
    assert check["permissions"] == ci["permissions"] == {"contents": "read"}
    assert not any("permissions" in j for j in check["jobs"].values())
    assert {n: j["permissions"] for n, j in ci["jobs"].items() if "permissions" in j} == {
        **dict.fromkeys(NO_IMAGES, {"contents": "read"}),
        "changes": {"actions": "read", "contents": "read"},
        "publish-app": {"contents": "read", "packages": "write"}, "deploy-app": {"actions": "write"}}
    assert [n for f in (check, ci) for n, j in f["jobs"].items() if j.get("with", {}).get("publish")] == ["publish-app"]
    assert _load("docker.yml")[1]["workflow_call"]["inputs"]["publish"]["default"] is False


def test_only_a_release_on_main_starts_a_deployment_that_nothing_cuts_off():
    start = _load("ci.yml")[0]["jobs"]["deploy-app"]
    assert start["needs"] == ["publish-app"] and start["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main' && vars.AWS_DEPLOY_ENABLED == 'true'"
    assert [s["run"] for s in start["steps"]] == ['gh workflow run deploy-aws.yml --repo "$GITHUB_REPOSITORY" --ref main -f commit="$GITHUB_SHA" -f only_if_changed=true']
    flow, on = _load("deploy-aws.yml")
    assert set(on) == {"workflow_dispatch"} and flow["concurrency"] == {"group": "deploy-aws", "cancel-in-progress": False} and flow["permissions"] == {}
    first, *later = flow["jobs"].values()
    assert first["if"] == "github.ref == 'refs/heads/main' && vars.AWS_DEPLOY_ENABLED == 'true'" and all("check" in j["needs"] for j in later)
    needed = {"contents": "read", "id-token": "write"}
    assert {n: j["permissions"] for n, j in flow["jobs"].items()} == {
        "check": {**needed, "actions": "read"}, "copy": {**needed, "packages": "read"}, "pages": needed, "night": needed, "verify": needed}
    for job in flow["jobs"].values():
        aws = next(s["with"] for s in job["steps"] if "configure-aws-credentials" in s.get("uses", ""))
        assert aws["mask-aws-account-id"] is True and "aws-access-key-id" not in aws and job["timeout-minutes"] * 60 < aws["role-duration-seconds"]
        # What a person types reaches the shell only as a variable, never as text of the script.
        assert not any("${{" in s.get("run", "") for s in job["steps"])
    assert not any("id-token" in (j.get("permissions") or {}) for f in WORKFLOWS.glob("*.yml") if f.name != "deploy-aws.yml" for j in _load(f.name)[0]["jobs"].values())


def test_a_pull_request_builds_the_images_once():
    started = [f.name for f in WORKFLOWS.glob("*.yml") if "pull_request" in _load(f.name)[1]]
    assert started == ["ci.yml"]


def _run_tests(tmp_path, python, part=1, files="abcdefghijkl", first=("b", "h", "e", "k", "l"), **env):
    """Runs the real test step of one part with a stand-in for pytest. Returns the process and the files in the order they were started."""
    (tmp_path / "tests").mkdir(exist_ok=True)
    for f in files:
        (tmp_path / f"tests/test_{f}.py").write_text("")
    home = tmp_path / f"part{part}"
    home.mkdir()
    _fake(home / "bin", "python", f'for f; do :; done; echo "$f" >> "{home}/started"\n{python}')
    run = next(s["run"] for s in _load("ci.yml")[0]["jobs"]["test"]["steps"] if "pytest" in s.get("run", ""))
    lists = {f"FIRST_{n}": " ".join(f"tests/test_{f}.py" for f in names) for n, names in enumerate(first, 1)}
    r = subprocess.run(["bash", "-e", "-c", run], cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{home / 'bin'}:{os.environ['PATH']}", "RUNNER_TEMP": str(home), "PART": str(part), **lists, "AT_ONCE": "1", **env})
    return r, [Path(f).stem.removeprefix("test_") for f in (home / "started").read_text().split()] if (home / "started").exists() else []


def test_the_parts_run_every_test_file_once_and_the_slow_ones_first(tmp_path):
    job = _load("ci.yml")[0]["jobs"]["test"]
    parts = job["strategy"]["matrix"]["part"]
    assert parts == [1, 2, 3, 4, 5]  # the step counts to 5 and knows five lists
    ran = []
    for part in parts:
        r, started = _run_tests(tmp_path, "echo 3 passed", part)
        assert r.returncode == 0, r.stdout + r.stderr
        assert started[0] == "bhekl"[part - 1] and len(started) in (2, 3)
        ran += started
    assert sorted(ran) == list("abcdefghijkl")


def test_the_parts_agree_on_machines_that_sort_names_differently(tmp_path):
    """Each part counts the files by itself. In the order of another language two files ran on no machine, and nothing said so."""
    files = ["b", "h", "e", "k", "l", *(name for n in ("review", "operations", "study") for name in (n, f"{n}_loop", f"{n}_page"))]
    ran = [f for part, language in ((1, "en_US.UTF-8"), (2, "en_US.UTF-8"), (3, "C.UTF-8"), (4, "C.UTF-8"), (5, "en_US.UTF-8"))
           for f in _run_tests(tmp_path, "echo 3 passed", part, files, LC_ALL=language)[1]]
    assert sorted(ran) == sorted(files)


def test_the_part_with_the_tools_has_every_file_that_needs_them():
    """A skipped infrastructure test fails on CI (tests/conftest.py), so in another part these files would fail."""
    job = _load("ci.yml")[0]["jobs"]["test"]
    lists = [job["env"][f"FIRST_{n}"].split() for n in (1, 2, 3, 4, 5)]
    listed = [f for names in lists for f in names]
    assert len(set(listed)) == len(listed) and all((ROOT / f).is_file() for f in listed)
    here = {f"tests/{p.name}" for p in (ROOT / "tests").glob("test_*.py") if p.name.startswith(("test_aws_", "test_postgres_"))}
    assert here <= set(lists[0]) and len(here) == 4
    assert all(s.get("if", "").endswith("matrix.part == 1") for s in job["steps"] if "docker" in s.get("run", "") or "terraform_" in s.get("run", "") or "smoke_aws" in s.get("run", ""))


@pytest.mark.parametrize("code", [1, 2, 5])  # failed, stopped, no test found
def test_one_failing_test_file_fails_the_job_after_all_have_run(tmp_path, code):
    r, started = _run_tests(tmp_path, f'echo "why it failed"; [[ "$f" != tests/test_b.py ]] || exit {code}')
    assert r.returncode == 1 and started == ["b", "g"] and "::error::Failed: tests/test_b.py" in r.stdout and "why it failed" in r.stdout


def test_a_listed_file_that_was_renamed_is_noticed(tmp_path):
    for part in (1, 3):  # by every part, not only by the one that should run it
        r, started = _run_tests(tmp_path, "echo 3 passed", part, first=("b", "h", "gone", "k", "l"))
        assert r.returncode != 0 and not started


def test_throwaway_services_are_closed_to_the_internet_and_always_removed():
    """The runner is a server of ours with a public address, and it keeps what a job leaves behind."""
    steps = _load("ci.yml")[0]["jobs"]["test"]["steps"]
    names = [s.get("name", "") for s in steps]
    start, last = steps[names.index("Start PostgreSQL")], steps[-1]
    assert names.index("Start PostgreSQL") < next(i for i, s in enumerate(steps) if "pytest" in s.get("run", ""))
    assert last["if"] == "always() && matrix.part == 1" and "docker rm -f -v" in last["run"] and "docker network rm" in last["run"]
    smoke = (ROOT / "tools/smoke_aws_pages.py").read_text(encoding="utf-8")
    assert '"host"' not in smoke and "--network host" not in start["run"]
    published = re.findall(r'(?:-p |"-p", ")([^ "]+)', start["run"] + smoke)
    assert len(published) == 4 and all(p.startswith("127.0.0.1::") for p in published), published


@pytest.mark.parametrize("on_ci", [True, False])
def test_infrastructure_tests_cannot_be_skipped_on_ci(tmp_path, on_ci):
    """Without the tools: skipped on a laptop, red on GitHub Actions."""
    env = {**os.environ, "PATH": str(tmp_path), "GITHUB_ACTIONS": "true" if on_ci else "", "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_aws_ecs.py", "-k", "boot_script"],
                       cwd=ROOT, env=env, capture_output=True, text=True)
    assert (r.returncode == 1) is on_ci, r.stdout
    assert ("skipped on CI" in r.stdout) is on_ci and (" skipped" in r.stdout.splitlines()[-1]) is not on_ci, r.stdout


def test_terraform_is_there_for_every_infrastructure_test():
    job = _load("ci.yml")[0]["jobs"]["test"]
    names = [s.get("name", "") for s in job["steps"]]
    install = next(s for s in job["steps"] if "Terraform" in s.get("name", ""))
    assert install["if"] == "matrix.part == 1" and "continue-on-error" not in install and names.index(install["name"]) < len(names) - 1
    needs = {f.name for f in (ROOT / "tests").glob("test_*.py") if re.search(r"""\[\s*["']terraform["']""", f.read_text(encoding="utf-8"))}
    assert needs and all(n.startswith("test_aws_") for n in needs)  # tests/conftest.py refuses a skip only in these files


@pytest.mark.parametrize("genuine", [True, False])
def test_terraform_is_installed_only_with_the_pinned_checksum(tmp_path, genuine):
    """Runs the real step with a stand-in for the download."""
    install = next(s for s in _load("ci.yml")[0]["jobs"]["test"]["steps"] if "Terraform" in s.get("name", ""))
    file = tmp_path / "download.zip"
    with zipfile.ZipFile(file, "w") as z:
        entry = zipfile.ZipInfo("terraform")
        entry.external_attr = 0o755 << 16
        z.writestr(entry, "#!/bin/sh\necho stand-in\n")
    (tmp_path / "bin").mkdir()
    curl = tmp_path / "bin/curl"
    curl.write_text(f'#!/bin/sh\nfor url; do :; done\necho "$url" >"{tmp_path}/url"\nwhile [ "$1" != -o ]; do shift; done\ncp "{file}" "$2"\n')
    curl.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "HOME": str(tmp_path), "RUNNER_TEMP": str(tmp_path), "GITHUB_PATH": str(tmp_path / "path"), **install["env"]}
    if genuine:
        env["SHA256"] = sha256(file.read_bytes()).hexdigest()
    r = subprocess.run(["bash", "-eo", "pipefail", "-c", install["run"]], env=env, capture_output=True, text=True)
    assert (r.returncode == 0) is genuine, r.stderr
    assert (tmp_path / "path").exists() is (tmp_path / "terraform-bin").exists() is genuine
    version = install["env"]["VERSION"]
    assert (tmp_path / "url").read_text().strip() == f"https://releases.hashicorp.com/terraform/{version}/terraform_{version}_linux_amd64.zip"
    kept = tmp_path / ".cache/bloodcast-ci" / f"terraform_{version}_linux_amd64.zip"
    assert kept.exists() is genuine
    if genuine:  # the next run takes the kept file, unless its content is no longer the pinned one
        for changed in (False, True):
            (tmp_path / "url").unlink(missing_ok=True)
            subprocess.run(["rm", "-rf", str(tmp_path / "terraform-bin")], check=True)
            if changed:
                kept.write_bytes(b"other")
            assert subprocess.run(["bash", "-eo", "pipefail", "-c", install["run"]], env=env, capture_output=True).returncode == 0
            assert (tmp_path / "url").exists() is changed
