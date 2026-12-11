import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_release_checksums.py"
SPEC = importlib.util.spec_from_file_location("verify_release_checksums", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
checksums = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checksums)


def manifest_line(content: bytes, path: str) -> str:
    return f"{hashlib.sha256(content).hexdigest()}  {path}\n"


def test_verify_accepts_flat_download_for_nested_release_paths(tmp_path):
    content = b"release asset"
    (tmp_path / "artifact.zip").write_bytes(content)
    (tmp_path / "SHA256SUMS.txt").write_text(
        manifest_line(content, "release-assets/windows/artifact.zip"),
        encoding="utf-8",
    )

    checksums.verify(tmp_path)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("not-a-checksum\n", "malformed checksum line"),
        ("0" * 64 + "  ../artifact.zip\n", "unsafe asset path"),
        ("0" * 64 + "  C:\\artifact.zip\n", "unsafe asset path"),
        (
            "0" * 64 + "  release-assets/one/artifact.zip\n"
            + "0" * 64 + "  release-assets/two/artifact.zip\n",
            "duplicate asset name",
        ),
    ],
)
def test_parse_manifest_rejects_invalid_entries(tmp_path, line, message):
    manifest = tmp_path / "SHA256SUMS.txt"
    manifest.write_text(line, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        checksums.parse_manifest(manifest)


def test_verify_reports_missing_and_unexpected_downloads(tmp_path):
    listed = b"listed"
    (tmp_path / "SHA256SUMS.txt").write_text(
        manifest_line(listed, "release-assets/python/listed.whl"),
        encoding="utf-8",
    )
    (tmp_path / "other.zip").write_bytes(b"other")

    with pytest.raises(RuntimeError, match=r"missing: listed\.whl.*unexpected: other\.zip"):
        checksums.verify(tmp_path)


def test_verify_rejects_changed_bytes(tmp_path):
    original = b"original"
    (tmp_path / "artifact.zip").write_bytes(b"changed")
    (tmp_path / "SHA256SUMS.txt").write_text(
        manifest_line(original, "release-assets/windows/artifact.zip"),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="Checksum mismatch for artifact.zip"):
        checksums.verify(tmp_path)


def test_parse_manifest_rejects_missing_or_empty_manifest(tmp_path):
    with pytest.raises(FileNotFoundError, match="Checksum manifest not found"):
        checksums.parse_manifest(tmp_path / "SHA256SUMS.txt")
    manifest = tmp_path / "SHA256SUMS.txt"
    manifest.write_text("\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no asset entries"):
        checksums.parse_manifest(manifest)


def test_main_verifies_requested_download_directory(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify_release_checksums.py", str(tmp_path)],
    )
    monkeypatch.setattr(checksums, "verify", lambda directory: calls.append(directory))

    checksums.main()

    assert calls == [tmp_path]
