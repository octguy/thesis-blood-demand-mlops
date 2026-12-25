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
    PR["Pull request"] --> CI["ci.yml<br/>privacy, secrets, lint, 4 test groups"]
    CI -->|"pull request with changed image inputs, or manual run<br/>read-only token"| IMG
    WK["Every Monday"] --> CHK["docker-check.yml<br/>read-only token"]
    CHK --> IMG["docker.yml<br/>build, smoke test, scan"]
    MAIN["Push to main"] --> CI
    CI -->|"push to main, all checks passed"| IMG
    IMG -->|"publish: true"| REG["GHCR<br/>:commit, :main, release.env"]
    REG -.->|"not built yet"| AWS["AWS deployment"]
```

| Workflow | Runs on | Token | Publishes |
|---|---|---|---|
| `ci.yml` | pull request, push to `main`, by hand | read; `packages: write` only in the `publish` job | only after a push to `main`, once privacy, secrets, lint and tests pass |
| `docker-check.yml` | Mondays 08:00 (Vietnam), by hand | read | never |
| `docker.yml` | only when called by the two above | what the caller grants | only with `publish: true` after a push to `main` |

## The merge gate: `ci passed`

| Image inputs changed? | Image check | `ci passed` |
|---|---|---|
| yes | succeeds | passes, if every other job succeeded |
| yes | fails, is cancelled or is skipped | **fails** |
| no | skipped on purpose | passes, if every other job succeeded |
| the comparison itself fails | skipped | **fails** |

The job `changes` compares the pull request with its target branch. The list of image inputs is in that job in `ci.yml`; a test fails if a file copied by `docker/Dockerfile` is missing from it. A path filter on a separate workflow would not work as a gate: a required workflow that does not start stays pending forever.

| How `ci` started | Image check | Publishes |
|---|---|---|
| Pull request | if an image input changed | never |
| Push to `main` | inside the publish job | yes, after the other checks pass |
| By hand, any branch including `main` | always | never |

**After changing a pull request's target branch, start a new run** by pushing a commit or by closing and reopening the pull request. GitHub does not start `ci` for that change, also when it retargets the pull request itself because the old target was merged and deleted. The earlier `ci passed` stays on the commit although it answered for the old target: the image check may have been skipped wrongly. "Re-run jobs" is not enough, it repeats the run for the old target.

## Everyday use

- **Branch without a pull request:** a push no longer starts CI. Use Actions → ci → Run workflow and choose the branch.
- **Publish again:** open the `ci` run of that push to `main` and choose Re-run all jobs. This also moves `:main` back to that commit if a newer one was published, so deploy by digest. A manual run never publishes.
- **New test file:** nothing to do, it runs in the `rest` group. To move a slow file to its own group, edit `env` of the `test` job in `ci.yml`; `rest` excludes it automatically.
- **Vulnerability scan:** a fixable CRITICAL or HIGH finding fails the application image. For Grafana it is only reported in the log, because the fix is a Grafana upgrade. Set `scan_exit` to `"1"` in `docker.yml` once that log is clean.
- **Dependabot:** opens monthly pull requests for actions and base images; nothing merges by itself. Python packages are excluded because an upgrade can change model results.

## Deploy or roll back an image

Every published run has an artifact `release-<commit>` with `release.env` (kept 90 days; the same text is in the run summary):

```
BLOODCAST_IMAGE=ghcr.io/<owner>/<repo>@sha256:...
BLOODCAST_GRAFANA_IMAGE=ghcr.io/<owner>/<repo>-grafana@sha256:...
```

Copy both lines into the settings file on the server, then run `docker compose pull` and `docker compose up -d --no-build`. To roll back, use the two lines of an earlier release. This changes the code only: follow [van-hanh.md](van-hanh.md) for pausing the schedule and backing up data first.

## Before relying on it

1. After the first publish, open both packages on GitHub and check that they are **private** and linked to this repository. The workflow does not set visibility.
2. **Protect `main`; until then nothing blocks a merge.** On 25/12/2026 it had no protection rule. After `ci` has run once on a pull request: require a pull request before merging, require the status check **`ci passed`** with GitHub Actions as its source, and disallow bypassing the rule. Require only that check: the individual image checks do not exist on every pull request.
3. Decide whether branches must be up to date before merging. Yes catches two changes that break only together, but each merge to `main` then costs the other open pull requests another run.
4. A pull request can edit `ci.yml` itself, so review workflow changes with care.

## Cost

Private repositories pay for runner minutes beyond the plan's allowance, and each job is rounded up to a whole minute.

- **Pull request that changes an image input:** four image jobs (two images, two CPU types) for every push. The application took about 7 minutes on amd64 and 9.5 on arm64 on 23/12; the Grafana jobs are not measured yet. These run beside the tests, which took 47 minutes in total.
- **Other pull requests:** about one extra minute, for the comparison.
- **Main:** the images are built once, by the publish job. This repeats the pull request build on purpose: the merged commit is a different one, and a pull request may not publish.
- **To spend less:** build only amd64 on pull requests. An arm64-only failure would then appear on `main`, where it stops publishing but no longer blocks the merge.

## Remaining steps for AWS

None of these exist yet. The Terraform and Compose files for the replay demo are in pull request 12.

1. **Update pull request 12 to this flow.** Its guide starts the `docker` workflow by hand to publish; that is no longer needed, since each commit on `main` publishes after its checks. If several merges land while a run is in progress, GitHub keeps only the newest waiting run: re-run the cancelled run of the wanted commit if it was skipped. Its guide also builds Grafana on the server and uses one ECR repository; the published Grafana image can replace that, with a second repository.
2. **ECR:** two repositories with immutable tags, copied from GHCR **by digest** with `docker buildx imagetools create`, then compare the digests.
3. **OIDC role:** trust limited to this repository and one GitHub environment; permission limited to pushing to the two ECR repositories and starting the deployment on one instance.
4. **GitHub environment** with a required reviewer, if the plan supports it on private repositories.
5. **Deployment workflow,** started by hand with a commit: read `release.env`, copy to ECR, then on the server through SSM: pause the schedule, back up, pull, start, check health, resume; restore the earlier digests on failure.
6. **Server secrets** in SSM Parameter Store or Secrets Manager. None in GitHub, none in the repository.
7. **Terraform checks in CI** (`fmt -check`, `validate`) once `infra/` is on `main`; remote state before more than one person applies.
8. **Rehearse** on public Zenodo data. Hospital data must not go to this environment.
