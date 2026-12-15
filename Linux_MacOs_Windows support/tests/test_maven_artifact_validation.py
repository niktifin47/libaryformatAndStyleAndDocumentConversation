import hashlib
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath
from runpy import run_path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote

import pytest


@pytest.fixture
def artifact_contract():
    return run_path(
        str(Path(__file__).resolve().parents[2] / "scripts" / "validate_maven_artifacts.py")
    )


@pytest.fixture
def signing_contract(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    return run_path(str(scripts / "sign_maven_artifacts.py"))


@pytest.fixture
def publisher_contract(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    return run_path(str(scripts / "publish_maven_bundle.py"))


def write_zip(path: Path, entries: dict[str, bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, contents in entries.items():
            archive.writestr(name, contents)


@pytest.fixture
def maven_build(tmp_path):
    build = tmp_path / "android-build"
    pom = build / "publications" / "maven" / "pom-default.xml"
    pom.parent.mkdir(parents=True)
    pom.write_text(
        """<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <groupId>io.github.niktifin47</groupId>
  <artifactId>LFASADC-android</artifactId>
  <version>0.1</version>
  <packaging>aar</packaging>
  <name>LFASADC Android</name>
  <description>Document conversion library</description>
  <url>https://github.com/niktifin47/document-format-toolkit</url>
  <licenses><license><name>BSD 3-Clause License</name><url>https://opensource.org/license/bsd-3-clause</url></license></licenses>
  <scm>
    <url>https://github.com/niktifin47/document-format-toolkit</url>
    <connection>scm:git:https://github.com/niktifin47/document-format-toolkit.git</connection>
    <developerConnection>scm:git:ssh://git@github.com/niktifin47/document-format-toolkit.git</developerConnection>
  </scm>
  <dependencies>
    <dependency><groupId>com.tom-roush</groupId><artifactId>pdfbox-android</artifactId><version>2.0.27.0</version></dependency>
  </dependencies>
</project>
""",
        encoding="utf-8",
    )

    aar = build / "outputs" / "aar" / "android-release.aar"
    write_zip(aar, {
        "AndroidManifest.xml": b"<manifest />",
        "R.txt": b"",
        "classes.jar": b"classes",
    })
    sources = build / "intermediates" / "source_jar" / "release" / "release-sources.jar"
    write_zip(sources, {"com/example/Api.kt": b"package example"})
    javadoc = build / "libs" / "android-javadoc.jar"
    write_zip(javadoc, {"index.html": b"<html>API docs</html>"})

    module = build / "publications" / "maven" / "module.json"
    module_data = {
        "formatVersion": "1.1",
        "component": {
            "group": "io.github.niktifin47",
            "module": "LFASADC-android",
            "version": "0.1",
        },
        "variants": [
            {
                "name": "release",
                "files": [
                    {
                        "name": "LFASADC-android-0.1.aar",
                        "size": aar.stat().st_size,
                        "sha256": hashlib.sha256(aar.read_bytes()).hexdigest(),
                    },
                    {
                        "name": "LFASADC-android-0.1-sources.jar",
                        "size": sources.stat().st_size,
                        "sha256": hashlib.sha256(sources.read_bytes()).hexdigest(),
                    },
                ],
            }
        ],
    }
    module.write_text(json.dumps(module_data), encoding="utf-8")
    return build


def test_prepare_validates_and_manifests_the_exact_maven_artifacts(
    artifact_contract, maven_build, tmp_path,
):
    output = tmp_path / "maven-release"
    commit = "a" * 40
    manifest_path = artifact_contract["prepare"](maven_build, output, "0.1", commit)

    artifact_directory = (
        output / "repository" / "io" / "github" / "niktifin47" / "LFASADC-android" / "0.1"
    )
    assert manifest_path.is_file()
    assert {
        path.name for path in artifact_directory.iterdir()
    } == {
        "LFASADC-android-0.1.pom",
        "LFASADC-android-0.1.module",
        "LFASADC-android-0.1.aar",
        "LFASADC-android-0.1-sources.jar",
        "LFASADC-android-0.1-javadoc.jar",
    }
    artifact_contract["validate_release_directory"](output, "0.1", commit)

    artifact = artifact_directory / "LFASADC-android-0.1-javadoc.jar"
    artifact.write_bytes(artifact.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="build-time release manifest"):
        artifact_contract["validate_release_directory"](output, "0.1", commit)


def test_prepare_rejects_mismatched_gradle_module_digest(
    artifact_contract, maven_build, tmp_path,
):
    module = maven_build / "publications" / "maven" / "module.json"
    metadata = json.loads(module.read_text(encoding="utf-8"))
    metadata["variants"][0]["files"][0]["sha256"] = "0" * 64
    module.write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(ValueError, match="module metadata digest"):
        artifact_contract["prepare"](maven_build, tmp_path / "release", "0.1", "a" * 40)


def test_prepare_rejects_incomplete_or_unstable_artifacts(
    artifact_contract, maven_build, tmp_path,
):
    pom = maven_build / "publications" / "maven" / "pom-default.xml"
    text = pom.read_text(encoding="utf-8").replace(
        "<artifactId>pdfbox-android</artifactId><version>2.0.27.0</version>",
        "<artifactId>pdfbox-android</artifactId><version>2.0.26.0</version>",
    )
    pom.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="transitive PDFBox"):
        artifact_contract["prepare"](maven_build, tmp_path / "bad-pom", "0.1", "a" * 40)

    with pytest.raises(ValueError, match="stable X.Y"):
        artifact_contract["prepare"](maven_build, tmp_path / "snapshot", "0.1-SNAPSHOT", "a" * 40)


def test_prepare_rejects_missing_dokka_index(
    artifact_contract, maven_build, tmp_path,
):
    javadoc = maven_build / "libs" / "android-javadoc.jar"
    write_zip(javadoc, {"overview.html": b"documentation"})

    with pytest.raises(ValueError, match="missing index.html"):
        artifact_contract["prepare"](maven_build, tmp_path / "release", "0.1", "a" * 40)


def test_maven_artifact_cli_prepares_validates_and_rejects_bad_identity(
    artifact_contract, maven_build, tmp_path, monkeypatch, capsys,
):
    output = tmp_path / "release"
    commit = "f" * 40
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_maven_artifacts.py",
            "--android-build-dir", str(maven_build),
            "--output-dir", str(output),
            "--version", "0.1",
            "--commit", commit,
        ],
    )
    assert artifact_contract["main"]() == 0
    assert "Prepared Maven release manifest" in capsys.readouterr().out

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_maven_artifacts.py",
            "--output-dir", str(output),
            "--version", "0.1",
            "--commit", commit,
        ],
    )
    assert artifact_contract["main"]() == 0
    assert "match the approved release manifest" in capsys.readouterr().out

    sys.argv[sys.argv.index(commit)] = "main"
    assert artifact_contract["main"]() == 1
    assert "does not match the approved identity" in capsys.readouterr().err


