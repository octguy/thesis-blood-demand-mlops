# CI/CD: how it works, how to run it, and the path to AWS

| Term | Meaning |
|---|---|
| GHCR | GitHub Container Registry, where the images are stored |
| ECR | Elastic Container Registry, the AWS equivalent |
| Digest | SHA-256 of an image. A tag can be moved to other content, a digest cannot |
| Reusable workflow | A workflow that only runs when another workflow calls it |
| OIDC | Lets a GitHub Actions run obtain short-lived AWS credentials, so no AWS key is stored in GitHub |
| Environment | A GitHub setting that can hold a deployment until someone approves it |

## Flow

```mermaid
flowchart LR
    PR["Pull request"] --> CI["ci.yml<br/>privacy, secrets, lint, tests"]
    CI -->|"pull request with changed image inputs, or manual run<br/>read-only token"| IMG
    WK["Every Monday"] --> CHK["docker-check.yml<br/>read-only token"]
    CHK --> IMG["docker.yml, once per image<br/>build, smoke test, scan"]
    MAIN["Push to main"] --> CI
    CI -->|"push to main, all checks passed"| IMG
    IMG -->|"publish: true"| REG["GHCR<br/>:commit, :main, release.env"]
    REG -.->|"not built yet"| AWS["AWS deployment"]
```

| Workflow | Runs on | Token | Publishes |
|---|---|---|---|
| `ci.yml` | pull request, push to `main`, by hand | read; `packages: write` only for the release job inside `publish-app` | only after a push to `main`, once privacy, secrets, lint and tests pass |
| `docker-check.yml` | Mondays 08:00 (Vietnam), by hand | read | never |
| `docker.yml` | only when called by the two above | builds: read; release job: what the caller grants | only with `publish: true` after a push to `main` |

## Runners

Everything runs on GitHub's own machines, which are free for a public repository: `ubuntu-24.04`, and `ubuntu-24.04-arm` for the arm64 image. Each job gets a new machine that is thrown away afterwards, so nothing stays between jobs except the build cache and pip's cache.

**Never connect a server of ours as a runner.** The repository is public: a pull request from a stranger can change a workflow, and a runner does whatever the workflow says. A test fails if a workflow asks for a runner of ours or uses an event such as `pull_request_target`, which gives a stranger's pull request the rights of this repository.

## The merge gate: `merge checks passed for main`

| Image inputs changed? | Image check | The gate |
|---|---|---|
| yes | succeeds | passes, if every other job succeeded |
| yes | fails, is cancelled or is skipped | **fails** |
| no | skipped on purpose | passes, if every other job succeeded |
| the comparison itself fails, or the run got the merge with another target | skipped | **fails** |

The job `changes` compares the pull request with its target branch. The list of image inputs is in that job in `ci.yml`; a test fails if a file copied by `docker/Dockerfile` is missing from it. A path filter on a separate workflow would not work as a gate: a required workflow that does not start stays pending forever.

| How `ci` started | Image check | Publishes |
|---|---|---|
| Pull request | if an image input changed | never |
| Push to `main` | inside the publish job | yes, after the other checks pass |
| By hand, any branch including `main` | always | never |

### Grafana is outside this flow

Grafana is optional since the API has its own operations page, so pull requests do not build it and `main` does not publish it. The full check (smoke test and scan) still runs every Monday in `docker-check.yml`, or by hand; it stays red for as long as the plugin has a fixable HIGH finding. A pull request that changes `docker/grafana` is therefore not tested automatically: run `docker-check` on its branch.

To release Grafana again, add a job like `publish-app` with `image: grafana` to `ci.yml`. `docker.yml` has no switch for the scan, so nothing is pushed until both CPU types pass.

### Which result counts

The gate is named after the target branch, for example `merge checks passed for main`. Manual and push runs report `ci summary (...)` instead, so they can never count as a pass.

| What happens | Effect on `merge checks passed for main` |
|---|---|
| The target changes to `main` | The result for the old target has another name. No run starts by itself: use "Update branch", or close and reopen the pull request |
| The title or description is edited, or the pull request is merged or closed | Nothing runs for the pull request. A merge starts the run of `main` |
| A manual run on the commit of an open pull request | It cannot allow a merge, but it can block one: GitHub [evaluates only the newest run of each workflow](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks), so an earlier pass may no longer count. Close and reopen the pull request for a new run. To check only the images, run `docker-check` instead |
| GitHub hands the run a merge with the old target | The run fails. Close and reopen the pull request; "Re-run jobs" would use the same merge |

