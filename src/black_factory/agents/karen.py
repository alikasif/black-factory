"""Karen: believes nothing, and checks a change against the approved documents."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from black_factory.agents.goose import AgentFailed, AgentRun, run_agent
from black_factory.sandbox.container import Sandbox
from black_factory.sandbox.tool_server import Tool, ToolBox

_RECIPE = Path(__file__).parent / "recipes" / "karen.yaml"
_RUNNING_RECIPE = Path(__file__).parent / "recipes" / "karen_running.yaml"
_TIMEOUT_S = 1800
_RUNNING_TIMEOUT_S = 1200  # two tries fit in the one-hour login of her tool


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
    """One requirement and what Karen found out about it."""

    source: Literal["spec", "design", "plan", "ticket"]
    requirement: str
    status: Literal["proven", "not_proven", "contradicted"]
    evidence: str


@dataclass(frozen=True)
class KarenReport:
    """Karen's findings. They are not a decision; ``decide`` makes that."""

    items: tuple[KarenItem, ...]
    unrequested: tuple[str, ...]


_REPORT = TypeAdapter(KarenReport)


def inspect(
    brief: KarenBrief, sandbox: Sandbox, model: str, max_turns: int, key: str
) -> KarenReport:
    """Let Karen inspect the app in ``sandbox``; a malformed answer is AgentFailed."""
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
        },
        model=model,
        max_turns=max_turns,
        timeout_s=_TIMEOUT_S,
    )
    return _read_report(run_agent(run, key))


def inspect_running(
    brief: RunningBrief, call_app: Tool, model: str, max_turns: int, key: str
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


def decide(report: KarenReport) -> bool:
    """Go only if something was checked, all of it is proven, and nothing is extra."""
    return (
        len(report.items) > 0
        and all(
            item.status == "proven" and item.evidence.strip() for item in report.items
        )
        and not report.unrequested
    )