def fake_gpg(monkeypatch, *, fail_operation=None):
    fingerprint = "A" * 40
    inputs = []
    commands = []

    def fingerprint_record(kind):
        fields = [kind] + [""] * 8 + [fingerprint, ""]
        return ":".join(fields).encode()

    def run(command, **kwargs):
        commands.append(command)
        input_data = kwargs.get("input")
        if input_data is not None:
            inputs.append(input_data)
        if fail_operation == "verify" and "--verify" in command:
            return subprocess.CompletedProcess(command, 1, b"", b"invalid")
        if fail_operation == "keyserver" and "--recv-keys" in command:
            return subprocess.CompletedProcess(command, 1, b"", b"unavailable")
        if "--list-secret-keys" in command:
            output = b"sec:u:::::::\n" + fingerprint_record("fpr")
        elif "--list-keys" in command:
            output = b"pub:u:::::::\n" + fingerprint_record("fpr")
        elif "--verify" in command:
            output = (
                f"[GNUPG:] VALIDSIG {fingerprint} 2026-01-01 "
                f"1767225600 0 4 0 1 10 00 {fingerprint}\n"
            ).encode()
        else:
            output = b""
        if "--detach-sign" in command:
            signature = Path(command[command.index("--output") + 1])
            signature.write_bytes(b"test signature")
        return subprocess.CompletedProcess(command, 0, output, b"")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr("shutil.which", lambda name: "gpg")
    return fingerprint, inputs, commands


