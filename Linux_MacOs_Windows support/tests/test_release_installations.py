import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_release_installations.py"
SPEC = importlib.util.spec_from_file_location("verify_release_installations", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
installations = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installations)


def test_release_artifacts_select_exact_wheel_and_source_archive(tmp_path):
    wheel = tmp_path / "lfsdc-1.2.3-py3-none-any.whl"
    sdist = tmp_path / "lfsdc-1.2.3.tar.gz"
    wheel.touch()
    sdist.touch()

    assert installations.release_artifacts(tmp_path, "1.2.3") == (wheel, sdist)


@pytest.mark.parametrize(
    "missing",
    ["lfsdc-1.2.3-py3-none-any.whl", "lfsdc-1.2.3.tar.gz"],
)
def test_release_artifacts_report_each_missing_install_input(tmp_path, missing):
    wheel = tmp_path / "lfsdc-1.2.3-py3-none-any.whl"
    sdist = tmp_path / "lfsdc-1.2.3.tar.gz"
    wheel.touch()
    sdist.touch()
    (tmp_path / missing).unlink()

    with pytest.raises(FileNotFoundError, match=missing.replace(".", r"\.")):
        installations.release_artifacts(tmp_path, "1.2.3")


def test_clean_environment_cannot_reuse_checkout_imports(monkeypatch):
    monkeypatch.setenv("PYTHONHOME", "stale-home")
    monkeypatch.setenv("PYTHONPATH", "stale-source")

    environment = installations.clean_environment()

    assert "PYTHONHOME" not in environment
    assert "PYTHONPATH" not in environment
    assert environment["PIP_NO_INPUT"] == "1"
    assert os.environ["PYTHONPATH"] == "stale-source"


def test_venv_paths_match_the_current_platform(tmp_path):
    python, cli = installations.venv_paths(tmp_path)
    scripts = "Scripts" if os.name == "nt" else "bin"

    assert python.parent.name == scripts
    assert cli.parent == python.parent


def test_run_reports_failed_child_process(tmp_path, monkeypatch):
    monkeypatch.setattr(
        installations.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=7, stdout="", stderr="install failed"),
    )

    with pytest.raises(RuntimeError, match=r"(?s)Command failed \(7\).*install failed"):
        installations.run(["python", "-m", "pip"], cwd=tmp_path, environment={})


def test_verify_artifact_uses_isolated_install_and_checks_consumers(tmp_path, monkeypatch):
    artifact = tmp_path / "lfsdc-1.2.3-py3-none-any.whl"
    artifact.touch()
    responses = iter([
        SimpleNamespace(stdout="", stderr=""),
        SimpleNamespace(stdout="", stderr=""),
        SimpleNamespace(stdout="1.2.3\n", stderr=""),
        SimpleNamespace(stdout="api-format-fix 1.2.3\n", stderr=""),
    ])
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return next(responses)

    monkeypatch.setattr(installations, "run", run)

    installations.verify_artifact(artifact, "1.2.3", tmp_path / "workspace")

    assert "venv" in commands[0]
    assert commands[1][2:4] == ["pip", "install"]
    assert "-c" in commands[2]
    assert commands[3][-1] == "--version"


def test_verify_checks_both_distribution_formats(tmp_path, monkeypatch):
    (tmp_path / "lfsdc-1.2.3-py3-none-any.whl").touch()
    (tmp_path / "lfsdc-1.2.3.tar.gz").touch()
    artifacts = []
    monkeypatch.setattr(
        installations,
        "verify_artifact",
        lambda artifact, version, workspace: artifacts.append((artifact.name, version)),
    )

    installations.verify(tmp_path, "1.2.3")

    assert artifacts == [
        ("lfsdc-1.2.3-py3-none-any.whl", "1.2.3"),
        ("lfsdc-1.2.3.tar.gz", "1.2.3"),
    ]
