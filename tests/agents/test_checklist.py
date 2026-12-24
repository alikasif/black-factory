import pytest

from black_factory.agents import goose
from black_factory.agents.checklist import (
    Checklist,
    ChecklistBrief,
    ChecklistItem,
    as_text,
    write_checklist,
)
from black_factory.agents.goose import AgentFailed
from tests.fake_model import FakeModel, Reply, call

BRIEF = ChecklistBrief(
    spec="the spec",
    design="the design",
    plan="the plan",
    goal="the goal",
    plan_item="the plan item",
    endpoints="GET /notes",
)
WRITTEN: dict[str, object] = {
    "source": "spec",
    "requirement": "GET /notes answers 200",
    "shows": "GET /notes, then 200",
    "quote": "`GET /notes` answers 200",
}


def _answer(*items: dict[str, object]) -> Reply:
    return call("final_output", items=list(items))


def _write(model: FakeModel, monkeypatch: pytest.MonkeyPatch) -> Checklist:
    monkeypatch.setattr(goose, "OPENROUTER", model.url)
    with model:
        return write_checklist(BRIEF, "running", "fake/model", "k")


@pytest.mark.docker
@pytest.mark.usefixtures("goose_image")
def test_the_writer_reads_the_documents_and_has_no_tool_of_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = FakeModel(_answer(WRITTEN, WRITTEN | {"requirement": "ids count up"}))

    checklist = _write(model, monkeypatch)

    assert [item.id for item in checklist.items] == ["1", "2"]
    assert checklist.items[1].requirement == "ids count up"
    assert model.offered_tools() == {"final_output", "load_skill"}
    prompt = str(model.requests[0]["messages"])
    for text in vars(BRIEF).values():
        assert text in prompt
    assert "through HTTP alone" in prompt  # the running scope
    assert "such as its port" in prompt  # what no request reaches is left out


@pytest.mark.docker
@pytest.mark.usefixtures("goose_image")
@pytest.mark.parametrize(
    "answer",
    [_answer(), _answer(WRITTEN | {"quote": None})],
    ids=["no items", "malformed"],
)
def test_an_empty_or_malformed_checklist_is_a_failure(
    monkeypatch: pytest.MonkeyPatch, answer: Reply
) -> None:
    with pytest.raises(AgentFailed):
        _write(FakeModel(answer), monkeypatch)


def test_the_checklist_as_text_names_each_item_by_its_id() -> None:
    item = ChecklistItem("2", "spec", "answers 422", "POST an empty text", "422 ...")

    text = as_text(Checklist((item,)))

    assert text.splitlines() == [
        "2 [spec] answers 422",
        "    shows: POST an empty text",
        "    quote: 422 ...",
    ]