def test_signing_verifies_public_key_signatures_and_records_checksums(
    signing_contract, artifact_contract, maven_build, tmp_path, monkeypatch,
):
    release_dir = tmp_path / "release"
    commit = "b" * 40
    artifact_contract["prepare"](maven_build, release_dir, "0.1", commit)
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKey", "private-key-sentinel")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKeyPassword", "passphrase-sentinel")
    monkeypatch.setenv("MAVEN_PUBLIC_KEYSERVER", "hkps://keys.example.test")
    fingerprint, inputs, commands = fake_gpg(monkeypatch)

    assert signing_contract["sign_release_directory"](release_dir, "0.1", commit) == fingerprint
    artifact_directory = (
        release_dir / "repository" / "io" / "github" / "niktifin47" / "LFASADC-android" / "0.1"
    )
    assert len(list(artifact_directory.glob("*.asc"))) == 5
    assert len(list(artifact_directory.glob("*.sha256"))) == 5
    manifest = json.loads((release_dir / "release-manifest.json").read_text(encoding="utf-8"))
    assert manifest["signingFingerprint"] == fingerprint
    assert len(manifest["signatures"]) == 5
    assert len(manifest["checksums"]) == 15
    assert b"private-key-sentinel" in inputs
    assert b"passphrase-sentinel\n" in inputs
    assert all(
        "private-key-sentinel" not in argument and "passphrase-sentinel" not in argument
        for command in commands
        for argument in command
    )


@pytest.mark.parametrize("failure", ["verify", "keyserver"])
def test_signing_fails_before_publishing_if_public_key_or_signature_fails(
    signing_contract, artifact_contract, maven_build, tmp_path, monkeypatch, failure,
):
    release_dir = tmp_path / "release"
    commit = "c" * 40
    artifact_contract["prepare"](maven_build, release_dir, "0.1", commit)
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKey", "private-key-sentinel")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKeyPassword", "passphrase-sentinel")
    fingerprint, _, _ = fake_gpg(monkeypatch, fail_operation=failure)

    with pytest.raises(ValueError, match="GPG"):
        signing_contract["sign_release_directory"](release_dir, "0.1", commit)
    artifact_directory = (
        release_dir / "repository" / "io" / "github" / "niktifin47" / "LFASADC-android" / "0.1"
    )
    assert not list(artifact_directory.glob("*.asc"))
    assert fingerprint not in (release_dir / "release-manifest.json").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "status",
    [
        b"[GNUPG:] EXPKEYSIG AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\n",
        b"[GNUPG:] EXPSIG AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\n",
        b"[GNUPG:] REVKEYSIG AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\n",
        (
            b"[GNUPG:] VALIDSIG BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB "
            b"2026-01-01 1767225600 0 4 0 1 10 00 BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB\n"
        ),
        (
            b"[GNUPG:] VALIDSIG AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA "
            b"2020-01-01 1577836800 1 4 0 1 10 00 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\n"
        ),
    ],
)
def test_signature_verification_rejects_expired_revoked_or_untrusted_keys(
    signing_contract, status,
):
    with pytest.raises(ValueError):
        signing_contract["verify_signature_status"](status, "A" * 40)


def test_signature_verification_ignores_unused_expired_subkey(signing_contract):
    status = (
        b"[GNUPG:] KEYEXPIRED 1577836800\n"
        b"[GNUPG:] VALIDSIG AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA "
        b"2026-01-01 1767225600 0 4 0 1 10 00 "
        b"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\n"
    )
    signing_contract["verify_signature_status"](status, "A" * 40)


def test_signing_cli_reports_verified_artifacts(
    signing_contract, artifact_contract, maven_build, tmp_path, monkeypatch, capsys,
):
    release_dir = tmp_path / "release"
    commit = "a" * 40
    artifact_contract["prepare"](maven_build, release_dir, "0.1", commit)
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKey", "private-key-sentinel")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKeyPassword", "passphrase-sentinel")
    monkeypatch.setenv("MAVEN_PUBLIC_KEYSERVER", "hkps://keys.example.test")
    fake_gpg(monkeypatch)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sign_maven_artifacts.py",
            "--release-dir", str(release_dir),
            "--version", "0.1",
            "--commit", commit,
        ],
    )

    assert signing_contract["main"]() == 0
    assert "Maven artifacts signed and verified." in capsys.readouterr().out


