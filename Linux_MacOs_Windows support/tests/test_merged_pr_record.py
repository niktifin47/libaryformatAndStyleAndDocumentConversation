import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "create_merged_pr_record.py"
spec = importlib.util.spec_from_file_location("create_merged_pr_record", SCRIPT)
assert spec is not None and spec.loader is not None
record_script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record_script)

MERGED_AT = "2026-12-04T16:06:46Z"


def check(conclusion="SUCCESS", completed="2026-12-04T16:06:45Z", status="COMPLETED"):
    return {
        "__typename": "CheckRun",
        "status": status,
        "conclusion": conclusion,
        "completedAt": completed,
    }


def event():
    return {
        "repository": {"full_name": "owner/repo"},
        "pull_request": {
            "number": 12,
            "merged": True,
            "merged_at": MERGED_AT,
            "head": {"sha": "a" * 40},
            "title": "Fix <markup>\n## heading",
            "milestone": None,
        },
    }


def test_checks_must_be_green_at_merge():
    valid = [check(), check("SKIPPED"), check("NEUTRAL")]
    assert record_script.checks_green_at_merge(valid, MERGED_AT)
    assert not record_script.checks_green_at_merge([], MERGED_AT)
    assert not record_script.checks_green_at_merge([check("SKIPPED")], MERGED_AT)
    assert not record_script.checks_green_at_merge([check("FAILURE")], MERGED_AT)
    assert not record_script.checks_green_at_merge([check(status="IN_PROGRESS")], MERGED_AT)
    assert not record_script.checks_green_at_merge(
        [check(completed="2026-12-04T16:06:47Z")], MERGED_AT
    )
    status = {"__typename": "StatusContext", "state": "SUCCESS", "createdAt": MERGED_AT}
    assert record_script.checks_green_at_merge([status], MERGED_AT)
    status["state"] = "PENDING"
    assert not record_script.checks_green_at_merge([status], MERGED_AT)


def test_milestone_prefers_pr_and_requires_unambiguous_same_repo_reference():
    first = {"number": 1, "title": "First"}
    second = {"number": 2, "title": "Second"}
    ref = lambda repo, milestone: {"repository": {"nameWithOwner": repo}, "milestone": milestone}
    references = [ref("owner/repo", first), ref("owner/repo", first), ref("other/repo", second)]
    assert record_script.choose_milestone(second, references, "owner/repo") == second
    assert record_script.choose_milestone(None, references, "owner/repo") == first
    references.append(ref("owner/repo", second))
    assert record_script.choose_milestone(None, references, "owner/repo") is None
    assert record_script.choose_milestone(None, [], "owner/repo") is None


def test_graphql_pages_reads_all_pages_and_rejects_missing_pr(monkeypatch):
    results = [
        {"data": {"repository": {"connection": {
            "nodes": [{"number": 1}],
            "pageInfo": {"hasNextPage": True, "endCursor": "next"},
        }}}},
        {"data": {"repository": {"connection": {
            "nodes": [{"number": 2}],
            "pageInfo": {"hasNextPage": False, "endCursor": None},
        }}}},
    ]
    calls = []

    def fake_run(*args, **kwargs):
        calls.append(args)
        return json.dumps(results.pop(0))

    monkeypatch.setattr(record_script, "run", fake_run)
    nodes = record_script.graphql_pages("query", {"owner": "owner"}, ("repository", "connection"))
    assert nodes == [{"number": 1}, {"number": 2}]
    assert "cursor=next" in calls[1]
    monkeypatch.setattr(record_script, "run", lambda *args: '{"data":{"repository":null}}')
    with pytest.raises(RuntimeError, match="no repository"):
        record_script.graphql_pages("query", {}, ("repository", "connection"))


def test_create_record_escapes_title_assigns_and_closes(monkeypatch):
    calls = []

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        if "POST" in args:
            return '{"number":15}'
        return '{"number":15,"state":"closed","html_url":"https://example.test/15"}'

    monkeypatch.setattr(record_script, "run", fake_run)
    result = record_script.create_record("owner/repo", event()["pull_request"], {
        "number": 3, "title": "Milestone"
    })
    assert result["state"] == "closed"
    create_data = calls[0][1]["data"]
    assert create_data["milestone"] == 3
    assert "&lt;markup&gt;" in create_data["body"]
    assert "\n## heading" not in create_data["body"]
    assert "<!-- merge-summary-issue:owner/repo#12 -->" in create_data["body"]
    assert calls[1][1]["data"] == {"state": "closed", "state_reason": "completed"}