For the last case, the job `changes` ties the merge commit to the event: its target side must contain the target commit named in the event and must itself be on the target branch, and its other side must be the head commit named in the event. Requiring the target side to *equal* the event's commit would fail good runs when the target advances around the time of the event.

### What this cannot prevent

- **An older result for the same target.** After `main` → other → `main` on one commit, or after `main` has advanced, the earlier result for `main` still counts until the new one is reported. Requiring branches to be up to date closes this.
- **A wrong event.** The check trusts the target name and commit that GitHub puts in the event. If that commit lags behind the branch, a merge that is equally behind is accepted; requiring up-to-date branches covers this as well.
- **No run at all.** A pull request with merge conflicts, a commit message with `[skip ci]`, or a target changed by a workflow using the built-in token starts nothing. Without an earlier result for this commit and target the gate stays pending, which blocks merging; an earlier one keeps counting.
- **A pull request that edits `ci.yml`,** which can change the gate itself.

## Everyday use

- **Merging:** only by squash, and the commit on `main` gets the title and the description of the pull request. Write the title as a Conventional Commit. Never put `[skip ci]` in a title or description: GitHub then starts no CI for that commit on `main`, so it is not checked there and no image is published. This happened with #19, when the setting still joined the messages of all commits. The next merge publishes the missing changes too.
- **Branch without a pull request:** a push no longer starts CI. Use Actions → ci → Run workflow and choose the branch.
- **Publish again:** open the `ci` run of that push to `main` and choose Re-run all jobs. This also moves `:main` back to that commit if a newer one was published, so deploy by digest. A manual run never publishes.
- **Infrastructure tests:** `tests/test_aws_*.py` need Terraform, which the job `test` installs (pinned version and SHA-256 in `ci.yml`; change both together). On a laptop they are skipped when Terraform or Docker Compose is missing. On GitHub Actions a skipped one **fails**, so the check cannot be green without having run them.
- **New test file:** nothing to do. The job `test` has five parts on five machines, and each `tests/test_*.py` runs in one of them, in its own process, one per core. Add a slow file to one of the lists `FIRST_1` to `FIRST_5` in `ci.yml`, so that it starts early; one that needs PostgreSQL or Terraform must be in `FIRST_1`. The log shows one line per file, the slowest tests, and the full output of the files that failed.
- **Fast tests:** `tests/conftest.py` leaves out waiting that tests nothing: SQLite does not wait for the disk, MLflow builds one empty database and copies it, looks for packages once per kind of model, and writes traces at once. A test that waits for a time limit should set a short one.
- **Vulnerability scan:** a fixable CRITICAL or HIGH finding fails the check of that image and stops its release. For the application it also blocks the merge. There is no ignore list. So does an operating system that is out of support, or one that the pinned Trivy does not know. The scan also runs after a failed smoke test, so one run shows both results. On 25/12/2026 the newest SQLite plugin (4.1.3) had four such HIGH findings, CVE-2026-97044, -97048, -97049 and -97053, so **the weekly Grafana check is expected to fail until a fixed plugin is released**. Its binaries cannot be removed one by one: Grafana then rejects the plugin's signature.
- **Pinned versions:** actions, base images and tools are updated by hand; nothing proposes updates. Check them monthly, because a pinned digest receives no security patches.

## Deploy or roll back an image

