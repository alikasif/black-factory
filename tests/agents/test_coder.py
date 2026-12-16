from pathlib import Path

import pytest

from black_factory.agents import goose
from black_factory.agents.coder import write_change
from black_factory.sandbox.container import Sandbox
from black_factory.tickets.ticket import Ticket
from tests.fake_model import FakeModel, call

pytestmark = [
    pytest.mark.docker,
    pytest.mark.usefixtures("sandbox_image", "goose_image"),
]

TICKET = Ticket(7, "notes-api", "List the notes.", "Slice 1", "// the done test\n")


@pytest.mark.parametrize("feedback", [None, "The list is in the wrong order."])
def test_the_coder_gets_the_ticket_and_any_feedback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, feedback: str | None
) -> None:
    write = call("sandbox__write_file", path="src/new.rs", content="// new\n")
    model = FakeModel(write, call("final_output", summary="Listed the notes."))
    monkeypatch.setattr(goose, "OPENROUTER", model.url)

    with model, Sandbox(tmp_path, network=False) as sandbox:
        write_change(TICKET, feedback, sandbox, "fake/model", max_turns=5, key="k")

    prompt = str(model.requests[0]["messages"])
    assert "List the notes." in prompt
    assert "tests/done_7.rs" in prompt
    assert ("The list is in the wrong order." in prompt) == (feedback is not None)
    assert (tmp_path / "src" / "new.rs").read_text() == "// new\n"
