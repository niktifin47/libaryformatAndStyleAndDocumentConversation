"""Check a coordinated release declaration without publishing or approving it."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from check_release_versions import check as check_source_versions

PYTHON_VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
MAVEN_VERSION = re.compile(
    r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){1,2}"
)
COMMIT = re.compile(r"[0-9a-f]{40}")
COORDINATES = re.compile(
    r'(?m)^[ \t]*coordinates\([ \t]*"([^"\\]+)"[ \t]*,'
    r'[ \t]*"([^"\\]+)"[ \t]*,[ \t]*"([^"\\]+)"[ \t]*\)[ \t]*$'
)
PYPI_INDEX = "https://pypi.org/simple/lfsdc/"
PYPI_VERSION = "https://pypi.org/pypi/LFSDC/{version}/json"
MAVEN_DIRECTORY = (
    "https://repo.maven.apache.org/maven2/io/github/niktifin47/LFASADC-android/{version}/"
)
MAVEN_METADATA = (
    "https://repo.maven.apache.org/maven2/io/github/niktifin47/LFASADC-android/maven-metadata.xml"
)
MAX_INDEX_BYTES = 8 * 1024 * 1024
METADATA_PATHS = (
    Path("CHANGELOG.md"),
    Path("Linux_MacOs_Windows support") / "src" / "api_format_fix" / "__init__.py",
    Path("npm package") / "package.json",
    Path("npm package") / "package-lock.json",
    Path("mobile development support") / "android" / "build.gradle.kts",
)


def git(root: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"Git {args[0]} timed out") from error
    if result.returncode:
        detail = result.stderr.strip() or f"exit status {result.returncode}"
        raise ValueError(f"Git {args[0]} failed: {detail}")
    return result.stdout


def maven_source_version(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    sections = re.findall(r"(?ms)^mavenPublishing[ \t]*\{(.*?)^\}", source)
    if (
        "/*" in source
        or "*/" in source
        or '"""' in source
        or len(sections) != 1
        or len(re.findall(r"\bcoordinates\s*\(", source)) != 1
    ):
        raise ValueError(f"{path}: expected one unambiguous Maven publication")
    coordinates = COORDINATES.findall(sections[0])
    if len(coordinates) != 1:
        raise ValueError(f"{path}: expected literal Maven coordinates")
    group, artifact, version = coordinates[0]
    if (group, artifact) != ("io.github.niktifin47", "LFASADC-android"):
        raise ValueError(f"{path}: unexpected Maven coordinates {group}:{artifact}")
    return version


def committed_versions(root: Path, commit: str) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="coordinated-release-") as directory:
        snapshot = Path(directory)
        for path in METADATA_PATHS:
            target = snapshot / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                git(root, "show", f"{commit}:{path.as_posix()}"),
                encoding="utf-8",
            )
        try:
            python_version = check_source_versions(snapshot)
            maven_version = maven_source_version(snapshot / METADATA_PATHS[-1])
        except (OSError, ValueError, SyntaxError) as error:
            detail = str(error).replace(str(snapshot), str(root))
            raise ValueError(f"Committed release metadata is invalid: {detail}") from error
    return python_version, maven_version


def pypi_release_key(version: str) -> tuple[str, ...] | None:
    match = re.fullmatch(r"(?i)\s*v?(?:0!)?([0-9]+(?:\.[0-9]+)*)\s*", version)
    if match is None:
        return None
    parts = [part.lstrip("0") or "0" for part in match[1].split(".")]
    while len(parts) > 1 and parts[-1] == "0":
        parts.pop()
    return tuple(parts)


def require_stable_version(version: str) -> None:
    if not isinstance(version, str) or PYTHON_VERSION.fullmatch(version) is None:
        raise ValueError("Python releases require stable X.Y.Z versions")


def require_maven_version(version: str) -> None:
    if not isinstance(version, str) or MAVEN_VERSION.fullmatch(version) is None:
        raise ValueError("Maven releases require stable X.Y or X.Y.Z versions")


