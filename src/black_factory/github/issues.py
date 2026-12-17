"""Tickets as they are kept on GitHub. An issue's label says where it stands."""

import json
from typing import Any

from black_factory.github.gh import gh
from black_factory.tickets.ticket import Issue

READY = "ready-for-agent"
WORKING = "factory-working"
NEEDS_INFO = "needs-info"
NEEDS_HUMAN = "ready-for-human"
STATES = (READY, WORKING, NEEDS_INFO, NEEDS_HUMAN)


def read_issue(repo: str, number: int) -> Issue:
    """Issue ``number`` of ``repo`` (``owner/name``)."""
    return _issue(json.loads(gh("api", f"repos/{repo}/issues/{number}")))


def next_ready(repo: str) -> Issue | None:
    """The oldest open issue that is ready to be worked on."""
    query = f"labels={READY}&state=open&sort=created&direction=asc"
    found = json.loads(gh("api", _path(repo, query)))
    return _issue(found[0]) if found else None


def find_working(repo: str) -> list[Issue]:
    """Open issues that a factory was working on when it last stopped."""
    query = f"labels={WORKING}&state=open"
    return [_issue(item) for item in json.loads(gh("api", _path(repo, query)))]


def set_label(repo: str, number: int, label: str | None) -> None:
    """Make ``label`` the only one of the factory's labels on the issue."""
    issue = json.loads(gh("api", f"repos/{repo}/issues/{number}"))
    has = {item["name"] for item in issue["labels"]}
    changes = [f"--remove-label={old}" for old in STATES if old in has - {label}]
    if label is not None:
        changes.append(f"--add-label={label}")
    gh("issue", "edit", str(number), "--repo", repo, *changes)


def comment(repo: str, number: int, text: str) -> None:
    """Write ``text`` under the issue."""
    gh("issue", "comment", str(number), "--repo", repo, "--body", text)


def _path(repo: str, query: str) -> str:
    return f"repos/{repo}/issues?{query}"


def _issue(item: dict[str, Any]) -> Issue:
    return Issue(item["number"], item["user"]["login"], item["body"] or "")
