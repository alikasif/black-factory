"""The coder: writes the change a ticket asks for."""

from pathlib import Path

from black_factory.agents.goose import AgentRun, run_agent
from black_factory.sandbox.container import Sandbox
from black_factory.sandbox.tool_server import ToolBox
from black_factory.tickets.ticket import Ticket

_RECIPE = Path(__file__).parent / "recipes" / "coder.yaml"
_TIMEOUT_S = 3600


def write_change(
    ticket: Ticket,
    feedback: str | None,
    sandbox: Sandbox,
    model: str,
    max_turns: int,
    key: str,
) -> None:
    """Change the app in ``sandbox`` until ``ticket`` is done.

    ``feedback`` says what was wrong with the previous attempt. The coder's own
    word that it is done counts for nothing; the caller checks the result.
    """
    inputs = {
        "Ticket": ticket.goal,
        "Plan item": ticket.plan_item,
        "Done test": f"tests/done_{ticket.number}.rs",
    }
    if feedback is not None:
        inputs["What was wrong with the previous attempt"] = feedback
    box = ToolBox(sandbox.name)
    run = AgentRun(
        recipe=_RECIPE,
        tools=(box.run, box.write_file, box.replace_text),
        inputs=inputs,
        model=model,
        max_turns=max_turns,
        timeout_s=_TIMEOUT_S,
    )
    run_agent(run, key)
