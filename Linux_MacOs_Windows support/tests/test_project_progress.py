import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "scripts" / "check_project_progress.py"
spec = importlib.util.spec_from_file_location("check_project_progress", SCRIPT)
assert spec is not None and spec.loader is not None
progress_script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(progress_script)


def test_build_summary_has_progress_without_milestone_changes(monkeypatch):
    since = datetime.now(timezone.utc) - timedelta(days=7)
    monkeypatch.setattr(
        progress_script,
        "get_recent_merged",
        lambda repository, report_since: [{"number": 12, "title": "Fix parser"}],
    )
    monkeypatch.setattr(
        progress_script,
        "get_task_counts",
        lambda repository: (3, 1, 1, 5),
    )
    monkeypatch.setattr(
        progress_script,
        "get_open_objectives",
        lambda repository: [{"number": 23}],
    )
    body = progress_script.build_summary("owner/repo", since)
    assert "Task completion: 3/5 (60%)" in body
    assert "Tasks closed as not planned: 1" in body
    assert "Closed tasks with unknown closure reason (not counted as completed): 1" in body
    assert "#12 Fix parser" in body
    assert "Small changes do not alter milestones" in body
    assert "Roadmap or milestone changes require personal approval" in body


def test_task_counts_distinguish_completion_reasons_and_exclude_non_tasks(monkeypatch):
    issues = [
        {"state": "closed", "state_reason": "completed", "user": {"login": "github-actions[bot]"},
         "body": "<!-- merge-summary-issue:owner/repo#12 -->", "labels": []},
        {"state": "open", "user": {"login": "human"},
         "body": "<!-- merge-summary-issue:owner/repo#12 -->", "labels": []},
        {"state": "closed", "state_reason": "completed", "user": {"login": "human"},
         "body": None, "labels": []},
        {"state": "closed", "state_reason": "not_planned", "user": {"login": "human"},
         "body": None, "labels": []},
        {"state": "closed", "state_reason": "future_reason", "user": {"login": "human"},
         "body": None, "labels": []},
        {"state": "closed", "user": {"login": "human"}, "body": None, "labels": []},
        {"state": "open", "state_reason": "reopened", "user": {"login": "human"},
         "body": None, "labels": []},
        {"state": "closed", "state_reason": "completed", "user": {"login": "human"},
         "body": None, "labels": [{"name": "objective"}]},
        {"state": "closed", "state_reason": "completed", "user": {"login": "human"},
         "body": None, "labels": [], "pull_request": {"url": "https://example.test/pr/1"}},
    ]
    monkeypatch.setattr(progress_script, "api_pages", lambda endpoint: issues)
    assert progress_script.get_task_counts("owner/repo") == (1, 1, 2, 6)
