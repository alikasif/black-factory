"""Real Goose in its real container, with a scripted model."""

import json
import subprocess
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from black_factory.agents import goose
from black_factory.agents.goose import AgentFailed, AgentRun, run_agent
from black_factory.sandbox.container import GOOSE_IMAGE, Sandbox
from black_factory.sandbox.tool_server import ToolBox
from tests.fake_model import FakeModel, call, say

pytestmark = [
    pytest.mark.docker,
    pytest.mark.usefixtures("sandbox_image", "goose_image"),
]

KEY = "sk-test-key-value"
RECIPE = """\
title: Test
description: A test role.
instructions: You are a test.
prompt: Do the task.
response:
  json_schema:
    type: object
    properties: {done: {type: boolean}}
    required: [done]
"""
DONE = call("final_output", done=True)

Use = Callable[[FakeModel], dict[str, object]]


@pytest.fixture
def run(tmp_path: Path) -> AgentRun:
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text(RECIPE)
    return AgentRun(
        recipe=recipe,
        tools=(),  # set by ``ask``, once the sandbox exists
        inputs={},
        model="fake/model",
        max_turns=5,
        timeout_s=60,
    )


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


@pytest.fixture
def ask(work: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., dict]:
    """Run the agent against a fake model instead of OpenRouter."""

    def _ask(model: FakeModel, run: AgentRun) -> dict[str, object]:
        monkeypatch.setattr(goose, "OPENROUTER", model.url)
        with model, Sandbox(work, network=False) as sandbox:
            box = ToolBox(sandbox.name)
            return run_agent(replace(run, tools=(box.run, box.write_file)), KEY)

    return _ask


def test_returns_the_answer(ask: Callable[..., dict], run: AgentRun) -> None:
    assert ask(FakeModel(DONE), run) == {"done": True}


def test_the_model_gets_only_the_allowed_tools(
    ask: Callable[..., dict], run: AgentRun
) -> None:
    model = FakeModel(DONE)

    ask(model, run)

    ours = {"sandbox__run", "sandbox__write_file"}
    assert model.offered_tools() == ours | {"final_output", "load_skill"}


def test_tools_act_in_the_sandbox(
    ask: Callable[..., dict], run: AgentRun, work: Path
) -> None:
    write = call("sandbox__write_file", path="made.txt", content="by the agent")

    ask(FakeModel(write, DONE), run)

    assert (work / "made.txt").read_text() == "by the agent"


def test_the_key_is_not_in_the_sandbox(ask: Callable[..., dict], run: AgentRun) -> None:
    model = FakeModel(call("sandbox__run", command="env; cat /proc/*/environ"), DONE)

    ask(model, run)

    seen = json.dumps(model.requests[-1])
    assert "CARGO_HOME" in seen
    assert KEY not in seen


def test_goose_has_no_folder_of_this_machine(
    ask: Callable[..., dict], run: AgentRun
) -> None:
    mounts: list[str] = []
    model = FakeModel(DONE, on_request=lambda: mounts.append(_goose_mounts()))

    ask(model, run)

    assert set(mounts) == {"[]"}


def test_inputs_reach_the_model_unchanged(
    ask: Callable[..., dict], run: AgentRun
) -> None:
    code = 'format!("{{\\"id\\": {}}}", id); // {{ name }} {% if x %} {# c #} {{{\r\né'
    model = FakeModel(DONE)

    ask(model, replace(run, inputs={"ticket": code}))

    prompt = json.dumps(model.requests[0]["messages"])
    assert json.dumps(code)[1:-1] in prompt


def test_the_conversation_is_logged_without_the_key(
    ask: Callable[..., dict], run: AgentRun, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="black_factory")

    ask(FakeModel(call("sandbox__run", command="echo from-the-agent"), DONE), run)

    assert "from-the-agent" in caplog.text
    assert "fake/model" in caplog.text
    assert KEY not in caplog.text


def test_no_usable_answer_is_a_failure(ask: Callable[..., dict], run: AgentRun) -> None:
    with pytest.raises(AgentFailed):
        ask(FakeModel(say("All done, trust me.")), run)


def test_running_out_of_time_is_a_failure(
    ask: Callable[..., dict], run: AgentRun
) -> None:
    with pytest.raises(AgentFailed, match="out of time"):
        ask(FakeModel(DONE, delay_s=30), replace(run, timeout_s=5))

    assert _goose_containers() == []


def test_a_running_command_does_not_hold_up_the_time_limit(
    ask: Callable[..., dict], run: AgentRun
) -> None:
    model = FakeModel(call("sandbox__run", command="sleep 90"))
    started = time.monotonic()

    with pytest.raises(AgentFailed, match="out of time"):
        ask(model, replace(run, timeout_s=8))

    assert time.monotonic() - started < 40


def _goose_containers() -> list[str]:
    args = ["docker", "ps", "--all", "--quiet", "--filter", f"ancestor={GOOSE_IMAGE}"]
    found = subprocess.run(args, check=True, capture_output=True, text=True)
    return found.stdout.split()


def _goose_mounts() -> str:
    args = ["docker", "inspect", "--format", "{{json .Mounts}}", *_goose_containers()]
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout[:-1]
