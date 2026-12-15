"""Require successful CI, Android, and CodeQL checks for one exact commit."""

import argparse
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

COMMIT = re.compile(r"[0-9a-f]{40}")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
REQUIRED_CHECKS = (
    "CI",
    "coverage-python",
    "quality",
    "Analyze (python)",
    "Analyze (javascript-typescript)",
)
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class RejectRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def open_without_redirect(request: Request, *, timeout: int):
    return build_opener(RejectRedirectHandler).open(request, timeout=timeout)


def required_check_names(*, require_android_codeql: bool = False) -> tuple[str, ...]:
    if require_android_codeql:
        return (*REQUIRED_CHECKS, "Analyze (java-kotlin)")
    return REQUIRED_CHECKS


def fetch_check_runs(repository: str, commit: str, token: str, api_url: str) -> list[dict[str, object]]:
    url = f"{api_url.rstrip('/')}/repos/{repository}/commits/{commit}/check-runs?per_page=100"
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with open_without_redirect(request, timeout=20) as response:
            if response.status != 200 or response.geturl() != url:
                raise ValueError("GitHub returned an unexpected check-runs response")
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as error:
        raise ValueError(f"GitHub check lookup failed: HTTP {error.code}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError(f"GitHub check lookup failed: {error}") from error
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("GitHub check-runs response exceeds the size limit")
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("GitHub returned invalid check-runs JSON") from error
    if not isinstance(payload, dict):
        raise TypeError("GitHub returned invalid check-runs data")
    runs = payload.get("check_runs")
    total = payload.get("total_count")
    if (
        not isinstance(runs, list)
        or type(total) is not int
        or total != len(runs)
    ):
        raise ValueError("GitHub returned an incomplete or invalid check-runs list")
    return [run for run in runs if isinstance(run, dict)]


def require_successful_checks(
    runs: list[dict[str, object]], commit: str, required_checks: tuple[str, ...] = REQUIRED_CHECKS
) -> None:
    for name in required_checks:
        matches = [
            run for run in runs
            if run.get("name") == name
            and run.get("head_sha") == commit
            and isinstance(run.get("app"), dict)
            and run["app"].get("slug") == "github-actions"
        ]
        if not matches:
            raise ValueError(f"Required check {name!r} is missing for the approved commit")
        run_ids = [run.get("id") for run in matches]
        if any(type(run_id) is not int or run_id <= 0 for run_id in run_ids):
            raise ValueError(f"Required check {name!r} has an invalid check-run ID")
        latest = max(matches, key=lambda run: run["id"])
        if latest.get("status") != "completed" or latest.get("conclusion") != "success":
            state = latest.get("conclusion") or latest.get("status") or "unknown"
            raise ValueError(f"Required check {name!r} is not successful for the approved commit: {state}")


def check(
    repository: str,
    commit: str,
    token: str,
    api_url: str = "https://api.github.com",
    *,
    require_android_codeql: bool = False,
) -> None:
    if not isinstance(repository, str) or REPOSITORY.fullmatch(repository) is None:
        raise ValueError("A valid owner/repository is required")
    if not isinstance(commit, str) or COMMIT.fullmatch(commit) is None:
        raise ValueError("The approved commit must be a full 40-character SHA")
    if not isinstance(token, str) or not token.strip():
        raise ValueError("A GitHub token with checks:read permission is required")
    runs = fetch_check_runs(repository, commit, token, api_url)
    require_successful_checks(
        runs,
        commit,
        required_check_names(require_android_codeql=require_android_codeql),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-android-codeql", action="store_true")
    args = parser.parse_args()
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    commit = os.environ.get("APPROVED_COMMIT", "")
    api_url = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    try:
        check(
            repository,
            commit,
            token,
            api_url,
            require_android_codeql=args.require_android_codeql,
        )
    except (OSError, TypeError, ValueError) as error:
        print(f"Release check gate failed:\n{error}", file=sys.stderr)
        return 1
    print("All required checks succeeded for the exact approved commit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
