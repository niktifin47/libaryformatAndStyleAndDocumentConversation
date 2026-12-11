import importlib.util
from pathlib import Path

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
