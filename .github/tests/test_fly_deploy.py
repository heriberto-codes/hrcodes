import json
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
RUN_SHA = "a" * 40
REPOSITORY = "example/hrcodes"
IMAGE_LABEL = f"git-{RUN_SHA}-123-2"
IMAGE = f"registry.fly.io/hrcodes:{IMAGE_LABEL}"
DIGEST = "sha256:" + "b" * 64
OTHER_DIGEST = "sha256:" + "c" * 64
DEPLOYED_IMAGE = f"registry.fly.io/hrcodes@{DIGEST}"
RELEASE = {"id": "release-id", "version": 5, "image_ref": DEPLOYED_IMAGE}
RELEASE_STEPS = ("build_release", "resolve_release_image", "confirm_main", "deploy_release")


def manifest_entry(architecture, digest):
    return {"platform": {"os": "linux", "architecture": architecture}, "digest": digest}


class TestFlyDeploy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workflow_path = ROOT / ".github/workflows/fly-deploy.yml"
        with workflow_path.open(encoding="utf-8") as source:
            # Preserve workflow keys such as `on` as strings.
            cls.workflow = yaml.load(source, Loader=yaml.BaseLoader)
        cls.deploy = cls.workflow["jobs"]["deploy"]
        cls.steps = {step["id"]: step for step in cls.deploy["steps"] if "id" in step}

    def test_workflow_actions_are_pinned_to_full_commit_shas(self):
        action_refs = [
            (job_id, step_number, step["uses"])
            for job_id, job in self.workflow["jobs"].items()
            for step_number, step in enumerate(job.get("steps", ()), start=1)
            if "uses" in step
        ]
        self.assertTrue(action_refs, "Expected action steps in the Fly deploy workflow")
        for job_id, step_number, action_ref in action_refs:
            with self.subTest(job=job_id, step=step_number):
                self.assertRegex(action_ref, r"^[^@\s]+@[0-9a-fA-F]{40}\Z")

    def test_release_requires_passing_main_push_and_rollout_opt_in(self):
        for event in ("push", "pull_request"):
            with self.subTest(event=event):
                self.assertEqual(self.workflow["on"][event]["branches"], ["main"])
        self.assertEqual(self.deploy["needs"], "ci_required")

        guard = self.deploy["if"].strip()
        self.assertTrue(guard.startswith("${{") and guard.endswith("}}"))
        self.assertCountEqual(
            (clause.strip() for clause in guard[3:-2].split("&&")),
            [
                "github.event_name == 'push'",
                "github.ref == 'refs/heads/main'",
                "needs.ci_required.result == 'success'",
                "vars.FLY_PRODUCTION_DEPLOY_ENABLED == 'true'",
            ],
        )
        self.assertEqual(self.deploy["environment"], "production")
        concurrency = self.deploy["concurrency"]
        self.assertEqual(concurrency["group"], "deploy-group")
        self.assertEqual(concurrency["cancel-in-progress"], "false")
        self.assertEqual(concurrency["queue"], "max")

    def test_releases_the_digest_resolved_for_the_checked_out_run(self):
        checkout = self.steps["checkout_release"]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
        self.assertEqual(checkout["with"]["ref"], "${{ github.sha }}")
        self.assertEqual(
            self.steps["resolve_release_image"]["env"]["RELEASE_IMAGE"],
            "${{ steps.build_release.outputs.image }}",
        )
        self.assertEqual(
            self.steps["deploy_release"]["env"]["RELEASE_DIGEST"],
            "${{ steps.resolve_release_image.outputs.digest }}",
        )

        results, calls, output, summary = self.run_release()
        self.assertEqual([result.returncode for result in results], [0, 0, 0, 0])
        self.assertEqual(output, f"image={IMAGE}\ndigest={DIGEST}\n")
        self.assertEqual(json.loads(results[-1].stdout), RELEASE)
        self.assertIn(RUN_SHA, summary)
        self.assertIn(IMAGE, summary)
        self.assertIn(DIGEST, summary)
        self.assertEqual(
            calls[:2],
            [
                "flyctl deploy --config fly.toml --remote-only --build-only --push"
                f" --image-label {IMAGE_LABEL}",
                "flyctl auth docker",
            ],
        )
        self.assertTrue(calls[2].startswith(f"docker buildx imagetools inspect {IMAGE} "))
        self.assertEqual(
            calls[3:],
            [
                f"gh api repos/{REPOSITORY}/git/ref/heads/main --jq .object.sha",
                f"flyctl deploy --config fly.toml --image {DEPLOYED_IMAGE}",
            ],
        )

    def test_resolves_only_the_linux_amd64_manifest_from_an_index(self):
        manifest = {
            "digest": OTHER_DIGEST,
            "manifests": [
                manifest_entry("arm64", OTHER_DIGEST),
                manifest_entry("amd64", DIGEST),
            ],
        }
        results, calls, output, _ = self.run_release(manifest=manifest)
        self.assertEqual([result.returncode for result in results], [0, 0, 0, 0])
        self.assertEqual(output, f"image={IMAGE}\ndigest={DIGEST}\n")
        self.assertEqual(
            calls[-1], f"flyctl deploy --config fly.toml --image {DEPLOYED_IMAGE}"
        )

    def test_invalid_or_ambiguous_image_digest_blocks_deployment(self):
        ambiguous = {"manifests": [
            manifest_entry("amd64", DIGEST), manifest_entry("amd64", OTHER_DIGEST),
        ]}
        for manifest in ({"digest": "invalid"}, ambiguous):
            with self.subTest(manifest=manifest):
                results, calls, output, _ = self.run_release(manifest=manifest)
                self.assertEqual(len(results), 2)
                self.assertEqual(results[0].returncode, 0)
                self.assertNotEqual(results[1].returncode, 0)
                self.assertEqual(output, f"image={IMAGE}\n")
                self.assertTrue(calls[-1].startswith("docker buildx imagetools inspect "))

    def test_rejects_unverified_image_output(self):
        invalid_outputs = {
            "wrong tag": f"image: registry.fly.io/hrcodes:git-{RUN_SHA}-123-1",
            "missing tag": "Build succeeded",
            "duplicate tag": f"image: {IMAGE}\nimage: {IMAGE}",
        }
        for case, build_output in invalid_outputs.items():
            with self.subTest(case=case):
                results, calls, output, _ = self.run_release(build_output=build_output)
                self.assertEqual([result.returncode for result in results], [1])
                self.assertIn(
                    "Fly did not report the expected release image", results[0].stdout
                )
                self.assertEqual(output, "")
                self.assertEqual(len(calls), 1)

    def test_build_error_blocks_release_even_if_a_tag_was_printed(self):
        results, calls, output, _ = self.run_release(build_status=23)
        self.assertEqual([result.returncode for result in results], [23])
        self.assertEqual(output, "")
        self.assertEqual(len(calls), 1)

    def test_release_requires_verifying_the_current_tip_of_main(self):
        for main_sha, lookup_status, expected_status in (
            ("b" * 40, 0, 1),
            (RUN_SHA, 17, 17),
        ):
            with self.subTest(main_sha=main_sha, lookup_status=lookup_status):
                results, calls, _, _ = self.run_release(
                    main_sha=main_sha, lookup_status=lookup_status
                )
                self.assertEqual(
                    [result.returncode for result in results], [0, 0, expected_status]
                )
                self.assertEqual(len(calls), 4)
                self.assertTrue(calls[-1].startswith("gh api "))

    def test_migration_failure_fails_release(self):
        with (ROOT / "fly.toml").open("rb") as source:
            fly_config = tomllib.load(source)
        self.assertEqual(
            fly_config["deploy"]["release_command"], "python manage.py migrate --noinput"
        )

        results, calls, _, _ = self.run_release(deploy_status=42)
        self.assertEqual([result.returncode for result in results], [0, 0, 0, 42])
        self.assertEqual(
            calls[-1], f"flyctl deploy --config fly.toml --image {DEPLOYED_IMAGE}"
        )

    def test_verification_runs_before_attempt_specific_artifact_upload(self):
        ordered_steps = [step["id"] for step in self.deploy["steps"] if "id" in step]
        release_steps = (*RELEASE_STEPS, "verify_release", "retain_release")
        self.assertEqual(
            [step for step in ordered_steps if step in release_steps], list(release_steps)
        )

        verify = self.steps["verify_release"]
        self.assertEqual(verify["run"], "python3 scripts/verify_fly_release.py")
        self.assertEqual(
            verify["env"]["RELEASE_IMAGE"], "${{ steps.build_release.outputs.image }}"
        )
        self.assertEqual(
            verify["env"]["RELEASE_DIGEST"],
            "${{ steps.resolve_release_image.outputs.digest }}",
        )
        retain = self.steps["retain_release"]
        for step in (verify, retain):
            self.assertNotIn("if", step)
            self.assertEqual(step.get("continue-on-error", "false"), "false")
        self.assertTrue(retain["uses"].startswith("actions/upload-artifact@"))
        self.assertEqual(
            retain["with"]["name"],
            "hrcodes-verified-production-release-${{ github.run_id }}-${{ github.run_attempt }}",
        )
        self.assertEqual(retain["with"].get("overwrite", "false"), "false")
        self.assertEqual(retain["with"]["path"], "${{ runner.temp }}/verified-fly-release.json")
        self.assertEqual(retain["with"]["if-no-files-found"], "error")

    def test_failed_verification_reports_commit_image_and_phase(self):
        report = self.deploy["steps"][-1]
        self.assertEqual(report["if"], "${{ failure() }}")
        self.assertEqual(self.deploy["permissions"]["actions"], "read")
        phase = "Fly revision or live verification"
        self.assertIn(
            f"steps.verify_release.outcome == 'failure' && '{phase}'",
            report["env"]["FAILED_PHASE"],
        )

        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            calls = workspace / "calls"
            summary = workspace / "summary"
            self.write_stub(workspace / "python3", "exit 0\n")
            env = {
                "PATH": directory,
                "CALL_LOG": str(calls),
                "GITHUB_STEP_SUMMARY": str(summary),
                "GITHUB_SHA": RUN_SHA,
                "RELEASE_IMAGE": IMAGE,
                "FAILED_PHASE": phase,
            }
            result = self.run_step(report, env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                calls.read_text().splitlines(),
                ["python3 scripts/verify_fly_release.py report-failure"],
            )
            report_text = summary.read_text()
            for value in ("Release failed", RUN_SHA, IMAGE, phase):
                self.assertIn(value, report_text)

    def run_release(
        self,
        *,
        build_output=f"image: {IMAGE}",
        build_status=0,
        manifest=None,
        main_sha=RUN_SHA,
        lookup_status=0,
        deploy_status=0,
    ):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            calls = workspace / "calls"
            output = workspace / "output"
            summary = workspace / "summary"
            for file in (calls, output, summary):
                file.touch()
            for command in ("tee", "awk", "mktemp", "jq", "rm"):
                executable = shutil.which(command)
                self.assertIsNotNone(executable, f"Test harness requires {command}")
                (workspace / command).symlink_to(executable)
            self.write_stub(
                workspace / "flyctl",
                'if [[ " $* " == *" --build-only "* ]]; then\n'
                '  printf "%s\\n" "$BUILD_OUTPUT" >&2\n'
                '  exit "$BUILD_STATUS"\n'
                'fi\n'
                'if [[ "$1" == auth ]]; then exit 0; fi\n'
                'if [[ "$DEPLOY_STATUS" == 0 && "$FLY_EMIT_RELEASE_JSON" == 1 ]]; then\n'
                '  printf "%s\\n" "$RELEASE_JSON"\n'
                'fi\n'
                'exit "$DEPLOY_STATUS"\n',
            )
            self.write_stub(workspace / "docker", 'printf "%s\\n" "$REGISTRY_MANIFEST"\n')
            self.write_stub(
                workspace / "gh",
                'printf "%s\\n" "$MAIN_SHA"\nexit "$LOOKUP_STATUS"\n',
            )
            if manifest is None:
                manifest = {"digest": DIGEST}
            fly_json = self.steps["deploy_release"]["env"]["FLY_EMIT_RELEASE_JSON"]
            env = {
                "PATH": directory,
                "RUNNER_TEMP": directory,
                "GITHUB_SHA": RUN_SHA,
                "GITHUB_RUN_ID": "123",
                "GITHUB_RUN_ATTEMPT": "2",
                "GITHUB_REPOSITORY": REPOSITORY,
                "GITHUB_OUTPUT": str(output),
                "GITHUB_STEP_SUMMARY": str(summary),
                "CALL_LOG": str(calls),
                "BUILD_OUTPUT": build_output,
                "BUILD_STATUS": str(build_status),
                "REGISTRY_MANIFEST": json.dumps(manifest),
                "MAIN_SHA": main_sha,
                "LOOKUP_STATUS": str(lookup_status),
                "DEPLOY_STATUS": str(deploy_status),
                "RELEASE_JSON": json.dumps(RELEASE),
                "FLY_EMIT_RELEASE_JSON": fly_json,
            }

            results = []
            for step_id in RELEASE_STEPS:
                step = self.steps[step_id]
                self.assertNotIn("if", step, step["name"])
                self.assertEqual(step.get("continue-on-error", "false"), "false")
                result = self.run_step(step, env)
                results.append(result)
                if result.returncode:
                    break
                outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
                if step_id == "build_release":
                    env["RELEASE_IMAGE"] = outputs["image"]
                elif step_id == "resolve_release_image":
                    env["RELEASE_DIGEST"] = outputs["digest"]
                elif step_id == "deploy_release":
                    self.assertEqual(
                        (workspace / "fly-deployed-release.log").read_text(), result.stdout
                    )

            return (
                results,
                calls.read_text().splitlines(),
                output.read_text(),
                summary.read_text(),
            )

    @staticmethod
    def run_step(step, env):
        shell = ["/bin/bash", "--noprofile", "--norc", "-e"]
        if step.get("shell") == "bash":
            shell.extend(["-o", "pipefail"])
        return subprocess.run(
            shell, input=step["run"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=10
        )

    @staticmethod
    def write_stub(path, body):
        path.write_text(
            '#!/bin/bash\n'
            '{ printf "%s" "${0##*/}"; printf " %q" "$@"; printf "\\n"; } '
            '>> "$CALL_LOG"\n'
            + body
        )
        path.chmod(0o700)