@pytest.fixture
def signed_release(
    signing_contract, artifact_contract, maven_build, tmp_path, monkeypatch,
):
    release_dir = tmp_path / "signed-release"
    commit = "d" * 40
    artifact_contract["prepare"](maven_build, release_dir, "0.1", commit)
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKey", "private-key-sentinel")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKeyPassword", "passphrase-sentinel")
    monkeypatch.setenv("MAVEN_PUBLIC_KEYSERVER", "hkps://keys.example.test")
    fake_gpg(monkeypatch)
    signing_contract["sign_release_directory"](release_dir, "0.1", commit)
    return release_dir, commit


def test_maven_bundle_dry_run_is_local_only(publisher_contract, signed_release, tmp_path, monkeypatch):
    release_dir, commit = signed_release

    def unexpected_request(request, timeout):
        raise AssertionError(f"Unexpected network request: {request.full_url}")

    monkeypatch.setitem(
        publisher_contract["release"].__globals__,
        "open_without_redirect",
        unexpected_request,
    )
    state_file = tmp_path / "maven-state.json"
    result = publisher_contract["release"](
        release_dir,
        version="0.1",
        commit=commit,
        deployment_name="LFASADC-android-0.1",
        deployment_id=None,
        publish=False,
        state_file=state_file,
        poll_interval=0,
        timeout=1,
    )

    assert result["deploymentState"] == "PREPARED"
    assert result["availabilityState"] == "NOT_PUBLISHED"
    assert result["deploymentId"] is None
    assert "private-key-sentinel" not in state_file.read_text(encoding="utf-8")


def test_maven_bundle_is_deterministic_for_restored_signed_artifacts(
    publisher_contract, signed_release,
):
    release_dir, _ = signed_release
    first, _ = publisher_contract["create_bundle"](release_dir, "0.1")
    first_digest = publisher_contract["sha256"](first.read_bytes())
    second, _ = publisher_contract["create_bundle"](release_dir, "0.1")
    assert publisher_contract["sha256"](second.read_bytes()) == first_digest


def test_authenticated_central_requests_reject_redirects(publisher_contract):
    request = publisher_contract["Request"](
        "https://central.example.test/upload",
        headers={"Authorization": "Bearer secret"},
    )
    handler = publisher_contract["RejectRedirectHandler"]()
    assert handler.redirect_request(
        request,
        object(),
        302,
        "Found",
        {},
        "https://attacker.example.test/collect",
    ) is None


def test_maven_publisher_cli_defaults_to_local_preparation(
    publisher_contract, signed_release, tmp_path, monkeypatch, capsys,
):
    release_dir, commit = signed_release
    state_file = tmp_path / "dry-run-state.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "publish_maven_bundle.py",
            "--release-dir", str(release_dir),
            "--version", "0.1",
            "--commit", commit,
            "--deployment-name", "LFASADC-android-0.1",
            "--state-file", str(state_file),
            "--poll-interval", "0",
            "--timeout", "2",
        ],
    )

    assert publisher_contract["main"]() == 0
    assert "NOT_PUBLISHED" in capsys.readouterr().out
    assert json.loads(state_file.read_text(encoding="utf-8"))["availabilityState"] == (
        "NOT_PUBLISHED"
    )


