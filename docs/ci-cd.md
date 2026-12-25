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
    PR -->|"image inputs changed"| CHK["docker-check.yml<br/>read-only token"]
    WK["Every Monday"] --> CHK
    CHK --> IMG["docker.yml<br/>build, smoke test, scan"]
    MAIN["Push to main"] --> CI
    CI -->|"main only, ci passed"| IMG
    IMG -->|"publish: true"| REG["GHCR<br/>:commit, :main, release.env"]
    REG -.->|"not built yet"| AWS["AWS deployment"]
```

| Workflow | Runs on | Token | Publishes |
|---|---|---|---|
| `ci.yml` | pull request, push to `main`, by hand | read; `packages: write` only in the `publish` job | yes, on `main`, after `ci passed` |
| `docker-check.yml` | pull request that changes an image input, Mondays 08:00 (Vietnam), by hand | read | never |
| `docker.yml` | only when called by the two above | what the caller grants | only with `publish: true` on `main` |

## Everyday use

- **Branch without a pull request:** a push no longer starts CI. Use Actions → ci → Run workflow and choose the branch.
- **Publish again:** Actions → ci → Run workflow on `main`. It repeats every check first. `docker-check` never publishes.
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
2. Require the check `ci passed` before merging to `main`, if the GitHub plan allows branch protection on a private repository. Do not require the `docker-check` checks: they do not run on every pull request.

## Remaining steps for AWS

None of these exist yet. The Terraform and Compose files for the replay demo are in pull request 12.

1. **Update pull request 12 to this flow.** Its guide starts the `docker` workflow by hand to publish; that is no longer needed, since each commit on `main` publishes after its checks. If several merges land while a run is in progress, GitHub keeps only the newest waiting run: run `ci` by hand if the wanted commit was skipped. Its guide also builds Grafana on the server and uses one ECR repository; the published Grafana image can replace that, with a second repository.
2. **ECR:** two repositories with immutable tags, copied from GHCR **by digest** with `docker buildx imagetools create`, then compare the digests.
3. **OIDC role:** trust limited to this repository and one GitHub environment; permission limited to pushing to the two ECR repositories and starting the deployment on one instance.
4. **GitHub environment** with a required reviewer, if the plan supports it on private repositories.
5. **Deployment workflow,** started by hand with a commit: read `release.env`, copy to ECR, then on the server through SSM: pause the schedule, back up, pull, start, check health, resume; restore the earlier digests on failure.
6. **Server secrets** in SSM Parameter Store or Secrets Manager. None in GitHub, none in the repository.
7. **Terraform checks in CI** (`fmt -check`, `validate`) once `infra/` is on `main`; remote state before more than one person applies.
8. **Rehearse** on public Zenodo data. Hospital data must not go to this environment.
