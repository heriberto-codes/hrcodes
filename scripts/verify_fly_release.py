"""Verify the deployed Hroman Codes release and report recovery evidence in CI."""

import http.client
import io
import json
import os
import re
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile


APP = "hrcodes"
IMAGE_REPOSITORY = f"registry.fly.io/{APP}"
HOMEPAGE = "https://heriberto.codes/"
ARTIFACT = "hrcodes-verified-production-release"
ARTIFACT_NAME = re.compile(rf"{ARTIFACT}-[0-9]+-[0-9]+")
RECORD_NAME = "verified-fly-release.json"
WORKFLOW = ".github/workflows/fly-deploy.yml"
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
RELEASE_ID = re.compile(r"[A-Za-z0-9_-]+")
STYLESHEET = re.compile(r"/static/style(?:\.[0-9a-f]{12})?\.css")
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_RECORD_BYTES = 4096


class VerificationError(Exception):
    pass


def summary(message):
    print(message, flush=True)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
        output.write(f"{message}\n\n")


def command_output(*command):
    try:
        result = subprocess.run(command, capture_output=True, check=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as error:
        raise VerificationError(f"{command[0]} could not complete the lookup") from error
    return result.stdout


def json_output(*command):
    try:
        return json.loads(command_output(*command))
    except ValueError as error:
        raise VerificationError(f"{command[0]} returned invalid JSON") from error


def retry(phase, check):
    for attempt in range(1, 5):
        try:
            return check()
        except VerificationError as error:
            print(f"{phase} attempt {attempt}/4: {error}", flush=True)
            if attempt == 4:
                raise VerificationError(f"{phase}: {error}") from error
            time.sleep(5)


def fly_releases():
    return json_output("flyctl", "releases", "--app", APP, "--image", "--json") or []


def deployed_release(image_references):
    # The pinned flyctl emits this JSON line only after a successful deployment.
    with (Path(os.environ["RUNNER_TEMP"]) / "fly-deployed-release.log").open(
        encoding="utf-8"
    ) as log:
        for line in log:
            if line.startswith('{"id":'):
                release = json.loads(line)
                if (
                    release.get("image_ref") in image_references
                    and RELEASE_ID.fullmatch(release.get("id", ""))
                    and type(release.get("version")) is int
                    and release["version"] > 0
                ):
                    return release
    raise VerificationError("Fly did not report a release ID for the candidate image")


def verify_revision(image_references, digest, deployed):
    releases = fly_releases()
    if not releases or releases[0].get("Version") != deployed["version"]:
        raise VerificationError("The candidate is not the latest Fly release")
    release = releases[0]
    if release.get("Status") not in {"complete", "succeeded"}:
        raise VerificationError("Fly has not marked the candidate release complete")
    if release.get("ImageRef") not in image_references:
        raise VerificationError("The Fly release does not reference the candidate digest")

    machines = json_output("flyctl", "machine", "list", "--app", APP, "--json") or []
    has_serving_machine = False
    for machine in machines:
        if machine.get("state") == "destroyed":
            continue
        config = machine.get("config")
        if config is None:
            raise VerificationError("A Fly Machine has no readable configuration")
        if not config.get("services"):
            continue

        # Include stopped service Machines, which Fly Proxy can wake for traffic.
        has_serving_machine = True
        machine_image = machine.get("image_ref") or {}
        if (
            (config.get("metadata") or {}).get("fly_release_id") != deployed["id"]
            or machine_image.get("registry") != "registry.fly.io"
            or machine_image.get("repository") != APP
            or machine_image.get("digest") != digest
        ):
            raise VerificationError("A serving Machine does not match the candidate release and digest")

    if not has_serving_machine:
        raise VerificationError("Fly returned no serving Machines for the candidate release")


def on_production_origin(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        "\\" not in url
        and parts.scheme == "https"
        and parts.netloc.lower() in {"heriberto.codes", "heriberto.codes:443"}
    )


class ProductionRedirects(HTTPRedirectHandler):
    max_redirections = 4

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not on_production_origin(newurl):
            raise VerificationError("Redirect left the production HTTPS origin")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, content_type):
    if not on_production_origin(url):
        raise VerificationError("URL is outside the production HTTPS origin")
    request = Request(url, headers={"Cache-Control": "no-cache"})
    try:
        with build_opener(ProductionRedirects()).open(request, timeout=10) as response:
            if not 200 <= response.status < 300:
                raise VerificationError(f"HTTP {response.status}")
            if response.status == 206:
                raise VerificationError("Received a partial HTTP response")
            if response.headers.get_content_type() != content_type:
                raise VerificationError(f"Expected {content_type} response")
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise VerificationError("Response exceeded the probe size limit")
            content_length = response.headers.get("Content-Length")
            if content_length is not None:
                try:
                    expected_size = int(content_length)
                except ValueError as error:
                    raise VerificationError("Invalid Content-Length header") from error
                if len(body) != expected_size:
                    raise VerificationError("Response body did not match its Content-Length")
            if not body.strip():
                raise VerificationError("Response body was empty")
            return response.geturl(), body
    except HTTPError as error:
        error.close()
        raise VerificationError(f"HTTP {error.code}") from error
    except (URLError, OSError, http.client.HTTPException) as error:
        raise VerificationError("HTTPS request failed") from error


class StylesheetLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            attributes = dict(attrs)
            if "stylesheet" in (attributes.get("rel") or "").lower().split():
                if href := attributes.get("href"):
                    self.hrefs.append(href)


