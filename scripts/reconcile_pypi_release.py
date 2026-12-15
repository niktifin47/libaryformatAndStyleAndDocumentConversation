"""Reconcile a PyPI version against the exact built distributions before retrying."""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

PYTHON_VERSION = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
)
COMMIT = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
PYPI_PROJECT = "LFSDC"
PYPI_API = "https://pypi.org/pypi/LFSDC/{version}/json"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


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
        with urlopen(request, timeout=20) as response:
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
    manifest_path: Path, python_dir: Path, version: str, commit: str
) -> str:
    if PYTHON_VERSION.fullmatch(version) is None:
        raise ValueError("Python release version must be stable X.Y.Z")
    if COMMIT.fullmatch(commit) is None:
        raise ValueError("Release reconciliation requires a full commit SHA")
    expected = expected_files(manifest_path, python_dir, version, commit)
    published = pypi_files(version)
    if published is None:
        return "missing"
    if published != expected:
        raise ValueError("PyPI already contains this version with different or incomplete artifacts")
    return "matches"


def write_state(
    path: Path,
    *,
    version: str,
    commit: str,
    state: str,
    artifacts: dict[str, str],
) -> None:
    history = []
    if path.exists():
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("Existing PyPI release state is unreadable") from error
        if not isinstance(previous, dict) or (
            previous.get("pythonVersion"), previous.get("commit")
        ) != (version, commit):
            raise ValueError("Existing PyPI release state belongs to another release")
        history = previous.get("history", [])
        if not isinstance(history, list) or not all(
            isinstance(item, dict) and isinstance(item.get("state"), str)
            for item in history
        ):
            raise ValueError("Existing PyPI release state history is invalid")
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
    args = parser.parse_args()
    try:
        files = expected_files(args.manifest, args.python_dir, args.version, args.commit)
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
        result = reconcile(args.manifest, args.python_dir, args.version, args.commit)
        if args.state_file is not None:
            write_state(
                args.state_file,
                version=args.version,
                commit=args.commit,
                state="PUBLISHED_VERIFIED" if result == "matches" else "NOT_PUBLISHED",
                artifacts=files,
            )
        if args.github_output is not None:
            args.github_output.parent.mkdir(parents=True, exist_ok=True)
            with args.github_output.open("a", encoding="utf-8") as output:
                output.write(f"already_published={'true' if result == 'matches' else 'false'}\n")
                output.write(f"publish_required={'false' if result == 'matches' else 'true'}\n")
    except (OSError, TypeError, ValueError) as error:
        if args.state_file is not None:
            try:
                write_state(
                    args.state_file,
                    version=args.version,
                    commit=args.commit,
                    state="RECONCILIATION_FAILED",
                    artifacts={},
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
