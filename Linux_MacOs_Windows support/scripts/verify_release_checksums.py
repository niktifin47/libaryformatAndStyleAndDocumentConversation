"""Verify a release checksum manifest against downloaded GitHub Release assets."""

import argparse
import hashlib
import re
from pathlib import Path, PurePosixPath

CHECKSUM = re.compile(r"(?P<digest>[0-9a-fA-F]{64}) (?P<marker>[ *])(?P<path>.+)")


def parse_manifest(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise FileNotFoundError(f"Checksum manifest not found: {path}")
    checksums: dict[str, str] = {}
    for number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw_line:
            continue
        match = CHECKSUM.fullmatch(raw_line)
        if match is None:
            raise ValueError(f"{path}: malformed checksum line {number}: {raw_line!r}")
        relative = PurePosixPath(match["path"])
        if relative.is_absolute() or "\\" in match["path"] or ".." in relative.parts:
            raise ValueError(f"{path}: unsafe asset path on line {number}: {match['path']!r}")
        name = relative.name
        if not name or name in {".", ".."}:
            raise ValueError(f"{path}: missing asset name on line {number}")
        if name in checksums:
            raise ValueError(f"{path}: duplicate asset name {name!r}")
        checksums[name] = match["digest"].lower()
    if not checksums:
        raise ValueError(f"{path}: checksum manifest has no asset entries")
    return checksums


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(download_dir: Path, manifest_name: str = "SHA256SUMS.txt") -> None:
    manifest = download_dir / manifest_name
    checksums = parse_manifest(manifest)
    actual = {
        path.name
        for path in download_dir.iterdir()
        if path.is_file() and path.name != manifest_name
    }
    missing = sorted(checksums.keys() - actual)
    unexpected = sorted(actual - checksums.keys())
    if missing or unexpected:
        details = []
        if missing:
            details.append(f"missing: {', '.join(missing)}")
        if unexpected:
            details.append(f"unexpected: {', '.join(unexpected)}")
        raise RuntimeError(f"Downloaded asset set does not match checksum manifest ({'; '.join(details)})")
    for name, expected in checksums.items():
        calculated = sha256(download_dir / name)
        if calculated != expected:
            raise RuntimeError(
                f"Checksum mismatch for {name}: expected {expected}, calculated {calculated}"
            )
        print(f"{name}: OK")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify GitHub Release assets against a flat download of SHA256SUMS.txt."
    )
    parser.add_argument("download_dir", type=Path, help="Directory containing downloaded assets")
    args = parser.parse_args()
    verify(args.download_dir)


if __name__ == "__main__":
    main()
