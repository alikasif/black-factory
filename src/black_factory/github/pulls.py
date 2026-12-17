"""Pull requests on GitHub."""

import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

from black_factory.github.gh import gh

# Only workflows can write as this user, and only main's workflows run. Anyone may
# comment on a public PR, so nothing else may ever reach the coder.
_KARENS_LOGIN = "github-actions[bot]"
_KARENS_NO = re.compile(
    r"## Karen: no\n\nCommit (?P<commit>\w+)\. [^\n]*\n\n"
    r"```text\n(?P<findings>.*)\n```\n?",
    re.DOTALL,
)


def read_karen_report(repo: str, number: int, commit: str) -> str | None:
    """What Karen had against ``commit``; None if she did not say no to it."""
    path = f"repos/{repo}/issues/{number}/comments?per_page=100"
    return find_karen_report(json.loads(gh("api", "--paginate", path)), commit)


def find_karen_report(comments: Iterable[Mapping[str, Any]], commit: str) -> str | None:
    """Karen's findings about ``commit`` among a PR's ``comments``."""
    for item in comments:
        report = _KARENS_NO.fullmatch(item["body"].replace("\r\n", "\n"))
        if (
            item["user"]["login"] == _KARENS_LOGIN
            and report is not None
            and report["commit"] == commit
        ):
            return report["findings"]
    return None


def comment(repo: str, number: int, text: str) -> None:
    """Write ``text`` under PR ``number`` of ``repo`` (``owner/name``)."""
    gh("pr", "comment", str(number), "--repo", repo, "--body", text)


def find_open(repo: str, branch: str) -> int | None:
    """The open PR for ``branch``, if there is one."""
    listed = gh("pr", "list", "--repo", repo, "--head", branch, "--json", "number")
    found = json.loads(listed)
    return found[0]["number"] if found else None


def open_or_update(repo: str, branch: str, ticket_number: int) -> int:
    """The PR for ``branch``, set to merge by itself once GitHub allows it."""
    number = find_open(repo, branch) or _open(repo, branch, ticket_number)
    gh("pr", "merge", str(number), "--repo", repo, "--auto", "--merge")
    return number


def stop_auto_merge(repo: str, number: int) -> None:
    """Leave the PR open, but do not merge it."""
    gh("pr", "merge", str(number), "--repo", repo, "--disable-auto")


def _open(repo: str, branch: str, ticket_number: int) -> int:
    url = gh(
        *("pr", "create", "--repo", repo, "--base", "main", "--head", branch),
        *("--title", f"Ticket #{ticket_number}", "--label", "factory"),
        *("--body", f"Closes #{ticket_number}\n\nMade by black-factory."),
    )
    return int(url.strip().rsplit("/", 1)[1])
