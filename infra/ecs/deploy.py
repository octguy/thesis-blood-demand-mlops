#!/usr/bin/env python3
"""Moves AWS to the application image that CI released for one commit. Called by .github/workflows/deploy-aws.yml; see CD.md.

    deploy.py --repo OWNER/NAME --commit SHA [--only-if-changed] [--note TEXT] [--step NAME --digest SHA256]

Terraform owns the infrastructure; this changes only the version. It copies the running task definitions and replaces the image in
them, so a change in infra/ecs itself still needs `terraform apply`. The nights follow only after the pages work with the new
version. Needs: git, gh, docker, aws. Prints no secret; the task definitions hold only the names of the passwords.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = "bloodcast"  # var.name in Terraform: the cluster, the service and the start of both task families
POLL = float(os.environ.get("DEPLOY_POLL", "15"))
# What a new revision takes from the old one. Everything else in the reply of AWS only describes the old one.
KEPT = ("family", "taskRoleArn", "executionRoleArn", "networkMode", "containerDefinitions", "volumes", "placementConstraints",
        "requiresCompatibilities", "cpu", "memory", "runtimePlatform", "ephemeralStorage")


class Stop(Exception):
    """A reason not to go on, in words for the person who reads the run."""


def run(*command, stdin=None):
    done = subprocess.run(command, input=stdin, cwd=ROOT, capture_output=True, text=True, check=False)
    if done.returncode:
        raise Stop(f"{' '.join(command[:3])} failed: {done.stderr.strip()[-1500:]}")
    return done.stdout


def aws(*args):
    out = run("aws", *args, "--output", "json")
    return json.loads(out) if out.strip() else {}


def say(text):
    print(text, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(text + "\n\n")


def released_image(repo, commit):
    """The digest that CI recorded for this commit on main, after its tests and the scan of the image."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise Stop("give the full SHA of the commit (40 characters)")
    run("git", "merge-base", "--is-ancestor", commit, "origin/main")
    # Only a push to main of this repository: a pull request could upload a file with the same name.
    runs = json.loads(run("gh", "api", f"repos/{repo}/actions/workflows/ci.yml/runs?head_sha={commit}&branch=main&event=push"))["workflow_runs"]
    if not runs:
        raise Stop(f"CI has not run for {commit} on main")
    with tempfile.TemporaryDirectory() as folder:
        run("gh", "run", "download", str(runs[0]["id"]), "--repo", repo, "--name", f"release-app-{commit}", "--dir", folder)
        text = (Path(folder) / "release.env").read_text(encoding="utf-8")
    found = re.fullmatch(rf"# Commit {commit}, app only\nBLOODCAST_IMAGE=({re.escape(ghcr(repo))}@sha256:[0-9a-f]{{64}})\n", text)
    if not found:
        raise Stop("release.env does not describe the image of this commit")
    return found[1]


def changed(old, new, *paths):
    return bool(run("git", "diff", "--name-only", old, new, "--", *paths).strip())


