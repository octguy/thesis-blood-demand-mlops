# CI/CD

From a pull request to the running version on AWS.

| Term | Meaning |
|---|---|
| GHCR | GitHub Container Registry, where the images are stored |
| Digest | SHA-256 of an image. A tag can be moved to other content, a digest cannot |
| Reusable workflow | A workflow that only runs when another workflow calls it |
| Gate | The one check that says whether a pull request may be merged |

## Flow

```mermaid
flowchart LR
    PR["Pull request"] --> CI["ci.yml<br/>privacy, secrets, lint, tests"]
    MAIN["Push to main"] --> CI
    CI -->|"image inputs changed"| IMG["docker.yml<br/>build, smoke test, scan"]
    WK["Every Monday"] --> CHK["docker-check.yml"] --> IMG
    IMG -->|"main only"| REG["GHCR<br/>:commit, :main, release.env"]
    REG -->|"image has new content"| AWS["deploy-aws.yml<br/>AWS"]
```

| Workflow | Runs on | Publishes |
|---|---|---|
| `ci.yml` | pull request, push to `main`, by hand | only after a push to `main`, once every check passed |
| `docker.yml` | only when called by `ci.yml` or `docker-check.yml` | only when `ci.yml` asks for it on `main` |
| `docker-check.yml` | Mondays 08:00 (Vietnam), by hand | never |
| `deploy-aws.yml` | started by `ci.yml` after a release, or by hand | never; it moves AWS to a released image |

`deploy-aws.yml` runs apart from `ci.yml`: a newer commit cancels `ci.yml`, but must not cut off a deployment. How it works, how to switch it off and how to go back: [CD.md](../infra/ecs/CD.md) (Vietnamese).

## Everyday use

- **Documents only:** a change of `docs/`, `report/`, `README.md`, `CLAUDE.md`, `thesis-decisions.md` or `infra/ecs/*.md` runs just the privacy, secret and lint checks (under a minute). It runs no tests, builds no image and does not touch AWS. Two exceptions run everything, because a test or a study script reads them: this file and `docs/giao-thuc-*.md`.
- **Merging:** by squash only. The commit on `main` gets the title and description of the pull request, so write the title as a Conventional Commit. **Never put `[skip ci]` in either:** GitHub then starts no CI for that commit, so nothing is checked or published. This happened with #19.
- **Several merges in a row:** each merge cancels the run of the one before, whose changes it contains. Only the newest commit is checked to the end and published. A document merged right after code is safe: `main` is compared with its last **green** run, so the code is still tested and released.
- **Branch without a pull request:** a push starts nothing. Use Actions → ci → Run workflow.
- **Publish again:** open the `ci` run of that push to `main` and choose Re-run all jobs. A run started by hand never publishes. This also moves `:main` back to that commit, so deploy by digest.
- **New test file:** nothing to do. The job `test` has five parts on five machines. Add a slow file to one of the lists `FIRST_1` to `FIRST_5` in `ci.yml` so that it starts early; one that needs PostgreSQL or Terraform must be in `FIRST_1`.
- **Infrastructure tests:** `tests/test_aws_*.py` need Terraform and Docker Compose. A laptop without them skips these tests; on GitHub a skipped one **fails**.
- **Vulnerability scan:** a fixable CRITICAL or HIGH finding in the application image blocks the merge and the release. There is no ignore list.
- **Pinned versions:** actions, base images and tools are updated by hand. Check them monthly, because a pinned digest receives no security patches.

## The gate: `merge checks passed for main`

| Image inputs changed? | Image check | The gate |
|---|---|---|
| yes | succeeds | passes, if every other job succeeded |
| yes | fails, is cancelled or is skipped | **fails** |
| no | skipped on purpose | passes, if every other job succeeded |
| only documents changed | skipped on purpose, like the tests | passes, if every other job succeeded |
| the comparison itself fails | skipped | **fails** |

The job `changes` in `ci.yml` holds the list of documents and the list of image inputs. A file on neither list counts as code, so the tests run. A test fails if a file copied by `docker/Dockerfile` is missing from it.

