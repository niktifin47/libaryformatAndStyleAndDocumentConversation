import fnmatch
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from runpy import run_path
from urllib.error import HTTPError, URLError

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check_coverage.py"
SKILL_FILES = sorted(REPO_ROOT.glob(".github/skills/*/SKILL.md"))
WORKFLOW_FILES = sorted(
    path for path in (REPO_ROOT / ".github" / "workflows").iterdir()
    if path.suffix in {".yml", ".yaml"}
)
LOCAL_ACTION_FILES = sorted(
    path for path in (REPO_ROOT / ".github" / "actions").rglob("action.*")
    if path.suffix in {".yml", ".yaml"}
)
MERGE_HISTORY = "docs/RECENT_MERGES.md"
CANONICAL_REPOSITORY = "niktifin47/libaryformatAndStyleAndDocumentConversation"
MERGE_NOTE = re.compile(
    r"- \[#(?P<number>[1-9][0-9]*)\]"
    r"\(https://github\.com/(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(?P=number)\): "
    r"(?P<summary>.+) <!-- project-merge-summary:(?P=repo)#(?P=number) -->"
)


def run_gate(platform: str, report: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), platform, str(report)],
        capture_output=True,
        text=True,
        check=False,
    )


def bash_executable() -> str:
    bash = shutil.which("bash")
    if bash is None and os.name == "nt":
        git = shutil.which("git")
        if git is not None:
            git_bash = Path(git).resolve().parents[1] / "bin" / "bash.exe"
            if git_bash.is_file():
                bash = str(git_bash)
    if bash is None:
        pytest.skip("Bash is required to exercise workflow scripts.")
    return bash


def python_report(color_covered: int = 10) -> str:
    totals = {
        "covered_lines": 10,
        "num_statements": 10,
        "covered_branches": 10,
        "num_branches": 10,
    }
    return json.dumps({
        "totals": totals,
        "files": {"src/api_format_fix/color.py": {
            "summary": {**totals, "covered_branches": color_covered}
        }},
    })


def node_report(color_covered: int = 10) -> str:
    total = {"lines": {"covered": 10, "total": 10}, "branches": {"covered": 10, "total": 10}}
    return json.dumps({
        "total": total,
        "repo/src/color.ts": {"branches": {"covered": color_covered, "total": 10}},
    })


def android_report(color_covered: int = 10) -> str:
    return (
        "<report><package><sourcefile name='OklchColor.kt'>"
        f"<counter type='BRANCH' covered='{color_covered}' missed='{10 - color_covered}'/>"
        "</sourcefile></package><counter type='LINE' covered='10' missed='0'/>"
        "<counter type='BRANCH' covered='10' missed='0'/></report>"
    )


@pytest.mark.parametrize(
    ("platform", "make_report"),
    [("python", python_report), ("node", node_report), ("android", android_report)],
)
def test_gate_accepts_good_reports_and_rejects_low_color_coverage(tmp_path, platform, make_report):
    report = tmp_path / "report"
    report.write_text(make_report(), encoding="utf-8")
    assert run_gate(platform, report).returncode == 0
    report.write_text(make_report(8), encoding="utf-8")
    failed = run_gate(platform, report)
    assert failed.returncode != 0
    assert "color branches" in failed.stderr


def test_gate_rejects_missing_empty_and_below_baseline_reports(tmp_path):
    report = tmp_path / "report"
    assert run_gate("python", report).returncode != 0
    report.write_text("{}", encoding="utf-8")
    assert run_gate("python", report).returncode != 0
    report.write_text(python_report().replace('"covered_lines": 10', '"covered_lines": 1'), encoding="utf-8")
    assert "below required minimum" in run_gate("python", report).stderr
    report.write_text(python_report().replace('"num_statements": 10', '"num_statements": 0'), encoding="utf-8")
    assert run_gate("python", report).returncode != 0


@pytest.mark.parametrize(
    ("lines", "branches", "color", "accepted"),
    [
        ((1197, 94), (85, 15), (10, 0), True),
        ((1196, 95), (85, 15), (10, 0), False),
        ((1197, 94), (8499999, 1500001), (10, 0), False),
        ((1197, 94), (85, 15), (9, 1), False),
    ],
)
def test_android_gate_enforces_exact_ratios(tmp_path, lines, branches, color, accepted):
    report = tmp_path / "report.xml"
    report.write_text(
        "<report><package><sourcefile name='OklchColor.kt'>"
        f"<counter type='BRANCH' covered='{color[0]}' missed='{color[1]}'/>"
        "</sourcefile></package>"
        f"<counter type='LINE' covered='{lines[0]}' missed='{lines[1]}'/>"
        f"<counter type='BRANCH' covered='{branches[0]}' missed='{branches[1]}'/>"
        "</report>",
        encoding="utf-8",
    )
    assert (run_gate("android", report).returncode == 0) is accepted


@pytest.mark.parametrize(
    "replacement",
    [
        "",
        "<counter type='{kind}' covered='0' missed='0'/>",
        (
            "<counter type='{kind}' covered='10' missed='0'/>"
            "<counter type='{kind}' covered='10' missed='0'/>"
        ),
        "<counter type='{kind}' covered='10' missed='-1'/>",
    ],
)
@pytest.mark.parametrize("kind", ["LINE", "BRANCH"])
def test_android_gate_rejects_missing_empty_ambiguous_or_invalid_counts(tmp_path, kind, replacement):
    report = tmp_path / "report.xml"
    counter = f"<counter type='{kind}' covered='10' missed='0'/>"
    before, after = android_report().rsplit(counter, 1)
    report.write_text(
        before + replacement.format(kind=kind) + after,
        encoding="utf-8",
    )
    assert run_gate("android", report).returncode != 0


@pytest.mark.parametrize(
    "source",
    [
        "",
        "<sourcefile name='OklchColor.kt'><counter type='BRANCH' covered='0' missed='0'/></sourcefile>",
        (
            "<sourcefile name='OklchColor.kt'><counter type='BRANCH' covered='10' missed='0'/></sourcefile>"
            "<sourcefile name='OklchColor.kt'><counter type='BRANCH' covered='10' missed='0'/></sourcefile>"
        ),
        (
            "<sourcefile name='OklchColor.kt'><counter type='BRANCH' covered='10' missed='0'/>"
            "<counter type='BRANCH' covered='10' missed='0'/></sourcefile>"
        ),
    ],
)
def test_android_gate_rejects_missing_empty_or_ambiguous_color_coverage(tmp_path, source):
    report = tmp_path / "report.xml"
    report.write_text(
        "<report><package>" + source + "</package>"
        "<counter type='LINE' covered='10' missed='0'/>"
        "<counter type='BRANCH' covered='10' missed='0'/></report>",
        encoding="utf-8",
    )
    assert run_gate("android", report).returncode != 0


