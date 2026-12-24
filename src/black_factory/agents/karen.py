"""Karen: believes nothing, and proves a frozen checklist item by item."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from black_factory.agents.checklist import Checklist, as_text
from black_factory.agents.goose import AgentFailed, AgentRun, run_agent
from black_factory.quality.report import StationResult, stops
from black_factory.sandbox.container import Sandbox
from black_factory.sandbox.tool_server import Tool, ToolBox

_RECIPE = Path(__file__).parent / "recipes" / "karen.yaml"
_RUNNING_RECIPE = Path(__file__).parent / "recipes" / "karen_running.yaml"
_TIMEOUT_S = 1800
_RUNNING_TIMEOUT_S = 1200  # two tries fit in the one-hour login of her tool
_HER_OWN = re.compile(r"K\d+")  # items she adds: K1, K2 and so on


@dataclass(frozen=True)
class KarenBrief:
    """All Karen is told. Nothing in it comes from the coder except the diff."""

    spec: str
    design: str
    plan: str
    goal: str
    plan_item: str
    diff: str


@dataclass(frozen=True)
class RunningBrief:
    """All Karen is told about a running app; she sees no code."""

    spec: str
    plan: str
    openapi: str
    goal: str  # empty when no ticket asked for the change
    plan_item: str


@dataclass(frozen=True)
class KarenItem:
    """One requirement and what Karen found out about it.

    ``id`` is the checklist's, or K1, K2 for what she adds herself.
    """

    id: str
    source: Literal["spec", "design", "plan", "ticket"]
    requirement: str
    status: Literal["proven", "not_proven", "contradicted"]
    evidence: str


@dataclass(frozen=True)
class KarenReport:
    """Karen's findings. They are not a decision; ``decide`` makes that."""

    items: tuple[KarenItem, ...]
    unrequested: tuple[str, ...]


@dataclass(frozen=True)
class Judgement:
    """All a go or a no is decided from. None: that agent crashed on every try."""

    checklist: Checklist | None
    report: KarenReport | None
    testers: tuple[StationResult, ...]


_REPORT = TypeAdapter(KarenReport)


def inspect(
    brief: KarenBrief,
    checklist: Checklist,
    testers: str,
    sandbox: Sandbox,
    model: str,
    max_turns: int,
    key: str,
) -> KarenReport:
    """Let Karen inspect the app in ``sandbox``; a malformed answer is AgentFailed.

    ``testers`` is the other testers' reports, as text.
    """
    run = AgentRun(
        recipe=_RECIPE,
        tools=(ToolBox(sandbox.name).run,),
        inputs={
            "Spec": brief.spec,
            "Design": brief.design,
            "Plan": brief.plan,
            "Ticket": brief.goal,
            "Plan item": brief.plan_item,
            "Diff": brief.diff,
            "Checklist": as_text(checklist),
            "Other testers' reports": testers or "none",
        },
        model=model,
        max_turns=max_turns,
        timeout_s=_TIMEOUT_S,
    )
    return _read_report(run_agent(run, key))


def inspect_running(
    brief: RunningBrief,
    checklist: Checklist,
    testers: str,
    call_app: Tool,
    model: str,
    max_turns: int,
    key: str,
) -> KarenReport:
    """Let Karen test a running app through ``call_app``, her only tool."""
    run = AgentRun(
        recipe=_RUNNING_RECIPE,
        tools=(call_app,),
        inputs={
            "Spec": brief.spec,
            "Plan": brief.plan,
            "openapi.json": brief.openapi,
            "Ticket": brief.goal or "none: this build was not made for a ticket",
            "Plan item": brief.plan_item or "none",
            "Checklist": as_text(checklist),
            "Other testers' reports": testers or "none",
        },
        model=model,
        max_turns=max_turns,
        timeout_s=_RUNNING_TIMEOUT_S,
    )
    return _read_report(run_agent(run, key))


def _read_report(answer: dict[str, object]) -> KarenReport:
    """A malformed answer is AgentFailed."""
    try:
        return _REPORT.validate_python(answer)
    except ValidationError as error:
        raise AgentFailed(f"Karen's answer is malformed: {error}") from error


def decide(
    checklist: Checklist, report: KarenReport, testers: Sequence[StationResult]
) -> bool:
    """Go only if no tester stops it, every item is proven and nothing is extra.

    Every item on the checklist must be in the report; Karen may add her own.
    """
    listed = {item.id for item in checklist.items}
    reported = {item.id for item in report.items}
    return (
        bool(listed)
        and not stops(testers)
        and listed <= reported
        and all(name in listed or _HER_OWN.fullmatch(name) for name in reported)
        and all(
            item.status == "proven" and item.evidence.strip() for item in report.items
        )
        and not report.unrequested
    )


def goes(judgement: Judgement) -> bool:
    """``decide`` on a judgement; a crashed agent is a no."""
    return (
        judgement.checklist is not None
        and judgement.report is not None
        and decide(judgement.checklist, judgement.report, judgement.testers)
    )