**The GHCR package is private by design.** Anyone can read the source. An anonymous pull can return 401. Ask the package owner to grant your GitHub account Read access to the package. Sign in with `docker login ghcr.io -u YOUR_GITHUB_USERNAME` and paste a personal access token (classic) with `read:packages` at the password prompt. Keep it out of the settings file. See [GitHub’s registry authentication guide](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry#authenticating-to-the-container-registry).

Sign in to GitHub, open the successful push to `main` in Actions → ci and download `release-app-<commit>` (kept 90 days). The publish job also writes the digest to its step summary. If the artifact and summary are unavailable, ask the release owner for the pinned line from `release.env`. Knowing the digest alone does not grant access.

```
BLOODCAST_IMAGE=ghcr.io/<owner>/<repo>@sha256:...
```

If Grafana is released again, its artifact is `release-grafana-<commit>` with `BLOODCAST_GRAFANA_IMAGE=ghcr.io/<owner>/<repo>-grafana@sha256:...`. The two lines may then come from different commits: when Grafana was not released, keep the line that the server already has. If no Grafana image was ever released, there is none to deploy; do not replace it with an unscanned one. The dashboards and the data source settings are read from the repository folder, so after an update of the application check that the Grafana in use still shows them.

Copy the lines into the settings file on the server, then run `docker compose pull` and `docker compose up -d --no-build`. To roll back, use the lines of earlier releases. This changes the code only: follow [van-hanh.md](van-hanh.md) for pausing the schedule and backing up data first.

## Upgrade Grafana or its SQLite plugin

Change the tag and digest in `docker/grafana/Dockerfile`, or `PLUGIN_VERSION` and `PLUGIN_SHA256`. Stay on 12.4 (supported until 24/05/2027): version 13 moves dashboards to a new storage, and its guide warns of "database is locked" with SQLite.

`tools/smoke_grafana.py` then checks the built image on both CPU types: versions, plugin signature, both stores (and that no query can write to them, even without the read-only mount), every SQL query of the dashboards, that viewers cannot save, and that nothing is downloaded at start. It cannot check these, so do them by hand once per minor version:

1. **Appearance:** open the three dashboards in the old and the new version, on the same store. Compare colours, thresholds, dates, titles with a window, and the links to MLflow and Prefect. Look at the Prometheus panels too.
2. **The existing volume:** Grafana upgrades its database in `grafana-data` at the first start, and going back needs a copy from before. `./demo backup` does not include this volume. Add the `--project-name` and `-f` options of the deployment:

   ```bash
   docker compose stop grafana
   docker compose cp grafana:/var/lib/grafana ./data/backups/grafana-before-upgrade
   ```

   To go back, restore this copy **and** the earlier image digest together. Rehearse both directions on a copy of the volume first; this has not been done yet. Data sources and dashboards come from the repository, so the volume holds only accounts, preferences and anything made by hand.

## Before relying on it

1. After the first publish, open both packages on GitHub and check that they are **private** and linked to this repository. The workflow does not set visibility.
2. **Protect `main`; until then nothing blocks a merge.** On 25/12/2026 it had no protection rule. GitHub offers a check for selection only if it succeeded in this repository within the last seven days, so first let `ci` pass once on a pull request to `main`. Then in Settings → Branches, add a rule for `main`:
   - Require a pull request before merging.
   - Require status checks to pass before merging: only **`merge checks passed for main`**, with GitHub Actions as the source. Not `ci summary`, not single jobs.
   - Require branches to be up to date before merging: **on**. It closes the stale-result cases above.
   - Do not allow bypassing the above settings: on. Allow force pushes and deletions: off.
   - Leave the merge queue off: `ci.yml` does not run for it, so merging would wait forever.
3. Another protected branch needs its own rule with its own name, such as `merge checks passed for release`.
4. Review pull requests that change `.github/` with care.

## Cost

Runs of a public repository use no paid minutes. What remains is time:

- **Every push to a pull request** repeats everything and cancels its run in progress.
- **Up-to-date branches:** after each merge to `main`, every other open pull request needs an update and a full run before it can merge.
- **Several merges in a row:** only the newest commit on `main` is checked to the end and published. A newer merge cancels the run of the older one, whose changes it contains. `:main` stays on the last finished release until then. Re-running an old run also cancels a newer one that is still going.
- **Main:** the application is built again by the publish job, on purpose: the merged commit is a different one, and a pull request may not publish. Each checked image is kept as an artifact for one day and is pushed only after both CPU types have passed. If one push fails, the other may leave a `:<commit>-<cpu>` tag behind, but `:<commit>` and `:main` do not move.
- **Storage on GitHub:** only the build cache and the small `release.env`.

## AWS

Nothing deploys to AWS yet. The configuration (Amazon ECS with one EC2 machine, Fargate nights and RDS PostgreSQL) is in [infra/ecs](../infra/ecs/README.md); the decisions are in [ke-hoach-aws-ecs.md](ke-hoach-aws-ecs.md) (both Vietnamese). The first deployment is made by hand: it copies the digest that `ci.yml` released to ECR and compares it. A deployment workflow follows only after that deployment works.

AWS runs the stock Grafana image, not the one of this repository. The job `test` starts a throwaway PostgreSQL, asks every dashboard query on the stock Grafana with it, and prints how much memory Grafana and Prometheus use.

Not covered: `terraform validate` in CI, because it downloads the AWS provider (178 MB) in every run, and remote Terraform state, needed before more than one person applies. Hospital data must not go to this environment.