@pytest.fixture
def release_checkout(tmp_path):
    files = {
        "CHANGELOG.md": "\ufeff# Changelog\n\n## Unreleased\n\n## 1.2.3 - 2026-12-04\n\n## 1.2.2\n",
        "Linux_MacOs_Windows support/src/api_format_fix/__init__.py": (
            '__version__ = "1.2.3"\nraise RuntimeError("Do not import this fixture")\n'
        ),
        "npm package/package.json": '{"version": "1.2.3"}',
        "npm package/package-lock.json": '{"version": "1.2.3", "packages": {"": {"version": "1.2.3"}}}',
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


@pytest.fixture(scope="module")
def release_check():
    return run_path(str(REPO_ROOT / "scripts" / "check_release_versions.py"))["main"]


def test_release_versions_accept_matching_metadata_with_unreleased_notes(
    release_check, release_checkout, capsys,
):
    assert release_check(release_checkout) == 0
    assert "versions agree: 1.2.3" in capsys.readouterr().out


def test_roadmap_records_the_completed_stage_one_release():
    roadmap = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8-sig")
    stage_one = roadmap.split("## Stage 2", 1)[0]
    assert "/releases/tag/v0.2.0)" in stage_one
    assert "Blockers:" not in stage_one


@pytest.mark.parametrize(
    ("path", "contents", "diagnostic"),
    [
        (
            "Linux_MacOs_Windows support/src/api_format_fix/__init__.py",
            '__version__ = "1.2.4"\n',
            "__init__.py __version__:",
        ),
        ("npm package/package.json", '{"version": "1.2.4"}', "package.json version:"),
        (
            "npm package/package-lock.json",
            '{"version": "1.2.4", "packages": {"": {"version": "1.2.3"}}}',
            "package-lock.json version:",
        ),
        (
            "npm package/package-lock.json",
            '{"version": "1.2.3", "packages": {"": {"version": "1.2.4"}}}',
            "package-lock.json packages[''].version:",
        ),
    ],
)
def test_release_versions_report_each_stale_source(
    release_check, release_checkout, capsys, path, contents, diagnostic,
):
    (release_checkout / path).write_text(contents, encoding="utf-8")
    assert release_check(release_checkout) == 1
    error = capsys.readouterr().err
    assert diagnostic in error
    assert "found '1.2.4', expected '1.2.3' from CHANGELOG.md" in error


def test_release_versions_reject_malformed_heading_before_matching_older_entry(
    release_check, release_checkout, capsys,
):
    (release_checkout / "CHANGELOG.md").write_text(
        "# Changelog\n\n## v1.2.4\n\n## 1.2.3\n", encoding="utf-8"
    )
    assert release_check(release_checkout) == 1
    assert "CHANGELOG.md: expected a release heading, found 'v1.2.4'" in capsys.readouterr().err


def test_release_versions_reject_unreadable_lockfile_metadata(release_check, release_checkout, capsys):
    (release_checkout / "npm package/package-lock.json").write_text(
        '{"version": "1.2.3", "packages": {}}', encoding="utf-8"
    )
    assert release_check(release_checkout) == 1
    assert "package-lock.json: cannot read version metadata" in capsys.readouterr().err


MAVEN_TEST_CREDENTIALS = {
    "ORG_GRADLE_PROJECT_mavenCentralUsername": "test-username-sentinel",
    "ORG_GRADLE_PROJECT_mavenCentralPassword": "test-token-sentinel",
    "ORG_GRADLE_PROJECT_signingInMemoryKey": "test-private-key-sentinel",
    "ORG_GRADLE_PROJECT_signingInMemoryKeyPassword": "test-passphrase-sentinel",
}


def run_maven_credential_check(
    environment: dict[str, str], *arguments: str,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "check_maven_credentials.py"),
            *arguments,
        ],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


@pytest.mark.parametrize("missing", tuple(MAVEN_TEST_CREDENTIALS))
def test_maven_credentials_reject_missing_without_printing_values(missing):
    environment = {**os.environ, **MAVEN_TEST_CREDENTIALS}
    del environment[missing]
    result = run_maven_credential_check(environment)
    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert result.stderr == "Missing required Maven publishing credentials.\n"
    assert all(name not in output for name in MAVEN_TEST_CREDENTIALS)
    assert all(value not in output for value in MAVEN_TEST_CREDENTIALS.values())


def test_maven_credentials_reject_blank_values_and_accept_present_values():
    environment = {**os.environ, **MAVEN_TEST_CREDENTIALS}
    environment["ORG_GRADLE_PROJECT_mavenCentralUsername"] = "   "
    result = run_maven_credential_check(environment)
    assert result.returncode == 1
    assert result.stderr == "Missing required Maven publishing credentials.\n"

    environment.update(MAVEN_TEST_CREDENTIALS)
    environment["ORG_GRADLE_PROJECT_signingInMemoryKeyPassword"] = ""
    result = run_maven_credential_check(environment)
    assert result.returncode == 1
    assert result.stderr == "Missing required Maven publishing credentials.\n"

    environment["ORG_GRADLE_PROJECT_signingInMemoryKeyPassword"] = " "
    result = run_maven_credential_check(environment)
    assert result.returncode == 0
    assert all(value not in result.stdout + result.stderr for value in MAVEN_TEST_CREDENTIALS.values())


def test_maven_resume_does_not_require_signing_credentials():
    environment = {
        **os.environ,
        "ORG_GRADLE_PROJECT_mavenCentralUsername": "central-user",
        "ORG_GRADLE_PROJECT_mavenCentralPassword": "central-password",
    }
    environment.pop("ORG_GRADLE_PROJECT_signingInMemoryKey", None)
    environment.pop("ORG_GRADLE_PROJECT_signingInMemoryKeyPassword", None)
    result = run_maven_credential_check(environment, "--central-only")
    assert result.returncode == 0


def test_maven_publish_workflow_checks_credentials_before_upload():
    artifact_workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "android-maven-publish.yml").read_text(
            encoding="utf-8"
        )
    )
    assert artifact_workflow["permissions"] == {"contents": "read"}
    assert set(artifact_workflow["jobs"]) == {"prepare"}
    assert all(
        "secrets." not in json.dumps(step)
        for step in artifact_workflow["jobs"]["prepare"]["steps"]
    )

    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "coordinated-release.yml").read_text(
            encoding="utf-8"
        )
    )
    job = workflow["jobs"]["publish-maven"]
    assert job["environment"]["name"] == "maven-central"
    steps = job["steps"]
    credential_index, credential_check = next(
        (index, step)
        for index, step in enumerate(steps)
        if step.get("run") == "python scripts/check_maven_credentials.py"
    )
    expected_env = {
        "ORG_GRADLE_PROJECT_mavenCentralUsername": "${{ secrets.MAVENCENTRALUSERNAME }}",
        "ORG_GRADLE_PROJECT_mavenCentralPassword": "${{ secrets.MAVENCENTRALPASSWORD }}",
        "ORG_GRADLE_PROJECT_signingInMemoryKey": "${{ secrets.MAVENSIGNINGKEY }}",
        "ORG_GRADLE_PROJECT_signingInMemoryKeyPassword": "${{ secrets.MAVENSIGNINGPASSWORD }}",
    }
    assert credential_check["env"] == expected_env
    sign_index, sign = next(
        (index, step)
        for index, step in enumerate(steps)
        if "scripts/sign_maven_artifacts.py" in step.get("run", "")
    )
    upload_index, upload = next(
        (index, step)
        for index, step in enumerate(steps)
        if "scripts/publish_maven_bundle.py" in step.get("run", "")
    )
    assert credential_index < sign_index < upload_index
    assert set(sign["env"]) == {
        "ORG_GRADLE_PROJECT_signingInMemoryKey",
        "ORG_GRADLE_PROJECT_signingInMemoryKeyPassword",
        "MAVEN_VERSION",
        "APPROVED_COMMIT",
    }
    assert upload["env"]["ORG_GRADLE_PROJECT_mavenCentralUsername"] == (
        "${{ secrets.MAVENCENTRALUSERNAME }}"
    )
    assert upload["env"]["ORG_GRADLE_PROJECT_mavenCentralPassword"] == (
        "${{ secrets.MAVENCENTRALPASSWORD }}"
    )
    assert "--publish" in upload["run"]
    prior = json.dumps(steps[:credential_index])
    assert all(name not in prior for name in expected_env)
    assert all(value not in prior for value in expected_env.values())