def test_central_release_persists_id_verifies_upload_and_waits_for_availability(
    publisher_contract, signed_release, tmp_path, monkeypatch,
):
    release_dir, commit = signed_release
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralUsername", "central-user")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralPassword", "central-password")
    manifest = json.loads((release_dir / "release-manifest.json").read_text(encoding="utf-8"))
    artifact_directory = (
        release_dir / "repository" / "io" / "github" / "niktifin47" / "LFASADC-android" / "0.1"
    )
    deployment_id = "12345678-1234-5678-9abc-1234567890ab"
    states = iter(["PENDING", "VALIDATED", "PUBLISHING", "PUBLISHED", "PUBLISHED"])
    calls = {"upload": 0, "publish": 0, "not_found": True}

    class Response(io.BytesIO):
        def __init__(self, url, body, status=200):
            super().__init__(body)
            self.url = url
            self.status = status

        def geturl(self):
            return self.url

    def open_request(request, timeout):
        url = request.full_url
        method = request.get_method()
        headers = {name.lower(): value for name, value in request.header_items()}
        if url.startswith(publisher_contract["API_BASE"]):
            assert headers["authorization"] == "Bearer Y2VudHJhbC11c2VyOmNlbnRyYWwtcGFzc3dvcmQ="
        if url.startswith(publisher_contract["API_BASE"] + "/upload?"):
            calls["upload"] += 1
            assert method == "POST"
            body = request.data
            assert b'filename="central-release-bundle.zip"' in body
            with zipfile.ZipFile(io.BytesIO(body.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0])) as bundle:
                assert len(bundle.namelist()) == (
                    len(manifest["artifacts"])
                    + len(manifest["signatures"])
                    + len(manifest["checksums"])
                )
            return Response(url, deployment_id.encode("ascii"), 201)
        if url.startswith(publisher_contract["API_BASE"] + "/status?"):
            if "id=00000000-0000-0000-0000-000000000000" in url:
                raise HTTPError(url, 404, "Not Found", None, None)
            state = next(states)
            return Response(url, json.dumps({
                "deploymentId": deployment_id,
                "deploymentState": state,
                "errors": [],
            }).encode())
        if "/download/" in url:
            relative = unquote(url.split("/download/", 1)[1])
            filename = PurePosixPath(relative).name
            return Response(url, (artifact_directory / filename).read_bytes())
        if url == f"{publisher_contract['API_BASE']}/deployment/{deployment_id}":
            calls["publish"] += 1
            assert method == "POST"
            return Response(url, b"", 204)
        if url.startswith(publisher_contract["MAVEN_BASE"]):
            if calls["not_found"]:
                calls["not_found"] = False
                raise HTTPError(url, 404, "Not Found", None, None)
            filename = url.rsplit("/", 1)[-1]
            return Response(url, (artifact_directory / filename).read_bytes())
        raise AssertionError(f"Unexpected network request: {url}")

    monkeypatch.setitem(
        publisher_contract["release"].__globals__,
        "open_without_redirect",
        open_request,
    )
    state_file = tmp_path / "maven-state.json"
    ledger = publisher_contract["release"](
        release_dir,
        version="0.1",
        commit=commit,
        deployment_name="LFASADC-android-0.1",
        deployment_id=None,
        publish=True,
        state_file=state_file,
        poll_interval=0,
        timeout=30,
    )

    assert calls == {"upload": 1, "publish": 1, "not_found": False}
    assert ledger["deploymentId"] == deployment_id
    assert ledger["deploymentState"] == "AVAILABLE"
    assert ledger["availabilityState"] == "AVAILABLE"
    assert ledger["verifiedArtifactSha256"] == manifest["artifacts"]
    stored = json.loads(state_file.read_text(encoding="utf-8"))
    assert stored["deploymentId"] == deployment_id
    assert stored["bundleSha256"] == ledger["bundleSha256"]


