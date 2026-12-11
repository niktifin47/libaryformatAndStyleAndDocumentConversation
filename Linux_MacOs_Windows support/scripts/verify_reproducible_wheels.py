"""Compare wheel hashes from two independent builds with pinned inputs."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from importlib import metadata
from pathlib import Path

DEFAULT_EPOCH = "1700000000"
EXPECTED_BUILD_VERSION = "1.6.1"
IGNORED_NAMES = {
    ".git",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "build",
    "dist",
    "reports",
}


def copy_source(source: Path, destination: Path, mtime: int) -> None:
    def ignore(_directory: str, names: list[str]) -> set[str]:
        return {
            name
            for name in names
            if name in IGNORED_NAMES or name.endswith((".egg-info", ".pyc", ".pyo"))
        }

    shutil.copytree(source, destination, ignore=ignore)
    for path in sorted((destination, *destination.rglob("*")), reverse=True):
        os.utime(path, (mtime, mtime))


def clean_environment(epoch: str) -> dict[str, str]:
    environment = os.environ.copy()
    environment.pop("PYTHONHOME", None)
    environment.pop("PYTHONPATH", None)
    environment["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    environment["PIP_NO_INPUT"] = "1"
    environment["SOURCE_DATE_EPOCH"] = epoch
    return environment


def build_command(source: Path, output: Path, constraints: Path) -> list[str]:
    return [
        sys.executable,
        "-m",
        "build",
        "--dependency-constraints-txt",
        str(constraints.resolve()),
        "--outdir",
        str(output.resolve()),
        str(source.resolve()),
    ]


def run_build(source: Path, output: Path, constraints: Path, epoch: str) -> Path:
    result = subprocess.run(
        build_command(source, output, constraints),
        env=clean_environment(epoch),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        output_text = "\n".join(part for part in (result.stdout, result.stderr) if part)
        raise RuntimeError(
            f"Wheel build failed for {source} ({result.returncode}):\n{output_text}"
        )
    wheels = sorted(output.glob("*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"Expected exactly one wheel in {output}, found {len(wheels)}")
    return wheels[0]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def compare_wheels(first: Path, second: Path) -> str:
    if first.name != second.name:
        raise RuntimeError(f"Wheel names differ: {first.name!r} and {second.name!r}")
    first_hash = sha256(first)
    second_hash = sha256(second)
    if first_hash != second_hash:
        raise RuntimeError(
            f"Wheel hashes differ for {first.name}: {first_hash} != {second_hash}"
        )
    return first_hash


def verify(source: Path, constraints: Path, epoch: str, delay_seconds: float) -> str:
    if not (source / "pyproject.toml").is_file():
        raise FileNotFoundError(f"Python project not found: {source / 'pyproject.toml'}")
    if not constraints.is_file():
        raise FileNotFoundError(f"Build constraints not found: {constraints}")
    installed_build = metadata.version("build")
    if installed_build != EXPECTED_BUILD_VERSION:
        raise RuntimeError(
            f"Expected build=={EXPECTED_BUILD_VERSION}, found build=={installed_build}"
        )
    with tempfile.TemporaryDirectory(prefix="lfsdc-wheel-repro-") as temporary:
        workspace = Path(temporary)
        first_source = workspace / "source-one"
        second_source = workspace / "source-two"
        copy_source(source.resolve(), first_source, int(epoch) - 86400)
        copy_source(source.resolve(), second_source, int(epoch) + 86400)
        first = run_build(
            first_source, workspace / "output-one", constraints.resolve(), epoch
        )
        time.sleep(delay_seconds)
        second = run_build(
            second_source, workspace / "output-two", constraints.resolve(), epoch
        )
        digest = compare_wheels(first, second)
        print(f"{first.name}: reproducible SHA-256 {digest}")
        return digest


def main() -> None:
    package_dir = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Compare wheels from independent source copies with pinned build inputs."
    )
    parser.add_argument("--source", type=Path, default=package_dir)
    parser.add_argument(
        "--constraints",
        type=Path,
        default=package_dir / "release-build-constraints.txt",
    )
    parser.add_argument("--source-date-epoch", default=DEFAULT_EPOCH)
    parser.add_argument("--delay-seconds", type=float, default=2.0)
    args = parser.parse_args()
    verify(args.source, args.constraints, args.source_date_epoch, args.delay_seconds)


if __name__ == "__main__":
    main()
