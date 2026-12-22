# Hroman Codes CI/CD Implementation Plan

## 1. Architecture grounding

Django serves the public site through URL routes, views, and templates. The project has no public JSON API. Django admin uses Django authentication and sessions. The app uses SQLite locally and PostgreSQL on Fly.io. Gunicorn serves the Docker image, with WhiteNoise and Fly.io serving static files. This plan works at the test and release boundaries. [Architecture](../../architecture.md), [repository map](../../repo_map.md)

The architecture notes describe a homepage based on recent posts and a GET blog-like action. The current homepage is a `FormView` with curated published insights and inquiry handling, and likes require POST. Use the current code when running and interpreting the suite. [Homepage view](../../apps/pages/views.py), [blog views](../../apps/blog/views.py)

## 2. Approved requirements

Feature slug `hrcodes_ci_cd`. Backlog item “Require passing CI checks for changes to `main` and automate verified Fly.io releases.” Every change to `main` requires a passing pull request. CI runs Django validation, the full test suite, and the production Docker build on both pull requests and pushes to `main`. A passing push run can deploy its own revision. Release success requires the expected Fly.io revision and successful HTTPS requests for the homepage and its linked stylesheet. A verification failure fails the release and leaves the recovery decision to the maintainer. [Approved brief](../briefs/hrcodes_ci_cd_brief.md), [backlog](../backlog.md)

## 3. Technology stack

Django 5.1.2 and its built-in test runner, Python 3.13, the checked-in Dockerfile, GitHub Actions, and Fly.io. The current workflow deploys on every push to `main` and runs a second `collectstatic` outside Docker. The Dockerfile already collects static assets, and `fly.toml` runs `python manage.py migrate --noinput` on release. [Dependencies](../../requirements.txt), [current workflow](../../.github/workflows/fly-deploy.yml), [Dockerfile](../../Dockerfile), [Fly configuration](../../fly.toml)

## 4. Files impacted

- `hrcodes/ci_test_runner.py` adds the nonempty-suite guard to Django's runner.
- `apps/blog/models.py` and `apps/blog/tests/test_blog_model.py` repair and cover the canonical post URL on the `main`-based validation branch.
- `.github/workflows/fly-deploy.yml` defines CI, release gating, deployment, and release results.
- `scripts/verify_fly_release.py` checks the Fly release identity and the two live HTTP responses.
- GitHub repository settings hold the rule for `main` and the production deployment credential. `Dockerfile`, `.dockerignore`, `fly.toml`, `hrcodes/settings.py`, and `templates/base.html` supply existing contracts for the checks.

## 5. Data and database

Use isolated SQLite for CI. Production keeps the existing `hrcodes-db` PostgreSQL instance and Fly release migration command. This feature introduces no schema changes.

## 6. API endpoints

Use the existing `GET https://heriberto.codes/` and the first-party stylesheet it links. Resolve the stylesheet URL from the returned HTML, preserving query strings and supporting hashed static filenames.

## 7. Frontend components

Read the global stylesheet declaration from the rendered output of `templates/base.html`. The release probe checks the delivered HTML and CSS.

## 8. Implementation approach

The full suite on the `main`-based validation branch exposed a pre-existing `NoReverseMatch` in `Post.get_absolute_url()`. Reuse the development checkout's method, which passes the saved post's `pk` and `slug` to the existing `blog_detail` route. Keep the model repair and its regression test limited to that URL contract.

