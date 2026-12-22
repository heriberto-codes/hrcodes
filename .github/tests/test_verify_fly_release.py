import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from http.client import HTTPResponse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/verify_fly_release.py"
REVISION = "a" * 40
DIGEST = "sha256:" + "b" * 64
OLD_DIGEST = "sha256:" + "c" * 64
IMAGE = f"registry.fly.io/hrcodes@{DIGEST}"
OLD_IMAGE = f"registry.fly.io/hrcodes@{OLD_DIGEST}"
RELEASE_ID = "release-id"
HOMEPAGE = "https://heriberto.codes/"
CSS_PATH = "/static/style.0123456789ab.css?v=release"
STYLESHEET = f"{HOMEPAGE.rstrip('/')}{CSS_PATH}"
HTML = f'<link rel="stylesheet" href="{CSS_PATH}">'.encode()
CSS = b"body{color:black}"
RECORD = "verified-fly-release.json"
RELEASES = ("flyctl", "releases", "--app", "hrcodes", "--image", "--json")
MACHINES = ("flyctl", "machine", "list", "--app", "hrcodes", "--json")
API = "repos/example/hrcodes/actions"
ARTIFACTS = ("gh", "api", "--paginate", "--slurp", f"{API}/artifacts?per_page=100")


def http_reply(status, content_type, body=b"", *, length=None, location=None):
    headers = [f"Content-Type: {content_type}"]
    headers.append(f"Content-Length: {len(body) if length is None else length}")
    if location is not None:
        headers.append(f"Location: {location}")
    head = "\r\n".join([f"HTTP/1.1 {status} Test", *headers, "", ""])
    return head.encode() + body


