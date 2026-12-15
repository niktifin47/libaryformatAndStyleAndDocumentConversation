"""Reconcile a PyPI version against the exact built distributions before retrying."""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

PYTHON_VERSION = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
)
COMMIT = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
PYPI_PROJECT = "LFSDC"
PYPI_API = "https://pypi.org/pypi/LFSDC/{version}/json"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
PYPI_STATES = {
    "NOT_PUBLISHED",
    "UPLOAD_OUTCOME_UNKNOWN",
    "PUBLISHED_VERIFIED",
    "ERROR",
    "RECONCILIATION_FAILED",
}


class RejectRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def open_without_redirect(request: Request, *, timeout: int):
    return build_opener(RejectRedirectHandler).open(request, timeout=timeout)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def expected_files(manifest_path: Path, python_dir: Path, version: str, commit: str) -> dict[str, str]:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Python release manifest is unreadable") from error
    if not isinstance(manifest, dict) or (
        manifest.get("schemaVersion"),
        manifest.get("pythonVersion"),
        manifest.get("commit"),
    ) != (1, version, commit):
        raise ValueError("Python release manifest does not match the approved identity")
    files = manifest.get("pythonArtifacts")
    if not isinstance(files, dict) or len(files) != 2:
        raise ValueError("Python release manifest must list one wheel and one source archive")
    expected_names = {f"lfsdc-{version}-py3-none-any.whl", f"lfsdc-{version}.tar.gz"}
    if set(files) != expected_names:
        raise ValueError("Python release manifest has unexpected distribution filenames")
    result = {}
    for name in sorted(expected_names):
        digest = files[name]
        artifact = python_dir / name
        if (
            not isinstance(digest, str)
            or SHA256.fullmatch(digest) is None
            or artifact.is_symlink()
            or not artifact.is_file()
            or sha256(artifact) != digest
        ):
            raise ValueError(f"Python release artifact changed after validation: {name}")
        result[name] = digest
    return result


