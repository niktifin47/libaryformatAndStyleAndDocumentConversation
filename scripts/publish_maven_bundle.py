"""Publish a verified Maven Central bundle and persist deployment state."""

import argparse
import base64
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from validate_maven_artifacts import ARTIFACT, GROUP, validate_release_directory

API_BASE = "https://central.sonatype.com/api/v1/publisher"
MAVEN_BASE = "https://repo.maven.apache.org/maven2"
DEPLOYMENT_ID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
DEPLOYMENT_STATES = {"PENDING", "VALIDATING", "VALIDATED", "PUBLISHING", "PUBLISHED", "FAILED"}
ATTEMPT_STATES = {
    "UPLOAD_STARTED",
    "UPLOAD_OUTCOME_UNKNOWN",
    "UPLOADED",
    "VALIDATING",
    "VALIDATED",
    "PUBLISHING",
    "PUBLISH_REQUESTED",
    "PUBLISH_OUTCOME_UNKNOWN",
    "PUBLISHED",
    "FAILED",
    "AVAILABLE",
}
MAX_BUNDLE_BYTES = 100 * 1024 * 1024
MAX_RESPONSE_BYTES = 64 * 1024 * 1024


class RejectRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def open_without_redirect(request: Request, *, timeout: int):
    return build_opener(RejectRedirectHandler).open(request, timeout=timeout)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Release manifest is unreadable: {path.name}") from error
    if not isinstance(value, dict):
        raise TypeError("Release manifest has an invalid shape")
    return value


def safe_filename(name: object) -> str:
    if (
        not isinstance(name, str)
        or not name
        or PurePosixPath(name).name != name
        or "\\" in name
        or name in (".", "..")
    ):
        raise ValueError("Release manifest contains an unsafe artifact name")
    return name


def publication_files(release_dir: Path, version: str) -> tuple[Path, dict[str, str]]:
    validate_release_directory(release_dir, version, read_json(release_dir / "release-manifest.json").get("commit", ""))
    manifest = read_json(release_dir / "release-manifest.json")
    artifacts = manifest.get("artifacts")
    signatures = manifest.get("signatures")
    checksums = manifest.get("checksums")
    if not all(isinstance(value, dict) for value in (artifacts, signatures, checksums)):
        raise ValueError("Maven release manifest is missing signature or checksum records")
    records: dict[str, str] = {}
    for collection in (artifacts, signatures, checksums):
        for raw_name, expected_hash in collection.items():
            name = safe_filename(raw_name)
            if not isinstance(expected_hash, str) or re.fullmatch(r"[0-9a-f]{64}", expected_hash) is None:
                raise ValueError("Maven release manifest contains an invalid SHA-256 digest")
            if name in records:
                raise ValueError("Maven release manifest contains duplicate file records")
            records[name] = expected_hash

    artifact_directory = (
        release_dir / "repository" / Path(*GROUP.split(".")) / ARTIFACT / version
    )
    expected_names = {
        path.name for path in artifact_directory.iterdir() if path.is_file()
    }
    if expected_names != set(records):
        raise ValueError("Maven release files do not match the signed release manifest")
    payload_names = set(artifacts)
    signature_names = set(signatures)
    checksum_names = set(checksums)
    if len(payload_names) != 5 or len(signature_names) != len(payload_names):
        raise ValueError("Maven release is missing a signed publication artifact")
    for payload in payload_names:
        signature = f"{payload}.asc"
        if signature not in signature_names:
            raise ValueError(f"Maven release is missing the signature for {payload}")
    for signed_name in payload_names:
        for extension in ("md5", "sha1", "sha256"):
            if f"{signed_name}.{extension}" not in checksum_names:
                raise ValueError(f"Maven release is missing the {extension} checksum for {signed_name}")

    for name, expected_hash in records.items():
        path = artifact_directory / name
        if path.is_symlink() or not path.is_file() or sha256(path.read_bytes()) != expected_hash:
            raise ValueError(f"Maven release file changed after validation: {name}")
    for name in payload_names:
        path = artifact_directory / name
        for extension in ("md5", "sha1", "sha256"):
            sidecar = artifact_directory / f"{name}.{extension}"
            expected = hashlib.new(extension, path.read_bytes()).hexdigest()
            if sidecar.read_text(encoding="ascii").strip() != expected:
                raise ValueError(f"Maven release {extension} checksum is invalid: {name}")
    return artifact_directory, records


