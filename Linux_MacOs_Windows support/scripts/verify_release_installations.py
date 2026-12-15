"""Verify wheel and source-archive installs in separate clean environments."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def release_artifacts(dist_dir: Path, version: str) -> tuple[Path, Path]:
    wheel = dist_dir / f"lfsdc-{version}-py3-none-any.whl"
    sdist = dist_dir / f"lfsdc-{version}.tar.gz"
    missing = [str(path) for path in (wheel, sdist) if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Expected release artifact(s) not found: {', '.join(missing)}")
    return wheel, sdist


def clean_environment() -> dict[str, str]:
    environment = os.environ.copy()
    environment.pop("PYTHONHOME", None)
    environment.pop("PYTHONPATH", None)
    environment["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    environment["PIP_NO_INPUT"] = "1"
    return environment


def run(command: list[str], *, cwd: Path, environment: dict[str, str]) -> subprocess.CompletedProcess:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        output = "\n".join(part for part in (result.stdout, result.stderr) if part)
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}\n{output}")
    return result


def venv_paths(environment: Path) -> tuple[Path, Path]:
    scripts = environment / ("Scripts" if os.name == "nt" else "bin")
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    cli = scripts / ("api-format-fix.exe" if os.name == "nt" else "api-format-fix")
    return python, cli


def verify_artifact(artifact: Path, version: str, workspace: Path) -> None:
    environment = workspace / ("wheel" if artifact.suffix == ".whl" else "sdist")
    run(
        [sys.executable, "-m", "venv", str(environment)],
        cwd=workspace,
        environment=clean_environment(),
    )
    python, cli = venv_paths(environment)
    run(
        [str(python), "-m", "pip", "install", str(artifact.resolve())],
        cwd=workspace,
        environment=clean_environment(),
    )
    smoke = (
        "import sys\n"
        "from pathlib import Path\n"
        "import api_format_fix\n"
        "root = Path(sys.argv[1]).resolve()\n"
        "module = Path(api_format_fix.__file__).resolve()\n"
        "assert module.is_relative_to(root), (module, root)\n"
        "assert api_format_fix.__version__ == sys.argv[2], api_format_fix.__version__\n"
        "assert 'format_content' in api_format_fix.__all__\n"
        "assert 'get_format_capabilities' in api_format_fix.__all__\n"
        "assert api_format_fix.get_format_capabilities()['.md'].can_read is True\n"
        "output = api_format_fix.format_content('# Release smoke', 'md', 'html')\n"
        "assert isinstance(output, str) and '<h1>Release smoke</h1>' in output\n"
        "print(api_format_fix.__version__)\n"
    )
    result = run(
        [str(python), "-c", smoke, str(environment.resolve()), version],
        cwd=workspace,
        environment=clean_environment(),
    )
    cli_result = run(
        [str(cli), "--version"],
        cwd=workspace,
        environment=clean_environment(),
    )
    expected_version = f"api-format-fix {version}"
    if result.stdout.strip() != version:
        raise RuntimeError(f"Installed import reported unexpected version: {result.stdout!r}")
    if cli_result.stdout.strip() != expected_version:
        raise RuntimeError(f"Installed CLI reported unexpected version: {cli_result.stdout!r}")
    print(f"Verified {artifact.name}: public API, conversion, and CLI entry point")


def verify(dist_dir: Path, version: str) -> None:
    wheel, sdist = release_artifacts(dist_dir.resolve(), version)
    with tempfile.TemporaryDirectory(prefix="lfsdc-release-install-") as temporary:
        workspace = Path(temporary)
        verify_artifact(wheel, version, workspace)
        verify_artifact(sdist, version, workspace)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Install and smoke-test Python wheel and source-archive artifacts."
    )
    parser.add_argument(
        "--dist-dir",
        type=Path,
        default=Path("dist"),
        help="Directory containing the built wheel and source archive",
    )
    parser.add_argument("--expected-version", required=True, help="Expected package version")
    args = parser.parse_args()
    verify(args.dist_dir, args.expected_version)


if __name__ == "__main__":
    main()
