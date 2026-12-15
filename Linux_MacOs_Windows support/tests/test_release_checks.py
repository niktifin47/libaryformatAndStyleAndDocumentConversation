import io
import json
import sys
from pathlib import Path
from runpy import run_path
from urllib.error import HTTPError, URLError

import pytest


@pytest.fixture
def release_checks():
    return run_path(str(Path(__file__).resolve().parents[2] / "scripts" / "check_release_checks.py"))


def check_run(
    name,
    sha,
    *,
    run_id=1,
    status="completed",
    conclusion="success",
    created_at="2026-01-01T00:00:00Z",
):
    return {
        "id": run_id,
        "name": name,
        "head_sha": sha,
        "status": status,
        "conclusion": conclusion,
        "created_at": created_at,
        "app": {"slug": "github-actions"},
    }


def test_release_gate_requires_every_check_on_exact_commit(release_checks):
    sha = "a" * 40
    runs = [
        check_run(name, sha)
        for name in release_checks["REQUIRED_CHECKS"]
    ]
    release_checks["require_successful_checks"](runs, sha)


def test_release_gate_rejects_missing_or_skipped_check(release_checks):
    sha = "a" * 40
    runs = [
        check_run(name, sha)
        for name in release_checks["REQUIRED_CHECKS"]
        if name != "coverage-python"
    ]
    with pytest.raises(ValueError, match="coverage-python.*missing"):
        release_checks["require_successful_checks"](runs, sha)

    runs.append(check_run("coverage-python", sha, conclusion="skipped"))
    with pytest.raises(ValueError, match="coverage-python.*not successful"):
        release_checks["require_successful_checks"](runs, sha)


def test_release_gate_rejects_failed_required_check(release_checks):
    sha = "a" * 40
    runs = [
        check_run(name, sha)
        for name in release_checks["REQUIRED_CHECKS"]
    ]
    python_check = next(run for run in runs if run["name"] == "Analyze (python)")
    python_check["conclusion"] = "failure"
    with pytest.raises(ValueError, match="Analyze \\(python\\).*failure"):
        release_checks["require_successful_checks"](runs, sha)


def test_release_gate_requires_android_codeql_when_android_sources_changed(release_checks):
    sha = "a" * 40
    runs = [
        check_run(name, sha)
        for name in release_checks["REQUIRED_CHECKS"]
    ]
    required = release_checks["required_check_names"](require_android_codeql=True)
    with pytest.raises(ValueError, match="Analyze \\(java-kotlin\\).*missing"):
        release_checks["require_successful_checks"](runs, sha, required)
    runs.append(check_run("Analyze (java-kotlin)", sha))
    release_checks["require_successful_checks"](runs, sha, required)


def test_release_gate_selects_the_highest_check_run_id(release_checks):
    sha = "a" * 40
    runs = [
        check_run(name, sha)
        for name in release_checks["REQUIRED_CHECKS"]
    ]
    runs.append(
        check_run(
            "CI",
            sha,
            run_id=2,
            status="in_progress",
            conclusion=None,
            created_at="2025-01-02T00:00:00Z",
        )
    )
    with pytest.raises(ValueError, match="CI.*in_progress"):
        release_checks["require_successful_checks"](runs, sha)


def test_release_gate_ignores_checks_from_other_commits_or_apps(release_checks):
    sha = "a" * 40
    runs = [
        check_run(name, sha)
        for name in release_checks["REQUIRED_CHECKS"]
    ]
    runs[0] = check_run("CI", "b" * 40)
    with pytest.raises(ValueError, match="CI.*missing"):
        release_checks["require_successful_checks"](runs, sha)

    runs[0] = check_run("CI", sha)
    runs[0]["app"] = {"slug": "other-app"}
    with pytest.raises(ValueError, match="CI.*missing"):
        release_checks["require_successful_checks"](runs, sha)


def test_github_token_requests_reject_redirects(release_checks):
    request = release_checks["Request"](
        "https://api.github.example.test/check-runs",
        headers={"Authorization": "Bearer secret"},
    )
    handler = release_checks["RejectRedirectHandler"]()
    assert handler.redirect_request(
        request,
        object(),
        302,
        "Found",
        {},
        "https://attacker.example.test/collect",
    ) is None


def test_release_gate_validates_api_response_and_fails_closed(release_checks, monkeypatch):
    sha = "a" * 40

    class Response(io.BytesIO):
        status = 200

        def __init__(self, url, payload):
            super().__init__(json.dumps(payload).encode())
            self.url = url

        def geturl(self):
            return self.url

    api_url = "https://api.example.test"
    payload = {
        "total_count": len(release_checks["REQUIRED_CHECKS"]),
        "check_runs": [
            check_run(name, sha)
            for name in release_checks["REQUIRED_CHECKS"]
        ],
    }
    monkeypatch.setitem(
        release_checks["fetch_check_runs"].__globals__,
        "open_without_redirect",
        lambda request, timeout: Response(request.full_url, payload),
    )
    release_checks["check"]("owner/repo", sha, "test-token", api_url)

    payload["total_count"] += 1
    with pytest.raises(ValueError, match="incomplete"):
        release_checks["check"]("owner/repo", sha, "test-token", api_url)

    def forbidden(request, timeout):
        raise HTTPError(request.full_url, 403, "Forbidden", None, None)

    monkeypatch.setitem(
        release_checks["fetch_check_runs"].__globals__,
        "open_without_redirect",
        forbidden,
    )
    with pytest.raises(ValueError, match="HTTP 403"):
        release_checks["check"]("owner/repo", sha, "test-token", api_url)

    def unavailable(request, timeout):
        raise URLError("unavailable")

    monkeypatch.setitem(
        release_checks["fetch_check_runs"].__globals__,
        "open_without_redirect",
        unavailable,
    )
    with pytest.raises(ValueError, match="check lookup failed"):
        release_checks["check"]("owner/repo", sha, "test-token", api_url)


def test_release_check_cli_uses_exact_sha_and_reports_missing_token(
    release_checks, monkeypatch, capsys,
):
    sha = "a" * 40
    api_url = "https://api.example.test"
    endpoint = f"{api_url}/repos/owner/repo/commits/{sha}/check-runs?per_page=100"
    payload = {
        "total_count": len(release_checks["REQUIRED_CHECKS"]),
        "check_runs": [
            check_run(name, sha)
            for name in release_checks["REQUIRED_CHECKS"]
        ],
    }

    class Response(io.BytesIO):
        status = 200

        def __init__(self):
            super().__init__(json.dumps(payload).encode())
            self.url = endpoint

        def geturl(self):
            return self.url

    monkeypatch.setitem(
        release_checks["fetch_check_runs"].__globals__,
        "open_without_redirect",
        lambda request, timeout: Response(),
    )
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("GITHUB_API_URL", api_url)
    monkeypatch.setenv("APPROVED_COMMIT", sha)
    monkeypatch.setattr(sys, "argv", ["check_release_checks.py"])
    assert release_checks["main"]() == 0
    assert "exact approved commit" in capsys.readouterr().out

    monkeypatch.delenv("GITHUB_TOKEN")
    assert release_checks["main"]() == 1
    assert "GitHub token" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("repository", "commit", "token", "message"),
    [
        ("bad", "a" * 40, "token", "owner/repository"),
        ("owner/repo", "main", "token", "full 40-character SHA"),
        ("owner/repo", "a" * 40, "", "GitHub token"),
    ],
)
def test_release_gate_rejects_invalid_inputs(release_checks, repository, commit, token, message):
    with pytest.raises(ValueError, match=message):
        release_checks["check"](repository, commit, token)