def pypi_files(version: str) -> dict[str, str] | None:
    url = PYPI_API.format(version=quote(version, safe=""))
    request = Request(url, headers={"Accept": "application/json"})
    try:
        with open_without_redirect(request, timeout=20) as response:
            if response.status != 200 or response.geturl() != url:
                raise ValueError("PyPI returned an unexpected response or redirect")
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise ValueError("PyPI version response exceeds the size limit")
    except HTTPError as error:
        if error.code == 404 and error.geturl() == url:
            return None
        raise ValueError(f"PyPI version lookup failed: HTTP {error.code}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError(f"PyPI version lookup failed: {error}") from error

    try:
        release = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("PyPI returned invalid release JSON") from error
    if not isinstance(release, dict):
        raise TypeError("PyPI release response has an invalid shape")
    info = release.get("info")
    urls = release.get("urls")
    if (
        not isinstance(info, dict)
        or not isinstance(urls, list)
        or not isinstance(info.get("name"), str)
        or info["name"].casefold() != PYPI_PROJECT.casefold()
        or info.get("version") != version
    ):
        raise ValueError("PyPI release metadata does not match the requested project and version")
    files: dict[str, str] = {}
    for item in urls:
        if not isinstance(item, dict):
            raise TypeError("PyPI release file entry has an invalid shape")
        filename = item.get("filename")
        digests = item.get("digests")
        if not isinstance(filename, str) or not isinstance(digests, dict):
            raise TypeError("PyPI release file entry is missing its filename or digests")
        digest = digests.get("sha256")
        if not isinstance(digest, str) or SHA256.fullmatch(digest) is None:
            raise ValueError(f"PyPI release file has an invalid SHA-256 digest: {filename}")
        if filename in files:
            raise ValueError(f"PyPI release contains duplicate file metadata: {filename}")
        files[filename] = digest
    return files


def reconcile(
    manifest_path: Path,
    python_dir: Path,
    version: str,
    commit: str,
    *,
    require_published: bool = False,
    poll_interval: int = 10,
    timeout: int = 300,
) -> str:
    if PYTHON_VERSION.fullmatch(version) is None:
        raise ValueError("Python release version must be stable X.Y.Z")
    if COMMIT.fullmatch(commit) is None:
        raise ValueError("Release reconciliation requires a full commit SHA")
    if poll_interval < 0 or poll_interval > 60 or timeout < 0 or timeout > 1800:
        raise ValueError("PyPI reconciliation polling limits are invalid")
    expected = expected_files(manifest_path, python_dir, version, commit)
    deadline = time.monotonic() + timeout
    while True:
        published = pypi_files(version)
        if published is None:
            if (
                not require_published
                or poll_interval == 0
                or timeout == 0
                or time.monotonic() >= deadline
            ):
                return "missing"
            time.sleep(min(poll_interval, max(0, deadline - time.monotonic())))
            continue
        if published != expected:
            raise ValueError("PyPI already contains this version with different or incomplete artifacts")
        return "matches"


def read_state(path: Path, *, version: str, commit: str) -> dict[str, object] | None:
    if not path.exists():
        return None
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Existing PyPI release state is unreadable") from error
    if (
        not isinstance(previous, dict)
        or previous.get("schemaVersion") != 1
        or (previous.get("pythonVersion"), previous.get("commit")) != (version, commit)
        or not isinstance(previous.get("state"), str)
        or previous.get("state") not in PYPI_STATES
        or not isinstance(previous.get("artifacts"), dict)
    ):
        raise ValueError("Existing PyPI release state belongs to another or invalid release")
    history = previous.get("history")
    if not isinstance(history, list) or not all(
        isinstance(item, dict) and isinstance(item.get("state"), str)
        for item in history
    ):
        raise ValueError("Existing PyPI release state history is invalid")
    return previous


def write_state(
    path: Path,
    *,
    version: str,
    commit: str,
    state: str,
    artifacts: dict[str, str],
) -> None:
    previous = read_state(path, version=version, commit=commit)
    history = list(previous["history"]) if previous is not None else []
    previous_state = previous.get("state") if previous is not None else None
    if previous_state == "UPLOAD_OUTCOME_UNKNOWN" and state in {
        "NOT_PUBLISHED",
        "ERROR",
        "RECONCILIATION_FAILED",
    }:
        state = "UPLOAD_OUTCOME_UNKNOWN"
    if previous_state == "PUBLISHED_VERIFIED" and state != "PUBLISHED_VERIFIED":
        state = "PUBLISHED_VERIFIED"
    if not history or history[-1].get("state") != state:
        history.append({"state": state, "at": datetime.now(timezone.utc).isoformat()})
    record = {
        "schemaVersion": 1,
        "pythonVersion": version,
        "commit": commit,
        "state": state,
        "artifacts": artifacts,
        "history": history,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as stream:
        temporary = Path(stream.name)
        json.dump(record, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--python-dir", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--state-file", type=Path)
    parser.add_argument("--mark-upload-started", action="store_true")
    parser.add_argument("--confirm-unused", action="store_true")
    parser.add_argument("--require-unused-confirmation", action="store_true")
    parser.add_argument("--require-prior-attempt", action="store_true")
    parser.add_argument("--require-published", action="store_true")
    parser.add_argument("--poll-interval", type=int, default=10)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    files: dict[str, str] = {}
    try:
        files = expected_files(args.manifest, args.python_dir, args.version, args.commit)
        previous = (
            read_state(args.state_file, version=args.version, commit=args.commit)
            if args.state_file is not None
            else None
        )
        if previous is not None and previous.get("artifacts") != files:
            raise ValueError("Existing PyPI release state has different artifact hashes")
        if args.require_prior_attempt and (
            previous is None
            or previous.get("state") not in {"UPLOAD_OUTCOME_UNKNOWN", "PUBLISHED_VERIFIED"}
        ):
            raise ValueError("PyPI resume requires evidence of a prior upload attempt")
        if args.mark_upload_started:
            if args.state_file is None:
                raise ValueError("--state-file is required when marking an upload attempt")
            write_state(
                args.state_file,
                version=args.version,
                commit=args.commit,
                state="UPLOAD_OUTCOME_UNKNOWN",
                artifacts=files,
            )
            print("PyPI upload attempt recorded; later read-back is required.")
            return 0
        result = reconcile(
            args.manifest,
            args.python_dir,
            args.version,
            args.commit,
            require_published=args.require_published,
            poll_interval=args.poll_interval,
            timeout=args.timeout,
        )
        if result == "missing" and args.require_published:
            raise ValueError("PyPI did not expose the exact release files before the verification timeout")
        if (
            result == "missing"
            and previous is not None
            and previous.get("state") == "PUBLISHED_VERIFIED"
        ):
            raise ValueError("A previously verified PyPI publication is no longer visible; refusing to re-upload")
        if (
            result == "missing"
            and previous is not None
            and previous.get("state") == "UPLOAD_OUTCOME_UNKNOWN"
            and not args.confirm_unused
        ):
            raise ValueError(
                "The previous PyPI upload outcome is still unknown; verify version history before retrying"
            )
        if result == "missing" and args.require_unused_confirmation and not args.confirm_unused:
            raise ValueError("PyPI version history must be confirmed before retrying an absent version")
        if args.state_file is not None:
            write_state(
                args.state_file,
                version=args.version,
                commit=args.commit,
                state=(
                    "PUBLISHED_VERIFIED"
                    if result == "matches"
                    else (
                        "UPLOAD_OUTCOME_UNKNOWN"
                        if previous is not None
                        and previous.get("state") == "UPLOAD_OUTCOME_UNKNOWN"
                        else "NOT_PUBLISHED"
                    )
                ),
                artifacts=files,
            )
        if args.github_output is not None:
            args.github_output.parent.mkdir(parents=True, exist_ok=True)
            with args.github_output.open("a", encoding="utf-8") as output:
                output.write(f"already_published={'true' if result == 'matches' else 'false'}\n")
                output.write(f"publish_required={'false' if result == 'matches' else 'true'}\n")
                output.write(f"published_verified={'true' if result == 'matches' else 'false'}\n")
    except (OSError, TypeError, ValueError) as error:
        if args.state_file is not None:
            try:
                previous = read_state(
                    args.state_file,
                    version=args.version,
                    commit=args.commit,
                )
                write_state(
                    args.state_file,
                    version=args.version,
                    commit=args.commit,
                    state="RECONCILIATION_FAILED",
                    artifacts=(
                        previous["artifacts"] if previous is not None else files
                    ),
                )
            except (OSError, TypeError, ValueError) as state_error:
                print(f"Could not persist PyPI release state: {state_error}", file=sys.stderr)
        print(f"PyPI release reconciliation failed:\n{error}", file=sys.stderr)
        return 1
    if result == "matches":
        print("PyPI already contains the exact approved distribution bytes.")
    else:
        print("PyPI does not contain this version; publication may proceed after all other gates pass.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
