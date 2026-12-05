"""Run Python and TypeScript checks on the local OpenSSH test VMs."""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import tarfile
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("ubuntu", "fedora", "arch")


def create_snapshot(destination: Path) -> None:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
    )
    paths = sorted({os.fsdecode(path) for path in result.stdout.split(b"\0") if path})
    with tarfile.open(destination, "w:gz") as archive:
        for name in paths:
            path = ROOT / name
            if not path.exists() and not path.is_symlink():
                continue
            archive.add(path, arcname=name, recursive=False)


def run_target(target: str, config: Path, snapshot: Path, reports: Path, run_id: str) -> bool:
    host = f"format-test-{target}"
    remote = f"api-format-fix-tests/runs/{run_id}"
    local = reports / target
    local.mkdir(parents=True)
    options = ["-F", str(config), "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes"]
    ssh = ["ssh", "-T", *options, host]
    scp = ["scp", *options]
    quoted = shlex.quote(remote)
    with (local / "transport.log").open("w", encoding="utf-8") as log:
        try:
            subprocess.run(
                [*ssh, f'cd "$HOME"; mkdir -p {quoted}/reports'],
                check=True,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            subprocess.run(
                [*scp, str(snapshot), f"{host}:{remote}/source.tar.gz"],
                check=True,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            result = subprocess.run(
                [
                    *ssh,
                    (
                        f'cd "$HOME/{remote}" && tar -xzf source.tar.gz'
                        " && bash scripts/remote-test.sh"
                    ),
                ],
                check=False,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            subprocess.run(
                [*scp, "-r", f"{host}:{remote}/reports", str(local)],
                check=True,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            if result.returncode:
                print(f"{target}: FAILED (exit {result.returncode}); reports: {local}", flush=True)
                return False
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"{target}: FAILED ({error}); transport log: {local / 'transport.log'}", flush=True)
            return False
    print(f"{target}: PASSED; reports: {local}", flush=True)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", nargs="+", choices=TARGETS, default=list(TARGETS))
    parser.add_argument(
        "--ssh-config",
        type=Path,
        default=Path.home() / ".ssh" / "api-format-fix-testing.conf",
    )
    parser.add_argument("--reports", type=Path, default=ROOT / "reports" / "remote-testing")
    args = parser.parse_args()
    config = args.ssh_config.resolve()
    if not config.is_file():
        parser.error(f"SSH config not found: {config}; see CONTRIBUTING.md for VM setup")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8]
    reports = args.reports.resolve() / run_id
    targets = list(dict.fromkeys(args.targets))
    with tempfile.TemporaryDirectory(prefix="api-format-fix-tests-") as temporary:
        snapshot = Path(temporary) / "source.tar.gz"
        create_snapshot(snapshot)
        with ThreadPoolExecutor(max_workers=len(targets)) as executor:
            results = list(
                executor.map(
                    lambda target: run_target(target, config, snapshot, reports, run_id),
                    targets,
                )
            )
    print(f"Reports: {reports}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
