"""Sign and verify a prepared Maven artifact set without exposing key material."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

from validate_maven_artifacts import artifact_files, validate_release_directory

FINGERPRINT = re.compile(r"[0-9A-Fa-f]{40}")
DEFAULT_KEYSERVER = "hkps://keys.openpgp.org"
CHECKSUMS = ("md5", "sha1", "sha256")


def run_gpg(home: Path, arguments: list[str], input_data: bytes | None = None) -> bytes:
    try:
        result = subprocess.run(
            ["gpg", "--homedir", str(home), "--batch", "--no-tty", *arguments],
            input=input_data,
            capture_output=True,
            timeout=90,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"GPG {arguments[0]} failed") from error
    if result.returncode:
        raise ValueError(f"GPG {arguments[0]} failed")
    return result.stdout


def fingerprints(output: bytes) -> list[str]:
    found = []
    for line in output.decode("utf-8", errors="strict").splitlines():
        fields = line.split(":")
        if len(fields) > 9 and fields[0] == "fpr" and fields[9]:
            found.append(fields[9].upper())
    return found


def primary_secret_fingerprint(output: bytes) -> str:
    records = [line.split(":") for line in output.decode("utf-8", errors="strict").splitlines()]
    for index, fields in enumerate(records):
        if fields[0] != "sec":
            continue
        for fingerprint_record in records[index + 1:]:
            if fingerprint_record[0] in ("sec", "ssb"):
                break
            if fingerprint_record[0] == "fpr" and len(fingerprint_record) > 9:
                fingerprint = fingerprint_record[9].upper()
                if FINGERPRINT.fullmatch(fingerprint):
                    return fingerprint
        break
    raise ValueError("Maven signing key has no usable primary fingerprint")


def verify_signature_status(output: bytes, expected_fingerprint: str) -> None:
    valid_signatures = []
    for line in output.decode("utf-8", errors="strict").splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[0] != "[GNUPG:]":
            continue
        if fields[1] in {"EXPKEYSIG", "KEYEXPIRED", "KEYREVOKED", "REVKEYSIG", "SIGEXPIRED"}:
            raise ValueError("Maven signing key or signature is expired or revoked")
        if fields[1] != "VALIDSIG":
            continue
        if len(fields) < 11:
            raise ValueError("GPG returned incomplete signature verification status")
        signing_fingerprint = fields[2].upper()
        primary_fingerprint = fields[11].upper() if len(fields) > 11 else signing_fingerprint
        if (
            FINGERPRINT.fullmatch(signing_fingerprint) is None
            or FINGERPRINT.fullmatch(primary_fingerprint) is None
        ):
            raise ValueError("GPG returned an invalid signature fingerprint")
        if primary_fingerprint != expected_fingerprint:
            raise ValueError("Maven artifact signature does not match the published public key")
        try:
            expiration = int(fields[5])
        except ValueError as error:
            raise ValueError("GPG returned an invalid signature expiration time") from error
        if expiration and expiration <= int(time.time()):
            raise ValueError("Maven signing key or signature is expired or revoked")
        valid_signatures.append(signing_fingerprint)
    if not valid_signatures:
        raise ValueError("GPG did not verify a Maven artifact signature")


def checksum(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def signing_environment() -> tuple[str, str, str]:
    key = os.environ.get("ORG_GRADLE_PROJECT_signingInMemoryKey", "")
    password = os.environ.get("ORG_GRADLE_PROJECT_signingInMemoryKeyPassword", "")
    keyserver = os.environ.get("MAVEN_PUBLIC_KEYSERVER", DEFAULT_KEYSERVER)
    parsed = urlparse(keyserver)
    if not key or not password.strip():
        raise ValueError("Maven signing key and passphrase are required")
    if parsed.scheme not in ("hkps", "https") or not parsed.netloc:
        raise ValueError("Maven public-key server must use hkps or https")
    return key, password, keyserver


def sign_release_directory(release_dir: Path, version: str, commit: str) -> str:
    key, password, keyserver = signing_environment()
    validate_release_directory(release_dir, version, commit)
    build_dir = release_dir / "repository" / "io" / "github" / "niktifin47" / "LFASADC-android" / version
    payloads = sorted(path for path in build_dir.iterdir() if path.is_file())
    expected_payloads = {
        path.name for path in artifact_files(build_dir, version).values()
    }
    if {path.name for path in payloads} != expected_payloads:
        raise ValueError("Maven release directory contains an unexpected artifact set")
    if not payloads or any(path.name.endswith((".asc", ".md5", ".sha1", ".sha256")) for path in payloads):
        raise ValueError("Maven release directory is already signed or contains unexpected files")
    if shutil.which("gpg") is None:
        raise ValueError("GPG is required to sign Maven artifacts")

    with tempfile.TemporaryDirectory(prefix="maven-signing-") as directory:
        root = Path(directory)
        signer_home = root / "signer"
        verifier_home = root / "verifier"
        signer_home.mkdir()
        verifier_home.mkdir()
        if os.name == "posix":
            signer_home.chmod(0o700)
            verifier_home.chmod(0o700)

        run_gpg(signer_home, ["--import"], key.encode("utf-8"))
        fingerprint = primary_secret_fingerprint(
            run_gpg(signer_home, ["--with-colons", "--list-secret-keys"])
        )
        run_gpg(
            verifier_home,
            ["--keyserver", keyserver, "--recv-keys", fingerprint],
        )
        public_fingerprints = fingerprints(
                run_gpg(verifier_home, ["--with-colons", "--list-keys", fingerprint])
            )
        if fingerprint not in public_fingerprints:
            raise ValueError("Maven public key server returned a different signing key")

        staged: list[tuple[Path, Path]] = []
        with tempfile.TemporaryDirectory(prefix="maven-signatures-") as signature_directory:
            staged_root = Path(signature_directory)
            for payload in payloads:
                signature = staged_root / f"{payload.name}.asc"
                run_gpg(
                    signer_home,
                    [
                        "--pinentry-mode", "loopback",
                        "--passphrase-fd", "0",
                        "--local-user", fingerprint,
                        "--armor", "--detach-sign",
                        "--output", str(signature),
                        str(payload),
                    ],
                    (password.rstrip("\r\n") + "\n").encode("utf-8"),
                )
                verification = run_gpg(
                    verifier_home,
                    ["--status-fd", "1", "--verify", str(signature), str(payload)],
                )
                verify_signature_status(verification, fingerprint)
                if not signature.is_file() or signature.stat().st_size == 0:
                    raise ValueError(f"GPG produced an empty signature for {payload.name}")
                staged.append((signature, build_dir / signature.name))

            for payload in payloads:
                for algorithm in CHECKSUMS:
                    sidecar = staged_root / f"{payload.name}.{algorithm}"
                    sidecar.write_text(checksum(payload, algorithm) + "\n", encoding="ascii")
                    staged.append((sidecar, build_dir / sidecar.name))

            manifest_path = release_dir / "release-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["signingFingerprint"] = fingerprint
            manifest["signatures"] = {
                destination.name: checksum(source, "sha256")
                for source, destination in staged
                if destination.name.endswith(".asc")
            }
            manifest["checksums"] = {
                destination.name: checksum(source, "sha256")
                for source, destination in staged
                if destination.name.endswith((".md5", ".sha1", ".sha256"))
            }
            for source, destination in staged:
                shutil.copyfile(source, destination)
            temporary_manifest = release_dir / "release-manifest.json.tmp"
            temporary_manifest.write_text(
                json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            os.replace(temporary_manifest, manifest_path)
    return fingerprint


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    try:
        fingerprint = sign_release_directory(args.release_dir, args.version, args.commit)
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"Maven signing failed:\n{error}", file=sys.stderr)
        return 1
    print(f"Maven artifacts signed and verified with public key {fingerprint}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
