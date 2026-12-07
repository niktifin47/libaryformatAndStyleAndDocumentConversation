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
    objective = {
        "number": 23,
        "title": "Objective C",
        "html_url": "https://github.com/owner/repo/issues/23",
    }
    monkeypatch.setattr(
        progress_script,
        "get_recent_merged",
        lambda repository, report_since: [{"number": 12, "title": "Fix parser"}],
    )
    monkeypatch.setattr(
        progress_script,
        "get_task_counts",
        lambda repository, target: (3, 1, 1, 5, 2),
    )
    body = progress_script.build_summary("owner/repo", since, objective)
    assert "- Objective: #23 Objective C" in body
    assert "Task completion: 3/5 (60%)" in body
    assert "Tasks closed as not planned: 1" in body
    assert "Closed tasks with unknown closure reason (not counted as completed): 1" in body
    assert "Unassigned tasks (excluded from objective totals): 2" in body
    assert "#12 Fix parser" in body
    assert "Small changes do not alter milestones" in body
    assert "Roadmap or milestone changes require personal approval" in body


def test_task_counts_distinguish_completion_reasons_and_exclude_non_tasks(monkeypatch):
    objective_23 = "https://github.com/owner/repo/issues/23"
    objective_24 = "https://github.com/owner/repo/issues/24"

    def make_task(
        state,
        references=(),
        state_reason=None,
        labels=None,
        body_content="",
        **extra,
    ):
        body = "\n".join(f"Objective: {reference}" for reference in references)
        if body_content:
            body = f"{body}\n{body_content}" if body else body_content
        issue = {
            "state": state,
            "user": {"login": "human"},
            "body": body or None,
            "labels": labels or [],
        }
        if state_reason is not None:
            issue["state_reason"] = state_reason
        issue.update(extra)
        return issue

    issues = [
        {
            "state": "closed",
            "state_reason": "completed",
            "user": {"login": "github-actions[bot]"},
            "body": (
                "<!-- merge-summary-issue:owner/repo#12 -->\n"
                f"Objective: {objective_23}"
            ),
            "labels": [],
        },
        make_task(
            "open",
            body_content="<!-- merge-summary-issue:owner/repo#12 -->",
        ),
        make_task("open", body_content="Objective: owner/repo#23"),
        make_task("closed", (objective_23,), "completed"),
        make_task("closed", (objective_23,), "not_planned"),
        make_task("closed", (objective_23,), "future_reason"),
        make_task("closed", (objective_23,)),
        make_task("open", (objective_23,), "reopened"),
        make_task("closed", (objective_23, objective_24), "completed"),
        make_task("closed", (objective_24,), "completed"),
        make_task(
            "closed",
            (objective_23,),
            "completed",
            labels=[{"name": "objective"}],
        ),
        make_task(
            "closed",
            (objective_23,),
            "completed",
            pull_request={"url": "https://example.test/pr/1"},
        ),
    ]
    monkeypatch.setattr(progress_script, "api_pages", lambda endpoint: issues)
    assert progress_script.get_task_counts(
        "owner/repo", {"number": 23, "html_url": objective_23}
    ) == (2, 1, 2, 6, 2)
    assert progress_script.get_task_counts(
        "owner/repo", {"number": 24, "html_url": objective_24}
    ) == (2, 0, 0, 2, 2)
