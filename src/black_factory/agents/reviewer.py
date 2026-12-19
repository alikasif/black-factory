"""The reviewer: reads a change and tells the coder what to fix."""

from dataclasses import dataclass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from black_factory.agents.goose import AgentFailed, AgentRun, run_agent
from black_factory.sandbox.container import Sandbox
from black_factory.sandbox.tool_server import ToolBox
from black_factory.tickets.ticket import Ticket

_RECIPE = Path(__file__).parent / "recipes" / "reviewer.yaml"
_TIMEOUT_S = 1800


@dataclass(frozen=True)
class Finding:
    """One thing the coder has to fix."""

    file: str
    line: int
    problem: str
    fix: str


_FINDINGS = TypeAdapter(tuple[Finding, ...])


def review_change(
    ticket: Ticket, diff: str, sandbox: Sandbox, model: str, max_turns: int, key: str
) -> tuple[Finding, ...]:
    """Review the app in ``sandbox``; no findings means there is nothing to fix."""
    run = AgentRun(
        recipe=_RECIPE,
        tools=(ToolBox(sandbox.name).run,),
        inputs={"Ticket": ticket.goal, "Plan item": ticket.plan_item, "Diff": diff},
        model=model,
        max_turns=max_turns,
        timeout_s=_TIMEOUT_S,
    )
    answer = run_agent(run, key)
    try:
        return _FINDINGS.validate_python(answer.get("findings"))
    except ValidationError as error:
        raise AgentFailed(f"the review is malformed: {error}") from error