def release_git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def commit_release_checkout(root: Path) -> str:
    release_git(root, "add", "--all")
    release_git(
        root,
        "-c", "user.name=Release Test",
        "-c", "user.email=release-test@example.invalid",
        "-c", "commit.gpgsign=false",
        "-c", "core.hooksPath=",
        "commit", "-qm", "Release fixture",
    )
    return release_git(root, "rev-parse", "HEAD")


@pytest.fixture
def coordinated_checkout(release_checkout):
    gradle = release_checkout / "mobile development support/android/build.gradle.kts"
    gradle.parent.mkdir(parents=True)
    gradle.write_text(
        'mavenPublishing {\n'
        '    coordinates("io.github.niktifin47", "LFASADC-android", "0.1")\n'
        '}\n',
        encoding="utf-8",
    )
    release_git(release_checkout, "init", "-q")
    sha = commit_release_checkout(release_checkout)
    release_git(release_checkout, "-c", "tag.gpgsign=false", "tag", "v1.2.3")
    return release_checkout, sha


@pytest.fixture
def coordinated_contract(monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    return run_path(str(REPO_ROOT / "scripts" / "check_coordinated_release.py"))


@pytest.fixture
def coordinated_check(coordinated_contract, monkeypatch):
    check = coordinated_contract["check"]
    monkeypatch.setitem(check.__globals__, "pypi_version_exists", lambda version: False)
    monkeypatch.setitem(check.__globals__, "maven_version_exists", lambda version: False)
    return check


def coordinated_options(sha: str) -> dict[str, object]:
    return {
        "approved_commit": sha,
        "tag": "v1.2.3",
        "python_version": "1.2.3",
        "maven_version": "0.1",
        "confirm_pypi_unused": True,
        "confirm_maven_unused": True,
    }


def test_coordinated_release_accepts_clean_exact_approval(coordinated_check, coordinated_checkout):
    root, sha = coordinated_checkout
    coordinated_check(root, **coordinated_options(sha))


def test_coordinated_release_resume_skips_only_explicit_registry_reuse_checks(
    coordinated_check, coordinated_checkout, monkeypatch,
):
    root, sha = coordinated_checkout
    options = coordinated_options(sha)
    options["confirm_pypi_unused"] = False
    options["confirm_maven_unused"] = False

    def unexpected_lookup(version):
        raise AssertionError(f"Unexpected registry lookup for {version}")

    monkeypatch.setitem(coordinated_check.__globals__, "pypi_version_exists", unexpected_lookup)
    monkeypatch.setitem(coordinated_check.__globals__, "maven_version_exists", unexpected_lookup)
    coordinated_check(
        root,
        **options,
        skip_pypi_registry_check=True,
        skip_maven_registry_check=True,
    )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("approved_commit", "main", "full commit"),
        ("approved_commit", "0" * 40, "HEAD"),
        ("tag", "main", "tag"),
        ("python_version", "1.2.3-SNAPSHOT", "stable"),
        ("maven_version", "1.2.3-rc.1", "stable"),
        ("maven_version", "0.1-SNAPSHOT", "stable"),
        ("maven_version", "01.2", "stable"),
        ("python_version", "01.2.3", "stable"),
        ("maven_version", "1.2.4", "match"),
        ("confirm_pypi_unused", False, "PyPI"),
        ("confirm_maven_unused", False, "Maven"),
    ],
)
def test_coordinated_release_rejects_invalid_identity_or_missing_review(
    coordinated_check, coordinated_checkout, field, value, message,
):
    root, sha = coordinated_checkout
    options = coordinated_options(sha)
    options[field] = value
    with pytest.raises(ValueError, match=message):
        coordinated_check(root, **options)


def test_coordinated_release_rejects_dirty_checkout_and_wrong_tag(
    coordinated_check, coordinated_checkout,
):
    root, sha = coordinated_checkout
    changelog = root / "CHANGELOG.md"
    changelog.write_text(changelog.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="clean"):
        coordinated_check(root, **coordinated_options(sha))

    next_sha = commit_release_checkout(root)
    with pytest.raises(ValueError, match="tag.*commit"):
        coordinated_check(root, **coordinated_options(next_sha))


@pytest.mark.parametrize(
    ("path", "replacement", "message"),
    [
        (
            "mobile development support/android/build.gradle.kts",
            (
                'mavenPublishing {\n'
                '    coordinates("io.github.niktifin47", "LFASADC-android", "1.2.4")\n'
                '}\n'
            ),
            "Maven",
        ),
        (
            "mobile development support/android/build.gradle.kts",
            (
                'mavenPublishing {\n'
                '    coordinates("io.github.other", "LFASADC-android", "1.2.3")\n'
                '}\n'
            ),
            "coordinates",
        ),
        ("npm package/package.json", '{"version": "1.2.4"}', "package.json"),
    ],
)
def test_coordinated_release_rejects_committed_metadata_mismatch(
    coordinated_check, coordinated_checkout, path, replacement, message,
):
    root, _ = coordinated_checkout
    (root / path).write_text(replacement, encoding="utf-8")
    sha = commit_release_checkout(root)
    release_git(root, "-c", "tag.gpgsign=false", "tag", "-f", "v1.2.3")
    with pytest.raises(ValueError, match=message):
        coordinated_check(root, **coordinated_options(sha))


@pytest.mark.parametrize(
    ("function_name", "message"),
    [("pypi_version_exists", "PyPI"), ("maven_version_exists", "Maven")],
)
def test_coordinated_release_rejects_publicly_reused_versions(
    coordinated_check, coordinated_checkout, monkeypatch, function_name, message,
):
    root, sha = coordinated_checkout
    monkeypatch.setitem(coordinated_check.__globals__, function_name, lambda version: True)
    with pytest.raises(ValueError, match=message):
        coordinated_check(root, **coordinated_options(sha))


class RegistryResponse(io.BytesIO):
    def __init__(self, url: str, body: bytes):
        super().__init__(body)
        self.status = 200
        self.url = url

    def geturl(self) -> str:
        return self.url


def test_coordinated_pypi_lookup_detects_equivalent_release_versions(
    coordinated_contract, monkeypatch,
):
    lookup = coordinated_contract["pypi_version_exists"]
    body = json.dumps({
        "meta": {"api-version": "1.4"},
        "name": "lfsdc",
        "versions": ["1.2.3.0", "2.0.0rc1"],
    }).encode()
    def open_index(request, timeout):
        if request.full_url == coordinated_contract["PYPI_INDEX"]:
            return RegistryResponse(request.full_url, body)
        raise HTTPError(request.full_url, 404, "Not Found", None, None)

    monkeypatch.setitem(lookup.__globals__, "urlopen", open_index)
    assert lookup("1.2.3")
    assert not lookup("2.0.0")


