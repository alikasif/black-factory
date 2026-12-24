"""The UAT tester: uses a running app the way a person would, through HTTP alone."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from black_factory.agents.goose import AgentFailed, AgentRun, run_agent
from black_factory.quality.report import StationResult
from black_factory.sandbox.tool_server import Tool

_RECIPE = Path(__file__).parent / "recipes" / "uat.yaml"
_TIMEOUT_S = 600  # runs beside the contract tester, before Karen's two tries


@dataclass(frozen=True)
class UatBrief:
    """All the UAT tester is told; it sees no code."""

    spec: str
    openapi: str
    goal: str  # empty when no ticket asked for the change


@dataclass(frozen=True)
class UatFlow:
    """One thing a person would do with the app, and how it went."""

    name: str
    result: Literal["works", "broken"]
    evidence: str


@dataclass(frozen=True)
class UatReport:
    flows: tuple[UatFlow, ...]
    surprises: tuple[str, ...]  # what a person would not expect, reported only


_REPORT = TypeAdapter(UatReport)


def try_as_user(
    brief: UatBrief, call_app: Tool, model: str, max_turns: int, key: str
) -> UatReport:
    """Let the UAT tester use the app; no flows or a malformed answer is AgentFailed."""
    run = AgentRun(
        recipe=_RECIPE,
        tools=(call_app,),
        inputs={
            "Spec": brief.spec,
            "openapi.json": brief.openapi,
            "Ticket": brief.goal or "none: this build was not made for a ticket",
        },
        model=model,
        max_turns=max_turns,
        timeout_s=_TIMEOUT_S,
    )
    try:
        report = _REPORT.validate_python(run_agent(run, key))
    except ValidationError as error:
        raise AgentFailed(f"the UAT tester's answer is malformed: {error}") from error
    if not report.flows:
        raise AgentFailed("the UAT tester tried no flow")
    return report


def as_result(report: UatReport | None) -> StationResult:
    """A blocking result: broken flows told in full, working ones in one line each.

    None: the UAT tester crashed.
    """
    if report is None:
        return StationResult("uat", False, True, "the UAT tester crashed")
    broken = [flow for flow in report.flows if flow.result == "broken"]
    lines = [f"broken: {flow.name}\n    {flow.evidence}" for flow in broken]
    lines += [f"works: {flow.name}" for flow in report.flows if flow.result == "works"]
    lines += [f"surprise: {surprise}" for surprise in report.surprises]
    return StationResult("uat", not broken, True, "\n".join(lines))
