"""Where a PR stands: what GitHub and the workflows say about it."""

import json
from collections.abc import Iterable, Mapping
from enum import Enum

from black_factory.github.gh import gh


class Progress(Enum):
    """Where a PR stands."""

    WAITING = "waiting"
    MERGED = "merged"
    BLOCKED = "blocked"


def read_progress(repo: str, pull: int, commit: str) -> Progress:
    """Whether ``pull`` is merged, or a workflow said no to ``commit``."""
    return judge_progress(_read_state(repo, pull), _read_runs(repo, commit))


def judge_progress(state: str, runs: Iterable[Mapping[str, str]]) -> Progress:
    """What the PR's ``state`` and its workflow ``runs`` mean together."""
    if state == "MERGED":
        return Progress.MERGED
    said_no = any(
        run["status"] == "completed" and run["conclusion"] != "success" for run in runs
    )
    return Progress.BLOCKED if state == "CLOSED" or said_no else Progress.WAITING


def _read_state(repo: str, pull: int) -> str:
    return json.loads(gh("pr", "view", str(pull), "--repo", repo, "--json", "state"))[
        "state"
    ]


def _read_runs(repo: str, commit: str) -> list[dict[str, str]]:
    fields = "status,conclusion"
    return json.loads(
        gh("run", "list", "--repo", repo, "--commit", commit, "--json", fields)
    )
