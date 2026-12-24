from dataclasses import replace
from pathlib import Path

import pytest

from black_factory.agents import goose
from black_factory.agents.checklist import Checklist, ChecklistItem
from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import (
    KarenBrief,
    KarenItem,
    KarenReport,
    RunningBrief,
    decide,
    inspect,
    inspect_running,
)
from black_factory.quality.report import StationResult
from black_factory.sandbox.container import Sandbox
from tests.fake_model import FakeModel, Reply, call

PROVEN = KarenItem("1", "spec", "GET /notes answers 200", "proven", "ran it, got 200")
CHECKLIST = Checklist(
    (
        ChecklistItem("1", "spec", "GET /notes answers 200", "GET it", "answers 200"),
        ChecklistItem("2", "spec", "ids count up", "POST twice", "count up from 1"),
    )
)
BOTH = (PROVEN, replace(PROVEN, id="2"))
PASSED = StationResult("mutation", passed=True, blocking=True, text="all caught")
BRIEF = KarenBrief(
    spec="the spec",
    design="the design",
    plan="the plan",
    goal="the goal",
    plan_item="the plan item",
    diff="the diff",
)


@pytest.mark.parametrize(
    "report",
    [
        KarenReport(items=BOTH, unrequested=()),
        KarenReport(items=(*BOTH, replace(PROVEN, id="K1")), unrequested=()),
        KarenReport(items=(*BOTH, PROVEN), unrequested=()),
    ],
    ids=["the list", "and her own", "one id twice"],
)
def test_go_when_every_item_is_proven(report: KarenReport) -> None:
    report_only = replace(PASSED, passed=False, blocking=False)

    assert decide(CHECKLIST, report, (PASSED, report_only))


@pytest.mark.parametrize(
    "report",
    [
        KarenReport(items=(PROVEN,), unrequested=()),
        KarenReport(items=(*BOTH, replace(PROVEN, id="3")), unrequested=()),
        KarenReport(
            items=(*BOTH, replace(PROVEN, status="not_proven")), unrequested=()
        ),
        KarenReport(
            items=(*BOTH, replace(PROVEN, id="K1", status="contradicted")),
            unrequested=(),
        ),
        KarenReport(items=(*BOTH, replace(PROVEN, evidence=" \n")), unrequested=()),
        KarenReport(items=BOTH, unrequested=("GET /notes/count",)),
    ],
    ids=[
        "an id missing",
        "an id not on the list",
        "not proven",
        "her own contradicted",
        "no evidence",
        "unrequested",
    ],
)
def test_no_go(report: KarenReport) -> None:
    assert not decide(CHECKLIST, report, (PASSED,))


def test_no_go_when_a_blocking_tester_failed() -> None:
    report = KarenReport(items=BOTH, unrequested=())

    assert not decide(CHECKLIST, report, (replace(PASSED, passed=False),))


def test_no_go_on_an_empty_checklist_whatever_she_proved() -> None:
    report = KarenReport(items=(replace(PROVEN, id="K1"),), unrequested=())

    assert not decide(Checklist(()), report, ())


def _answer(**changes: object) -> Reply:
    item = {
        "id": "1",
        "source": "spec",
        "requirement": "GET /notes answers 200",
        "status": "proven",
        "evidence": "ran it, got 200",
    }
    return call("final_output", items=[item | changes], unrequested=["x"])


def _ask(model: FakeModel, work: Path, monkeypatch: pytest.MonkeyPatch) -> KarenReport:
    monkeypatch.setattr(goose, "OPENROUTER", model.url)
    with model, Sandbox(work, network=False) as sandbox:
        return inspect(
            BRIEF, CHECKLIST, "the testers' reports", sandbox, "fake/model", 3, "k"
        )


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image", "goose_image")
def test_karen_gets_the_documents_and_only_one_working_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeModel(_answer())

    report = _ask(model, tmp_path, monkeypatch)

    assert report == KarenReport(items=(PROVEN,), unrequested=("x",))
    assert model.offered_tools() == {"sandbox__run", "final_output", "load_skill"}
    prompt = str(model.requests[0]["messages"])
    for text in [*vars(BRIEF).values(), "count up from 1", "the testers' reports"]:
        assert text in prompt


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image", "goose_image")
@pytest.mark.parametrize("changes", [{"status": "probably"}, {"evidence": None}])
def test_a_malformed_answer_is_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changes: dict[str, object]
) -> None:
    with pytest.raises(AgentFailed):
        _ask(FakeModel(_answer(**changes)), tmp_path, monkeypatch)


RUNNING = RunningBrief(
    spec="the spec",
    plan="the plan",
    openapi="the openapi",
    goal="the goal",
    plan_item="the plan item",
)


@pytest.mark.docker
@pytest.mark.usefixtures("goose_image")
def test_karen_on_a_running_app_gets_the_documents_and_only_call_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[tuple[str, str]] = []

    def call_app(method: str, path: str, body: str = "") -> str:
        """Send one HTTP request to the running app."""
        sent.append((method, path))
        return "status 200\ncontent-type: application/json\n\n[]"

    model = FakeModel(call("sandbox__call_app", method="GET", path="/notes"), _answer())
    monkeypatch.setattr(goose, "OPENROUTER", model.url)

    with model:
        report = inspect_running(
            RUNNING, CHECKLIST, "the testers' reports", call_app, "fake/model", 3, "k"
        )

    assert report == KarenReport(items=(PROVEN,), unrequested=("x",))
    assert sent == [("GET", "/notes")]
    assert model.offered_tools() == {"sandbox__call_app", "final_output", "load_skill"}
    prompt = str(model.requests[0]["messages"])
    for text in [*vars(RUNNING).values(), "count up from 1", "the testers' reports"]:
        assert text in prompt
    # what needs an untouched app is checked before anything changes it
    assert "before any request that changes it" in str(model.requests[0])
