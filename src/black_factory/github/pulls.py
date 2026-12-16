"""Pull requests on GitHub."""

import json

from black_factory.github.gh import gh


def comment(repo: str, number: int, text: str) -> None:
    """Write ``text`` under PR ``number`` of ``repo`` (``owner/name``)."""
    gh("pr", "comment", str(number), "--repo", repo, "--body", text)


def open_or_update(repo: str, branch: str, ticket_number: int) -> int:
    """The PR for ``branch``, set to merge by itself once GitHub allows it."""
    listed = gh("pr", "list", "--repo", repo, "--head", branch, "--json", "number")
    found = json.loads(listed)
    number = found[0]["number"] if found else _open(repo, branch, ticket_number)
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
