import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_release_sboms.py"
SPEC = importlib.util.spec_from_file_location("verify_release_sboms", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
verification = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verification)


def bom_for(artifact: Path, *, windows: bool = False):
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    reference = f"urn:sha256:{digest}"
    if windows:
        subject = {
            "type": "application",
            "name": "api-format-fix",
            "version": "1.2.3",
        }
        components = [
            {
                "type": "platform",
                "name": "CPython",
                "version": "3.12.0",
                "purl": "pkg:generic/cpython@3.12.0",
                "bom-ref": "pkg:generic/cpython@3.12.0",
            },
            {
                "type": "library",
                "name": "LFSDC",
                "version": "1.2.3",
                "purl": "pkg:pypi/lfsdc@1.2.3",
                "bom-ref": "pkg:pypi/lfsdc@1.2.3",
            },
        ]
    else:
        subject = {
            "type": "library",
            "name": "LFSDC",
            "version": "1.2.3",
            "purl": "pkg:pypi/lfsdc@1.2.3",
        }
        components = []
    bom = {
        "$schema": verification.SCHEMA,
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "component": {
                **subject,
                "bom-ref": reference,
                "hashes": [{"alg": "SHA-256", "content": digest}],
                "properties": [{"name": "release:artifact", "value": artifact.name}],
            }
        },
        "components": components,
    }
    if windows:
        bom["compositions"] = [{"aggregate": "incomplete", "assemblies": [reference]}]
    return bom


def write_sbom(artifact: Path, *, windows: bool = False) -> Path:
    path = artifact.with_name(f"{artifact.name}.cdx.json")
    path.write_text(json.dumps(bom_for(artifact, windows=windows)), encoding="utf-8")
    return path


@pytest.mark.parametrize("windows", [False, True])
def test_verify_sbom_accepts_documented_inventory_boundaries(tmp_path, windows):
    artifact = tmp_path / (
        "api-format-fix-windows-x64.zip" if windows else "lfsdc-1.2.3-py3-none-any.whl"
    )
    artifact.write_bytes(b"release")
    sbom = write_sbom(artifact, windows=windows)

    verification.verify_sbom(artifact, sbom, "1.2.3", windows=windows)


def test_verify_sbom_rejects_changed_artifact(tmp_path):
    artifact = tmp_path / "lfsdc-1.2.3-py3-none-any.whl"
    artifact.write_bytes(b"original")
    sbom = write_sbom(artifact)
    artifact.write_bytes(b"changed")

    with pytest.raises(ValueError, match="subject SHA-256"):
        verification.verify_sbom(artifact, sbom, "1.2.3", windows=False)


def test_verify_sbom_rejects_bundled_extra_claim_in_python_package(tmp_path):
    artifact = tmp_path / "lfsdc-1.2.3-py3-none-any.whl"
    artifact.write_bytes(b"release")
    bom = bom_for(artifact)
    bom["components"].append({"name": "pypdf"})
    sbom = artifact.with_name(f"{artifact.name}.cdx.json")
    sbom.write_text(json.dumps(bom), encoding="utf-8")

    with pytest.raises(ValueError, match="must not claim bundled extras"):
        verification.verify_sbom(artifact, sbom, "1.2.3", windows=False)


def test_verify_sbom_requires_incomplete_windows_inventory(tmp_path):
    artifact = tmp_path / "api-format-fix-windows-x64.zip"
    artifact.write_bytes(b"release")
    bom = bom_for(artifact, windows=True)
    bom["compositions"][0]["aggregate"] = "complete"
    sbom = artifact.with_name(f"{artifact.name}.cdx.json")
    sbom.write_text(json.dumps(bom), encoding="utf-8")

    with pytest.raises(ValueError, match="explicitly incomplete"):
        verification.verify_sbom(artifact, sbom, "1.2.3", windows=True)


def test_verify_rejects_missing_subject_artifact(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"lfsdc-1\.2\.3-py3-none-any\.whl"):
        verification.verify(tmp_path, "1.2.3")
