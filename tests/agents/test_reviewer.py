from pathlib import Path

import pytest

from black_factory.agents import goose
from black_factory.agents.goose import AgentFailed
from black_factory.agents.reviewer import Finding, review_change
from black_factory.sandbox.container import Sandbox
from black_factory.tickets.ticket import Ticket
from tests.fake_model import FakeModel, Reply, call

pytestmark = [
    pytest.mark.docker,
    pytest.mark.usefixtures("sandbox_image", "goose_image"),
]

TICKET = Ticket(7, "notes-api", "List the notes.", "Slice 1", "// the done test\n")
FINDING = {"file": "src/main.rs", "line": 3, "problem": "wrong", "fix": "correct it"}


def _review(
    reply: Reply, work: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[tuple[Finding, ...], FakeModel]:
    model = FakeModel(reply)
    monkeypatch.setattr(goose, "OPENROUTER", model.url)
    with model, Sandbox(work, network=False) as sandbox:
        findings = review_change(TICKET, "the diff", sandbox, "fake/model", 3, "k")
    return findings, model


def test_findings_come_back_and_no_tool_can_write_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reply = call("final_output", findings=[FINDING])

    findings, model = _review(reply, tmp_path, monkeypatch)

    assert findings == (Finding("src/main.rs", 3, "wrong", "correct it"),)
    assert model.offered_tools() == {"sandbox__run", "final_output", "load_skill"}
    prompt = str(model.requests[0]["messages"])
    assert "List the notes." in prompt
    assert "the diff" in prompt


def test_no_findings_means_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    findings, _ = _review(call("final_output", findings=[]), tmp_path, monkeypatch)

    assert findings == ()


def test_a_malformed_answer_is_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reply = call("final_output", findings=[FINDING | {"line": "somewhere"}])

    with pytest.raises(AgentFailed):
        _review(reply, tmp_path, monkeypatch)