def test_find_record_only_reuses_bot_issue_and_rejects_duplicates(monkeypatch):
    marker = record_script.marker_for("owner/repo", 12)
    human = {"user": {"login": "human"}, "body": marker}
    bot = {"user": {"login": "github-actions[bot]"}, "body": marker, "state": "closed"}
    monkeypatch.setattr(record_script, "run", lambda *args: json.dumps([[human, bot]]))
    assert record_script.find_record("owner/repo", marker) == bot
    monkeypatch.setattr(record_script, "run", lambda *args: json.dumps([[bot, bot]]))
    with pytest.raises(RuntimeError, match="Multiple summary issues"):
        record_script.find_record("owner/repo", marker)


def test_process_skips_failed_checks_and_reuses_closed_record(monkeypatch):
    monkeypatch.setenv("PROJECT_TOKEN", "test-token")
    calls = []
    monkeypatch.setattr(record_script, "graphql_pages", lambda *args: [check("FAILURE")])
    monkeypatch.setattr(record_script, "find_record", lambda *args: pytest.fail("unexpected write"))
    record_script.process(event())

    monkeypatch.setattr(record_script, "graphql_pages", lambda *args: [check()])
    monkeypatch.setattr(
        record_script, "find_record",
        lambda *args: {"state": "closed", "html_url": "https://example.test/15"},
    )
    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        return '{"id":"item-id"}'

    monkeypatch.setattr(record_script, "run", fake_run)
    record_script.process(event())
    assert calls[0][0][:3] == ("gh", "project", "item-add")
    assert calls[0][1]["project"] is True
    assert len(calls) == 1


def test_process_creates_closed_record_with_linked_milestone(monkeypatch):
    monkeypatch.setenv("PROJECT_TOKEN", "test-token")
    milestone = {"number": 3, "title": "Milestone"}

    def fake_graphql(query, variables, path):
        if path[-1] == "contexts":
            return [check()]
        return [{"repository": {"nameWithOwner": "owner/repo"}, "milestone": milestone}]

    calls = []

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        if args[:3] == ("gh", "project", "view"):
            return '{"id":"project-id"}'
        if args[:3] == ("gh", "project", "field-list"):
            return json.dumps({"fields": [{"name": "Status", "id": "field-id",
                                            "options": [{"name": "Completed", "id": "option-id"}]}]})
        if "POST" in args:
            return '{"number":15}'
        if "PATCH" in args:
            return '{"number":15,"state":"closed","html_url":"https://example.test/15"}'
        if args[:3] == ("gh", "project", "item-add"):
            return '{"id":"item-id"}'
        return ""

    monkeypatch.setattr(record_script, "graphql_pages", fake_graphql)
    monkeypatch.setattr(record_script, "find_record", lambda *args: None)
    monkeypatch.setattr(record_script, "run", fake_run)
    record_script.process(event())
    assert calls[2][1]["data"]["milestone"] == 3
    assert calls[3][1]["data"]["state"] == "closed"
    project_calls = [args for args, _ in calls if args[:2] == ("gh", "project")]
    assert project_calls[0][2:4] == ("view", "2")
    assert project_calls[1][2:4] == ("field-list", "2")
    assert project_calls[2][2:4] == ("item-add", "2")
    assert project_calls[3][2:5] == ("item-edit", "--project-id", "project-id")
    assert "--id" in project_calls[3]
    assert not any(args[:3] == ("gh", "project", "edit") for args, _ in calls)
    assert not any("visibility" in args for args, _ in calls)


def test_process_surfaces_project_permission_failure(monkeypatch):
    monkeypatch.setenv("PROJECT_TOKEN", "test-token")
    monkeypatch.setattr(record_script, "graphql_pages", lambda *args: [check()])
    monkeypatch.setattr(
        record_script, "find_record",
        lambda *args: {"state": "closed", "html_url": "https://example.test/15"},
    )
    commands = []

    def deny_project_access(command, **kwargs):
        commands.append((tuple(command), kwargs))
        raise subprocess.CalledProcessError(
            1, command, stderr="Resource not accessible by integration"
        )

    monkeypatch.setattr(record_script.subprocess, "run", deny_project_access)
    with pytest.raises(subprocess.CalledProcessError) as error:
        record_script.process(event())

    assert "Resource not accessible" in error.value.stderr
    assert commands[0][0][:4] == ("gh", "project", "item-add", "2")
    assert commands[0][1]["check"] is True
    assert commands[0][1]["env"]["GH_TOKEN"] == "test-token"


def test_process_stops_for_open_existing_record_and_missing_token(monkeypatch):
    monkeypatch.setenv("PROJECT_TOKEN", "test-token")
    monkeypatch.setattr(record_script, "graphql_pages", lambda *args: [check()])
    monkeypatch.setattr(record_script, "find_record", lambda *args: {"state": "open"})
    with pytest.raises(RuntimeError, match="Existing merge record is open"):
        record_script.process(event())
    monkeypatch.delenv("PROJECT_TOKEN")
    with pytest.raises(RuntimeError, match="PROJECT_TOKEN"):
        record_script.process(event())