def test_central_resume_never_uploads_or_blindly_releases_again(
    publisher_contract, signed_release, tmp_path, monkeypatch,
):
    release_dir, commit = signed_release
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralUsername", "central-user")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralPassword", "central-password")
    manifest = json.loads((release_dir / "release-manifest.json").read_text(encoding="utf-8"))
    artifact_directory = (
        release_dir / "repository" / "io" / "github" / "niktifin47" / "LFASADC-android" / "0.1"
    )
    deployment_id = "12345678-1234-5678-9abc-1234567890ab"

    class Response(io.BytesIO):
        status = 200

        def __init__(self, url, body):
            super().__init__(body)
            self.url = url

        def geturl(self):
            return self.url

    def open_request(request, timeout):
        url = request.full_url
        if url.startswith(publisher_contract["API_BASE"] + "/upload?") or (
            url == f"{publisher_contract['API_BASE']}/deployment/{deployment_id}"
        ):
            raise AssertionError("A resumed Central deployment must not upload or republish")
        if url.startswith(publisher_contract["API_BASE"] + "/status?"):
            if "id=00000000-0000-0000-0000-000000000000" in url:
                raise HTTPError(url, 404, "Not Found", None, None)
            return Response(url, json.dumps({
                "deploymentId": deployment_id,
                "deploymentState": "PUBLISHED",
                "errors": [],
            }).encode())
        if url.startswith(publisher_contract["MAVEN_BASE"]):
            return Response(url, (artifact_directory / url.rsplit("/", 1)[-1]).read_bytes())
        raise AssertionError(f"Unexpected network request: {url}")

    monkeypatch.setitem(
        publisher_contract["release"].__globals__,
        "open_without_redirect",
        open_request,
    )
    state_file = tmp_path / "resumed-state.json"
    result = publisher_contract["release"](
        release_dir,
        version="0.1",
        commit=commit,
        deployment_name="LFASADC-android-0.1",
        deployment_id=deployment_id,
        publish=True,
        state_file=state_file,
        poll_interval=0,
        timeout=30,
    )
    assert result["deploymentState"] == "AVAILABLE"
    assert result["verifiedArtifactSha256"] == manifest["artifacts"]


def test_central_unknown_upload_outcome_is_recorded_and_blocks_retry(
    publisher_contract, signed_release, tmp_path, monkeypatch,
):
    release_dir, commit = signed_release
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralUsername", "central-user")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralPassword", "central-password")

    def unavailable(request, timeout):
        if request.full_url.startswith(publisher_contract["API_BASE"] + "/status?"):
            raise HTTPError(request.full_url, 404, "Not Found", None, None)
        raise URLError("unavailable")

    monkeypatch.setitem(
        publisher_contract["release"].__globals__,
        "open_without_redirect",
        unavailable,
    )
    state_file = tmp_path / "unknown-state.json"
    with pytest.raises(ValueError, match="outcome is unknown"):
        publisher_contract["release"](
            release_dir,
            version="0.1",
            commit=commit,
            deployment_name="LFASADC-android-0.1",
            deployment_id=None,
            publish=True,
            state_file=state_file,
            poll_interval=0,
            timeout=30,
        )
    ledger = json.loads(state_file.read_text(encoding="utf-8"))
    assert ledger["deploymentId"] is None
    assert ledger["deploymentState"] == "UPLOAD_OUTCOME_UNKNOWN"
    with pytest.raises(ValueError, match="outcome is uncertain"):
        publisher_contract["release"](
            release_dir,
            version="0.1",
            commit=commit,
            deployment_name="LFASADC-android-0.1",
            deployment_id=None,
            publish=True,
            state_file=state_file,
            poll_interval=0,
            timeout=30,
        )


def test_central_rerun_recovers_the_saved_deployment_id(
    publisher_contract, signed_release, tmp_path, monkeypatch,
):
    release_dir, commit = signed_release
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralUsername", "central-user")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralPassword", "central-password")
    artifact_directory = (
        release_dir / "repository" / "io" / "github" / "niktifin47" / "LFASADC-android" / "0.1"
    )
    deployment_id = "12345678-1234-5678-9abc-1234567890ab"
    state_file = tmp_path / "maven-state.json"
    calls = {"upload": 0, "deployment_status": 0}

    class Response(io.BytesIO):
        def __init__(self, url, body, status=200):
            super().__init__(body)
            self.url = url
            self.status = status

        def geturl(self):
            return self.url

    def open_request(request, timeout):
        url = request.full_url
        if url.startswith(publisher_contract["API_BASE"] + "/status?"):
            if "id=00000000-0000-0000-0000-000000000000" in url:
                raise HTTPError(url, 404, "Not Found", None, None)
            calls["deployment_status"] += 1
            if calls["deployment_status"] == 1:
                raise URLError("response lost")
            return Response(
                url,
                json.dumps({
                    "deploymentId": deployment_id,
                    "deploymentState": "PUBLISHED",
                    "errors": [],
                }).encode(),
            )
        if url.startswith(publisher_contract["API_BASE"] + "/upload?"):
            calls["upload"] += 1
            return Response(url, deployment_id.encode("ascii"), 201)
        if url.startswith(publisher_contract["MAVEN_BASE"]):
            filename = url.rsplit("/", 1)[-1]
            return Response(url, (artifact_directory / filename).read_bytes())
        raise AssertionError(f"Unexpected request: {url}")

    monkeypatch.setitem(
        publisher_contract["release"].__globals__,
        "open_without_redirect",
        open_request,
    )
    with pytest.raises(ValueError, match="Central Portal request failed"):
        publisher_contract["release"](
            release_dir,
            version="0.1",
            commit=commit,
            deployment_name="LFASADC-android-0.1",
            deployment_id=None,
            publish=True,
            state_file=state_file,
            poll_interval=0,
            timeout=30,
        )
    assert json.loads(state_file.read_text(encoding="utf-8"))["deploymentId"] == deployment_id

    result = publisher_contract["release"](
        release_dir,
        version="0.1",
        commit=commit,
        deployment_name="LFASADC-android-0.1",
        deployment_id=None,
        publish=True,
        state_file=state_file,
        poll_interval=0,
        timeout=30,
    )
    assert result["availabilityState"] == "AVAILABLE"
    assert calls["upload"] == 1


