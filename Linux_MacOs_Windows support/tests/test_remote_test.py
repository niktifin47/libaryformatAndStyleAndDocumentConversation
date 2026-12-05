import importlib.util
import subprocess
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "remote_test.py"
spec = importlib.util.spec_from_file_location("remote_test", SCRIPT)
assert spec is not None and spec.loader is not None
remote_test = importlib.util.module_from_spec(spec)
spec.loader.exec_module(remote_test)


def test_snapshot_includes_worktree_edits_and_untracked_files_but_not_ignored_files(
    tmp_path, monkeypatch,
):
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text(".env\n", encoding="utf-8")
    (root / "tracked file.txt").write_text("original", encoding="utf-8")
    (root / "deleted.txt").write_text("deleted", encoding="utf-8")
    subprocess.run(
        ["git", "add", ".gitignore", "tracked file.txt", "deleted.txt"], cwd=root, check=True,
    )
    (root / "tracked file.txt").write_text("edited worktree", encoding="utf-8")
    (root / "deleted.txt").unlink()
    (root / "new.txt").write_text("untracked", encoding="utf-8")
    (root / ".env").write_text("ignored", encoding="utf-8")
    monkeypatch.setattr(remote_test, "ROOT", root)
    archive_path = tmp_path / "snapshot.tar.gz"
    remote_test.create_snapshot(archive_path)
    with tarfile.open(archive_path) as archive:
        assert set(archive.getnames()) == {".gitignore", "tracked file.txt", "new.txt"}
        edited = archive.extractfile("tracked file.txt")
        assert edited is not None
        assert edited.read() == b"edited worktree"


@pytest.mark.parametrize("exit_code", [0, 1])
def test_remote_checks_download_reports_even_on_failure(tmp_path, monkeypatch, exit_code):
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        status = exit_code if len(commands) == 3 else 0
        return subprocess.CompletedProcess(command, status)

    monkeypatch.setattr(remote_test.subprocess, "run", run)
    passed = remote_test.run_target(
        "ubuntu", tmp_path / "ssh config", tmp_path / "snapshot.tar.gz", tmp_path, "test-run",
    )
    assert passed is (exit_code == 0)
    assert len(commands) == 4
    assert commands[-1][0] == "scp"
    assert "-r" in commands[-1]
    assert commands[-1][-2].endswith("/test-run/reports")
    assert all("BatchMode=yes" in command for command in commands)
    assert all("StrictHostKeyChecking=yes" in command for command in commands)


def test_transport_failure_is_reported_without_running_checks(tmp_path, monkeypatch, capsys):
    def run(command, **kwargs):
        raise subprocess.CalledProcessError(255, command)

    monkeypatch.setattr(remote_test.subprocess, "run", run)
    assert not remote_test.run_target(
        "arch", tmp_path / "config", tmp_path / "snapshot.tar.gz", tmp_path, "test-run",
    )
    assert "arch: FAILED" in capsys.readouterr().out
    assert (tmp_path / "arch" / "transport.log").is_file()
