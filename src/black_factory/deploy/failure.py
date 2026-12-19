"""The issue the owner gets when a release stops."""

import json
from collections.abc import Sequence

from black_factory.github.gh import gh

_LABEL = "ready-for-human"


def open_issue(repo: str, pull: int, failed: Sequence[str], run_url: str) -> None:
    """Tell the owner which steps of PR ``pull``'s release failed.

    A re-run that stops again adds to the same open issue instead of a new one.
    """
    title = f"Release of PR #{pull} stopped"
    body = (
        f"The release of PR #{pull} stopped. Failed: {', '.join(failed)}.\n\n"
        f"Run: {run_url}\n\n"
        "prod keeps the version it had, unless the run says that switching back "
        f"failed. If Karen said no, her report is on PR #{pull}; a no stands, so "
        "fix the app or its documents in a new PR. Anything else: fix the cause, "
        "then use Re-run failed jobs."
    )
    found = gh(
        *("issue", "list", "--repo", repo, "--state", "open"),
        *("--search", f'in:title "{title}"', "--json", "number,title"),
    )
    same = [item for item in json.loads(found) if item["title"] == title]
    if same:
        gh("issue", "comment", str(same[0]["number"]), "--repo", repo, "--body", body)
        return
    gh(
        *("issue", "create", "--repo", repo, "--title", title),
        *("--body", body, "--label", _LABEL),
    )