The gate is named after the target branch. Runs by hand and runs of `main` report `ci summary (...)` instead, so they can never count as a pass.

| What happens | What to do |
|---|---|
| The target of the pull request changes to `main` | No run starts by itself: use "Update branch", or close and reopen the pull request |
| A manual run on the commit of an open pull request | It cannot allow a merge, but it can block one: GitHub [evaluates only the newest run of each workflow](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks). Close and reopen the pull request. To check only the images, run `docker-check` instead |
| "This run did not get the merge of the pull request" | GitHub handed the run a merge with the old target. Close and reopen the pull request; re-running uses the same merge |
| The gate stays pending | A merge conflict or `[skip ci]` kept CI from starting |

**Nothing enforces the gate today.** `main` has no protection rule (checked on 27/12/2026), and a merge now also changes the version on AWS. To enforce it: Settings → Branches → add a rule for `main`, require **only** `merge checks passed for main`, require branches to be up to date, and leave the merge queue off, because `ci.yml` does not run for it.

Even then, a pull request that edits `ci.yml` can change the gate itself. Review changes to `.github/` with care.

## Runners

Everything runs on GitHub's own machines, which are free for a public repository. Each job gets a new machine that is thrown away afterwards.

**Never connect a server of ours as a runner.** The repository is public: a pull request from a stranger can change a workflow, and a runner does whatever the workflow says. A test fails if a workflow asks for a runner of ours, or uses an event such as `pull_request_target` that gives a stranger's pull request the rights of this repository.

## Deploy or roll back an image on another server

AWS does this by itself. For a server with Docker Compose, every release has an artifact `release-app-<commit>` with one line, kept for 90 days:

```
BLOODCAST_IMAGE=ghcr.io/<owner>/<repo>@sha256:...
```

Copy it into the settings file on the server, then run `docker compose pull` and `docker compose up -d --no-build`. To roll back, use the line of an earlier release. This changes the code only: pause the schedule and back up the data first, as in [van-hanh.md](van-hanh.md).

The package is private (checked on 27/12/2026), so the server must sign in to GHCR.

## Grafana

Our Grafana image is optional and **not released**. Run `docker-check` on the branch to scan it. The `test` job checks dashboard queries on the stock Grafana image used by AWS. Package upgrades in our Dockerfile only affect the custom image. To upgrade Grafana on AWS, the operator must update `grafana_image` in `infra/ecs/task/main.tf`, review `terraform plan -out=demo.tfplan` and run `terraform apply demo.tfplan` from `infra/ecs`.

On 28/12/2026, `docker-check` still fails on two HIGH CVEs in the Tempo dependency compiled into Grafana 12.4.18 (CVE-2026-21728 and CVE-2026-28377) and four in the signed SQLite plugin 4.1.3 (CVE-2026-97044, -97048, -97049 and -97053).

To release it again, add a job like `publish-app` with `image: grafana` to `ci.yml`. Both CPU types must pass the scan first.

### Upgrade Grafana or its plugin

Change the tag and digest in `docker/grafana/Dockerfile`, or `PLUGIN_VERSION` and `PLUGIN_SHA256`. Stay on 12.4 (supported until 24/05/2027): version 13 moves dashboards to a new storage, and its guide warns of "database is locked" with SQLite.

`tools/smoke_grafana.py` checks the built image. Two things need a person:

1. **Appearance:** open the three dashboards in both versions, on the same store, and compare.
2. **The existing volume:** Grafana upgrades `grafana-data` at the first start, and `./demo backup` does not include it. Copy it first; to go back, restore the copy **and** the earlier digest together. This has not been rehearsed yet.

   ```bash
   docker compose stop grafana
   docker compose cp grafana:/var/lib/grafana ./data/backups/grafana-before-upgrade
   ```

## Not covered

- `terraform validate` in CI: it would download the AWS provider (178 MB) in every run.
- Shared Terraform state, needed before more than one person applies.
- Hospital data, which must not go to any of these environments.
