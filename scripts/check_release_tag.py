"""Recheck that the release tag still points to the exact approved commit."""

import argparse
import re
import subprocess
import sys
from pathlib import Path

COMMIT = re.compile(r"[0-9a-f]{40}")
TAG = re.compile(
    r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
)


def git(root: Path, *arguments: str) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"Git {arguments[0]} failed") from error
    if result.returncode:
        raise ValueError(f"Git {arguments[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def check(root: Path, commit: str, tag: str, remote: str = "origin") -> None:
    if not isinstance(commit, str) or COMMIT.fullmatch(commit) is None:
        raise ValueError("Approved release commit must be a full 40-character SHA")
    if not isinstance(tag, str) or TAG.fullmatch(tag) is None:
        raise ValueError("Release tag must be v followed by a stable X.Y.Z Python version")
    ref = f"refs/tags/{tag}"
    git(root, "fetch", "--no-tags", remote, f"{ref}:{ref}")
    tagged_commit = git(root, "rev-parse", "--verify", f"{ref}^{{commit}}")
    if tagged_commit != commit:
        raise ValueError("Release tag no longer points to the approved commit")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="Full approved commit SHA")
    parser.add_argument("--tag", required=True, help="Existing v<python_version> tag")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        check(args.root, args.commit, args.tag)
    except (OSError, ValueError) as error:
        print(f"Release tag check failed:\n{error}", file=sys.stderr)
        return 1
    print(f"{args.tag} still points to the approved commit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
