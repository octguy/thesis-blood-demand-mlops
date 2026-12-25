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
    PR["Pull request"] --> CI["ci.yml<br/>privacy, secrets, lint, 5 test groups"]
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
| The target changes to `main` | The result for the old target has another name. Merging stays blocked until the new run, which starts by itself, passes |
| The title or description is edited | Everything runs again. Runs are never shortened, because GitHub accepts a skipped job as passed |
| A manual run on the commit of an open pull request | It cannot allow a merge, but it can block one: GitHub [evaluates only the newest run of each workflow](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks), so an earlier pass may no longer count. Close and reopen the pull request for a new run. To check only the images, run `docker-check` instead |
| GitHub hands the run a merge with the old target | The run fails. Close and reopen the pull request; "Re-run jobs" would use the same merge |

For the last case, the job `changes` ties the merge commit to the event: its target side must contain the target commit named in the event and must itself be on the target branch, and its other side must be the head commit named in the event. Requiring the target side to *equal* the event's commit would fail good runs when the target advances around the time of the event.

### What this cannot prevent

- **An older result for the same target.** After `main` → other → `main` on one commit, or after `main` has advanced, the earlier result for `main` still counts until the new one is reported. Requiring branches to be up to date closes this.
- **A wrong event.** The check trusts the target name and commit that GitHub puts in the event. If that commit lags behind the branch, a merge that is equally behind is accepted; requiring up-to-date branches covers this as well.
- **No run at all.** A pull request with merge conflicts, a commit message with `[skip ci]`, or a target changed by a workflow using the built-in token starts nothing. Without an earlier result for this commit and target the gate stays pending, which blocks merging; an earlier one keeps counting.
- **A pull request that edits `ci.yml`,** which can change the gate itself.

## Everyday use

- **Branch without a pull request:** a push no longer starts CI. Use Actions → ci → Run workflow and choose the branch.
- **Publish again:** open the `ci` run of that push to `main` and choose Re-run all jobs. This also moves `:main` back to that commit if a newer one was published, so deploy by digest. A manual run never publishes.
- **Infrastructure tests:** `tests/test_aws_*.py` run in the group `infra`, the only one that installs Terraform (pinned version and SHA-256 in `ci.yml`; change both together). On a laptop they are skipped when Terraform or Docker Compose is missing. On GitHub Actions a skipped one **fails**, so the check cannot be green without having run them.
- **New test file:** nothing to do, it runs in the `rest` group. A new `test_aws_*.py` must be added to `infra`; a test says so. To move a slow file to its own group, edit `env` of the `test` job in `ci.yml`; `rest` excludes it automatically.
- **Vulnerability scan:** a fixable CRITICAL or HIGH finding fails the check of that image and stops its release. For the application it also blocks the merge. There is no ignore list. So does an operating system that is out of support, or one that the pinned Trivy does not know. The scan also runs after a failed smoke test, so one run shows both results. On 25/12/2026 the newest SQLite plugin (4.1.3) had four such HIGH findings, CVE-2026-97044, -97048, -97049 and -97053, so **the weekly Grafana check is expected to fail until a fixed plugin is released**. Its binaries cannot be removed one by one: Grafana then rejects the plugin's signature.
- **Pinned versions:** actions, base images and tools are updated by hand; nothing proposes updates. Check them monthly, because a pinned digest receives no security patches.

## Deploy or roll back an image

Every published image has an artifact with one line in `release.env` (kept 90 days; the same text is in the run summary). Today that is only `release-app-<commit>`:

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

Private repositories pay for runner minutes beyond the plan's allowance, and each job is rounded up to a whole minute.

- **Pull request that changes an image input:** two image jobs for every push, one per CPU type. The application took about 7 minutes on amd64 and 9.5 on arm64 on 23/12; the Grafana jobs took about 2.5 minutes with version 11.3.1 on 25/12. These run beside the tests, which took 47 minutes in total.
- **Other pull requests:** about one extra minute, for the comparison.
- **Every edit of a title or description:** a full run again, about 55 job minutes without images and 75 or more with them, roughly $0.35 to $0.45 at the [listed prices](https://docs.github.com/en/billing/reference/actions-runner-pricing) ($0.006 per minute for amd64, $0.005 for arm64) once the included minutes are used up. It also cancels a run in progress. Finish the text before opening the pull request.
- **Up-to-date branches:** after each merge to `main`, every other open pull request needs an update and a full run before it can merge.
- **Main:** the application is built once, by the publish job. Each build is kept as an artifact for one day until both CPU types of that image have passed; only then does its release job push them, so a failed build leaves nothing of that image in GHCR. To repeat a release more than a day later, re-run all jobs, not only the failed one. The artifacts count towards the storage of the plan; their size is not measured yet. This repeats the pull request build on purpose: the merged commit is a different one, and a pull request may not publish.
- **To spend less:** build only amd64 on pull requests. An arm64-only failure would then appear on `main`, where it stops publishing but no longer blocks the merge.

## Remaining steps for AWS

None of these exist yet. The Terraform and Compose files for the replay demo are in pull request 12.

1. **Update pull request 12 to this flow.** Its guide starts the `docker` workflow by hand to publish; that is no longer needed, since each commit on `main` publishes after its checks. If several merges land while a run is in progress, GitHub keeps only the newest waiting run: re-run the cancelled run of the wanted commit if it was skipped. Its guide also builds Grafana on the server and uses one ECR repository; the published Grafana image can replace that, with a second repository.
2. **ECR:** two repositories with immutable tags, copied from GHCR **by digest** with `docker buildx imagetools create`, then compare the digests.
3. **OIDC role:** trust limited to this repository and one GitHub environment; permission limited to pushing to the two ECR repositories and starting the deployment on one instance.
4. **GitHub environment** with a required reviewer, if the plan supports it on private repositories.
5. **Deployment workflow,** started by hand with a commit: read `release.env`, copy to ECR, then on the server through SSM: pause the schedule, back up, pull, start, check health, resume; restore the earlier digests on failure.
6. **Server secrets** in SSM Parameter Store or Secrets Manager. None in GitHub, none in the repository.
7. **More Terraform checks in CI:** the `infra` test group evaluates the ECS task and IAM modules without a provider. `validate` of the whole configuration is still done by hand, because it downloads the AWS provider (178 MB) in every run; remote state before more than one person applies.
8. **Rehearse** on public Zenodo data. Hospital data must not go to this environment.
