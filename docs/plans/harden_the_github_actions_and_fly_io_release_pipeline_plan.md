# Harden the GitHub Actions and Fly.io release pipeline

## 1. Architecture grounding

Hroman Codes serves Django templates through Gunicorn on Fly.io, with PostgreSQL in production and isolated SQLite in CI. The release workflow builds the image, deploys the resolved digest, and verifies the release and public HTTPS responses. The architecture snapshot describes the older push-only deploy with runner-side static collection and AWS variables. The current workflow runs PR and push CI, collects static assets in Docker, and reads the Fly deploy token from the `production` environment. Use the workflow as the release contract. [Architecture](../../architecture.md) · [Repository map](../../repo_map.md) · [Workflow](../../.github/workflows/fly-deploy.yml)

## 2. Requirements grounding

Feature slug `harden_the_github_actions_and_fly_io_release_pipeline`. The selected backlog item covers three security findings. Pin workflow actions to reviewed commits, retire confirmed-unused repository credentials, and require independent review of release changes when a second maintainer is available. The existing CI/CD rollout establishes the production gates and release verification criteria for this follow-up. [Selected backlog item](../backlog.md#architecture-improvements) · [CI/CD implementation plan](hrcodes_ci_cd_plan.md)

## 3. Technology stack

GitHub Actions on Ubuntu, Python 3.13, Django 5.1.2, Gunicorn, Docker, and Fly.io. The workflow installs flyctl `0.5.36` and uses the app-scoped deployment token for `hrcodes`. [Dependencies](../../requirements.txt) · [Workflow](../../.github/workflows/fly-deploy.yml) · [Fly configuration](../../fly.toml)

## 4. Files and settings impacted

- `.github/workflows/fly-deploy.yml` for the action references.
- `.github/CODEOWNERS` for release ownership if an eligible second maintainer is available.
- Repository Actions secrets, the existing `main` ruleset, and provider-side records for individually approved credential retirements.
- `.github/tests/test_fly_deploy.py`, `.github/tests/test_verify_fly_release.py`, and `scripts/verify_fly_release.py` provide existing validation and release evidence.

## 5. Data and database

Keep CI on isolated SQLite. Production stays on the current PostgreSQL connection and uses the existing Fly release migration command. Confirm whether the legacy GitHub database entry shares a credential with the running app before treating the provider credential as unused. [Fly configuration](../../fly.toml)

## 6. API endpoints

Reuse the existing production HTTPS checks on `https://heriberto.codes/` and its linked first-party stylesheet. [Release verifier](../../scripts/verify_fly_release.py)

## 7. Frontend components

The homepage template and linked stylesheet are the live verification targets. [Base template](../../templates/base.html)

## 8. Implementation approach

Pin every checkout, Python setup, Fly CLI setup, and artifact upload reference in the workflow to a full commit SHA from the action’s upstream repository. Prefer the resolved commits from a successful hosted run once their provenance is confirmed. Retain the existing action inputs, including the explicit flyctl version. Validate on a protected PR before an authorized merge triggers deployment. [GitHub action pinning](https://docs.github.com/en/actions/reference/security/secure-use#using-third-party-actions)

Inventory the legacy Fly, database, Django, Sentry, and AWS entries in GitHub repository Actions settings. Compare the current workflow references with eligible branches, other known automation, and available provider metadata. Record each entry’s known consumers, credential identity, and proposed disposition using names and metadata only. Obtain explicit authorization for the exact retirement list. Delete GitHub entries confirmed unused and revoke a provider credential only when its identity and lack of consumers are confirmed. Verify the separate `production` environment token and required Fly runtime secret names after cleanup. [GitHub secret scope](https://docs.github.com/en/actions/reference/security/secrets#naming-your-secrets) · [Fly token management](https://docs.fly.io/security/tokens)

If a second maintainer can review release PRs, use `.github/CODEOWNERS` to cover the Fly workflow, release verifier, and ownership file. Land the file through a protected PR, then enable code-owner review on the existing `main` ruleset with authorization. GitHub uses the base branch’s ownership file for PR review, so validate enforcement after the file lands. [GitHub code ownership](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners) · [Ruleset review options](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets#require-a-pull-request-before-merging)

## 9. Risks and edge cases

- A correctly formatted SHA can point to the wrong repository or action revision. Verify upstream provenance and check the versions that hosted jobs actually load.
- A GitHub secret name cannot establish the underlying provider identity or whether it is shared with production. Defer uncertain entries and record which evidence is missing.
- Enabling review without an eligible independent owner can block release PRs. Confirm repository write access, reviewer availability, and ruleset behavior before enforcing it.

## 10. Security considerations

Preserve the `main`-only deployment environment, read-only CI permissions, required `CI required checks` result, and empty ruleset bypass list. Use the app-scoped Fly token from the production environment and keep credential values out of diffs, logs, and reported evidence. Obtain explicit authorization before any merge that triggers a production release or any credential retirement. [Deploy gate](../../.github/workflows/fly-deploy.yml#L100) · [Repository guidelines](../../agents.md)

## 11. Testing strategy

- Check every `uses:` entry in the workflow for a verified full upstream SHA and run the existing workflow and verifier unit tests from `.github/tests/`.
- On the protected PR, confirm Django validation, the full Django suite, the Docker build, and `CI required checks` pass while the production job is skipped. For the authorized production run, confirm the merged SHA, Fly image and serving Machines, homepage, linked stylesheet, and `verified-fly-release.json` artifact.
- After credential retirement, compare the approved removal list with GitHub and provider metadata. Verify the production environment token and required Fly runtime secret names are present, and confirm public HTTPS health.
- If code-owner review is enabled, check the effective `main` ruleset and confirm a PR touching an owned path requires an independent owner’s approval even after CI passes. Confirm the existing required CI and no-bypass controls are still effective.

## 12. Assumptions and unresolved questions

The prior review established which repository secret names exist. Their validity, provider identities, and other consumers require implementation-time evidence. Reviewer availability is unconfirmed. If there is only one maintainer, record the deferred review control and the condition for enabling it. Use the deployed `main` revision as the workflow baseline and recheck it before implementation.

## 13. Step-by-step plan

- [x] Pin every action reference in `.github/workflows/fly-deploy.yml` to a verified upstream commit SHA.
- [x] Validate `.github/workflows/fly-deploy.yml` on a protected PR and verify the first production run after the maintainer authorizes merging it to `main`.
- [x] Inventory legacy GitHub repository Actions secrets against `.github/workflows/fly-deploy.yml`, other known consumers, and provider metadata to identify which entries and credentials can be retired safely.
- [x] With explicit authorization, retire the confirmed-unused GitHub repository Actions secrets and attributable provider credentials, then verify the `production` environment token and Fly runtime secret names.
- [x] If an eligible second maintainer is available, land `.github/CODEOWNERS` for `.github/workflows/fly-deploy.yml`, `scripts/verify_fly_release.py`, and `.github/CODEOWNERS` through an authorized protected PR. If no reviewer is available, record that dependency in the step evidence.
- [x] Once `.github/CODEOWNERS` is active on `main` and a second maintainer is available, enable authorized code-owner review in the existing `main` ruleset and verify the approval gate. If the reviewer condition is unmet, verify and report the deferred safeguard.
