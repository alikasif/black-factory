"""Karen on the running new version, after a merge and before it gets traffic."""

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

from black_factory.agents.checklist import ChecklistBrief
from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import Judgement, RunningBrief, inspect_running
from black_factory.deploy.app_client import AppClient
from black_factory.gate.karen_job import Models, checklist_for
from black_factory.rules.endpoints import listed_endpoints
from black_factory.targets.target import Release
from black_factory.tickets.ticket import Ticket

_MAX_TURNS = 60


def judge_running(
    main: Path,
    release: Release,
    copies: Sequence[AppClient],
    ticket: Ticket | None,
    models: Models,
    key: str,
) -> Judgement:
    """Karen's judgement of the build.

    Each try gets a copy of its own, so notes left by a crashed try are not in the
    next. The documents come from the PR's merge commit: ``main`` may be newer.
    """
    spec, design, plan, openapi = (
        _read(main, release, path)
        for path in ("docs/spec.md", "docs/design.md", "docs/plan.md", "openapi.json")
    )
    goal = ticket.goal if ticket else ""
    plan_item = ticket.plan_item if ticket else ""
    endpoints = listed_endpoints(json.loads(openapi))
    listed = ChecklistBrief(spec, design, plan, goal, plan_item, endpoints)
    checklist = checklist_for(listed, "running", models.checklist, key)
    if checklist is None:
        return Judgement(None, None, ())
    brief = RunningBrief(spec, plan, openapi, goal, plan_item)
    for copy in copies:
        try:
            report = inspect_running(
                brief, checklist, "", copy.call_app, models.karen, _MAX_TURNS, key
            )
            return Judgement(checklist, report, ())
        except AgentFailed as error:
            print(f"Karen crashed: {error}")
    return Judgement(checklist, None, ())


def _read(main: Path, release: Release, path: str) -> str:
    """A file of the app as it is in the merge commit."""
    done = subprocess.run(
        ["git", "show", f"{release.commit}:apps/{release.app}/{path}"],
        cwd=main,
        check=True,
        capture_output=True,
    )
    return done.stdout.decode("utf-8", errors="replace")
