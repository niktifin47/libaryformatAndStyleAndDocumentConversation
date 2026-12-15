import subprocess
import sys
from pathlib import Path
from runpy import run_path

import pytest


@pytest.fixture
def release_tag_contract():
    return run_path(
        str(Path(__file__).resolve().parents[2] / "scripts" / "check_release_tag.py")
    )


def git(root: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *arguments],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def create_remote_release(tmp_path: Path) -> tuple[Path, Path, str]:
    checkout = tmp_path / "checkout"
    remote = tmp_path / "origin.git"
    checkout.mkdir()
    git(checkout, "init", "-q")
    git(checkout, "config", "user.name", "Release Test")
    git(checkout, "config", "user.email", "release@example.invalid")
    (checkout / "release.txt").write_text("approved\n", encoding="utf-8")
    git(checkout, "add", "release.txt")
    git(checkout, "commit", "-qm", "Release fixture")
    commit = git(checkout, "rev-parse", "HEAD")
    git(checkout, "-c", "tag.gpgsign=false", "tag", "v1.2.3")

    git(tmp_path, "init", "--bare", "-q", str(remote))
    git(checkout, "remote", "add", "origin", str(remote))
    git(checkout, "push", "-q", "origin", "HEAD:refs/heads/main", "refs/tags/v1.2.3")
    return checkout, remote, commit


def test_release_tag_rechecks_remote_tag_against_approved_sha(tmp_path, release_tag_contract):
    checkout, _, commit = create_remote_release(tmp_path)
    release_tag_contract["check"](checkout, commit, "v1.2.3")


def test_release_tag_rejects_moved_remote_tag(tmp_path, release_tag_contract):
    checkout, remote, commit = create_remote_release(tmp_path)
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--branch", "main", str(remote), str(clone))
    git(clone, "config", "user.name", "Release Test")
    git(clone, "config", "user.email", "release@example.invalid")
    (clone / "release.txt").write_text("moved\n", encoding="utf-8")
    git(clone, "commit", "-am", "Move release tag")
    git(clone, "-c", "tag.gpgsign=false", "tag", "-f", "v1.2.3")
    git(clone, "push", "-q", "--force", "origin", "refs/tags/v1.2.3")

    with pytest.raises(ValueError, match="Git fetch failed|no longer points"):
        release_tag_contract["check"](checkout, commit, "v1.2.3")


def test_release_tag_rejects_tag_at_different_commit(
    release_tag_contract, tmp_path, monkeypatch,
):
    checkout, _, commit = create_remote_release(tmp_path)
    original_run = subprocess.run

    def report_mismatched_target(command, *args, **kwargs):
        if "rev-parse" in command:
            return subprocess.CompletedProcess(command, 0, stdout="b" * 40, stderr="")
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", report_mismatched_target)
    with pytest.raises(ValueError, match="no longer points"):
        release_tag_contract["check"](checkout, commit, "v1.2.3")


def test_release_tag_rejects_branch_names_and_non_python_tags(release_tag_contract, tmp_path):
    with pytest.raises(ValueError, match="full 40-character SHA"):
        release_tag_contract["check"](tmp_path, "main", "v1.2.3")
    with pytest.raises(ValueError, match="stable X.Y.Z"):
        release_tag_contract["check"](tmp_path, "a" * 40, "release")


def test_release_tag_surfaces_git_execution_errors(
    release_tag_contract, tmp_path, monkeypatch,
):
    def missing_git(*args, **kwargs):
        raise FileNotFoundError("git unavailable")

    monkeypatch.setattr(subprocess, "run", missing_git)
    with pytest.raises(ValueError, match="Git fetch failed"):
        release_tag_contract["git"](tmp_path, "fetch", "origin")


def test_release_tag_cli_verifies_and_reports_invalid_tag(
    release_tag_contract, tmp_path, monkeypatch, capsys,
):
    checkout, _, commit = create_remote_release(tmp_path)
    monkeypatch.chdir(checkout)
    monkeypatch.setattr(
        sys,
        "argv",
        ["check_release_tag.py", "--commit", commit, "--tag", "v1.2.3"],
    )
    assert release_tag_contract["main"]() == 0
    assert "still points to the approved commit" in capsys.readouterr().out

    monkeypatch.setattr(
        sys,
        "argv",
        ["check_release_tag.py", "--commit", commit, "--tag", "release"],
    )
    assert release_tag_contract["main"]() == 1
    assert "stable X.Y.Z" in capsys.readouterr().err
