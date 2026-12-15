"""Tickets as they are kept on GitHub."""

import json

from black_factory.github.gh import gh
from black_factory.tickets.ticket import Issue


def read_issue(repo: str, number: int) -> Issue:
    """Issue ``number`` of ``repo`` (``owner/name``)."""
    issue = json.loads(gh("api", f"repos/{repo}/issues/{number}"))
    return Issue(number, issue["user"]["login"], issue["body"] or "")
