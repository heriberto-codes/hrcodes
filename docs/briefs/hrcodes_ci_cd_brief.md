# Hroman Codes CI/CD

status: approved
feature_slug: hrcodes_ci_cd
requirements_owner: turtle-ci-cd
approved_on: 2026-12-20
approval_note: The maintainer explicitly approved the consolidated CI/CD brief for implementation planning.

## Goal and users

Give the Hroman Codes maintainer reliable feedback on Django changes before they reach the public portfolio, and make it clear which revision is eligible to release to the existing Fly.io app.

## Scope

Repository-wide CI and production releases for the single Hroman Codes Django app. The draft uses the existing GitHub Actions and Fly.io setup as its baseline. It covers pull request checks, the production trigger, build and migration behavior, post-deployment verification, and recovery.

## Exclusions

This assessment covers requirements only. Workflow changes, branch settings, credential changes, infrastructure, and deployments belong to later work. The first pass covers the existing production app. A staging environment remains a separate decision if needed.

## Behavior and ownership

### Current setup

- The repository's only checked-in Actions workflow runs on a push to `main`. It installs dependencies, collects static files, and calls Fly.io to build and deploy. The workflow contains neither a pull request test job nor a Django test step.
- The production Dockerfile uses Python 3.13 by default, collects static assets, and starts Gunicorn. The Fly.io configuration runs Django migrations as a release command. The checked-in Fly configuration has no explicit HTTP health check.
- During the preceding Turtle AI update, Django's bare test command found zero tests in this checkout. Running the test modules explicitly covered `pages`, `blog`, and `archive` and passed all 146 tests. This was a local result from that task. This assessment did not rerun the tests or inspect hosted run history.
- GitHub reports that the repository is public, `main` is the default branch, and `main` has no classic branch protection or active ruleset rules as of December 20, 2026. The connected GitHub account has repository admin access.
- Fly.io listed `hrcodes-db` as a deployed unmanaged Postgres app. Its database roles included `hrcodes`, the expected role for the attached Hroman Codes app. On December 20, 2026, Fly.io listed five snapshots for the database volume. The newest had status `created`, was taken at 13:40 UTC that day, and had five-day retention.

### Confirmed checks, merge policy, release trigger, and failure handling

- On December 20, 2026, the maintainer chose automatic deployment to Fly.io when the required checks pass for the exact revision pushed to `main`, including through a pull request merge. Pull requests run CI without deploying production. A failed, skipped, or missing required check blocks deployment for that revision.
- The maintainer chose both Django validation and a production Docker build as required CI checks. On pull requests targeting `main` and on pushes to `main`, run `python manage.py check`, the full Django test suite, and a build with the checked-in production Dockerfile. This build exercises Django's `collectstatic`. The release retains Django's existing Fly.io migration command.
- The maintainer chose to require a pull request with all required CI checks passing for every change to `main`. GitHub branch protection must block direct pushes and block merges with failed or missing required checks, including for maintainers.
- The maintainer chose to have GitHub mark the release failed if the live-site checks fail and leave recovery to a separate decision. The failure result must identify the affected commit and release, the failed verification, and the last known-good image when available. Codex can investigate and recommend a fix or rollback when asked. The maintainer authorizes any change to production after reviewing the available evidence.
- The maintainer confirmed that Fly.io currently hosts both the application and its PostgreSQL database.

### Implementation requirements

- Confirm a CI entry point that reliably discovers all app tests and fails when discovery is empty. Use the production Python version and isolated test settings without production credentials. Build the image in CI without production credentials.
- Establish the required check names from a successful GitHub Actions run before enabling and verifying the merge rule.
- Track the source revision and deployed image or Fly release identifier together. Keep the existing migration step and treat a failed build or migration as a failed release.
- After deployment, verify the expected revision on Fly.io, request the production homepage at `https://heriberto.codes/`, and load the site stylesheet linked by the rendered homepage. Both HTTP requests should succeed. Before choosing a prior image, verify that it works with any database migrations already applied. Confirm recovery with the same revision and live-site checks.
- When data recovery is needed, an authorized Fly.io operator should verify the latest usable recovery point and the potential loss of writes after that point. Restore the chosen snapshot to a separate volume and validate the recovered database before any production cutover. A cutover requires separate authorization.

## Acceptance criteria

- A pull request targeting `main` shows results for Django validation, the full Django test suite, and the production Docker build. A failing Django check, empty test discovery, test failure, or build failure prevents CI from passing.
- GitHub accepts changes to `main` only through pull requests with passing required checks. A direct push or a merge with a failed or missing check is rejected.
- A push to `main` deploys the checked revision automatically after all required checks pass. A failed, skipped, or missing check blocks that deployment.
- Release output identifies the source revision, the deployed image or release, and the live-site check outcome. Build, migration, and live-site check failures remain visible as failures. A failed live-site check ends the workflow with a failed result and requires a separate recovery decision.
- Recovery guidance identifies a prior image and explains how to confirm schema compatibility or recover from a Fly volume snapshot. Releasing a prior image alone leaves database state as it is.

## Constraints

- CI runs with isolated settings. Production uses its existing Fly.io application and environment-backed configuration. Runtime variables include `DATABASE_URL`, `SECRET_KEY`, and `SENTRY_DSN`. The current release workflow also references AWS-related variables and `FLY_API_TOKEN`. Check which variables the release truly needs before choosing where each should be available. The production credential should be scoped to deployment of the target app.
- Public repository visibility and connected admin access are confirmed. The repository settings needed for the confirmed merge policy belong to implementation. Verify the Fly deployment token scope before enabling production deployment.
- Fly.io's listed volume snapshots establish available recovery points at the time of inspection. An actual restoration and any independent database backups remain unverified. Before any restore, verify the operator's permissions and the selected snapshot.

## Open questions

- None. The first release and any recovery exercise remain subject to the prerequisites above.

## References

- [Existing GitHub Actions workflow](../../.github/workflows/fly-deploy.yml), [Dockerfile](../../Dockerfile), and [Fly.io configuration](../../fly.toml)
- [GitHub protected branches and required checks](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)
- [GitHub Actions job prerequisites](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-jobs#defining-prerequisite-jobs)
- [Django management commands](https://docs.djangoproject.com/en/5.1/ref/django-admin/)
- [Fly.io GitHub Actions deployment and tokens](https://fly.io/docs/launch/continuous-deployment-with-github-actions/)
- [Fly.io rollback and database migration limits](https://fly.io/docs/blueprints/rollback-guide/)
- [Unmanaged Fly Postgres](https://docs.fly.io/unmanaged-postgres) and [Fly volume snapshot recovery](https://fly.io/docs/volumes/snapshots/#restore-a-volume-from-a-snapshot)
