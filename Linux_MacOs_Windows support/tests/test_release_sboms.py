import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "create_release_sboms.py"
SPEC = importlib.util.spec_from_file_location("create_release_sboms", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
sboms = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sboms)


def test_python_sboms_bind_the_distribution_metadata_and_hash(tmp_path):
    headers = b"Name: LFSDC\nVersion: 1.2.3\nRequires-Dist: pypdf; extra == 'pdf'\n"
    wheel = tmp_path / "lfsdc-1.2.3-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("lfsdc-1.2.3.dist-info/METADATA", headers)
    sdist = tmp_path / "lfsdc-1.2.3.tar.gz"
    with tarfile.open(sdist, "w:gz") as archive:
        for name in ("lfsdc-1.2.3/PKG-INFO", "lfsdc-1.2.3/src/lfsdc.egg-info/PKG-INFO"):
            member = tarfile.TarInfo(name)
            member.size = len(headers)
            archive.addfile(member, io.BytesIO(headers))

    output = tmp_path / "release SBOMs"
    subprocess.run(
        [sys.executable, str(SCRIPT), "--output-dir", str(output), str(wheel), str(sdist)],
        check=True,
    )
    for asset in (wheel, sdist):
        bom = json.loads((output / f"{asset.name}.cdx.json").read_text(encoding="utf-8"))
        subject = bom["metadata"]["component"]
        assert subject["purl"] == "pkg:pypi/lfsdc@1.2.3"
        assert subject["hashes"] == [{
            "alg": "SHA-256", "content": hashlib.sha256(asset.read_bytes()).hexdigest(),
        }]
        assert bom["components"] == []


def test_wheel_missing_metadata_does_not_emit_a_bom(tmp_path):
    wheel = tmp_path / "lfsdc-1.2.3-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("api_format_fix/__init__.py", "")
    output = tmp_path / "sboms"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--output-dir", str(output), str(wheel)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "expected exactly one wheel METADATA file" in result.stderr
    assert not output.exists()


def test_windows_sbom_includes_only_matched_distributions_and_the_runtime(tmp_path, monkeypatch):
    asset = tmp_path / "api-format-fix-windows-x64.zip"
    with zipfile.ZipFile(asset, "w") as archive:
        archive.writestr("api-format-fix.exe", b"build executable")

    def inspect_executable(executable):
        assert executable.read_bytes() == b"build executable"
        runtime = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
        return {runtime, "lxml/etree.pyd"}, {"api_format_fix", "pypdf._reader"}

    def distribution(name, file):
        return SimpleNamespace(
            metadata={"Name": name}, version="1.2.3", files=[PurePosixPath(file)],
        )

    monkeypatch.setattr(sboms, "bundle_contents", inspect_executable)
    monkeypatch.setattr(sboms.metadata, "distributions", lambda: [
        distribution("LFSDC", "api_format_fix/__init__.py"),
        distribution("pypdf", "pypdf/_reader.py"),
        distribution("lxml", "lxml/etree.pyd"),
        distribution("setuptools", "setuptools/__init__.py"),
    ])
    output = sboms.create_sbom(asset, tmp_path / "sboms")
    bom = json.loads(output.read_text(encoding="utf-8"))
    subject = bom["metadata"]["component"]
    assert (subject["name"], subject["version"]) == ("api-format-fix", "1.2.3")
    assert subject["hashes"][0]["content"] == hashlib.sha256(asset.read_bytes()).hexdigest()
    assert {component["name"] for component in bom["components"]} == {
        "CPython", "LFSDC", "pypdf", "lxml",
    }
    assert bom["compositions"] == [{"aggregate": "incomplete", "assemblies": [subject["bom-ref"]]}]