def test_central_rejects_unauthorized_credentials_before_bundle_upload(
    publisher_contract, signed_release, tmp_path, monkeypatch,
):
    release_dir, commit = signed_release
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralUsername", "central-user")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralPassword", "expired-password")
    requests = []

    def unauthorized(request, timeout):
        requests.append(request.full_url)
        raise HTTPError(request.full_url, 401, "Unauthorized", None, None)

    monkeypatch.setitem(
        publisher_contract["release"].__globals__,
        "open_without_redirect",
        unauthorized,
    )
    with pytest.raises(ValueError, match="HTTP 401"):
        publisher_contract["release"](
            release_dir,
            version="0.1",
            commit=commit,
            deployment_name="LFASADC-android-0.1",
            deployment_id=None,
            publish=True,
            state_file=tmp_path / "unauthorized-state.json",
            poll_interval=0,
            timeout=30,
        )
    assert len(requests) == 1
    assert "/status?" in requests[0]
    assert "/upload?" not in requests[0]


def test_central_polling_timeout_persists_the_last_known_state(
    publisher_contract, signed_release, tmp_path, monkeypatch,
):
    release_dir, commit = signed_release
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralUsername", "central-user")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralPassword", "central-password")
    deployment_id = "12345678-1234-5678-9abc-1234567890ab"

    class Response(io.BytesIO):
        def __init__(self, url, body, status=200):
            super().__init__(body)
            self.url = url
            self.status = status

        def geturl(self):
            return self.url

    def open_request(request, timeout):
        url = request.full_url
        if "/status?" in url and "id=00000000-0000-0000-0000-000000000000" in url:
            raise HTTPError(url, 404, "Not Found", None, None)
        if url.startswith(publisher_contract["API_BASE"] + "/upload?"):
            return Response(url, deployment_id.encode("ascii"), 201)
        if url.startswith(publisher_contract["API_BASE"] + "/status?"):
            return Response(url, json.dumps({
                "deploymentId": deployment_id,
                "deploymentState": "PENDING",
                "errors": [],
            }).encode())
        raise AssertionError(f"Unexpected network request: {url}")

    class Clock:
        def __init__(self):
            self.values = iter((0, 0, 2))

        def monotonic(self):
            return next(self.values)

        def sleep(self, _seconds):
            return None

    monkeypatch.setitem(
        publisher_contract["release"].__globals__,
        "open_without_redirect",
        open_request,
    )
    monkeypatch.setitem(publisher_contract["release"].__globals__, "time", Clock())
    state_file = tmp_path / "timed-out-state.json"
    with pytest.raises(ValueError, match="timed out in state PENDING"):
        publisher_contract["release"](
            release_dir,
            version="0.1",
            commit=commit,
            deployment_name="LFASADC-android-0.1",
            deployment_id=None,
            publish=True,
            state_file=state_file,
            poll_interval=0,
            timeout=1,
        )
    ledger = json.loads(state_file.read_text(encoding="utf-8"))
    assert ledger["deploymentId"] == deployment_id
    assert ledger["deploymentState"] == "PENDING"
    assert ledger["availabilityState"] == "UNKNOWN"


