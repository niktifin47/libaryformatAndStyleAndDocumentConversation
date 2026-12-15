import hashlib
import io
import sys
import tarfile
import zipfile
from pathlib import Path
from runpy import run_path

import pytest


@pytest.fixture
def release_artifact_contract():
    return run_path(
        str(Path(__file__).resolve().parents[2] / "scripts" / "check_release_artifacts.py")
    )


def write_zip(path: Path, entries: dict[str, bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, contents in entries.items():
            archive.writestr(name, contents)


@pytest.fixture
def release_assets(tmp_path):
    version = "0.3.0"
    python_dir = tmp_path / "python"
    windows_dir = tmp_path / "windows"
    python_sbom_dir = tmp_path / "python-sboms"
    windows_sbom_dir = tmp_path / "windows-sboms"
    metadata = f"Metadata-Version: 2.4\nName: LFSDC\nVersion: {version}\n\n".encode()

    wheel = python_dir / f"lfsdc-{version}-py3-none-any.whl"
    write_zip(wheel, {f"lfsdc-{version}.dist-info/METADATA": metadata})

    sdist = python_dir / f"lfsdc-{version}.tar.gz"
    sdist.parent.mkdir(parents=True, exist_ok=True)
    info = tarfile.TarInfo(f"lfsdc-{version}/PKG-INFO")
    info.size = len(metadata)
    with tarfile.open(sdist, "w:gz") as archive:
        archive.addfile(info, io.BytesIO(metadata))

    windows_name = "api-format-fix-windows-x64.zip"
    write_zip(windows_dir / windows_name, {"api-format-fix.exe": b"windows binary"})
    python_sbom_dir.mkdir()
    windows_sbom_dir.mkdir()
    for artifact in (wheel, sdist):
        (python_sbom_dir / f"{artifact.name}.cdx.json").write_text("{}", encoding="utf-8")
    (windows_sbom_dir / f"{windows_name}.cdx.json").write_text("{}", encoding="utf-8")
    return python_dir, windows_dir, python_sbom_dir, windows_sbom_dir


def test_release_manifest_binds_verified_artifacts_and_sboms(
    release_artifact_contract, release_assets, tmp_path, monkeypatch,
):
    python_dir, windows_dir, python_sboms, windows_sboms = release_assets
    verified = []
    monkeypatch.setitem(
        release_artifact_contract["create_manifest"].__globals__,
        "verify_sbom",
        lambda artifact, sbom, version, *, windows: verified.append(
            (artifact.name, sbom.name, version, windows)
        ),
    )
    output = tmp_path / "release-assets" / "manifest.json"
    commit = "e" * 40

    manifest = release_artifact_contract["create_manifest"](
        python_dir=python_dir,
        windows_dir=windows_dir,
        python_sbom_dir=python_sboms,
        windows_sbom_dir=windows_sboms,
        version="0.3.0",
        commit=commit,
        output=output,
    )

    assert manifest["commit"] == commit
    assert set(manifest["pythonArtifacts"]) == {
        "lfsdc-0.3.0-py3-none-any.whl",
        "lfsdc-0.3.0.tar.gz",
    }
    assert manifest["windowsArtifacts"] == {
        "api-format-fix-windows-x64.zip": hashlib.sha256(
            (windows_dir / "api-format-fix-windows-x64.zip").read_bytes()
        ).hexdigest()
    }
    assert len(manifest["sboms"]) == 3
    assert len(verified) == 3
    assert output.is_file()


def test_release_artifact_validator_rejects_mismatched_metadata_or_inventory(
    release_artifact_contract, release_assets, tmp_path, monkeypatch,
):
    python_dir, windows_dir, python_sboms, windows_sboms = release_assets
    monkeypatch.setitem(
        release_artifact_contract["create_manifest"].__globals__,
        "verify_sbom",
        lambda *args, **kwargs: None,
    )
    wheel = python_dir / "lfsdc-0.3.0-py3-none-any.whl"
    write_zip(wheel, {"lfsdc-0.3.0.dist-info/METADATA": b"Name: LFSDC\nVersion: 0.3.1\n\n"})
    with pytest.raises(ValueError, match="version does not match"):
        release_artifact_contract["create_manifest"](
            python_dir=python_dir,
            windows_dir=windows_dir,
            python_sbom_dir=python_sboms,
            windows_sbom_dir=windows_sboms,
            version="0.3.0",
            commit="f" * 40,
            output=tmp_path / "bad-version.json",
        )

    extra = python_dir / "unexpected.whl"
    extra.write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="directory does not match"):
        release_artifact_contract["create_manifest"](
            python_dir=python_dir,
            windows_dir=windows_dir,
            python_sbom_dir=python_sboms,
            windows_sbom_dir=windows_sboms,
            version="0.3.0",
            commit="f" * 40,
            output=tmp_path / "bad-inventory.json",
        )


def test_release_artifact_cli_reports_validation_result(
    release_artifact_contract, release_assets, tmp_path, monkeypatch, capsys,
):
    python_dir, windows_dir, python_sboms, windows_sboms = release_assets
    monkeypatch.setitem(
        release_artifact_contract["create_manifest"].__globals__,
        "verify_sbom",
        lambda *args, **kwargs: None,
    )
    arguments = [
        "check_release_artifacts.py",
        "--python-dir", str(python_dir),
        "--windows-dir", str(windows_dir),
        "--python-sbom-dir", str(python_sboms),
        "--windows-sbom-dir", str(windows_sboms),
        "--version", "0.3.0",
        "--commit", "a" * 40,
        "--output", str(tmp_path / "release-manifest.json"),
    ]
    monkeypatch.setattr(sys, "argv", arguments)
    assert release_artifact_contract["main"]() == 0
    assert "Verified 2 Python artifacts" in capsys.readouterr().out

    arguments[arguments.index("0.3.0")] = "0.3.0-SNAPSHOT"
    assert release_artifact_contract["main"]() == 1
    assert "stable X.Y.Z" in capsys.readouterr().err


def test_release_artifact_cli_reports_success_and_invalid_version(
    release_artifact_contract, release_assets, tmp_path, monkeypatch, capsys,
):
    python_dir, windows_dir, python_sboms, windows_sboms = release_assets
    monkeypatch.setitem(
        release_artifact_contract["create_manifest"].__globals__,
        "verify_sbom",
        lambda *args, **kwargs: None,
    )
    output = tmp_path / "release-manifest.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_release_artifacts.py",
            "--python-dir", str(python_dir),
            "--windows-dir", str(windows_dir),
            "--python-sbom-dir", str(python_sboms),
            "--windows-sbom-dir", str(windows_sboms),
            "--version", "0.3.0",
            "--commit", "a" * 40,
            "--output", str(output),
        ],
    )
    assert release_artifact_contract["main"]() == 0
    assert "Verified 2 Python artifacts" in capsys.readouterr().out

    sys.argv[sys.argv.index("0.3.0")] = "0.3.0-rc.1"
    assert release_artifact_contract["main"]() == 1
    assert "stable X.Y.Z" in capsys.readouterr().err