def image_inputs():
    text = (ROOT / "docker/Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
    return ["docker/Dockerfile", ".dockerignore", *(source for line in re.findall(r"^COPY (?!--from)(.+)$", text, re.M) for source in line.split()[:-1])]


def service_state():
    services = aws("ecs", "describe-services", "--cluster", NAME, "--services", NAME)["services"]
    if len(services) != 1 or services[0]["status"] != "ACTIVE" or services[0]["desiredCount"] != 1:
        raise Stop("the pages are switched off; the first start is made by hand (TRIEN-KHAI.md)")
    return services[0]


def definition(name):
    return aws("ecs", "describe-task-definition", "--task-definition", name)["taskDefinition"]


def app_image(task):
    """The one image of this repository in a task. The others are stock images."""
    images = {c["image"] for c in task["containerDefinitions"] if ".dkr.ecr." in c["image"]}
    if len(images) != 1:
        raise Stop(f"expected one application image in {task['family']}, found {len(images)}")
    return images.pop()


def register(task, image, note):
    """A new revision with another image. Returns its ARN."""
    old = app_image(task)
    new = {key: task[key] for key in KEPT if key in task}
    for container in new["containerDefinitions"]:
        if container["image"] == old:
            container["image"] = image
        for entry in container.get("environment", []):
            entry["value"] = {"BLOODCAST_IMAGE_ID": image.split("@")[1], "BLOODCAST_RELEASE_NOTE": note}.get(entry["name"], entry["value"])
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as file:
        json.dump(new, file)
        file.flush()
        return aws("ecs", "register-task-definition", "--cli-input-json", f"file://{file.name}")["taskDefinition"]["taskDefinitionArn"]


def tags(repository, digest):
    """The tags of an image on ECR, or None when it is not there."""
    try:
        found = aws("ecr", "describe-images", "--repository-name", repository.split("/", 1)[1], "--image-ids", f"imageDigest={digest}")
    except Stop as reason:
        if "ImageNotFoundException" in str(reason):
            return None
        raise
    return found["imageDetails"][0].get("imageTags", [])


def copy_image(source, repository, commit):
    """GHCR to ECR, without building again. The tag is the commit; tags there cannot be moved."""
    digest = source.split("@")[1]
    if tags(repository, digest) is None:
        password = run("aws", "ecr", "get-login-password")
        run("docker", "login", "--username", "AWS", "--password-stdin", repository.split("/")[0], stdin=password)
        for tries_left in (2, 1, 0):  # a long upload can break off; what has arrived is not sent again
            try:
                run("docker", "buildx", "imagetools", "create", "--tag", f"{repository}:{commit}", source)
                break
            except Stop:
                if not tries_left:
                    raise
                time.sleep(POLL)
        if tags(repository, digest) is None:
            raise Stop("the copy on ECR has another digest than the image CI checked")
    return f"{repository}@{digest}"


def commit_of(image):
    """The commit an image on ECR was tagged with, when git knows it."""
    for tag in tags(*image.split("@")) or []:
        if re.fullmatch(r"[0-9a-f]{40}", tag) and not subprocess.run(["git", "cat-file", "-e", f"{tag}^{{commit}}"], cwd=ROOT, capture_output=True, check=False).returncode:
            return tag
    return None


def wait(what, ready, minutes):
    start = time.monotonic()
    while not ready():
        passed = time.monotonic() - start
        if passed > minutes * 60:
            raise Stop(f"{what}: gave up after {minutes} minutes")
        print(f"{passed:4.0f} s: {what}", flush=True)
        time.sleep(POLL)


def no_night_is_running():
    return not aws("ecs", "list-tasks", "--cluster", NAME, "--family", f"{NAME}-nightly", "--desired-status", "RUNNING")["taskArns"]


def switched_to(revision):
    def ready():
        found = [d for d in service_state()["deployments"] if d["taskDefinition"] == revision]
        if not found or found[0].get("rolloutState") == "FAILED":
            raise Stop("the new version did not become healthy, and ECS went back to the one before. The nights were not changed")
        return found[0].get("rolloutState") == "COMPLETED"
    return ready


def broken_containers():
    tasks = aws("ecs", "list-tasks", "--cluster", NAME, "--service-name", NAME)["taskArns"]
    found = aws("ecs", "describe-tasks", "--cluster", NAME, "--tasks", *tasks)["tasks"] if tasks else []
    return sorted(c["name"] for t in found for c in t["containers"] if c["lastStatus"] != "RUNNING" and c.get("exitCode") != 0)


def ghcr(repo):
    return f"ghcr.io/{repo.lower()}"


def repository():
    """Our repository on ECR, as the running pages name it."""
    return app_image(definition(service_state()["taskDefinition"])).split("@")[0]


# --- the steps. In GitHub Actions each one is a job on a machine of its own, so each asks AWS again what is running. ---
def check(args):
    """Is there anything to deploy? Returns the digest, or None. Changes nothing."""
    digest = released_image(args.repo, args.commit).split("@")[1]
    running, night = app_image(definition(service_state()["taskDefinition"])), app_image(definition(f"{NAME}-nightly"))
    if running.endswith(digest) and night.endswith(digest):
        return say(f"Already running {args.commit[:7]}.")
    before = commit_of(running)
    if args.only_if_changed and before and night == running and not changed(before, args.commit, *image_inputs()):
        return say(f"Not deployed: nothing in the image changed since {before[:7]}, which keeps running.")
    if before and changed(before, args.commit, "infra/ecs/*.tf", "infra/ecs/task", "infra/ecs/iam"):
        say("::warning::infra/ecs changed since the running version. This run does not change the infrastructure: compare with `terraform plan`.")
    say(f"To deploy: {args.commit[:7]}. Running now: {before[:7] if before else 'unknown'}.")
    return digest


def copy(args):
    copy_image(f"{ghcr(args.repo)}@{args.digest}", repository(), args.commit)
    say("The image is on ECR.")


def pages(args):
    wait("a night is still running", no_night_is_running, 30)  # it needs MLflow, which is about to restart
    task = definition(service_state()["taskDefinition"])
    running = app_image(task)
    if running.endswith(args.digest):
        return say("The pages already use this image.")
    revision = register(task, f"{running.split('@')[0]}@{args.digest}", args.note)
    aws("ecs", "update-service", "--cluster", NAME, "--service", NAME, "--task-definition", revision)
    wait("the new version is not healthy yet", switched_to(revision), 25)
    say("The pages use the new image.")


def night(args):
    image = app_image(definition(service_state()["taskDefinition"]))
    if not image.endswith(args.digest):  # for example a job of an old run that is started again
        raise Stop("the pages run another version, so the nights were not changed")
    register(definition(f"{NAME}-nightly"), image, args.note)  # the schedule always starts the newest revision
    aws("ssm", "put-parameter", "--name", f"/{NAME}/app-digest", "--value", args.digest, "--type", "String", "--overwrite")  # for Terraform
    say("The nights use the new image, and it is recorded for Terraform.")


def verify(args):
    time.sleep(POLL)
    broken = broken_containers()
    if broken:
        raise Stop(f"deployed, but these containers are not running: {', '.join(broken)}")
    say(f"Deployed {args.commit[:7]}. Every container is running.")


STEPS = {"copy": copy, "pages": pages, "night": night, "verify": verify}  # after `check`, in this order


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--only-if-changed", action="store_true", help="do nothing when the image has the same content")
    parser.add_argument("--note", default="", help="reason, when the configuration or the data changed on purpose")
    parser.add_argument("--step", choices=["check", *STEPS], help="only this step; without it, all of them")
    parser.add_argument("--digest", default="", help="what the step `check` found; needed by the later steps")
    args = parser.parse_args()
    try:
        if args.step in STEPS:
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.digest):
                raise Stop("this step needs the digest that the step `check` found")
            return STEPS[args.step](args)
        args.digest = check(args)
        if args.step:  # for the next jobs; an empty digest skips them. Never the address on ECR: it holds the account number
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                output.write(f"digest={args.digest or ''}\n")
        elif args.digest:
            for step in STEPS.values():
                step(args)
    except Stop as reason:
        say(f"::error::{reason}")
        sys.exit(1)


if __name__ == "__main__":
    main()
