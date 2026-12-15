"""Verify Python and Windows release artifacts and bind them to a commit."""

import argparse
import hashlib
import json
import re
import sys
import tarfile
import zipfile
from email.parser import BytesParser
from pathlib import Path
from runpy import run_path

verify_sbom = run_path(
    str(
        Path(__file__).resolve().parents[1]
        / "Linux_MacOs_Windows support"
        / "scripts"
        / "verify_release_sboms.py"
    )
)["verify_sbom"]

PYTHON_VERSION = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
)
COMMIT = re.compile(r"[0-9a-f]{40}")
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 20_000


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def require_artifact(path: Path) -> None:
    try:
        size = path.stat().st_size
    except OSError as error:
        raise ValueError(f"Release artifact is missing or unreadable: {path.name}") from error
    if not path.is_file() or size <= 0 or size > MAX_ARCHIVE_BYTES:
        raise ValueError(f"Release artifact has an invalid size: {path.name}")


def validate_distribution_metadata(path: Path, version: str) -> None:
    require_artifact(path)
    try:
        if path.name.endswith(".whl"):
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                if len(entries) > MAX_ARCHIVE_ENTRIES:
                    raise ValueError(f"Python wheel has too many entries: {path.name}")
                if sum(entry.file_size for entry in entries) > MAX_ARCHIVE_BYTES:
                    raise ValueError(f"Python wheel exceeds the expanded size limit: {path.name}")
                metadata_paths = [
                    entry.filename
                    for entry in entries
                    if entry.filename.count("/") == 1
                    and entry.filename.endswith(".dist-info/METADATA")
                ]
                if len(metadata_paths) != 1:
                    raise ValueError(f"Python wheel must contain one dist-info METADATA: {path.name}")
                metadata = BytesParser().parsebytes(
                    archive.read(metadata_paths[0]),
                    headersonly=True,
                )
        else:
            with tarfile.open(path, "r:gz") as archive:
                members = archive.getmembers()
                if len(members) > MAX_ARCHIVE_ENTRIES:
                    raise ValueError(f"Python source archive has too many entries: {path.name}")
                if sum(member.size for member in members if member.isfile()) > MAX_ARCHIVE_BYTES:
                    raise ValueError(f"Python source archive exceeds the expanded size limit: {path.name}")
                metadata_members = [
                    member
                    for member in members
                    if member.isfile()
                    and member.name.count("/") == 1
                    and member.name.endswith("/PKG-INFO")
                ]
                if len(metadata_members) != 1:
                    raise ValueError(f"Python source archive must contain one PKG-INFO: {path.name}")
                source = archive.extractfile(metadata_members[0])
                if source is None:
                    raise ValueError(f"Python source archive metadata is unreadable: {path.name}")
                with source:
                    metadata = BytesParser().parse(source, headersonly=True)
    except (OSError, zipfile.BadZipFile, tarfile.TarError) as error:
        raise ValueError(f"Python release artifact is invalid: {path.name}") from error

    name = metadata.get("Name")
    artifact_version = metadata.get("Version")
    if not isinstance(name, str) or name.casefold() != "lfsdc":
        raise ValueError(f"Python release artifact has an unexpected project name: {path.name}")
    if artifact_version != version:
        raise ValueError(f"Python release artifact version does not match approval: {path.name}")


def create_manifest(
    *,
    python_dir: Path,
    windows_dir: Path,
    python_sbom_dir: Path,
    windows_sbom_dir: Path,
    version: str,
    commit: str,
    output: Path,
) -> dict[str, object]:
    if not isinstance(version, str) or PYTHON_VERSION.fullmatch(version) is None:
        raise ValueError("Python release version must be stable X.Y.Z")
    if not isinstance(commit, str) or COMMIT.fullmatch(commit) is None:
        raise ValueError("Release artifact manifest requires a full commit SHA")
    python_names = {f"lfsdc-{version}-py3-none-any.whl", f"lfsdc-{version}.tar.gz"}
    windows_name = "api-format-fix-windows-x64.zip"
    if {path.name for path in python_dir.iterdir() if path.is_file()} != python_names:
        raise ValueError("Python distribution directory does not match the approved release")
    if {path.name for path in windows_dir.iterdir() if path.is_file()} != {windows_name}:
        raise ValueError("Windows artifact directory does not match the release contract")

    python_files = {name: python_dir / name for name in python_names}
    for artifact in python_files.values():
        validate_distribution_metadata(artifact, version)
    windows_artifact = windows_dir / windows_name
    require_artifact(windows_artifact)

    python_sbom_names = {f"{name}.cdx.json" for name in python_names}
    windows_sbom_name = f"{windows_name}.cdx.json"
    if {path.name for path in python_sbom_dir.iterdir() if path.is_file()} != python_sbom_names:
        raise ValueError("Python SBOM directory does not match the released distributions")
    if {path.name for path in windows_sbom_dir.iterdir() if path.is_file()} != {windows_sbom_name}:
        raise ValueError("Windows SBOM directory does not match the release artifact")
    for name in python_names:
        verify_sbom(
            python_files[name],
            python_sbom_dir / f"{name}.cdx.json",
            version,
            windows=False,
        )
    verify_sbom(
        windows_artifact,
        windows_sbom_dir / windows_sbom_name,
        version,
        windows=True,
    )

    manifest = {
        "schemaVersion": 1,
        "commit": commit,
        "pythonVersion": version,
        "pythonArtifacts": {name: sha256(path) for name, path in sorted(python_files.items())},
        "windowsArtifacts": {windows_name: sha256(windows_artifact)},
        "sboms": {
            name: sha256(path)
            for directory in (python_sbom_dir, windows_sbom_dir)
            for name, path in sorted(
                (path.name, path) for path in directory.iterdir() if path.is_file()
            )
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-dir", required=True, type=Path)
    parser.add_argument("--windows-dir", required=True, type=Path)
    parser.add_argument("--python-sbom-dir", required=True, type=Path)
    parser.add_argument("--windows-sbom-dir", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        manifest = create_manifest(
            python_dir=args.python_dir,
            windows_dir=args.windows_dir,
            python_sbom_dir=args.python_sbom_dir,
            windows_sbom_dir=args.windows_sbom_dir,
            version=args.version,
            commit=args.commit,
            output=args.output,
        )
    except (OSError, TypeError, ValueError) as error:
        print(f"Release artifact validation failed:\n{error}", file=sys.stderr)
        return 1
    print(
        f"Verified {len(manifest['pythonArtifacts'])} Python artifacts, "
        "the Windows ZIP, and their SBOMs."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
