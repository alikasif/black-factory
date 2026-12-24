import pytest

from black_factory.agents import goose
from black_factory.agents.goose import AgentFailed
from black_factory.agents.uat import (
    UatBrief,
    UatFlow,
    UatReport,
    as_result,
    try_as_user,
)
from black_factory.quality.report import StationResult
from tests.fake_model import FakeModel, Reply, call

BRIEF = UatBrief(spec="the spec", openapi="the openapi", goal="the goal")
WORKS: dict[str, object] = {
    "name": "add a note, then see it listed",
    "result": "works",
    "evidence": "POST /notes 201, GET /notes lists it",
}


def _answer(*flows: dict[str, object], surprises: tuple[str, ...] = ()) -> Reply:
    return call("final_output", flows=list(flows), surprises=list(surprises))


def _try(model: FakeModel, monkeypatch: pytest.MonkeyPatch) -> UatReport:
    monkeypatch.setattr(goose, "OPENROUTER", model.url)

    def call_app(method: str, path: str, body: str = "") -> str:
        """Send one HTTP request to the running app."""
        return "status 200\ncontent-type: application/json\n\n[]"

    with model:
        return try_as_user(BRIEF, call_app, "fake/model", 3, "k")


@pytest.mark.docker
@pytest.mark.usefixtures("goose_image")
def test_the_uat_tester_reads_the_documents_and_uses_only_call_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = FakeModel(
        call("sandbox__call_app", method="GET", path="/notes"),
        _answer(WORKS, surprises=("ids skip 2",)),
    )

    report = _try(model, monkeypatch)

    assert report == UatReport(
        flows=(
            UatFlow("add a note, then see it listed", "works", str(WORKS["evidence"])),
        ),
        surprises=("ids skip 2",),
    )
    assert model.offered_tools() == {"sandbox__call_app", "final_output", "load_skill"}
    prompt = str(model.requests[0]["messages"])
    for text in vars(BRIEF).values():
        assert text in prompt


@pytest.mark.docker
@pytest.mark.usefixtures("goose_image")
@pytest.mark.parametrize(
    "answer",
    [_answer(), _answer(WORKS | {"result": "fine"})],
    ids=["no flows", "malformed"],
)
def test_no_flows_or_a_malformed_answer_is_a_failure(
    monkeypatch: pytest.MonkeyPatch, answer: Reply
) -> None:
    with pytest.raises(AgentFailed):
        _try(FakeModel(answer), monkeypatch)


def test_a_broken_flow_stops_the_release_and_is_told_in_full() -> None:
    broken = UatFlow("refuse an empty text", "broken", "POST {} answered 201")
    works = UatFlow("add a note", "works", "a long story of what was sent")

    result = as_result(UatReport((works, broken), ("ids skip 2",)))

    assert result == StationResult(
        "uat",
        False,
        True,
        "broken: refuse an empty text\n    POST {} answered 201\n"
        "works: add a note\n"
        "surprise: ids skip 2",
    )


def test_working_flows_pass() -> None:
    result = as_result(UatReport((UatFlow("add a note", "works", "201"),), ()))

    assert result == StationResult("uat", True, True, "works: add a note")


def test_a_crashed_uat_tester_stops_the_release() -> None:
    assert as_result(None) == StationResult(
        "uat", False, True, "the UAT tester crashed"
    )
