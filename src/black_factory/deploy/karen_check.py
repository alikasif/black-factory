"""Karen on the running new version, after a merge and before it gets traffic."""

import json
import subprocess
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from black_factory.agents.checklist import ChecklistBrief
from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import Judgement, RunningBrief, inspect_running
from black_factory.agents.uat import UatBrief, UatReport, as_result, try_as_user
from black_factory.deploy.app_client import AppClient
from black_factory.deploy.contract import run_contract
from black_factory.gate.karen_job import Models, checklist_for
from black_factory.quality.report import StationResult, as_text
from black_factory.rules.endpoints import listed_endpoints
from black_factory.targets.target import Release
from black_factory.tickets.ticket import Ticket

_MAX_TURNS = 60
_FOR_KAREN = 12_000  # characters of the testers' reports, about 3k tokens


@dataclass(frozen=True)
class Copies:
    """Copies of the new version, each for one tester, so none sees another's notes."""

    karen: Sequence[AppClient]  # one per try
    contract: AppClient
    uat: AppClient


def judge_running(
    main: Path,
    release: Release,
    copies: Copies,
    ticket: Ticket | None,
    models: Models,
    uat_model: str,
    key: str,
) -> Judgement:
    """The testers' results and Karen's judgement of the build.

    The contract tester, the UAT tester and the checklist writer run side by
    side, then Karen reads the testers' reports. Each of Karen's tries gets a
    copy of its own, so notes left by a crashed try are not in the next. The
    documents come from the PR's merge commit: ``main`` may be newer.
    """
    spec, design, plan, openapi = (
        _read(main, release, path)
        for path in ("docs/spec.md", "docs/design.md", "docs/plan.md", "openapi.json")
    )
    goal = ticket.goal if ticket else ""
    plan_item = ticket.plan_item if ticket else ""
    endpoints = listed_endpoints(json.loads(openapi))
    listed = ChecklistBrief(spec, design, plan, goal, plan_item, endpoints)
    used = UatBrief(spec, openapi, goal)
    with ThreadPoolExecutor(max_workers=3) as pool:
        contract = pool.submit(run_contract, copies.contract, openapi)
        uat = pool.submit(_uat, used, copies.uat, uat_model, key)
        written = pool.submit(checklist_for, listed, "running", models.checklist, key)
    testers = (contract.result(), uat.result())
    checklist = written.result()
    if checklist is None:
        return Judgement(None, None, testers)
    brief = RunningBrief(spec, plan, openapi, goal, plan_item)
    told = as_text(testers)[:_FOR_KAREN]
    for copy in copies.karen:
        try:
            report = inspect_running(
                brief, checklist, told, copy.call_app, models.karen, _MAX_TURNS, key
            )
            return Judgement(checklist, report, testers)
        except AgentFailed as error:
            print(f"Karen crashed: {error}")
    return Judgement(checklist, None, testers)


def _uat(brief: UatBrief, copy: AppClient, model: str, key: str) -> StationResult:
    """One try: the testers run once, beside the checklist writer."""
    report: UatReport | None = None
    try:
        report = try_as_user(brief, copy.call_app, model, _MAX_TURNS, key)
    except AgentFailed as error:
        print(f"The UAT tester crashed: {error}")
    return as_result(report)


def _read(main: Path, release: Release, path: str) -> str:
    """A file of the app as it is in the merge commit."""
    done = subprocess.run(
        ["git", "show", f"{release.commit}:apps/{release.app}/{path}"],
        cwd=main,
        check=True,
        capture_output=True,
    )
    return done.stdout.decode("utf-8", errors="replace")