def test_partial_registry_success_is_reconciled_without_republishing_maven(
    publisher_contract, signing_contract, artifact_contract, maven_build, tmp_path, monkeypatch,
):
    release_dir = tmp_path / "signed-release"
    commit = "e" * 40
    artifact_contract["prepare"](maven_build, release_dir, "0.1", commit)
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKey", "private-key-sentinel")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_signingInMemoryKeyPassword", "passphrase-sentinel")
    monkeypatch.setenv("MAVEN_PUBLIC_KEYSERVER", "hkps://keys.example.test")
    fake_gpg(monkeypatch)
    signing_contract["sign_release_directory"](release_dir, "0.1", commit)
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralUsername", "central-user")
    monkeypatch.setenv("ORG_GRADLE_PROJECT_mavenCentralPassword", "central-password")

    deployment_id = "12345678-1234-5678-9abc-1234567890ab"
    artifact_directory = (
        release_dir / "repository" / "io" / "github" / "niktifin47" / "LFASADC-android" / "0.1"
    )
    central_calls = {"upload": 0, "publish": 0}

    class Response(io.BytesIO):
        status = 200

        def __init__(self, url, body):
            super().__init__(body)
            self.url = url

        def geturl(self):
            return self.url

    def central_request(request, timeout):
        url = request.full_url
        if "/status?" in url and "id=00000000-0000-0000-0000-000000000000" in url:
            raise HTTPError(url, 404, "Not Found", None, None)
        if url.startswith(publisher_contract["API_BASE"] + "/upload?"):
            central_calls["upload"] += 1
            raise AssertionError("A resumed Maven release must not upload again")
        if url.startswith(publisher_contract["API_BASE"] + "/status?"):
            return Response(url, json.dumps({
                "deploymentId": deployment_id,
                "deploymentState": "PUBLISHED",
                "errors": [],
            }).encode())
        if url == f"{publisher_contract['API_BASE']}/deployment/{deployment_id}":
            central_calls["publish"] += 1
            raise AssertionError("A published Maven release must not be published again")
        if url.startswith(publisher_contract["MAVEN_BASE"]):
            return Response(url, (artifact_directory / url.rsplit("/", 1)[-1]).read_bytes())
        raise AssertionError(f"Unexpected Maven request: {url}")

    monkeypatch.setitem(
        publisher_contract["release"].__globals__,
        "open_without_redirect",
        central_request,
    )
    central_state = publisher_contract["release"](
        release_dir,
        version="0.1",
        commit=commit,
        deployment_name="LFASADC-android-0.1",
        deployment_id=deployment_id,
        publish=True,
        state_file=tmp_path / "central-state.json",
        poll_interval=0,
        timeout=30,
    )
    assert central_state["availabilityState"] == "AVAILABLE"
    assert central_calls == {"upload": 0, "publish": 0}

    pypi_contract = run_path(
        str(Path(__file__).resolve().parents[2] / "scripts" / "reconcile_pypi_release.py")
    )
    python_dir = tmp_path / "python"
    python_dir.mkdir()
    python_files = {
        "lfsdc-0.3.0-py3-none-any.whl": b"approved wheel",
        "lfsdc-0.3.0.tar.gz": b"approved source",
    }
    for name, body in python_files.items():
        (python_dir / name).write_bytes(body)
    python_manifest = tmp_path / "python-release.json"
    python_manifest.write_text(json.dumps({
        "schemaVersion": 1,
        "pythonVersion": "0.3.0",
        "commit": commit,
        "pythonArtifacts": {
            name: hashlib.sha256(body).hexdigest()
            for name, body in python_files.items()
        },
    }), encoding="utf-8")
    mismatched_pypi = {
        name: hashlib.sha256(body).hexdigest()
        for name, body in python_files.items()
    }
    mismatched_pypi["lfsdc-0.3.0.tar.gz"] = "0" * 64
    monkeypatch.setitem(
        pypi_contract["reconcile"].__globals__,
        "pypi_files",
        lambda version: mismatched_pypi,
    )

    with pytest.raises(ValueError, match="different or incomplete artifacts"):
        pypi_contract["reconcile"](python_manifest, python_dir, "0.3.0", commit)
