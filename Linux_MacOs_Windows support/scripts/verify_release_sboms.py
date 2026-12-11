"""Verify release SBOM identity, hashes, and documented inventory boundaries."""

import argparse
import hashlib
import json
import re
from pathlib import Path

SCHEMA = "https://cyclonedx.org/schema/bom-1.6.schema.json"
SEMVER = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z][0-9A-Za-z.+-]*)?")


def mapping(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError(f"{label} must be a JSON object")
    return value


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_sbom(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise FileNotFoundError(f"SBOM not found: {path}")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path}: invalid JSON: {error}") from error
    return mapping(document, str(path))


def subject_property(subject: dict[str, object], name: str) -> str:
    properties = subject.get("properties")
    if not isinstance(properties, list):
        raise TypeError("SBOM subject properties must be an array")
    values = [
        item.get("value")
        for item in properties
        if isinstance(item, dict) and item.get("name") == name
    ]
    if len(values) != 1 or not isinstance(values[0], str):
        raise ValueError(f"SBOM subject must contain exactly one {name!r} property")
    return values[0]


def verify_sbom(artifact: Path, sbom: Path, version: str, *, windows: bool) -> None:
    if not artifact.is_file():
        raise FileNotFoundError(f"Release artifact not found: {artifact}")
    document = load_sbom(sbom)
    if document.get("$schema") != SCHEMA:
        raise ValueError(f"{sbom}: expected CycloneDX 1.6 schema")
    if (document.get("bomFormat"), document.get("specVersion"), document.get("version")) != (
        "CycloneDX",
        "1.6",
        1,
    ):
        raise ValueError(f"{sbom}: expected CycloneDX 1.6 BOM version 1")

    metadata = mapping(document.get("metadata"), f"{sbom}: metadata")
    subject = mapping(metadata.get("component"), f"{sbom}: metadata.component")
    digest = sha256(artifact)
    hashes = subject.get("hashes")
    if hashes != [{"alg": "SHA-256", "content": digest}]:
        raise ValueError(f"{sbom}: subject SHA-256 does not match {artifact.name}")
    if subject.get("bom-ref") != f"urn:sha256:{digest}":
        raise ValueError(f"{sbom}: subject bom-ref does not match the artifact hash")
    if subject_property(subject, "release:artifact") != artifact.name:
        raise ValueError(f"{sbom}: release:artifact does not identify {artifact.name}")
    components = document.get("components")
    if not isinstance(components, list):
        raise TypeError(f"{sbom}: components must be an array")

    if windows:
        if (subject.get("type"), subject.get("name"), subject.get("version")) != (
            "application",
            "api-format-fix",
            version,
        ):
            raise ValueError(f"{sbom}: unexpected Windows application identity")
        compositions = document.get("compositions")
        expected = {
            "aggregate": "incomplete",
            "assemblies": [subject["bom-ref"]],
        }
        if not isinstance(compositions, list) or len(compositions) != 1:
            raise ValueError(f"{sbom}: Windows inventory must have one composition")
        if compositions[0] != expected:
            raise ValueError(f"{sbom}: Windows inventory must be explicitly incomplete")
        names = {}
        for raw_component in components:
            component = mapping(raw_component, f"{sbom}: component")
            name = component.get("name")
            component_version = component.get("version")
            if not isinstance(name, str) or not isinstance(component_version, str):
                raise TypeError(f"{sbom}: component name and version must be strings")
            names[name] = component_version
        if names.get("CPython") is None or names.get("LFSDC") != version:
            raise ValueError(f"{sbom}: Windows inventory must identify CPython and LFSDC {version}")
    else:
        if (
            subject.get("type"),
            subject.get("name"),
            subject.get("version"),
            subject.get("purl"),
        ) != ("library", "LFSDC", version, f"pkg:pypi/lfsdc@{version}"):
            raise ValueError(f"{sbom}: unexpected Python distribution identity")
        if components:
            raise ValueError(f"{sbom}: Python package inventory must not claim bundled extras")
        if "compositions" in document:
            raise ValueError(f"{sbom}: Python package SBOM must not claim an incomplete bundle")
    print(f"{artifact.name}: SBOM structure, identity, hash, and inventory boundary verified")


def verify(download_dir: Path, version: str) -> None:
    if SEMVER.fullmatch(version) is None:
        raise ValueError(f"Invalid release version: {version!r}")
    artifacts = [
        (f"lfsdc-{version}-py3-none-any.whl", False),
        (f"lfsdc-{version}.tar.gz", False),
        ("api-format-fix-windows-x64.zip", True),
    ]
    for name, windows in artifacts:
        verify_sbom(
            download_dir / name,
            download_dir / f"{name}.cdx.json",
            version,
            windows=windows,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify release SBOM identity, hashes, and inventory boundaries."
    )
    parser.add_argument("download_dir", type=Path, help="Directory containing artifacts and SBOMs")
    parser.add_argument("--version", required=True, help="Release version")
    args = parser.parse_args()
    verify(args.download_dir, args.version)


if __name__ == "__main__":
    main()