class TestVerifyFlyRelease(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.summary = directory / "summary"
        self.record = directory / RECORD
        self.env = {
            "RUNNER_TEMP": str(directory),
            "GITHUB_STEP_SUMMARY": str(self.summary),
            "GITHUB_SHA": REVISION,
            "GITHUB_RUN_ID": "123",
            "GITHUB_RUN_ATTEMPT": "2",
            "GITHUB_REPOSITORY": "example/hrcodes",
            "GITHUB_REPOSITORY_ID": "321",
            "RELEASE_IMAGE": f"registry.fly.io/hrcodes:git-{REVISION}-123-2",
            "RELEASE_DIGEST": DIGEST,
            "DEPLOY_OUTCOME": "success",
        }
        (directory / "fly-deployed-release.log").write_text(
            json.dumps({"id": RELEASE_ID, "version": 5, "image_ref": IMAGE}) + "\n"
        )
        self.releases = [
            {"ID": RELEASE_ID, "Version": 5, "Status": "complete", "ImageRef": IMAGE},
        ]
        self.machines = [
            {
                "state": "stopped",
                "config": {
                    "image": IMAGE,
                    "services": [{"internal_port": 8000}],
                    "metadata": {"fly_release_id": RELEASE_ID},
                },
                "image_ref": {
                    "registry": "registry.fly.io",
                    "repository": "hrcodes",
                    "digest": DIGEST,
                },
            },
        ]
        self.commands = {RELEASES: self.releases, MACHINES: self.machines}
        self.responses = {
            HOMEPAGE: [http_reply(200, "text/html", HTML)],
            STYLESHEET: [http_reply(200, "text/css", CSS)],
        }
        self.requests = []
        self.enterContext(patch("subprocess.run", side_effect=self.command_response))
        self.enterContext(
            patch("urllib.request.HTTPSHandler.https_open", side_effect=self.https_open)
        )
        self.enterContext(patch("time.sleep"))

    def command_response(self, args, **kwargs):
        response = self.commands[tuple(args)]
        stdout = response if isinstance(response, bytes) else json.dumps(response).encode()
        return subprocess.CompletedProcess(args, 0, stdout=stdout)

    def https_open(self, request):
        url = request.full_url
        self.requests.append(url)
        replies = self.responses[url]
        payload = replies.pop(0) if len(replies) > 1 else replies[0]
        stream = io.BytesIO(payload)
        socket = SimpleNamespace(makefile=lambda *args: stream)
        response = HTTPResponse(socket)
        self.addCleanup(response.close)
        response.begin()
        # Match the response attributes attached by urllib's HTTPS handler.
        response.url = url
        response.msg = response.reason
        return response

    def run_verifier(self, *arguments):
        self.summary.write_text("")
        self.requests.clear()
        with (
            patch.dict(os.environ, self.env, clear=True),
            patch.object(sys, "argv", [str(SCRIPT), *arguments]),
            redirect_stdout(io.StringIO()),
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")

    def assert_verification_failed(self, reason, requests):
        with self.assertRaises(SystemExit) as failed:
            self.run_verifier()
        self.assertEqual(failed.exception.code, 1)
        summary = self.summary.read_text()
        self.assertIn(f"Fly release `{RELEASE_ID}`", summary)
        self.assertIn("Release verification failed", summary)
        self.assertIn(reason, summary)
        self.assertEqual(self.requests, requests)
        self.assertFalse(self.record.exists())

    def test_success_retries_homepage_and_records_the_verified_image(self):
        self.responses[HOMEPAGE].insert(0, http_reply(503, "text/html"))
        self.run_verifier()

        self.assertEqual(self.requests, [HOMEPAGE, HOMEPAGE, STYLESHEET])
        self.assertEqual(
            json.loads(self.record.read_text()),
            {
                "revision": REVISION,
                "image": IMAGE,
                "release_id": RELEASE_ID,
                "release_version": 5,
                "run_attempt": 2,
            },
        )
        summary = self.summary.read_text()
        self.assertIn("Homepage HTTPS probe passed", summary)
        self.assertIn("Stylesheet HTTPS probe passed", summary)

    def test_wrong_release_digest_fails_before_live_probes(self):
        self.releases[0]["ImageRef"] = OLD_IMAGE
        self.assert_verification_failed("Fly release does not reference the candidate digest", [])

    def test_wrong_stopped_machine_digest_fails_even_with_matching_config(self):
        stopped = self.machines[0]
        started = {**stopped, "state": "started", "image_ref": stopped["image_ref"].copy()}
        stopped["image_ref"]["digest"] = OLD_DIGEST
        self.machines.insert(0, started)
        self.assert_verification_failed(
            "serving Machine does not match the candidate release", []
        )

    def test_persistent_homepage_failure_exhausts_retries(self):
        self.responses[HOMEPAGE] = [http_reply(503, "text/html")]
        self.assert_verification_failed("Homepage verification: HTTP 503", [HOMEPAGE] * 4)

    def test_missing_site_stylesheet_fails_live_verification(self):
        html = b'<link rel="stylesheet" href="/static/other.css">'
        self.responses[HOMEPAGE] = [http_reply(200, "text/html", html)]
        self.assert_verification_failed(
            "Homepage did not link the production site stylesheet", [HOMEPAGE]
        )

    def test_failed_or_incomplete_css_fails_live_verification(self):
        cases = (
            (http_reply(404, "text/css"), "HTTP 404"),
            (http_reply(206, "text/css", CSS), "partial HTTP response"),
            (
                http_reply(200, "text/css", CSS, length=len(CSS) + 10),
                "did not match its Content-Length",
            ),
        )
        for reply, reason in cases:
            with self.subTest(reason=reason):
                self.responses[STYLESHEET] = [reply]
                self.assert_verification_failed(reason, [HOMEPAGE] + [STYLESHEET] * 4)

    def test_production_probe_refuses_an_off_origin_redirect(self):
        self.responses[STYLESHEET] = [
            http_reply(302, "text/css", location="https://other.example/static/style.css")
        ]
        self.assert_verification_failed(
            "Redirect left the production HTTPS origin", [HOMEPAGE] + [STYLESHEET] * 4
        )

    def add_artifact(
        self, *, artifact_id, run_id, attempt, image, release, workflow="fly-deploy.yml"
    ):
        artifact = {
            "id": artifact_id,
            "name": f"hrcodes-verified-production-release-{run_id}-{attempt}",
            "expired": False,
            "created_at": f"2026-12-20T01:00:{artifact_id:02}Z",
            "workflow_run": {
                "id": run_id,
                "head_branch": "main",
                "head_repository_id": 321,
                "head_sha": REVISION,
            },
        }
        self.commands[("gh", "api", f"{API}/runs/{run_id}")] = {
            "event": "push",
            "path": f".github/workflows/{workflow}",
        }
        archive = io.BytesIO()
        with ZipFile(archive, "w") as artifact_zip:
            record = {
                "revision": REVISION,
                "image": image,
                "release_id": release,
                "run_attempt": attempt,
            }
            artifact_zip.writestr(RECORD, json.dumps(record))
        self.commands[("gh", "api", f"{API}/artifacts/{artifact_id}/zip")] = archive.getvalue()
        return artifact

    def test_failure_reports_latest_eligible_prior_attempt(self):
        older = self.add_artifact(
            artifact_id=1, run_id=120, attempt=1, image=IMAGE, release="older"
        )
        prior = self.add_artifact(
            artifact_id=2, run_id=123, attempt=1, image=OLD_IMAGE, release="prior"
        )
        current = self.add_artifact(
            artifact_id=3, run_id=123, attempt=2, image=IMAGE, release="current"
        )
        wrong_workflow = self.add_artifact(
            artifact_id=4,
            run_id=122,
            attempt=1,
            image=IMAGE,
            release="unrelated",
            workflow="other.yml",
        )
        self.commands[ARTIFACTS] = [
            {"artifacts": [older, current]},
            {"artifacts": [prior, wrong_workflow]},
        ]

        self.run_verifier("report-failure")

        self.assertIn(
            f"Last verified image `{OLD_IMAGE}` from commit `{REVISION}` and Fly release `prior`",
            self.summary.read_text(),
        )
        self.assertFalse(self.record.exists())

    def test_failed_deploy_reports_recorded_release_and_missing_recovery_evidence(self):
        self.env["DEPLOY_OUTCOME"] = "failure"
        self.releases[0]["Status"] = "failed"
        self.commands[ARTIFACTS] = [{"artifacts": []}]

        self.run_verifier("report-failure")

        summary = self.summary.read_text()
        self.assertIn(f"Fly recorded candidate release `{RELEASE_ID}`", summary)
        self.assertIn("No prior verified production image was found", summary)
        self.assertFalse(self.record.exists())