1. Run Django test discovery from the repository root with `--top-level-directory .` and directory labels `apps/archive`, `apps/blog`, and `apps/pages`. Extend `DiscoverRunner.build_suite()` to fail when the suite is empty. Planning-time discovery on Python 3.13.0 found 146 tests across all ten modules with these directory labels. Dotted package labels failed in this checkout because `apps` is a namespace package. New tests in the existing apps should be picked up automatically. [Django test runner API](https://docs.djangoproject.com/en/5.1/topics/testing/advanced/#defining-a-test-runner)
2. Give Django validation, Django tests, and the Docker build stable job names. Add a required summary job that runs after those jobs and succeeds only when all three results are `success`. GitHub can accept a skipped job as a successful required check, so explicitly evaluate each result. Configure an active `main` ruleset that requires a pull request and the summary check observed on a green run, with GitHub Actions as the expected source and an empty bypass list. [GitHub required checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks), [GitHub rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)
3. Replace the existing release job in the same workflow. Restrict it to successful pushes to `main` and check out that run's exact SHA. Retain Fly's remote build using that checkout, tag the candidate with the SHA and run attempt, then deploy the returned image reference. Run migrations via `fly.toml`. Serialize production releases through verification and guard against an old rerun replacing a newer revision. Keep release activation tied to the approved rollout so the new job and legacy deployment path never run side by side. [GitHub job dependencies](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-jobs), [Fly deploy reference](https://docs.fly.io/flyctl/cmd/fly_deploy)
4. Match the expected image to the completed Fly release and the serving Machines before accepting the live probes. Use bounded retries for startup and redirect handling. Report the commit, image, release, failed phase, and last known-good image when available in the GitHub run summary. Retain the revision, image, and release ID from successful production verification as an Actions artifact that later release jobs can read while it is available. If there is no verified prior image, report that explicitly.

## 9. Risks and recovery

- Preserve the public blog detail path and route name. The regression test must verify the generated URL identifies its saved post by both `pk` and `slug`.
- A successful image build does not prove that migrations or the live site work. Treat failed builds, migrations, image mismatches, and failed probes as release failures. A failed probe can leave the candidate live. Preserve the evidence for a separate maintainer decision.
- For an approved application rollback, identify the prior image from a verified release, confirm it is still available, and compare its schema expectations with migrations applied to production. Redeploy only after reviewing compatibility and the release command. Verify the recovered revision, homepage, and stylesheet again. [Fly rollback guide](https://docs.fly.io/blueprints/rollback-guide)
- For separately authorized data recovery, have a Fly operator verify the usable snapshot, operator permissions, and likely loss of newer writes. Restore to a separate volume and validate the recovered database before requesting production cutover approval. [Fly snapshot guide](https://docs.fly.io/volumes/snapshots)

## 10. Security

Run PR and CI jobs with read-only repository access and no production credentials. Set an isolated SQLite URL, an empty `SENTRY_DSN`, and in-memory email for Django checks and tests. Limit the app-scoped `FLY_API_TOKEN` to the deployment job in the production environment restricted to `main`. Verify runtime environment dependencies and remove unused database, Django, Sentry, and AWS credential references from the workflow. Check live stylesheet URLs and redirects against the production HTTPS origin before fetching them. [Fly token scope](https://docs.fly.io/security/tokens)

## 11. Testing strategy

- On the `main`-based validation branch with the existing test compatibility repairs, run the focused post URL regression on Python 3.13, then run the full Django suite. Continue to hosted pull request validation in the CI workflow step.
- Verify the same entry point discovers all current app tests, fails a deliberately empty suite, propagates failures, and passes the full suite. Run `manage.py check` and build the production Dockerfile with no production secrets.
- On pull requests, verify all three results and the required summary. Exercise failure, skipped, and missing-result handling off production. Read back the active `main` policy and verify a failed or pending pull request is blocked. Confirm direct pushes are disallowed for maintainers through the effective rule and bypass settings.
- Exercise the verifier with controlled release and HTTP responses, including a wrong image, a failed homepage, a missing stylesheet, and a failed CSS request. Use the first authorized rollout to verify the actual merged SHA, Fly image and release, and both live responses. A failed rollout remains failed in GitHub for review.

## 12. Assumptions and unresolved questions

- The first rollout needs a confirmed app-scoped token and explicit maintainer authorization for production deployment or any secret change. The brief records snapshot availability at the time of inspection. Restore execution and independent backups remain unverified.
- Planning verified test discovery only. The full test run, Docker build, GitHub rules, token scope, and live release require implementation-time verification. The CI build validates the Dockerfile and exact source revision, and Fly builds the release candidate from the same SHA using the existing remote build path.

## 13. Step-by-step plan

- [x] Add the nonempty Django test runner in `hrcodes/ci_test_runner.py` and validate discovery of all app tests from repository-relative directory labels.
- [x] Fix `Post.get_absolute_url()` in `apps/blog/models.py` to reverse `blog_detail` with both `pk` and `slug`, and update the regression test in `apps/blog/tests/test_blog_model.py`.
- [x] Add Django validation, the full test suite, the Docker build, and the required summary job to `.github/workflows/fly-deploy.yml` for pull requests targeting `main` and pushes to `main`.
- [x] Gate the production job in `.github/workflows/fly-deploy.yml` on the passing `main` run and ship its exact SHA through a tagged Fly image, preserving the release command in `fly.toml` and keeping production inactive until rollout authorization.
- [x] Add `scripts/verify_fly_release.py` and wire it into `.github/workflows/fly-deploy.yml` to verify revision, homepage, and CSS, fail visibly, and retain the verified image reference for recovery.
- [x] Use the successful pull request run from `.github/workflows/fly-deploy.yml` to configure and verify the active `main` ruleset without bypasses.
- [x] Verify the Fly token scope and rollout prerequisites. After maintainer authorization, merge the protected pull request and verify the first production run of `.github/workflows/fly-deploy.yml` on `main`.