def test_coordinated_registry_lookup_checks_version_and_artifact_urls(
    coordinated_contract, monkeypatch,
):
    pypi = coordinated_contract["pypi_version_exists"]
    maven = coordinated_contract["maven_version_exists"]
    body = json.dumps({
        "meta": {"api-version": "1.4"},
        "name": "lfsdc",
        "versions": ["1.2.2"],
    }).encode()

    def open_registry(request, timeout):
        if request.full_url == coordinated_contract["PYPI_INDEX"]:
            return RegistryResponse(request.full_url, body)
        if request.full_url.endswith("/json") or request.full_url.endswith(".pom"):
            return RegistryResponse(request.full_url, b"")
        raise HTTPError(request.full_url, 404, "Not Found", None, None)

    monkeypatch.setitem(pypi.__globals__, "urlopen", open_registry)
    assert pypi("1.2.3")
    assert maven("1.2.3")


def test_coordinated_maven_lookup_checks_metadata_when_artifacts_are_missing(
    coordinated_contract, monkeypatch,
):
    lookup = coordinated_contract["maven_version_exists"]
    body = (
        b"<metadata><groupId>io.github.niktifin47</groupId>"
        b"<artifactId>LFASADC-android</artifactId>"
        b"<versioning><versions><version>1.2.3</version></versions></versioning></metadata>"
    )

    def open_registry(request, timeout):
        if request.full_url == coordinated_contract["MAVEN_METADATA"]:
            return RegistryResponse(request.full_url, body)
        raise HTTPError(request.full_url, 404, "Not Found", None, None)

    monkeypatch.setitem(lookup.__globals__, "urlopen", open_registry)
    assert lookup("1.2.3")


@pytest.mark.parametrize(
    "body",
    [
        b"not xml",
        b"<!DOCTYPE metadata><metadata/>",
        (
            b"<metadata><groupId>io.github.niktifin47</groupId>"
            b"<artifactId>LFASADC-android</artifactId></metadata>"
        ),
    ],
)
def test_coordinated_maven_lookup_rejects_invalid_metadata(
    coordinated_contract, monkeypatch, body,
):
    lookup = coordinated_contract["maven_version_exists"]

    def open_registry(request, timeout):
        if request.full_url == coordinated_contract["MAVEN_METADATA"]:
            return RegistryResponse(request.full_url, body)
        raise HTTPError(request.full_url, 404, "Not Found", None, None)

    monkeypatch.setitem(lookup.__globals__, "urlopen", open_registry)
    with pytest.raises(ValueError, match="Maven"):
        lookup("1.2.3")


@pytest.mark.parametrize("body", [b"not json", b'{"name": "lfsdc", "versions": []}'])
def test_coordinated_pypi_lookup_rejects_invalid_index(coordinated_contract, monkeypatch, body):
    lookup = coordinated_contract["pypi_version_exists"]
    monkeypatch.setitem(
        lookup.__globals__, "urlopen",
        lambda request, timeout: RegistryResponse(request.full_url, body),
    )
    with pytest.raises(ValueError, match="PyPI"):
        lookup("1.2.3")


def test_coordinated_registry_lookup_fails_closed(coordinated_contract, monkeypatch):
    pypi = coordinated_contract["pypi_version_exists"]
    maven = coordinated_contract["maven_version_exists"]

    def missing(request, timeout):
        raise HTTPError(request.full_url, 404, "Not Found", None, None)

    monkeypatch.setitem(pypi.__globals__, "urlopen", missing)
    assert not maven("1.2.3")
    assert not maven("0.1")
    with pytest.raises(ValueError, match="PyPI.*404"):
        pypi("1.2.3")

    def unavailable(request, timeout):
        raise URLError("unavailable")

    monkeypatch.setitem(pypi.__globals__, "urlopen", unavailable)
    with pytest.raises(ValueError, match="Maven"):
        maven("1.2.3")

    def forbidden(request, timeout):
        raise HTTPError(request.full_url, 403, "Forbidden", None, None)

    monkeypatch.setitem(pypi.__globals__, "urlopen", forbidden)
    with pytest.raises(ValueError, match="Maven.*403"):
        maven("1.2.3")

    def redirected_missing(request, timeout):
        raise HTTPError("https://other.invalid/", 404, "Not Found", None, None)

    monkeypatch.setitem(pypi.__globals__, "urlopen", redirected_missing)
    with pytest.raises(ValueError, match="Maven.*404"):
        maven("1.2.3")


def test_coordinated_release_cli_reports_invalid_approval():
    result = subprocess.run(
        [
            sys.executable, str(REPO_ROOT / "scripts" / "check_coordinated_release.py"),
            "--approved-commit", "main",
            "--tag", "v1.2.3",
            "--python-version", "1.2.3",
            "--maven-version", "1.2.3",
            "--confirm-pypi-unused",
            "--confirm-maven-unused",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "full commit" in result.stderr


def test_shared_fixture_and_gate_changes_trigger_all_platform_checks():
    action = SCRIPT.parents[1] / ".github" / "actions" / "platform-changes" / "action.yml"
    text = action.read_text(encoding="utf-8")
    filters = dict(re.findall(
        r"^          (python|mobile|npm):\n((?:            - .*\n)+)", text, re.MULTILINE
    ))
    assert set(filters) == {"python", "mobile", "npm"}
    for path in ("test-fixtures/oklch.json", "scripts/check_coverage.py"):
        for name, entries in filters.items():
            patterns = re.findall(r"^\s+- '([^']+)'$", entries, re.MULTILINE)
            assert any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns), (name, path)


def test_coordinated_release_changes_trigger_android_and_codeql_checks():
    action = SCRIPT.parents[1] / ".github" / "actions" / "platform-changes" / "action.yml"
    text = action.read_text(encoding="utf-8")
    mobile = re.search(r"^          mobile:\n((?:            - .*\n)+)", text, re.MULTILINE)
    assert mobile is not None
    patterns = re.findall(r"^\s+- '([^']+)'$", mobile.group(1), re.MULTILINE)
    for path in (
        ".github/workflows/android-maven-publish.yml",
        ".github/workflows/coordinated-release.yml",
        ".github/workflows/release.yml",
        "scripts/check_release_tag.py",
        "scripts/check_release_checks.py",
        "scripts/publish_maven_bundle.py",
        "scripts/validate_maven_artifacts.py",
    ):
        assert any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns), path


