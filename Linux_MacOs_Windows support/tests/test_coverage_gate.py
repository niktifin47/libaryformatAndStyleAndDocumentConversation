import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path
from runpy import run_path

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

    assert jobs["test-macos"]["runs-on"] == "macos-15"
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

    configured = []
    for update in config["updates"]:
        if update["package-ecosystem"] == ecosystem:
            directories = update["directories"] if "directories" in update else [update["directory"]]
            configured.extend(directories)
    assert sorted(configured) == sorted(expected)


@pytest.fixture
def release_workflow():
    path = SCRIPT.parents[1] / ".github" / "workflows" / "release.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("artifact", "filename"),
    [("python-distributions", "*.whl"), ("windows-app", "api-format-fix-windows-x64.zip")],
)
def test_release_attests_each_download_before_publishing(release_workflow, artifact, filename):
    steps = release_workflow["jobs"]["publish"]["steps"]
    download_index, download = next(
        (index, step)
        for index, step in enumerate(steps)
        if step.get("uses", "").startswith("actions/download-artifact@")
        and step["with"]["name"] == artifact
    )
    subject = f"{download['with']['path']}/{filename}"
    attestations = [
        (index, step)
        for index, step in enumerate(steps)
        if step.get("uses", "").startswith("actions/attest@")
        and step["with"] == {"subject-path": subject}
    ]
    assert len(attestations) == 1, f"{artifact} must have its own build provenance step"
    attest_index, attest = attestations[0]
    assert "if" not in attest and not attest.get("continue-on-error", False)
    for action in ("pypa/gh-action-pypi-publish@", "softprops/action-gh-release@"):
        publish_index = next(
            index for index, step in enumerate(steps) if step.get("uses", "").startswith(action)
        )
        assert download_index < attest_index < publish_index


def test_release_attestation_permission_is_scoped_to_publish(release_workflow):
    default = release_workflow["permissions"]
    assert default == {"contents": "read"}
    for name, job in release_workflow["jobs"].items():
        permissions = job.get("permissions", default)
        if name == "publish":
            assert permissions == {
                "contents": "write", "id-token": "write", "attestations": "write",
            }
        else:
            assert permissions == {"contents": "read"}, name


def test_linux_distribution_job_retries_transient_image_pull_failures():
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
    assert script.index('docker pull "$IMAGE"') < script.index("docker run --pull=never --rm")
    assert 'sleep "$((attempt * 10))"' in script
