"""Follows an open PR until GitHub has merged or blocked it."""

import time
from dataclasses import dataclass

from black_factory.github import pulls, runs
from black_factory.repo.clone import Clone

POLL_S = 30


@dataclass(frozen=True)
class Ending:
    """How it ended. ``karens_findings`` is set if it was Karen who said no."""

    merged: bool
    why: str = ""
    karens_findings: str | None = None


def follow_until_closed(repo: str, clone: Clone, branch: str, pull: int) -> Ending:
    """Wait for ``pull``; a risky one waits for the owner, for as long as it takes.

    GitHub merges only what is up to date, so whenever main moves it is merged
    into the branch. Every check, Karen and any click then start again.
    """
    commit = clone.newest_commit()
    while True:
        # Looked at first: once the PR is merged, main is ahead because of it.
        behind = clone.is_behind_main()
        progress = runs.read_progress(repo, pull, commit)
        if progress == runs.Progress.MERGED:
            return Ending(merged=True)
        if progress == runs.Progress.BLOCKED:
            findings = pulls.read_karen_report(repo, pull, commit)
            why = findings or "a check failed, or the PR was closed; see there"
            return Ending(False, why, findings)
        if behind:
            print("main has moved; updating the branch")
            if not clone.merge_main():
                return Ending(False, "main has changed the same lines")
            clone.push_branch(branch)
            commit = clone.newest_commit()
        time.sleep(POLL_S)
