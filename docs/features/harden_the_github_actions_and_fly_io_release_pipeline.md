# Harden the GitHub Actions and Fly.io Release Pipeline

## Summary

- Pinned checkout, Python setup, Fly CLI setup, and artifact upload to full upstream commit SHAs in the release workflow. The Fly CLI version remains `0.5.36`. [Released changes](https://github.com/heriberto-codes/hrcodes/pull/4/files)
- Removed seven legacy repository-level GitHub Actions secret entries after maintainer approval. GitHub reported zero repository-level entries, and Fly.io reported the same eight deployed runtime secret names after the cleanup. [Credential inventory and retirement result](../release_credential_inventory.md#retirement-result)
- All six plan steps and the matching backlog item are checked. The verification and engineer checkpoint passed, and the final test confirmed the plan's conditions for deferring code-owner approval. [Completed plan](../plans/harden_the_github_actions_and_fly_io_release_pipeline_plan.md#13-step-by-step-plan) · [Backlog](../backlog.md#architecture-improvements)

## Architecture Impact

- The released code diff is limited to action references in `.github/workflows/fly-deploy.yml`. CI still aggregates Django configuration validation, the Django test suite, and the Docker build into `CI required checks`. Production still deploys the resolved image digest from `main` and verifies the live release before uploading recovery evidence. [Deployed workflow](https://github.com/heriberto-codes/hrcodes/blob/5b46bc812402e4e0a0abf0345eecba8c8784b8cf/.github/workflows/fly-deploy.yml)

## Decisions

- Keep the app-scoped `FLY_API_TOKEN` in the `production` environment, which permits deployments from `main` only. Retire provider credentials only after confirming their identities and consumers. [Credential inventory](../release_credential_inventory.md)
- Keep the existing `Require CI on main` ruleset active. It requires a pull request and a passing `CI required checks` result, has no bypass actors, and requires zero approving reviews. [Main ruleset](https://github.com/heriberto-codes/hrcodes/rules/30082621)

## Test Impact

- Hosted CI passed for release commit `5b46bc8`. The final plan step used read-only GitHub checks to confirm that `main` had no `CODEOWNERS` file, the ruleset left code-owner approval disabled, and only one collaborator had write access or higher. The released diff adds no tests. [Hosted run](https://github.com/heriberto-codes/hrcodes/actions/runs/50900583537) · [Completed plan](../plans/harden_the_github_actions_and_fly_io_release_pipeline_plan.md#13-step-by-step-plan)

## Deployment Notes

- PR #4 shipped as `5b46bc8`. Its production run succeeded, including the release, homepage, and stylesheet verification steps and the upload of `verified-fly-release.json`. [Merged PR](https://github.com/heriberto-codes/hrcodes/pull/4) · [Production run](https://github.com/heriberto-codes/hrcodes/actions/runs/50900583537)

## Follow-ups / Accepted Risks

- Defer mandatory code-owner approval until a second eligible maintainer can review independently. Land `.github/CODEOWNERS` on `main`, then enable the approval rule with authorization and verify that CI and code-owner approval each block a release PR independently. [Review plan](../plans/harden_the_github_actions_and_fly_io_release_pipeline_plan.md#11-testing-strategy)
- Provider-side revocation remains deferred until the legacy credentials can be attributed and their remaining consumers checked. [Retirement result](../release_credential_inventory.md#retirement-result)
- The pinned Fly setup action downloads the Fly CLI archive without checking it against an expected digest. The security review identified digest verification as a follow-up. [Pinned setup action source](https://github.com/superfly/flyctl-actions/blob/bbcd1a56a152a17ba6a0f72011ea586b7364cbaa/setup-flyctl/src/main.ts#L21-L46)
