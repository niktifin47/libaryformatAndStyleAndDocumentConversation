import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_reproducible_wheels.py"
SPEC = importlib.util.spec_from_file_location("verify_reproducible_wheels", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
reproducibility = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reproducibility)


def test_copy_source_excludes_generated_outputs_and_applies_distinct_mtimes(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "pyproject.toml").write_text("project = true\n", encoding="utf-8")
    (source / "dist").mkdir()
    (source / "dist" / "old.whl").write_bytes(b"old")
    (source / "src").mkdir()
    (source / "src" / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    destination = tmp_path / "copy"

    reproducibility.copy_source(source, destination, 1_700_000_000)

    assert (destination / "pyproject.toml").is_file()
    assert (destination / "src" / "module.py").is_file()
    assert not (destination / "dist").exists()
    assert (destination / "src" / "module.py").stat().st_mtime == 1_700_000_000


def test_build_command_uses_pinned_constraints_and_separate_output(tmp_path):
    command = reproducibility.build_command(
        tmp_path / "source", tmp_path / "output", tmp_path / "constraints.txt"
    )

    assert command[:3] == [reproducibility.sys.executable, "-m", "build"]
    assert command[command.index("--dependency-constraints-txt") + 1] == str(
        (tmp_path / "constraints.txt").resolve()
    )
    assert command[command.index("--outdir") + 1] == str((tmp_path / "output").resolve())


def test_compare_wheels_accepts_identical_bytes(tmp_path):
    first = tmp_path / "first" / "lfsdc-1.2.3-py3-none-any.whl"
    second = tmp_path / "second" / "lfsdc-1.2.3-py3-none-any.whl"
    first.parent.mkdir()
    second.parent.mkdir()
    first.write_bytes(b"wheel")
    second.write_bytes(b"wheel")

    assert reproducibility.compare_wheels(first, second) == reproducibility.sha256(first)


def test_compare_wheels_rejects_different_bytes(tmp_path):
    first = tmp_path / "first" / "lfsdc-1.2.3-py3-none-any.whl"
    second = tmp_path / "second" / "lfsdc-1.2.3-py3-none-any.whl"
    first.parent.mkdir()
    second.parent.mkdir()
    first.write_bytes(b"wheel-one")
    second.write_bytes(b"wheel-two")

    with pytest.raises(RuntimeError, match="Wheel hashes differ"):
        reproducibility.compare_wheels(first, second)


def test_verify_rejects_invalid_source_before_building(tmp_path):
    constraints = tmp_path / "constraints.txt"
    constraints.write_text("wheel==1\n", encoding="utf-8")

    with pytest.raises(FileNotFoundError, match=r"pyproject\.toml"):
        reproducibility.verify(tmp_path, constraints, "1700000000", 0)


def test_clean_environment_pins_source_date_epoch(monkeypatch):
    monkeypatch.setenv("PYTHONHOME", "stale-home")
    monkeypatch.setenv("PYTHONPATH", "stale-source")

    environment = reproducibility.clean_environment("1700000000")

    assert "PYTHONHOME" not in environment
    assert "PYTHONPATH" not in environment
    assert environment["SOURCE_DATE_EPOCH"] == "1700000000"
    assert os.environ["PYTHONPATH"] == "stale-source"


def test_run_build_returns_exactly_one_wheel(tmp_path, monkeypatch):
    output = tmp_path / "output"

    def run(command, **kwargs):
        output.mkdir()
        (output / "lfsdc-1.2.3-py3-none-any.whl").write_bytes(b"wheel")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(reproducibility.subprocess, "run", run)

    wheel = reproducibility.run_build(
        tmp_path / "source", output, tmp_path / "constraints.txt", "1700000000"
    )

    assert wheel.name == "lfsdc-1.2.3-py3-none-any.whl"


def test_run_build_surfaces_backend_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(
        reproducibility.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1, stdout="", stderr="backend failed"
        ),
    )

    with pytest.raises(RuntimeError, match="backend failed"):
        reproducibility.run_build(
            tmp_path / "source",
            tmp_path / "output",
            tmp_path / "constraints.txt",
            "1700000000",
        )


def test_verify_builds_two_independent_copies(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "pyproject.toml").write_text("", encoding="utf-8")
    constraints = tmp_path / "constraints.txt"
    constraints.write_text("", encoding="utf-8")
    copied = []
    built = []
    monkeypatch.setattr(reproducibility.metadata, "version", lambda name: "1.6.1")
    monkeypatch.setattr(
        reproducibility,
        "copy_source",
        lambda source_path, destination, mtime: copied.append(
            (source_path, destination, mtime)
        ),
    )

    def run_build(source_path, output, constraints_path, epoch):
        built.append((source_path, output, constraints_path, epoch))
        return output / "wheel.whl"

    monkeypatch.setattr(reproducibility, "run_build", run_build)
    monkeypatch.setattr(reproducibility.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(reproducibility, "compare_wheels", lambda first, second: "digest")

    assert reproducibility.verify(source, constraints, "1700000000", 2) == "digest"
    assert len(copied) == 2
    assert copied[0][2] != copied[1][2]
    assert len(built) == 2
