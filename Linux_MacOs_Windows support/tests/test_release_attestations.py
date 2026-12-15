import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_release_attestations.py"
SPEC = importlib.util.spec_from_file_location("verify_release_attestations", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
attestations = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(attestations)


@pytest.mark.parametrize(
    "missing",
    ["lfsdc-1.2.3-py3-none-any.whl", "api-format-fix-windows-x64.zip"],
)
def test_release_artifacts_report_each_missing_subject(tmp_path, missing):
    wheel = tmp_path / "lfsdc-1.2.3-py3-none-any.whl"
    windows_zip = tmp_path / "api-format-fix-windows-x64.zip"
    wheel.touch()
    windows_zip.touch()
    (tmp_path / missing).unlink()

    with pytest.raises(FileNotFoundError, match=missing.replace(".", r"\.")):
        attestations.release_artifacts(tmp_path, "1.2.3")


def test_verification_command_enforces_release_identity(tmp_path):
    artifact = tmp_path / "artifact.whl"

    command = attestations.verification_command(
        artifact, "owner/repository", "v1.2.3"
    )

    assert command == [
        "gh",
        "attestation",
        "verify",
        str(artifact),
        "--repo",
        "owner/repository",
        "--signer-workflow",
        "owner/repository/.github/workflows/release.yml",
        "--source-ref",
        "refs/tags/v1.2.3",
        "--deny-self-hosted-runners",
    ]


def test_coordinated_verification_binds_to_exact_main_commit(tmp_path):
    commit = "a" * 40
    command = attestations.verification_command(
        tmp_path / "artifact.whl",
        "owner/repository",
        "v1.2.3",
        commit=commit,
    )

    assert command == [
        "gh",
        "attestation",
        "verify",
        str(tmp_path / "artifact.whl"),
        "--repo",
        "owner/repository",
        "--signer-workflow",
        "owner/repository/.github/workflows/coordinated-release.yml",
        "--source-ref",
        "refs/heads/main",
        "--deny-self-hosted-runners",
        "--source-digest",
        commit,
    ]


def test_verify_rejects_mismatched_tag_before_reading_assets(tmp_path):
    with pytest.raises(ValueError, match="does not match release version"):
        attestations.verify(tmp_path, "1.2.3", "v1.2.4", "owner/repository")


def test_verify_rejects_invalid_source_commit_before_reading_assets(tmp_path):
    with pytest.raises(ValueError, match="full 40-character commit SHA"):
        attestations.verify(
            tmp_path,
            "1.2.3",
            "v1.2.3",
            "owner/repository",
            commit="main",
        )


def test_verify_checks_both_attested_subjects(tmp_path, monkeypatch):
    wheel = tmp_path / "lfsdc-1.2.3-py3-none-any.whl"
    windows_zip = tmp_path / "api-format-fix-windows-x64.zip"
    wheel.touch()
    windows_zip.touch()
    commands = []

    def run(command, **kwargs):
        commands.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", run)

    attestations.verify(
        tmp_path,
        "1.2.3",
        "v1.2.3",
        "owner/repository",
        commit="b" * 40,
    )

    assert [Path(command[3]).name for command, _ in commands] == [
        wheel.name,
        windows_zip.name,
    ]
    assert all(
        "--source-digest" in command
        and "b" * 40 in command
        and "refs/heads/main" in command
        for command, _ in commands
    )
    assert all(kwargs == {
        "capture_output": True,
        "text": True,
        "check": False,
    } for _, kwargs in commands)


def test_run_verification_reports_explicit_artifact_failure(tmp_path, monkeypatch):
    artifact = tmp_path / "artifact.whl"
    artifact.touch()

    def run(*args, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="no valid attestations")

    monkeypatch.setattr(subprocess, "run", run)

    with pytest.raises(RuntimeError, match=r"(?s)artifact\.whl.*no valid attestations"):
        attestations.run_verification(["gh"], artifact)


def test_run_verification_reports_missing_github_cli(monkeypatch, tmp_path):
    def run(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", run)

    with pytest.raises(RuntimeError, match="GitHub CLI 'gh' is required"):
        attestations.run_verification(["gh"], tmp_path / "artifact.whl")


def test_main_passes_cli_inputs_to_verifier(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "verify_release_attestations.py",
            str(tmp_path),
            "--version",
            "1.2.3",
            "--tag",
            "v1.2.3",
            "--repo",
            "owner/repository",
        ],
    )
    monkeypatch.setattr(
        attestations,
        "verify",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    attestations.main()

    assert calls == [(
        (tmp_path, "1.2.3", "v1.2.3", "owner/repository"),
        {"commit": None, "workflow": None, "source_ref": None},
    )]