def stylesheet_url(page_url, body):
    links = StylesheetLinks()
    links.feed(body.decode("utf-8", errors="replace"))
    links.close()
    for href in links.hrefs:
        try:
            url = urljoin(page_url, href)
        except ValueError:
            continue
        if on_production_origin(url) and STYLESHEET.fullmatch(urlsplit(url).path):
            return url
    raise VerificationError("Homepage did not link the production site stylesheet")


def verify():
    revision = os.environ["GITHUB_SHA"]
    image = os.environ["RELEASE_IMAGE"]
    digest = os.environ["RELEASE_DIGEST"]
    run = os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    expected_image = f"{IMAGE_REPOSITORY}:git-{revision}-{run}-{attempt}"
    if not SHA.fullmatch(revision) or image != expected_image:
        raise VerificationError("Candidate image tag does not match this workflow revision")
    if not DIGEST.fullmatch(digest):
        raise VerificationError("The candidate image digest is missing or invalid")

    verified_image = f"{IMAGE_REPOSITORY}@{digest}"
    image_references = {verified_image, f"{image}@{digest}"}
    deployed = deployed_release(image_references)
    summary(f"Fly release `{deployed['id']}` (v{deployed['version']})")
    retry(
        "Fly revision verification",
        lambda: verify_revision(image_references, digest, deployed),
    )
    summary(f"Fly revision and serving Machine image verified as `{verified_image}`")
    page_url, body = retry("Homepage verification", lambda: fetch(HOMEPAGE, "text/html"))
    summary("Homepage HTTPS probe passed.")
    css_url = stylesheet_url(page_url, body)
    retry("Stylesheet verification", lambda: fetch(css_url, "text/css"))
    summary("Stylesheet HTTPS probe passed.")

    record = {
        "revision": revision,
        "image": verified_image,
        "release_id": deployed["id"],
        "release_version": deployed["version"],
        "run_attempt": int(attempt),
    }
    (Path(os.environ["RUNNER_TEMP"]) / RECORD_NAME).write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8"
    )


def last_verified_release():
    repository = f"repos/{os.environ['GITHUB_REPOSITORY']}"
    path = f"{repository}/actions/artifacts?per_page=100"
    pages = json_output("gh", "api", "--paginate", "--slurp", path)
    candidates = sorted(
        (
            item
            for page in pages
            for item in page["artifacts"]
            if not item["expired"] and ARTIFACT_NAME.fullmatch(item["name"])
        ),
        key=lambda item: (item["created_at"], item["id"]),
        reverse=True,
    )
    for artifact in candidates:
        source = artifact.get("workflow_run") or {}
        if (
            source.get("head_branch") != "main"
            or source.get("head_repository_id") != int(os.environ["GITHUB_REPOSITORY_ID"])
        ):
            continue
        run_id = source["id"]
        try:
            run = json_output("gh", "api", f"{repository}/actions/runs/{run_id}")
            if run["event"] != "push" or run["path"] != WORKFLOW:
                continue
            archive_path = f"{repository}/actions/artifacts/{artifact['id']}/zip"
            archive = command_output("gh", "api", archive_path)
            # Read only the expected small record. Do not extract the archive to disk.
            with ZipFile(io.BytesIO(archive)) as artifact_zip:
                if artifact_zip.getinfo(RECORD_NAME).file_size > MAX_RECORD_BYTES:
                    continue
                record = json.loads(artifact_zip.read(RECORD_NAME))
            prefix = f"{IMAGE_REPOSITORY}@"
            if (
                record["revision"] == source["head_sha"]
                and SHA.fullmatch(record["revision"])
                and record["image"].startswith(prefix)
                and DIGEST.fullmatch(record["image"][len(prefix):])
                and RELEASE_ID.fullmatch(record["release_id"])
                and type(record["run_attempt"]) is int
                and artifact["name"] == f"{ARTIFACT}-{run_id}-{record['run_attempt']}"
                and (
                    run_id != int(os.environ["GITHUB_RUN_ID"])
                    or record["run_attempt"] < int(os.environ["GITHUB_RUN_ATTEMPT"])
                )
            ):
                return record
        except (VerificationError, OSError, BadZipFile, KeyError, TypeError, ValueError):
            print(f"Could not read verified release artifact {artifact['id']}.", flush=True)
    return None


def report_failure():
    image = os.environ.get("RELEASE_IMAGE")
    digest = os.environ.get("RELEASE_DIGEST", "")
    if image and DIGEST.fullmatch(digest) and os.environ["DEPLOY_OUTCOME"] == "failure":
        image_references = {f"{IMAGE_REPOSITORY}@{digest}", f"{image}@{digest}"}
        try:
            for release in fly_releases():
                if release.get("ImageRef") in image_references and RELEASE_ID.fullmatch(
                    release.get("ID") or ""
                ):
                    summary(f"Fly recorded candidate release `{release['ID']}`.")
                    break
            else:
                summary("Fly did not return a release ID for the candidate image.")
        except VerificationError as error:
            summary(f"Could not look up the candidate Fly release. {error}.")

    try:
        prior = last_verified_release()
    except (VerificationError, KeyError, TypeError, ValueError) as error:
        summary(f"Last verified image lookup failed. {error}.")
    else:
        if prior is None:
            summary("No prior verified production image was found in retained artifacts.")
        else:
            summary(
                f"Last verified image `{prior['image']}` from commit `{prior['revision']}` "
                f"and Fly release `{prior['release_id']}`."
            )


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["report-failure"]:
            report_failure()
        else:
            verify()
    except (VerificationError, KeyError, OSError, TypeError, ValueError) as error:
        summary(f"Release verification failed. {error}.")
        sys.exit(1)
