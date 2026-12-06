"""Create a closed project issue for a PR whose checks were green at merge."""

import html
import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

PROJECT_OWNER = "niktifin47"
PROJECT_NUMBER = "2"
MARKER_PREFIX = "<!-- merge-summary-issue:"
BOT = "github-actions[bot]"

CHECKS_QUERY = """
query($owner: String!, $name: String!, $sha: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    object(expression: $sha) {
      ... on Commit {
        statusCheckRollup {
          contexts(first: 100, after: $cursor) {
            nodes {
              __typename
              ... on CheckRun { status conclusion completedAt }
              ... on StatusContext { state createdAt }
            }
            pageInfo { hasNextPage endCursor }
          }
        }
      }
    }
  }
}
"""

ISSUES_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      closingIssuesReferences(first: 100, after: $cursor) {
        nodes { repository { nameWithOwner } milestone { number title } }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""

PROJECT_ITEMS_QUERY = """
query($owner: String!, $number: Int!, $cursor: String) {
  user(login: $owner) {
    projectV2(number: $number) {
      items(first: 100, after: $cursor) {
        nodes {
          id
          content {
            ... on Issue { url }
            ... on PullRequest { url }
          }
        }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""


def run(*command: str, data: dict | None = None, project: bool = False) -> str:
    env = os.environ.copy()
    if project:
        env["GH_TOKEN"] = env["PROJECT_TOKEN"]
    result = subprocess.run(
        command,
        check=True,
        input=json.dumps(data) if data is not None else None,
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    return result.stdout.strip()


def graphql_pages(
    query: str,
    variables: dict,
    path: tuple[str, ...],
    project: bool = False,
) -> list[dict]:
    cursor = None
    nodes = []
    while True:
        args = ["gh", "api", "graphql", "-f", f"query={query}"]
        for key, value in variables.items():
            flag = "-F" if isinstance(value, int) else "-f"
            args.extend((flag, f"{key}={value}"))
        if cursor is not None:
            args.extend(("-f", f"cursor={cursor}"))
        result = json.loads(run(*args, project=True) if project else run(*args))
        value = result["data"]
        for key in path:
            value = value[key]
            if value is None:
                if key == "statusCheckRollup":
                    return nodes
                raise RuntimeError(f"GitHub returned no {key} for the requested operation")
        nodes.extend(value["nodes"])
        if not value["pageInfo"]["hasNextPage"]:
            return nodes
        next_cursor = value["pageInfo"]["endCursor"]
        if not next_cursor or next_cursor == cursor:
            raise RuntimeError("GraphQL pagination did not advance")
        cursor = next_cursor


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def checks_green_at_merge(checks: list[dict], merged_at: str) -> bool:
    if not checks:
        return False
    merge_time = parse_time(merged_at)
    successful = False
    for check in checks:
        if check["__typename"] == "CheckRun":
            if (
                check["status"] != "COMPLETED"
                or check["conclusion"] not in {"SUCCESS", "NEUTRAL", "SKIPPED"}
                or not check["completedAt"]
                or parse_time(check["completedAt"]) > merge_time
            ):
                return False
            successful |= check["conclusion"] == "SUCCESS"
        elif check["__typename"] == "StatusContext":
            if (
                check["state"] != "SUCCESS"
                or not check["createdAt"]
                or parse_time(check["createdAt"]) > merge_time
            ):
                return False
            successful = True
        else:
            raise ValueError(f"Unknown check context type: {check['__typename']}")
    return successful


def choose_milestone(pr_milestone: dict | None, references: list[dict], repository: str):
    if pr_milestone is not None:
        return pr_milestone
    milestones = {
        item["milestone"]["number"]: item["milestone"]
        for item in references
        if item["repository"]["nameWithOwner"].lower() == repository.lower()
        and item["milestone"] is not None
    }
    return next(iter(milestones.values())) if len(milestones) == 1 else None


def safe_text(value: str) -> str:
    text = html.escape(" ".join(value.split())[:200], quote=False)
    return re.sub(r"([\\`*_{}\[\]()#+.!|~>-])", r"\\\1", text)


def marker_for(repository: str, number: int) -> str:
    return f"{MARKER_PREFIX}{repository}#{number} -->"


def find_record(repository: str, marker: str) -> dict | None:
    pages = json.loads(
        run("gh", "api", "--paginate", "--slurp", f"repos/{repository}/issues?state=all&per_page=100")
    )
    matches = [
        issue
        for page in pages
        for issue in page
        if not issue.get("pull_request")
        and issue["user"]["login"] == BOT
        and marker in (issue.get("body") or "")
    ]
    if len(matches) > 1:
        raise RuntimeError("Multiple summary issues have the same marker; inspect them before retrying")
    return matches[0] if matches else None


def find_project_item(issue_url: str) -> dict | None:
    items = graphql_pages(
        PROJECT_ITEMS_QUERY,
        {"owner": PROJECT_OWNER, "number": int(PROJECT_NUMBER)},
        ("user", "projectV2", "items"),
        project=True,
    )
    matches = [
        item
        for item in items
        if isinstance(item.get("content"), dict)
        and item["content"].get("url") == issue_url
    ]
    if len(matches) > 1:
        raise RuntimeError("Multiple project items reference the same merge record; inspect the project")
    return matches[0] if matches else None


def create_record(repository: str, pr: dict, milestone: dict | None) -> dict:
    number = pr["number"]
    title = " ".join(pr["title"].split())[:180]
    milestone_text = safe_text(milestone["title"]) if milestone else "Unassigned"
    body = (
        f"{marker_for(repository, number)}\n"
        f"### Merged pull request\n\n"
        f"- PR: [#{number}](https://github.com/{repository}/pull/{number}) - {safe_text(title)}\n"
        f"- Checks: green at merge (completed checks; skipped/neutral permitted).\n"
        f"- Milestone: {milestone_text}.\n"
        "- API impact and validation beyond the reported checks were not independently assessed.\n"
    )
    data = {"title": f"Merge record #{number}: {title}", "body": body}
    if milestone:
        data["milestone"] = milestone["number"]
    issue = json.loads(run("gh", "api", "--method", "POST", f"repos/{repository}/issues", "--input", "-", data=data))
    return json.loads(
        run(
            "gh", "api", "--method", "PATCH", f"repos/{repository}/issues/{issue['number']}",
            "--input", "-", data={"state": "closed", "state_reason": "completed"},
        )
    )


def completed_project_config() -> tuple[str, str, str]:
    project = json.loads(
        run("gh", "project", "view", PROJECT_NUMBER, "--owner", PROJECT_OWNER, "--format", "json",
            project=True)
    )
    fields = json.loads(
        run("gh", "project", "field-list", PROJECT_NUMBER, "--owner", PROJECT_OWNER,
            "--limit", "100", "--format", "json", project=True)
    )["fields"]
    status_fields = [field for field in fields if field["name"] == "Status"]
    if len(status_fields) != 1:
        raise RuntimeError("The project must have exactly one Status field")
    field = status_fields[0]
    options = [option for option in field.get("options", []) if option["name"] == "Completed"]
    if len(options) != 1:
        raise RuntimeError("The project Status field must have a Completed option")
    return project["id"], field["id"], options[0]["id"]


def process(event: dict) -> None:
    repository = event["repository"]["full_name"]
    pr = event["pull_request"]
    number = pr["number"]
    if (
        pr["merged"] is not True
        or not isinstance(number, int)
        or isinstance(number, bool)
        or number < 1
        or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
        or not re.fullmatch(r"[0-9a-f]{40}", pr["head"]["sha"])
    ):
        raise ValueError("Expected a merged pull request with a valid repository, number and head SHA")
    if not os.environ.get("PROJECT_TOKEN"):
        raise RuntimeError("PROJECT_TOKEN is required to add the record to the project")
    owner, name = repository.split("/")
    variables = {"owner": owner, "name": name}
    checks = graphql_pages(
        CHECKS_QUERY,
        {**variables, "sha": pr["head"]["sha"]},
        ("repository", "object", "statusCheckRollup", "contexts"),
    )
    if not checks_green_at_merge(checks, pr["merged_at"]):
        print("::warning::No merge record created: checks were missing, pending or not green at merge.")
        return
    record = find_record(repository, marker_for(repository, number))
    record_reused = record is not None
    project_config = None
    if record is None:
        project_config = completed_project_config()
        references = graphql_pages(
            ISSUES_QUERY,
            {**variables, "number": number},
            ("repository", "pullRequest", "closingIssuesReferences"),
        )
        milestone = choose_milestone(pr["milestone"], references, repository)
        record = create_record(repository, pr, milestone)
    if record["state"] != "closed":
        raise RuntimeError("Existing merge record is open; inspect it before closing or retrying")
    item = find_project_item(record["html_url"])
    if item is None:
        item = json.loads(run(
            "gh", "project", "item-add", PROJECT_NUMBER, "--owner", PROJECT_OWNER,
            "--url", record["html_url"], "--format", "json", project=True,
        ))
    if project_config is not None:
        project_id, field_id, option_id = project_config
        run(
            "gh", "project", "item-edit", "--project-id", project_id, "--id", item["id"],
            "--field-id", field_id, "--single-select-option-id", option_id, project=True,
        )
    elif record_reused:
        print("::warning::Existing record reused; verify its project status after any failed run.")
    print(f"Closed merge record project item is present: {record['html_url']}")


def main() -> None:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    process(event)


if __name__ == "__main__":
    main()
