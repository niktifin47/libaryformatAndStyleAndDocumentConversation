"""Verify GitHub build provenance for a Python wheel and Windows ZIP."""

import argparse
import re
import subprocess
from pathlib import Path

DEFAULT_REPOSITORY = "niktifin47/libaryformatAndStyleAndDocumentConversation"
WORKFLOW = ".github/workflows/coordinated-release.yml"
HISTORICAL_WORKFLOW = ".github/workflows/release.yml"
SEMVER = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z][0-9A-Za-z.+-]*)?")
COMMIT = re.compile(r"[0-9a-f]{40}")


def release_artifacts(download_dir: Path, version: str) -> tuple[Path, Path]:
    if SEMVER.fullmatch(version) is None:
        raise ValueError(f"Invalid release version: {version!r}")
    wheel = download_dir / f"lfsdc-{version}-py3-none-any.whl"
    windows_zip = download_dir / "api-format-fix-windows-x64.zip"
    missing = [str(path) for path in (wheel, windows_zip) if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Expected attested artifact(s) not found: {', '.join(missing)}")
    return wheel, windows_zip


def verification_command(
    artifact: Path,
    repository: str,
    tag: str,
    *,
    commit: str | None = None,
    workflow: str | None = None,
    source_ref: str | None = None,
) -> list[str]:
    if commit is not None and COMMIT.fullmatch(commit) is None:
        raise ValueError("Attestation source must be a full 40-character commit SHA")
    signer_workflow = workflow or (WORKFLOW if commit else HISTORICAL_WORKFLOW)
    expected_source_ref = source_ref or (
        "refs/heads/main" if commit else f"refs/tags/{tag}"
    )
    command = [
        "gh",
        "attestation",
        "verify",
        str(artifact),
        "--repo",
        repository,
        "--signer-workflow",
        f"{repository}/{signer_workflow}",
        "--source-ref",
        expected_source_ref,
        "--deny-self-hosted-runners",
    ]
    if commit is not None:
        command.extend(["--source-digest", commit])
    return command


def run_verification(command: list[str], artifact: Path) -> None:
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise RuntimeError("GitHub CLI 'gh' is required for attestation verification.") from error
    if result.returncode != 0:
        output = "\n".join(part for part in (result.stdout, result.stderr) if part)
        raise RuntimeError(
            f"Attestation verification failed for {artifact.name} ({result.returncode}):\n{output}"
        )
    print(f"{artifact.name}: attestation verified")


def verify(
    download_dir: Path,
    version: str,
    tag: str,
    repository: str,
    *,
    commit: str | None = None,
    workflow: str | None = None,
    source_ref: str | None = None,
) -> None:
    if tag != f"v{version}":
        raise ValueError(f"Tag {tag!r} does not match release version {version!r}")
    if commit is not None and COMMIT.fullmatch(commit) is None:
        raise ValueError("Attestation source must be a full 40-character commit SHA")
    for artifact in release_artifacts(download_dir, version):
        run_verification(
            verification_command(
                artifact,
                repository,
                tag,
                commit=commit,
                workflow=workflow,
                source_ref=source_ref,
            ),
            artifact,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify GitHub build provenance for a release wheel and Windows ZIP."
    )
    parser.add_argument("download_dir", type=Path, help="Directory containing downloaded assets")
    parser.add_argument("--version", required=True, help="Release version without the leading v")
    parser.add_argument("--tag", required=True, help="Expected release tag")
    parser.add_argument("--commit", help="Exact source commit for coordinated releases")
    parser.add_argument("--workflow", help="Signer workflow path for historical verification")
    parser.add_argument("--source-ref", help="Expected source Git ref")
    parser.add_argument("--repo", default=DEFAULT_REPOSITORY, help="GitHub repository owner/name")
    args = parser.parse_args()
    verify(
        args.download_dir,
        args.version,
        args.tag,
        args.repo,
        commit=args.commit,
        workflow=args.workflow,
        source_ref=args.source_ref,
    )


if __name__ == "__main__":
    main()
