"""Karen on the running new version, after a merge and before it gets traffic."""

import subprocess
from collections.abc import Sequence
from pathlib import Path

from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import KarenReport, RunningBrief, inspect_running
from black_factory.deploy.app_client import AppClient
from black_factory.targets.target import Release
from black_factory.tickets.ticket import Ticket

_MAX_TURNS = 60


def judge_running(
    main: Path,
    release: Release,
    copies: Sequence[AppClient],
    ticket: Ticket | None,
    model: str,
    key: str,
) -> KarenReport | None:
    """Karen's report on the build, or None if she crashed on every try.

    Each try gets a copy of its own, so notes left by a crashed try are not in the
    next. The documents come from the PR's merge commit: ``main`` may be newer.
    """
    brief = RunningBrief(
        spec=_read(main, release, "docs/spec.md"),
        plan=_read(main, release, "docs/plan.md"),
        openapi=_read(main, release, "openapi.json"),
        goal=ticket.goal if ticket else "",
        plan_item=ticket.plan_item if ticket else "",
    )
    for copy in copies:
        try:
            return inspect_running(brief, copy.call_app, model, _MAX_TURNS, key)
        except AgentFailed as error:
            print(f"Karen crashed: {error}")
    return None


def _read(main: Path, release: Release, path: str) -> str:
    """A file of the app as it is in the merge commit."""
    done = subprocess.run(
        ["git", "show", f"{release.commit}:apps/{release.app}/{path}"],
        cwd=main,
        check=True,
        capture_output=True,
    )
    return done.stdout.decode("utf-8", errors="replace")