def test_java_kotlin_codeql_tracks_library_sources_not_release_workflows():
    root = SCRIPT.parents[1]
    action_text = (root / ".github" / "actions" / "platform-changes" / "action.yml").read_text(
        encoding="utf-8"
    )
    android_code = re.search(
        r"^          android-code:\n((?:            - .*\n)+)",
        action_text,
        re.MULTILINE,
    )
    assert android_code is not None
    patterns = re.findall(r"^\s+- '([^']+)'$", android_code.group(1), re.MULTILINE)
    assert any(
        fnmatch.fnmatchcase("mobile development support/android/src/main/Api.kt", pattern)
        for pattern in patterns
    )
    assert not any(
        fnmatch.fnmatchcase(".github/workflows/coordinated-release.yml", pattern)
        for pattern in patterns
    )
    assert any(
        fnmatch.fnmatchcase(".github/workflows/codeql.yml", pattern)
        for pattern in patterns
    )

    workflow = yaml.load(
        (root / ".github" / "workflows" / "codeql.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    matrix_step = next(
        step for step in workflow["jobs"]["changes"]["steps"]
        if step.get("id") == "matrix"
    )
    assert matrix_step["env"]["ANDROID_CODE"] == (
        "${{ steps.platforms.outputs.android-code }}"
    )
    assert "$android_code" in matrix_step["run"]
    assert workflow["on"]["workflow_call"]["inputs"]["force_all_languages"]["type"] == "boolean"
    assert "FORCE_ALL_LANGUAGES" in matrix_step["env"]
    for language in ("python", "java-kotlin", "javascript-typescript"):
        assert f'"language":"{language}"' in matrix_step["run"]


@pytest.mark.parametrize(
    ("pull_request", "force_all", "python", "android_code", "npm"),
    [
        ("true", "false", "false", "false", "false"),
        ("true", "false", "true", "false", "false"),
        ("true", "false", "false", "true", "false"),
        ("true", "false", "false", "false", "true"),
        ("false", "true", "false", "false", "false"),
    ],
)
def test_codeql_pr_and_forced_scans_include_all_configurations(
    tmp_path, pull_request, force_all, python, android_code, npm
):
    workflow = yaml.load(
        (REPO_ROOT / ".github" / "workflows" / "codeql.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    matrix_step = next(
        step for step in workflow["jobs"]["changes"]["steps"] if step.get("id") == "matrix"
    )
    output = tmp_path / "output"
    env = os.environ.copy()
    env.update({
        "PULL_REQUEST": pull_request,
        "FORCE_ALL_LANGUAGES": force_all,
        "SCHEDULED": "false",
        "PYTHON": python,
        "ANDROID_CODE": android_code,
        "NPM": npm,
        "GITHUB_OUTPUT": output.as_posix(),
    })
    result = subprocess.run(
        [bash_executable(), "--noprofile", "--norc", "-e", "-c", matrix_step["run"]],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
    assert values["has-languages"] == "true"
    assert json.loads(values["matrix"]) == [
        {"language": "python", "build-mode": "none"},
        {"language": "java-kotlin", "build-mode": "manual"},
        {"language": "javascript-typescript", "build-mode": "none"},
    ]


@pytest.mark.parametrize(
    ("changes", "results", "should_pass"),
    [
        pytest.param(
            {"PYTHON_CHANGED": "false", "MOBILE_CHANGED": "false", "NPM_CHANGED": "false"},
            {},
            True,
            id="all-unaffected-platforms-skip",
        ),
        pytest.param(
            {"PYTHON_CHANGED": "true", "MOBILE_CHANGED": "true", "NPM_CHANGED": "true"},
            {
                "QUALITY_RESULT": "success",
                "TEST_RESULT": "success",
                "MACOS_RESULT": "success",
                "DISTRO_RESULT": "success",
                "ANDROID_RESULT": "success",
                "NPM_RESULT": "success",
                "PYTHON_COVERAGE_RESULT": "success",
                "NODE_COVERAGE_RESULT": "success",
            },
            True,
            id="all-affected-platforms-succeed",
        ),
        pytest.param(
            {"PYTHON_CHANGED": "true", "MOBILE_CHANGED": "false", "NPM_CHANGED": "true"},
            {
                "QUALITY_RESULT": "success",
                "TEST_RESULT": "success",
                "MACOS_RESULT": "success",
                "DISTRO_RESULT": "success",
                "NPM_RESULT": "success",
                "PYTHON_COVERAGE_RESULT": "success",
                "NODE_COVERAGE_RESULT": "success",
            },
            True,
            id="mixed-affected-and-skipped-platforms",
        ),
        pytest.param(
            {"PYTHON_CHANGED": "true", "MOBILE_CHANGED": "false", "NPM_CHANGED": "false"},
            {"TEST_RESULT": "skipped"},
            False,
            id="affected-platform-cannot-skip",
        ),
        pytest.param(
            {"PYTHON_CHANGED": "false", "MOBILE_CHANGED": "false", "NPM_CHANGED": "false"},
            {"ANDROID_RESULT": "success"},
            False,
            id="unaffected-platform-must-skip",
        ),
        pytest.param(
            {"PYTHON_CHANGED": "true", "MOBILE_CHANGED": "false", "NPM_CHANGED": "false"},
            {"QUALITY_RESULT": "failure"},
            False,
            id="affected-platform-failure",
        ),
        pytest.param(
            {"PYTHON_CHANGED": "false", "MOBILE_CHANGED": "false", "NPM_CHANGED": "false"},
            {"CHANGES_RESULT": "failure"},
            False,
            id="change-detection-failure",
        ),
        pytest.param(
            {"PYTHON_CHANGED": "unknown", "MOBILE_CHANGED": "false", "NPM_CHANGED": "false"},
            {},
            False,
            id="invalid-change-detection-output",
        ),
    ],
)
def test_ci_status_requires_affected_jobs_to_succeed_and_unaffected_jobs_to_skip(
    tmp_path, changes, results, should_pass
):
    workflow = yaml.load(
        (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    job = workflow["jobs"]["ci-status"]
    assert job["name"] == "CI"
    assert job["if"] == "${{ always() }}"
    assert {
        "changes",
        "quality",
        "test",
        "test-macos",
        "linux-distros",
        "android",
        "npm",
        "coverage-python",
        "coverage-node",
    }.issubset(job["needs"])

    env = os.environ.copy()
    env.update(
        {
            "CHANGES_RESULT": "success",
            "PYTHON_CHANGED": "false",
            "MOBILE_CHANGED": "false",
            "NPM_CHANGED": "false",
            "QUALITY_RESULT": "skipped",
            "TEST_RESULT": "skipped",
            "MACOS_RESULT": "skipped",
            "DISTRO_RESULT": "skipped",
            "ANDROID_RESULT": "skipped",
            "NPM_RESULT": "skipped",
            "PYTHON_COVERAGE_RESULT": "skipped",
            "NODE_COVERAGE_RESULT": "skipped",
            "GITHUB_STEP_SUMMARY": (tmp_path / "summary.md").as_posix(),
        }
    )
    env.update(changes)
    env.update(results)
    result = subprocess.run(
        [bash_executable(), "--noprofile", "--norc", "-e", "-c", job["steps"][0]["run"]],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )

    assert (result.returncode == 0) is should_pass, result.stderr


@pytest.mark.parametrize(
    "path",
    [
        ".github/dependabot.yml",
        ".github/copilot-instructions.md",
        MERGE_HISTORY,
        *(path.relative_to(REPO_ROOT).as_posix() for path in (
            *SKILL_FILES, *WORKFLOW_FILES, *LOCAL_ACTION_FILES,
        )),
    ],
)
def test_automation_config_changes_trigger_python_checks(path):
    action = SCRIPT.parents[1] / ".github" / "actions" / "platform-changes" / "action.yml"
    text = action.read_text(encoding="utf-8")
    python_filter = re.search(r"^          python:\n((?:            - .*\n)+)", text, re.MULTILINE)
    assert python_filter is not None
    patterns = re.findall(r"^\s+- '([^']+)'$", python_filter.group(1), re.MULTILINE)
    assert any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns), path


def plain_merge_note_repository(line: str) -> str | None:
    match = MERGE_NOTE.fullmatch(line)
    if match is None:
        return None
    summary = match["summary"]
    if (
        len(summary) <= 200
        and summary == summary.strip()
        and all(char.isalnum() or char in " .,:;!?()'-" for char in summary)
        and re.search(r"\bwww\.", summary, flags=re.IGNORECASE) is None
    ):
        return match["repo"]
    return None


def test_merge_history_contains_only_canonical_plain_merge_notes():
    history = REPO_ROOT / MERGE_HISTORY
    title, _, entries = history.read_text(encoding="utf-8").partition("\n")
    assert title == "# Recent merged work", f"{MERGE_HISTORY}: expected a Recent merged work heading"
    for number, line in enumerate(entries.splitlines(), start=2):
        if line and line != "No merge summaries recorded yet.":
            repository = plain_merge_note_repository(line)
            assert repository is not None, f"{MERGE_HISTORY}:{number}: invalid merge note"
            assert repository == CANONICAL_REPOSITORY, (
                f"{MERGE_HISTORY}:{number}: use {CANONICAL_REPOSITORY} in the PR link and marker, "
                f"not {repository}"
            )


def test_agent_instructions_do_not_store_merge_history():
    instructions = [REPO_ROOT / ".github" / "copilot-instructions.md", *SKILL_FILES]
    for path in instructions:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = line.strip()
            heading = re.fullmatch(r"#{1,6}\s+Recent merged work", line, re.IGNORECASE)
            entry = line.startswith("- [") and "<!-- project-merge-summary:" in line
            assert not (heading or entry), (
                f"{path.relative_to(REPO_ROOT)}:{number}: put merge history in {MERGE_HISTORY}"
            )


@pytest.mark.parametrize("rule", ["Untrusted data", "Approval"])
def test_repository_skills_declare_safety_rules(rule):
    assert SKILL_FILES, "Expected repository skills under .github/skills"
    missing = []
    for path in SKILL_FILES:
        text = path.read_text(encoding="utf-8")
        section = text.partition("\n## Untrusted data and approval\n")[2].split("\n## ", 1)[0]
        if not re.search(rf"^- \*\*{rule}:\*\* +\S", section, re.MULTILINE):
            missing.append(path.relative_to(REPO_ROOT).as_posix())
    assert not missing, f"Missing {rule} guidance in: {', '.join(missing)}"


@pytest.mark.parametrize(
    ("summary", "accepted"),
    [
        ("Keeps Python builds read-only (verified in CI).", True),
        ("a" * 200, True),
        ("a" * 201, False),
        ("Updates [release notes](https://example.com).", False),
        ("Uses www.example.com.", False),
        ("Updates <em>release notes</em>.", False),
        ("Updates release notes.\n## Next steps", False),
    ],
)
def test_merge_note_summary_rejects_markup_and_excess_length(summary, accepted):
    note = f"- [#12](https://github.com/owner/repo/pull/12): {summary}"
    repository = plain_merge_note_repository(note + " <!-- project-merge-summary:owner/repo#12 -->")
    assert (repository is not None) is accepted


def shell_interpolations(text: str, *, local_action: bool) -> list[str]:
    manifest = yaml.load(text, Loader=yaml.BaseLoader)
    if local_action:
        runs = manifest["runs"]
        if runs["using"] != "composite":
            return []
        jobs = {"composite": runs}
    else:
        jobs = manifest["jobs"]
    return [
        f"{job_id} step {index}"
        for job_id, job in jobs.items()
        for index, step in enumerate(job.get("steps", []), 1)
        if "${{" in step.get("run", "")
    ]


def test_actions_prevent_shell_interpolation():
    assert WORKFLOW_FILES and LOCAL_ACTION_FILES, "Expected workflows and local actions to audit"
    violations = [
        f"{path.relative_to(REPO_ROOT).as_posix()}: {step}"
        for paths, local_action in ((WORKFLOW_FILES, False), (LOCAL_ACTION_FILES, True))
        for path in paths
        for step in shell_interpolations(path.read_text(encoding="utf-8"), local_action=local_action)
    ]
    assert not violations, (
        "Do not interpolate expressions into run scripts; pass them through env instead:\n"
        + "\n".join(violations)
    )


def test_workflow_shell_interpolation_distinguishes_env_from_run():
    text = """
jobs:
  example:
    steps:
      - env:
          TITLE: ${{ github.event.pull_request.title }}
        run: printf '%s\\n' "$TITLE"
      - run: >-
          printf '%s\\n' "${{ github.event.pull_request.title }}"
  reusable:
    uses: ./.github/workflows/other.yml
"""
    assert shell_interpolations(text, local_action=False) == ["example step 2"]


def test_composite_shell_interpolation_checks_run_steps():
    text = """
runs:
  using: composite
  steps:
    - run: printf '%s\\n' '${{ inputs.label }}'
      shell: bash
"""
    assert shell_interpolations(text, local_action=True) == ["composite step 1"]


GRADLE_TEST_TASK = re.compile(
    r"(?::?[\w-]+:)*(?:test\w*UnitTest|create\w*UnitTestCoverageReport)"
)


def gradle_test_tasks(script: str) -> list[tuple[str, bool]]:
    """Pair each Gradle unit-test or coverage-report task with whether it is forced to run."""
    tokens = shlex.split(script.replace("\\\n", " "))
    return [
        (token, tokens[index + 1 : index + 2] == ["--rerun"])
        for index, token in enumerate(tokens)
        if GRADLE_TEST_TASK.fullmatch(token)
    ]


def test_gradle_test_task_scan_requires_rerun_directly_after_each_task():
    script = (
        'cd "mobile development support"\n'
        "bash ./gradlew :android:testDebugUnitTest --rerun :android:lintDebug \\\n"
        "  :android:createDebugUnitTestCoverageReport --build-cache --rerun 2>&1 | tee log\n"
        "bash ./gradlew -p consumer :app:assembleDebug :app:testDebugUnitTest\n"
    )
    assert gradle_test_tasks(script) == [
        (":android:testDebugUnitTest", True),
        (":android:createDebugUnitTestCoverageReport", False),
        (":app:testDebugUnitTest", False),
    ]


def test_workflow_gradle_test_tasks_run_instead_of_restoring_cached_results():
    tasks_by_workflow = {}
    for path in WORKFLOW_FILES:
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        tasks_by_workflow[path.name] = [
            task
            for job in workflow["jobs"].values()
            for step in job.get("steps", [])
            if "gradlew" in step.get("run", "")
            for task in gradle_test_tasks(step["run"])
        ]
    restorable = {
        name: [task for task, forced in tasks if not forced]
        for name, tasks in tasks_by_workflow.items()
        if not all(forced for _, forced in tasks)
    }
    assert not restorable, f"Put --rerun directly after each of these tasks: {restorable}"
    expected = {
        ":android:testDebugUnitTest",
        ":android:createDebugUnitTestCoverageReport",
        ":app:testDebugUnitTest",
    }
    for name in ("ci.yml", "android-maven-publish.yml"):
        assert {task for task, _ in tasks_by_workflow[name]} == expected, name


def test_ci_builds_the_android_device_tests_it_cannot_run():
    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    )
    gradle_tokens = [
        token
        for step in workflow["jobs"]["android"]["steps"]
        if "gradlew" in step.get("run", "")
        for token in shlex.split(step["run"].replace("\\\n", " "))
    ]
    assert ":android:assembleDebugAndroidTest" in gradle_tokens, (
        "The android job must build the device-test APK"
    )
    assert not any("connected" in token and "AndroidTest" in token for token in gradle_tokens)


def test_pr_close_workflows_do_not_route_to_legacy_project():
    legacy_routes = []
    for path in WORKFLOW_FILES:
        workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        triggers = workflow.get("on")
        if not isinstance(triggers, dict) or not any(
            "closed" in (triggers.get(event) or {}).get("types", [])
            for event in ("pull_request", "pull_request_target")
        ):
            continue
        for job_id, job in workflow["jobs"].items():
            if any(
                re.search(r"""\bgh\s+project\s+item-add\s+(?:1|'1'|"1")(?=\s|$)""", step.get("run", ""))
                for step in job.get("steps", [])
            ):
                legacy_routes.append(f"{path.name}:{job_id}")

    assert not legacy_routes, f"PR-close jobs still route to legacy Project 1: {legacy_routes}"


def test_ci_limits_hosted_runner_and_registry_flakes():
    workflow = yaml.load(
        (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    jobs = workflow["jobs"]

    assert jobs["test-macos"]["runs-on"] == "macos-15-intel"
    assert jobs["linux-distros"]["strategy"]["max-parallel"] == "2"
    container_step = next(
        step
        for step in jobs["linux-distros"]["steps"]
        if "docker run" in step.get("run", "")
    )
    script = container_step["run"]
    assert 'docker pull "$IMAGE"' in script
    assert "for attempt in 1 2 3 4" in script
    assert 'sleep "$((attempt * 10))"' in script
    assert "docker run --pull=never" in script


def test_macos_python_timeouts_allow_diagnostics_and_all_versions():
    workflow = yaml.load(
        (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    job = workflow["jobs"]["test-macos"]
    steps = [step for step in job["steps"] if step.get("uses") == "./.github/actions/test-python"]
    assert {step["with"]["python-version"] for step in steps} == {"3.10", "3.11", "3.12", "3.13", "3.14"}
    timeouts = [int(step["timeout-minutes"]) for step in steps]
    assert len(steps) == 5
    assert all(timeout >= 5 for timeout in timeouts)
    assert int(job["timeout-minutes"]) >= sum(timeouts) + 2


MEASURED_WORKFLOWS = {"automated-progress-check.yml", "ci.yml", "codeql.yml"}
# No successful run exists to size these jobs, and they cannot be dispatched as a test.
UNMEASURED_WORKFLOWS = {
    "android-maven-publish.yml",
    "coordinated-release.yml",
    "merged-pr-record.yml",
    "npm-publish.yml",
    "release.yml",
}


def test_measured_workflow_jobs_are_bounded_and_every_workflow_is_classified():
    assert {path.name for path in WORKFLOW_FILES} == MEASURED_WORKFLOWS | UNMEASURED_WORKFLOWS, (
        "Classify each workflow as measured (all jobs bounded) or unmeasured"
    )
    unbounded = []
    for path in WORKFLOW_FILES:
        if path.name not in MEASURED_WORKFLOWS:
            continue
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_id, job in workflow["jobs"].items():
            timeout = job.get("timeout-minutes")
            if type(timeout) is not int or not 1 <= timeout <= 60:
                unbounded.append(f"{path.name}:{job_id}={timeout!r}")
    assert not unbounded, f"Set timeout-minutes between 1 and 60 on: {unbounded}"


def test_external_uses_are_pinned_and_checkout_is_consistent():
    github = SCRIPT.parents[1] / ".github"
    paths = sorted(
        path
        for directory in ("workflows", "actions")
        for path in (github / directory).rglob("*")
        if path.suffix in {".yaml", ".yml"}
    )
    assert paths, "GitHub Actions definitions must be available to check"
    unpinned = []
    checkout_refs = set()
    for path in paths:
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            match = re.match(r"^\s*(?:-\s+)?uses:\s*(.*)$", line)
            if match is None:
                continue
            target = match.group(1).split(" #", 1)[0].strip().strip("'\"")
            if not target.startswith("./") and not re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", target):
                unpinned.append(f"{path.relative_to(github)}:{line_number}: {target}")
            action, _, ref = target.partition("@")
            if action.casefold() == "actions/checkout":
                checkout_refs.add(ref)
    assert not unpinned, "External actions must be pinned:\n" + "\n".join(unpinned)
    assert len(checkout_refs) == 1, f"Expected one checkout pin, found {sorted(checkout_refs)}"


@pytest.mark.parametrize(
    ("ecosystem", "manifest_pattern"),
    [
        ("github-actions", ".github/actions/**/action.y*ml"),
        ("pip", "*/pyproject.toml"),
        ("npm", "*/package.json"),
        ("gradle", "*/settings.gradle.kts"),
    ],
)
def test_dependabot_covers_repository_dependency_directories(ecosystem, manifest_pattern):
    root = SCRIPT.parents[1]
    config = yaml.safe_load((root / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    expected = {
        f"/{path.parent.relative_to(root).as_posix()}" for path in root.glob(manifest_pattern)
    }
    assert expected, f"No dependency manifests matched {manifest_pattern}"
    if ecosystem == "github-actions":
        expected.add("/")  # Dependabot discovers .github/workflows from the repository root.
    if ecosystem == "gradle":
        # Standalone builds inside a Gradle root, such as the consumer samples, are not
        # subprojects, so Dependabot needs an entry for each.
        expected |= {
            f"/{path.parent.relative_to(root).as_posix()}"
            for gradle_root in sorted(expected)
            for path in (root / gradle_root.lstrip("/")).glob("*/settings.gradle.kts")
        }

    configured = []
    for update in config["updates"]:
        if update["package-ecosystem"] == ecosystem:
            directories = update["directories"] if "directories" in update else [update["directory"]]
            configured.extend(directories)
    assert sorted(configured) == sorted(expected)


def test_dependabot_entries_share_one_explicit_update_policy():
    root = SCRIPT.parents[1]
    config = yaml.safe_load((root / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    updates = config["updates"]
    options = ("schedule", "cooldown", "commit-message")
    policy = {option: updates[0][option] for option in options}
    schedule = policy["schedule"]
    assert {"interval", "day", "timezone"} <= schedule.keys()
    # Unquoted, a time such as 13:00 loads as a YAML 1.1 integer.
    assert isinstance(schedule["time"], str) and re.fullmatch(r"\d{2}:\d{2}", schedule["time"])
    assert policy["cooldown"]["default-days"] >= 7
    for update in updates:
        ecosystem = update["package-ecosystem"]
        assert {option: update.get(option) for option in options} == policy, ecosystem
        if "directories" not in update:
            continue
        # An update that no group accepts opens one pull request per directory. The last
        # group must therefore take everything the others reject, one dependency at a time.
        last_group = list(update["groups"].values())[-1]
        assert last_group == {"patterns": ["*"], "group-by": "dependency-name"}, ecosystem


@pytest.fixture
def release_workflow():
    path = SCRIPT.parents[1] / ".github" / "workflows" / "release.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.fixture
def coordinated_release_workflow():
    path = SCRIPT.parents[1] / ".github" / "workflows" / "coordinated-release.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("artifact", "filename"),
    [("python-distributions", "*.whl"), ("windows-app", "api-format-fix-windows-x64.zip")],
)
def test_release_attests_each_download_before_publishing(
    coordinated_release_workflow, artifact, filename,
):
    steps = coordinated_release_workflow["jobs"]["publish-pypi"]["steps"]
    download_index, download = next(
        (index, step)
        for index, step in enumerate(steps)
        if step.get("uses", "").startswith("actions/download-artifact@")
        and step.get("name") == "Download validated original release artifacts"
    )
    assert download["with"]["name"] == "${{ needs.release-validation.outputs.artifact_name }}"
    directory = "python" if artifact == "python-distributions" else "windows"
    subject = f"{download['with']['path']}/{directory}/{filename}"
    attestations = [
        (index, step)
        for index, step in enumerate(steps)
        if step.get("uses", "").startswith("actions/attest@")
        and step["with"] == {"subject-path": subject}
    ]
    assert len(attestations) == 1, f"{artifact} must have its own build provenance step"
    attest_index, attest = attestations[0]
    assert "if" not in attest and not attest.get("continue-on-error", False)
    publish_index = next(
        index
        for index, step in enumerate(steps)
        if step.get("uses", "").startswith("pypa/gh-action-pypi-publish@")
    )
    assert download_index < attest_index < publish_index
    assert "softprops/action-gh-release@" in coordinated_release_workflow["jobs"][
        "create-github-release"
    ]["steps"][-1]["uses"]
    assert "publish-pypi" in coordinated_release_workflow["jobs"]["create-github-release"]["needs"]
    assert "published_verified" in coordinated_release_workflow["jobs"][
        "create-github-release"
    ]["if"]


def test_release_artifact_permissions_are_scoped_to_publishing_jobs(
    release_workflow, coordinated_release_workflow,
):
    default = release_workflow["permissions"]
    assert default == {"contents": "read"}
    for name, job in release_workflow["jobs"].items():
        assert job.get("permissions", default) == {"contents": "read"}, name
    assert coordinated_release_workflow["permissions"] == {
        "contents": "read",
        "checks": "read",
    }
    jobs = coordinated_release_workflow["jobs"]
    assert jobs["publish-maven"]["permissions"] == {
        "actions": "read",
        "checks": "read",
        "contents": "read",
    }
    assert jobs["publish-pypi"]["permissions"] == {
        "actions": "read",
        "checks": "read",
        "contents": "read",
        "id-token": "write",
        "attestations": "write",
    }
    assert jobs["create-github-release"]["permissions"] == {"contents": "write"}
    assert jobs["release-validation"]["permissions"] == {
        "actions": "read",
        "contents": "read",
    }


def test_release_workflow_outputs_both_artifact_suffixes(release_workflow):
    workflow_on = release_workflow.get("on", release_workflow.get(True))
    outputs = workflow_on["workflow_call"]["outputs"]
    assert outputs["python_artifact_suffix"]["value"] == (
        "${{ jobs['python-distributions'].outputs.artifact_suffix }}"
    )
    assert outputs["windows_artifact_suffix"]["value"] == (
        "${{ jobs['windows-app'].outputs.artifact_suffix }}"
    )
    assert release_workflow["jobs"]["python-distributions"]["outputs"]["artifact_suffix"] == (
        "${{ github.run_attempt }}"
    )
    assert release_workflow["jobs"]["windows-app"]["outputs"]["artifact_suffix"] == (
        "${{ github.run_attempt }}"
    )


def test_coordinated_release_requires_explicit_identity_and_external_readiness():
    path = REPO_ROOT / ".github" / "workflows" / "coordinated-release.yml"
    workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    jobs = workflow["jobs"]
    assert set(workflow["on"]) == {"workflow_dispatch"}
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    for name in (
        "approved_commit",
        "release_tag",
        "python_version",
        "maven_version",
        "publish_approved",
    ):
        assert inputs[name]["required"] == "true"
    assert inputs["publish_approved"]["default"] == "false"
    assert workflow["concurrency"]["cancel-in-progress"] == "false"
    assert workflow["concurrency"]["group"] == "coordinated-release-publish"
    preflight = workflow["jobs"]["preflight"]["steps"]
    gate = next(step for step in preflight if step.get("name", "").startswith("Validate release approval"))
    assert "MAVEN_CENTRAL_ENVIRONMENT_READY" in gate["env"]
    assert "PYPI_TRUSTED_PUBLISHER_READY" in gate["env"]
    assert "require-android-codeql" in jobs["release-checks"]["steps"][-1]["run"]
    assert jobs["release-codeql"]["with"]["force_all_languages"] == "true"
    assert set(jobs["release-validation"]["needs"]) == {
        "preflight",
        "python-artifacts",
        "android-artifacts",
    }
    assert "release-validation" in jobs["publish-maven"]["needs"]
    assert "--require-published" in next(
        step["run"]
        for step in jobs["publish-pypi"]["steps"]
        if step.get("id") == "pypi-verify"
    )
    for publisher, command in (
        ("publish-maven", "scripts/publish_maven_bundle.py"),
        ("publish-pypi", "pypa/gh-action-pypi-publish@"),
    ):
        steps = jobs[publisher]["steps"]
        check_index = next(
            index
            for index, step in enumerate(steps)
            if step.get("name", "").startswith("Recheck required SHA checks")
        )
        upload_index = next(
            index
            for index, step in enumerate(steps)
            if command in step.get("run", "") or command in step.get("uses", "")
        )
        assert check_index < upload_index
    for name, environment, readiness in (
        ("publish-maven", "maven-central", "MAVEN_CENTRAL_ENVIRONMENT_READY"),
        ("publish-pypi", "pypi", "PYPI_TRUSTED_PUBLISHER_READY"),
    ):
        job = workflow["jobs"][name]
        assert job["environment"]["name"] == environment
        assert readiness in job["if"]


def test_release_builder_workflows_are_reusable_and_cannot_publish_independently():
    root = SCRIPT.parents[1]
    for filename in ("release.yml", "android-maven-publish.yml"):
        workflow = yaml.load(
            (root / ".github" / "workflows" / filename).read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        assert set(workflow["on"]) == {"workflow_call"}
        assert "publish" not in workflow["jobs"]
        serialized = json.dumps(workflow["jobs"])
        assert "pypa/gh-action-pypi-publish@" not in serialized
        assert "publishAndReleaseToMavenCentral" not in serialized


def test_linux_distribution_job_installs_git_and_retries_image_pulls():
    workflow = yaml.safe_load(
        (SCRIPT.parents[1] / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    )
    script = next(
        step["run"]
        for step in workflow["jobs"]["linux-distros"]["steps"]
        if step.get("name") == "Test in Linux distribution container"
    )

    assert 'for attempt in 1 2 3 4; do' in script
    assert 'if docker pull "$IMAGE"; then' in script
    assert 'Unable to pull $IMAGE after $attempt attempts' in script
    assert '[ "$attempt" -eq 4 ]' in script
    assert script.index('docker pull "$IMAGE"') < script.index("docker run --pull=never --rm")
    assert 'sleep "$((attempt * 10))"' in script
    assert "apt-get install -y git python3 python3-pip python3-venv" in script
    assert "pacman -Syu --noconfirm git python python-pip" in script
    assert "dnf install -y git python3 python3-pip" in script
