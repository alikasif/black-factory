from dataclasses import replace
from pathlib import Path

import pytest

from black_factory.agents import goose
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
from black_factory.sandbox.container import Sandbox
from tests.fake_model import FakeModel, Reply, call

PROVEN = KarenItem("spec", "GET /notes answers 200", "proven", "ran it, got 200")
BRIEF = KarenBrief(
    spec="the spec",
    design="the design",
    plan="the plan",
    goal="the goal",
    plan_item="the plan item",
    diff="the diff",
)


def test_go_when_everything_is_proven() -> None:
    assert decide(KarenReport(items=(PROVEN, PROVEN), unrequested=()))


@pytest.mark.parametrize(
    "report",
    [
        KarenReport(items=(), unrequested=()),
        KarenReport(
            items=(PROVEN, replace(PROVEN, status="not_proven")), unrequested=()
        ),
        KarenReport(
            items=(PROVEN, replace(PROVEN, status="contradicted")), unrequested=()
        ),
        KarenReport(items=(PROVEN, replace(PROVEN, evidence=" \n")), unrequested=()),
        KarenReport(items=(PROVEN,), unrequested=("GET /notes/count",)),
    ],
    ids=["nothing checked", "not proven", "contradicted", "no evidence", "unrequested"],
)
def test_no_go(report: KarenReport) -> None:
    assert not decide(report)


def _answer(**changes: object) -> Reply:
    item = {
        "source": "spec",
        "requirement": "GET /notes answers 200",
        "status": "proven",
        "evidence": "ran it, got 200",
    }
    return call("final_output", items=[item | changes], unrequested=["x"])


def _ask(model: FakeModel, work: Path, monkeypatch: pytest.MonkeyPatch) -> KarenReport:
    monkeypatch.setattr(goose, "OPENROUTER", model.url)
    with model, Sandbox(work, network=False) as sandbox:
        return inspect(BRIEF, sandbox, "fake/model", max_turns=3, key="k")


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
    for text in vars(BRIEF).values():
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
        report = inspect_running(RUNNING, call_app, "fake/model", 3, key="k")

    assert report == KarenReport(items=(PROVEN,), unrequested=("x",))
    assert sent == [("GET", "/notes")]
    assert model.offered_tools() == {"sandbox__call_app", "final_output", "load_skill"}
    prompt = str(model.requests[0]["messages"])
    for text in vars(RUNNING).values():
        assert text in prompt