def create_bundle(release_dir: Path, version: str) -> tuple[Path, dict[str, str]]:
    artifact_directory, records = publication_files(release_dir, version)
    bundle_path = release_dir / "central-release-bundle.zip"
    if bundle_path.is_symlink():
        raise ValueError("Maven Central bundle path must not be a symbolic link")
    relative_root = PurePosixPath(*GROUP.split(".")) / ARTIFACT / version
    try:
        with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for name in sorted(records):
                info = zipfile.ZipInfo(
                    str(relative_root / name),
                    date_time=(1980, 1, 1, 0, 0, 0),
                )
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                bundle.writestr(info, (artifact_directory / name).read_bytes())
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError("Unable to create Maven Central deployment bundle") from error
    if bundle_path.stat().st_size <= 0 or bundle_path.stat().st_size > MAX_BUNDLE_BYTES:
        raise ValueError("Maven Central bundle exceeds the allowed size")
    return bundle_path, records


def credentials() -> str:
    username = os.environ.get("ORG_GRADLE_PROJECT_mavenCentralUsername", "")
    password = os.environ.get("ORG_GRADLE_PROJECT_mavenCentralPassword", "")
    if not username.strip() or not password.strip():
        raise ValueError("Maven Central credentials are missing")
    raw = f"{username}:{password}".encode()
    return "Bearer " + base64.b64encode(raw).decode("ascii")