def public_resource_exists(url: str, registry: str) -> bool:
    request = Request(url, method="HEAD")
    try:
        with urlopen(request, timeout=15) as response:
            if response.status != 200 or response.geturl() != url:
                raise ValueError(f"{registry} returned an unexpected response or redirect")
            return True
    except HTTPError as error:
        if error.code == 404 and error.geturl() == url:
            return False
        raise ValueError(f"{registry} lookup failed: HTTP {error.code}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError(f"{registry} lookup failed: {error}") from error


def public_resource_content(url: str, registry: str, *, accept: str | None = None) -> bytes:
    headers = {"Accept": accept} if accept else {}
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=15) as response:
            if response.status != 200 or response.geturl() != url:
                raise ValueError(f"{registry} returned an unexpected response or redirect")
            body = response.read(MAX_INDEX_BYTES + 1)
    except HTTPError as error:
        raise ValueError(f"{registry} lookup failed: HTTP {error.code}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError(f"{registry} lookup failed: {error}") from error
    if len(body) > MAX_INDEX_BYTES:
        raise ValueError(f"{registry} response exceeds the size limit")
    return body


def pypi_version_exists(version: str) -> bool:
    require_stable_version(version)
    body = public_resource_content(
        PYPI_INDEX, "PyPI index", accept="application/vnd.pypi.simple.v1+json"
    )
    try:
        data = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("PyPI index returned invalid JSON") from error
    try:
        meta = data["meta"]
        name = data["name"]
        versions = data["versions"]
    except (KeyError, TypeError) as error:
        raise ValueError("PyPI index returned invalid project metadata") from error
    api_version = meta.get("api-version") if isinstance(meta, dict) else None
    if (
        not isinstance(api_version, str)
        or not re.fullmatch(r"1\.[1-9][0-9]*", api_version)
        or not isinstance(name, str)
        or name.lower() != "lfsdc"
        or not isinstance(versions, list)
        or not versions
        or not all(isinstance(item, str) for item in versions)
    ):
        raise ValueError("PyPI index lacks a usable project version list")
    requested = pypi_release_key(version)
    if any(pypi_release_key(existing) == requested for existing in versions):
        return True
    return public_resource_exists(PYPI_VERSION.format(version=version), "PyPI")


def maven_version_exists(version: str) -> bool:
    require_maven_version(version)
    directory = MAVEN_DIRECTORY.format(version=version)
    artifact = f"LFASADC-android-{version}"
    paths = (
        "",
        f"{artifact}.pom",
        f"{artifact}.aar",
        f"{artifact}.module",
        f"{artifact}-sources.jar",
        f"{artifact}-javadoc.jar",
    )
    if any(public_resource_exists(directory + path, "Maven Central") for path in paths):
        return True
    if not public_resource_exists(MAVEN_METADATA, "Maven Central"):
        return False
    body = public_resource_content(MAVEN_METADATA, "Maven Central metadata")
    if b"<!DOCTYPE" in body.upper():
        raise ValueError("Maven Central metadata must not contain a document type")
    try:
        metadata = ElementTree.fromstring(body)
    except ElementTree.ParseError as error:
        raise ValueError("Maven Central returned invalid metadata") from error
    versions = []
    for item in metadata.findall("./versioning/versions/version"):
        text = item.text
        if text is None or not text.strip():
            raise ValueError("Maven Central metadata lacks a usable version list")
        versions.append(text.strip())
    if (
        metadata.tag != "metadata"
        or metadata.findtext("groupId") != "io.github.niktifin47"
        or metadata.findtext("artifactId") != "LFASADC-android"
        or not versions
    ):
        raise ValueError("Maven Central metadata lacks a usable version list")
    return version in versions


def check(
    root: Path,
    *,
    approved_commit: str,
    tag: str,
    python_version: str,
    maven_version: str,
    confirm_pypi_unused: bool,
    confirm_maven_unused: bool,
    skip_pypi_registry_check: bool = False,
    skip_maven_registry_check: bool = False,
) -> None:
    if not isinstance(approved_commit, str) or COMMIT.fullmatch(approved_commit) is None:
        raise ValueError("Approval must name a full commit SHA, not a branch")
    require_stable_version(python_version)
    require_maven_version(maven_version)
    if tag != f"v{python_version}":
        raise ValueError(f"Release tag must be v{python_version}")
    if not skip_pypi_registry_check and confirm_pypi_unused is not True:
        raise ValueError("PyPI version history must be confirmed unused")
    if not skip_maven_registry_check and confirm_maven_unused is not True:
        raise ValueError("Maven deployment history must be confirmed unused")

    head = git(root, "rev-parse", "--verify", "HEAD^{commit}").strip()
    if head != approved_commit:
        raise ValueError("Approved commit does not match HEAD")
    if git(root, "status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"):
        raise ValueError("The release checkout must be clean")
    tag_commit = git(root, "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}").strip()
    if tag_commit != approved_commit:
        raise ValueError("Release tag must point to the approved commit")

    source_python, source_maven = committed_versions(root, approved_commit)
    if source_python != python_version:
        raise ValueError(f"Python source version {source_python!r} does not match the approval")
    if source_maven != maven_version:
        raise ValueError(f"Maven source version {source_maven!r} does not match the approval")
    if not skip_pypi_registry_check and pypi_version_exists(python_version):
        raise ValueError(f"PyPI already contains version {python_version}")
    if not skip_maven_registry_check and maven_version_exists(maven_version):
        raise ValueError(f"Maven Central already contains version {maven_version}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved-commit", required=True, help="Full approved commit SHA")
    parser.add_argument("--tag", required=True, help="Local tag for the approved commit")
    parser.add_argument("--python-version", required=True)
    parser.add_argument("--maven-version", required=True)
    parser.add_argument("--confirm-pypi-unused", action="store_true")
    parser.add_argument("--confirm-maven-unused", action="store_true")
    parser.add_argument("--skip-pypi-registry-check", action="store_true")
    parser.add_argument("--skip-maven-registry-check", action="store_true")
    args = parser.parse_args()
    try:
        check(
            Path(__file__).resolve().parents[1],
            approved_commit=args.approved_commit,
            tag=args.tag,
            python_version=args.python_version,
            maven_version=args.maven_version,
            confirm_pypi_unused=args.confirm_pypi_unused,
            confirm_maven_unused=args.confirm_maven_unused,
            skip_pypi_registry_check=args.skip_pypi_registry_check,
            skip_maven_registry_check=args.skip_maven_registry_check,
        )
    except (OSError, ValueError, SyntaxError) as error:
        print(f"Coordinated release check failed: {error}", file=sys.stderr)
        return 1
    print("Coordinated release checks passed; this does not approve or publish a release.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
