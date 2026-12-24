"""The checklist writer: lists what must be true, from the approved documents only.

It never sees the code, so the code cannot shape what Karen is asked to prove.
"""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from black_factory.agents.goose import AgentFailed, AgentRun, run_agent

_RECIPE = Path(__file__).parent / "recipes" / "checklist.yaml"
_TIMEOUT_S = 300  # with two of Karen's tries, inside the one-hour login after a merge
_MAX_TURNS = 10  # it has no tool: one answer, and room for a retry of its format

Scope = Literal["change", "running"]
Source = Literal["spec", "design", "plan", "ticket"]

_SCOPES: dict[Scope, str] = {
    "change": (
        "One change, judged before the merge through its code and tests. List "
        "what the ticket's plan item asks for, and nothing that belongs only to "
        "other plan items."
    ),
    "running": (
        "The running app, judged after the merge through HTTP alone, one request "
        "at a time. List every requirement for each endpoint under 'Endpoints "
        "built'. Endpoints the spec names that are not in that list are not built "
        "yet: leave them out, unless the ticket's plan item is to add them. "
        "Leave out what no request reaches: how the server is started or set "
        "up, such as its port."
    ),
}


@dataclass(frozen=True)
class ChecklistBrief:
    """All the writer is told. ``endpoints`` is empty before the merge."""

    spec: str
    design: str
    plan: str
    goal: str  # empty when no ticket asked for the change
    plan_item: str
    endpoints: str  # one "METHOD /path" a line, from openapi.json


@dataclass(frozen=True)
class ChecklistItem:
    """One requirement. ``id`` is given by the factory: 1, 2, 3 and so on."""

    id: str
    source: Source
    requirement: str
    shows: str  # how someone could see that it is true
    quote: str  # the sentence of the documents it comes from


@dataclass(frozen=True)
class Checklist:
    """Frozen before anyone judges the code or the app."""

    items: tuple[ChecklistItem, ...]


@dataclass(frozen=True)
class _Written:
    """An item as the writer gives it, before the factory numbers it."""

    source: Source
    requirement: str
    shows: str
    quote: str


_WRITTEN = TypeAdapter(tuple[_Written, ...])


def write_checklist(
    brief: ChecklistBrief, scope: Scope, model: str, key: str
) -> Checklist:
    """The checklist for ``scope``; an empty or malformed answer is AgentFailed."""
    run = AgentRun(
        recipe=_RECIPE,
        tools=(),
        inputs={
            "Scope": _SCOPES[scope],
            "Spec": brief.spec,
            "Design": brief.design,
            "Plan": brief.plan,
            "Ticket": brief.goal or "none: no ticket asked for this build",
            "Plan item": brief.plan_item or "none",
            **({"Endpoints built": brief.endpoints} if scope == "running" else {}),
        },
        model=model,
        max_turns=_MAX_TURNS,
        timeout_s=_TIMEOUT_S,
    )
    try:
        written = _WRITTEN.validate_python(run_agent(run, key).get("items"))
    except ValidationError as error:
        raise AgentFailed(f"the checklist is malformed: {error}") from error
    if not written:
        raise AgentFailed("the checklist is empty")
    return Checklist(
        tuple(
            ChecklistItem(str(number), **asdict(item))
            for number, item in enumerate(written, start=1)
        )
    )


def as_text(checklist: Checklist) -> str:
    """The checklist as Karen and the PR read it."""
    return "\n".join(
        f"{item.id} [{item.source}] {item.requirement}\n"
        f"    shows: {item.shows}\n"
        f"    quote: {item.quote}"
        for item in checklist.items
    )