def api_request(
    url: str,
    token: str,
    *,
    method: str,
    body: bytes | None = None,
    content_type: str | None = None,
    max_bytes: int = MAX_RESPONSE_BYTES,
    allow_not_found: bool = False,
) -> tuple[int, bytes] | None:
    headers = {"Authorization": token, "Accept": "application/json, text/plain"}
    if content_type:
        headers["Content-Type"] = content_type
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with open_without_redirect(request, timeout=30) as response:
            if response.geturl() != url:
                raise ValueError("Central Portal returned an unexpected redirect")
            payload = response.read(max_bytes + 1)
            if len(payload) > max_bytes:
                raise ValueError("Central Portal response exceeds the size limit")
            return response.status, payload
    except HTTPError as error:
        if allow_not_found and error.code == 404:
            return None
        raise ValueError(f"Central Portal request failed: HTTP {error.code}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError(f"Central Portal request failed: {error}") from error


def upload_bundle(bundle: Path, name: str, token: str) -> str:
    boundary = f"----maven-release-{uuid.uuid4().hex}".encode("ascii")
    data = bundle.read_bytes()
    body = (
        b"--" + boundary + b"\r\n"
        b'Content-Disposition: form-data; name="bundle"; filename="central-release-bundle.zip"\r\n'
        b"Content-Type: application/octet-stream\r\n\r\n"
        + data
        + b"\r\n--" + boundary + b"--\r\n"
    )
    query = urlencode({"name": name, "publishingType": "USER_MANAGED"})
    result = api_request(
        f"{API_BASE}/upload?{query}",
        token,
        method="POST",
        body=body,
        content_type=f"multipart/form-data; boundary={boundary.decode('ascii')}",
        max_bytes=1024,
    )
    if result is None or result[0] != 201:
        raise ValueError("Central Portal did not accept the Maven deployment bundle")
    deployment_id = result[1].decode("ascii", errors="strict").strip()
    if DEPLOYMENT_ID.fullmatch(deployment_id) is None:
        raise ValueError("Central Portal returned an invalid deployment ID")
    return deployment_id


def deployment_status(deployment_id: str, token: str) -> tuple[str, dict[str, object]]:
    result = api_request(
        f"{API_BASE}/status?{urlencode({'id': deployment_id})}",
        token,
        method="POST",
        body=b"",
    )
    if result is None or result[0] != 200:
        raise ValueError("Central Portal returned an invalid deployment status response")
    try:
        status = json.loads(result[1])
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Central Portal returned invalid deployment status JSON") from error
    if (
        not isinstance(status, dict)
        or status.get("deploymentId") != deployment_id
        or status.get("deploymentState") not in DEPLOYMENT_STATES
    ):
        raise ValueError("Central Portal returned an invalid deployment status")
    return status["deploymentState"], status


def validate_central_credentials(token: str) -> None:
    probe_id = "00000000-0000-0000-0000-000000000000"
    result = api_request(
        f"{API_BASE}/status?{urlencode({'id': probe_id})}",
        token,
        method="POST",
        body=b"",
        allow_not_found=True,
    )
    if result is not None:
        raise ValueError("Central Portal credential preflight returned an unexpected response")


def verify_deployment_artifacts(
    deployment_id: str,
    token: str,
    files: dict[str, str],
    version: str,
) -> None:
    prefix = PurePosixPath(*GROUP.split(".")) / ARTIFACT / version
    for name, expected_hash in files.items():
        relative = f"{prefix}/{name}"
        url = f"{API_BASE}/deployment/{deployment_id}/download/{quote(relative, safe='/')}"
        result = api_request(url, token, method="GET")
        if result is None or result[0] != 200 or sha256(result[1]) != expected_hash:
            raise ValueError(f"Central Portal deployment artifact mismatch: {name}")


def public_artifact(url: str) -> bytes | None:
    request = Request(url, headers={"Accept": "application/octet-stream"})
    try:
        with open_without_redirect(request, timeout=20) as response:
            if response.geturl() != url:
                raise ValueError("Maven Central returned an unexpected redirect")
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if response.status != 200 or len(body) > MAX_RESPONSE_BYTES:
                raise ValueError("Maven Central returned an invalid artifact response")
            return body
    except HTTPError as error:
        if error.code == 404:
            return None
        raise ValueError(f"Maven Central availability check failed: HTTP {error.code}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError(f"Maven Central availability check failed: {error}") from error


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_ledger(path: Path, ledger: dict[str, object]) -> None:
    ledger["updatedAt"] = utc_now()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as stream:
        temporary_path = Path(stream.name)
        json.dump(ledger, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary_path, path)


def read_ledger(path: Path) -> dict[str, object] | None:
    if not path.exists():
        return None
    try:
        ledger = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Existing Maven deployment state is unreadable") from error
    if (
        not isinstance(ledger, dict)
        or ledger.get("schemaVersion") != 1
        or not isinstance(ledger.get("commit"), str)
        or not isinstance(ledger.get("version"), str)
        or not isinstance(ledger.get("deploymentName"), str)
        or not isinstance(ledger.get("deploymentState"), str)
        or not isinstance(ledger.get("history"), list)
        or not all(
            isinstance(item, dict) and isinstance(item.get("state"), str)
            for item in ledger["history"]
        )
    ):
        raise ValueError("Existing Maven deployment state is invalid")
    deployment_id = ledger.get("deploymentId")
    if deployment_id is not None and (
        not isinstance(deployment_id, str)
        or DEPLOYMENT_ID.fullmatch(deployment_id) is None
    ):
        raise ValueError("Existing Maven deployment state has an invalid deployment ID")
    return ledger


def record_state(ledger: dict[str, object], state: str) -> None:
    previous_state = ledger.get("deploymentState")
    ledger["deploymentState"] = state
    history = ledger.setdefault("history", [])
    if isinstance(history, list) and previous_state != state:
        history.append({"state": state, "at": utc_now()})


def release(
    release_dir: Path,
    *,
    version: str,
    commit: str,
    deployment_name: str,
    deployment_id: str | None,
    publish: bool,
    state_file: Path,
    poll_interval: int,
    timeout: int,
    confirm_unused: bool = False,
) -> dict[str, object]:
    if not isinstance(deployment_name, str) or not deployment_name.strip():
        raise ValueError("A Maven deployment name is required")
    if poll_interval < 0 or poll_interval > 60 or timeout <= 0 or timeout > 7200:
        raise ValueError("Maven deployment polling limits are invalid")
    manifest = read_json(release_dir / "release-manifest.json")
    if (
        manifest.get("version") != version
        or manifest.get("commit") != commit
    ):
        raise ValueError("Maven release manifest does not match the approved identity")
    if deployment_id is not None and DEPLOYMENT_ID.fullmatch(deployment_id) is None:
        raise ValueError("Resume requires a valid Central deployment ID")
    bundle, file_hashes = create_bundle(release_dir, version)
    bundle_digest = sha256(bundle.read_bytes())
    ledger = read_ledger(state_file)
    restored_state = ledger is not None
    if ledger is None:
        ledger = {
            "schemaVersion": 1,
            "commit": commit,
            "version": version,
            "deploymentName": deployment_name,
            "deploymentId": deployment_id,
            "deploymentState": "PREPARED",
            "artifactSha256": manifest["artifacts"],
            "bundleSha256": bundle_digest,
            "history": [],
        }
    elif (
        ledger.get("commit") != commit
        or ledger.get("version") != version
        or ledger.get("deploymentName") != deployment_name
        or ledger.get("artifactSha256") != manifest["artifacts"]
        or ledger.get("bundleSha256") != bundle_digest
    ):
        raise ValueError("Existing Maven deployment state belongs to different release artifacts")
    stored_deployment_id = ledger.get("deploymentId")
    if stored_deployment_id is not None:
        if deployment_id is not None and deployment_id != stored_deployment_id:
            raise ValueError("Central deployment ID does not match the saved attempt")
        deployment_id = stored_deployment_id
    elif deployment_id is not None:
        ledger["deploymentId"] = deployment_id
    elif publish and deployment_id is None and (
        ledger.get("deploymentState") in ATTEMPT_STATES
        or any(item.get("state") in ATTEMPT_STATES for item in ledger["history"])
    ):
        raise ValueError(
            "The previous Central upload outcome is uncertain; recover its deployment ID before retrying."
        )
    elif publish and restored_state and deployment_id is None and not confirm_unused:
        raise ValueError("Confirm Maven version history before retrying without a saved deployment ID")
    write_ledger(state_file, ledger)

    if not publish:
        if ledger.get("deploymentState") in {"UPLOAD_STARTED", "UPLOAD_OUTCOME_UNKNOWN"}:
            return ledger
        ledger["availabilityState"] = "NOT_PUBLISHED"
        write_ledger(state_file, ledger)
        return ledger
    token = credentials()
    validate_central_credentials(token)

    if deployment_id is None:
        record_state(ledger, "UPLOAD_STARTED")
        write_ledger(state_file, ledger)
        try:
            deployment_id = upload_bundle(bundle, deployment_name, token)
        except ValueError as error:
            record_state(ledger, "UPLOAD_OUTCOME_UNKNOWN")
            write_ledger(state_file, ledger)
            raise ValueError(
                "Maven Central upload outcome is unknown; inspect the Portal before retrying."
            ) from error
        ledger["deploymentId"] = deployment_id
        record_state(ledger, "UPLOADED")
        write_ledger(state_file, ledger)
    started = time.monotonic()
    history = ledger.get("history", [])
    publish_requested = bool(ledger.get("publishRequestedAt")) or any(
        isinstance(item, dict)
        and item.get("state") in {"PUBLISH_REQUESTED", "PUBLISH_OUTCOME_UNKNOWN"}
        for item in history
    )
    while True:
        current_state, details = deployment_status(deployment_id, token)
        record_state(ledger, current_state)
        ledger["deploymentErrorsPresent"] = bool(details.get("errors"))
        write_ledger(state_file, ledger)
        if current_state == "FAILED":
            raise ValueError("Maven Central deployment failed; do not retry without reconciliation")
        if current_state == "VALIDATED":
            verify_deployment_artifacts(deployment_id, token, file_hashes, version)
            if not publish_requested:
                try:
                    result = api_request(
                        f"{API_BASE}/deployment/{deployment_id}",
                        token,
                        method="POST",
                        body=b"",
                    )
                except ValueError as error:
                    record_state(ledger, "PUBLISH_OUTCOME_UNKNOWN")
                    write_ledger(state_file, ledger)
                    raise ValueError(
                        "Central publish outcome is unknown; inspect the deployment before retrying."
                    ) from error
                if result is None or result[0] != 204:
                    record_state(ledger, "PUBLISH_OUTCOME_UNKNOWN")
                    write_ledger(state_file, ledger)
                    raise ValueError("Central Portal did not accept the publish request")
                publish_requested = True
                ledger["publishRequestedAt"] = utc_now()
                record_state(ledger, "PUBLISH_REQUESTED")
                write_ledger(state_file, ledger)
        if current_state == "PUBLISHED":
            prefix = f"{MAVEN_BASE}/{quote(GROUP.replace('.', '/'), safe='/')}/{ARTIFACT}/{version}"
            for name, expected_hash in manifest["artifacts"].items():
                body = public_artifact(f"{prefix}/{quote(name, safe='')}")
                if body is None:
                    if time.monotonic() - started >= timeout:
                        ledger["availabilityState"] = "PUBLISHED_NOT_AVAILABLE"
                        write_ledger(state_file, ledger)
                        raise ValueError("Maven Central reports PUBLISHED but artifacts are not available")
                    break
                if sha256(body) != expected_hash:
                    raise ValueError(f"Published Maven artifact hash mismatch: {name}")
            else:
                ledger["availabilityState"] = "AVAILABLE"
                ledger["verifiedArtifactSha256"] = manifest["artifacts"]
                record_state(ledger, "AVAILABLE")
                write_ledger(state_file, ledger)
                return ledger
        if time.monotonic() - started >= timeout:
            ledger["availabilityState"] = "UNKNOWN"
            write_ledger(state_file, ledger)
            raise ValueError(f"Maven Central deployment timed out in state {current_state}")
        time.sleep(poll_interval)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--deployment-name", required=True)
    parser.add_argument("--deployment-id")
    parser.add_argument("--state-file", type=Path, required=True)
    parser.add_argument("--poll-interval", type=int, default=10)
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument("--confirm-maven-unused", action="store_true")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    try:
        ledger = release(
            args.release_dir,
            version=args.version,
            commit=args.commit,
            deployment_name=args.deployment_name,
            deployment_id=args.deployment_id,
            publish=args.publish,
            state_file=args.state_file,
            poll_interval=args.poll_interval,
            timeout=args.timeout,
            confirm_unused=args.confirm_maven_unused,
        )
    except (OSError, TypeError, ValueError, zipfile.BadZipFile) as error:
        print(f"Maven Central release failed:\n{error}", file=sys.stderr)
        return 1
    print(
        f"Maven Central deployment {ledger.get('deploymentId')} reached "
        f"{ledger.get('availabilityState', ledger.get('deploymentState'))}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
