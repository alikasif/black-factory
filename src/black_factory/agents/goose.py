"""Runs one agent in Goose. The only file that knows about Goose.

Goose always adds a ``load_skill`` tool that reads skill folders. It therefore
runs in a container of its own, with the model key and no folder of this machine.
"""

import json
import logging
import os
import re
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

import yaml

from black_factory.sandbox.container import (
    GOOSE_IMAGE,
    HOST_ACCESS,
    LOCKED_DOWN,
    PREFIX,
    Sandbox,
    docker,
)
from black_factory.sandbox.tool_server import ToolAddress, serve_tools

OPENROUTER = "https://openrouter.ai"
_log = logging.getLogger(__name__)
_TOOL_TIMEOUT_S = 240  # longer than the tool server's own limit for one command
_START = "cat > /tmp/recipe.json && exec goose run --recipe /tmp/recipe.json"


class AgentFailed(Exception):
    """The agent crashed, ran out of time or gave no usable answer."""


@dataclass(frozen=True)
class AgentRun:
    """One agent's job. ``inputs`` are added to the recipe's prompt by name."""

    recipe: Path
    tools: tuple[str, ...]
    inputs: dict[str, str]
    model: str
    max_turns: int
    timeout_s: int


def run_agent(run: AgentRun, sandbox: Sandbox, key: str) -> dict[str, object]:
    """Run the agent on ``sandbox`` and return its answer."""
    with serve_tools(sandbox.name, run.tools) as tools:
        return _read_answer(_run_goose(run, _fill_recipe(run, tools), key))


def _fill_recipe(run: AgentRun, tools: ToolAddress) -> str:
    recipe = yaml.safe_load(run.recipe.read_text(encoding="utf-8"))
    sections = [f"# {name}\n{text}" for name, text in run.inputs.items()]
    recipe["version"] = "1.0.0"
    recipe["prompt"] = "\n\n".join([recipe["prompt"], *sections])
    recipe["extensions"] = [
        {
            "type": "streamable_http",
            "name": "sandbox",
            "uri": tools.url,
            "headers": {"Authorization": f"Bearer {tools.password}"},
            "timeout": _TOOL_TIMEOUT_S,
        }
    ]
    return _without_templates(json.dumps(recipe))


def _without_templates(recipe: str) -> str:
    """Hide ``{{``, ``{%`` and ``{#`` from Goose, which would run them as templates.

    Spelled as a JSON code, the brace is back once Goose has read the JSON.
    """
    return re.sub(r"\{(?=[{%#])", r"\\u007b", recipe)


def _run_goose(run: AgentRun, recipe: str, key: str) -> str:
    name = f"{PREFIX}goose-{uuid.uuid4().hex[:12]}"
    settings = {
        "GOOSE_PROVIDER": "openrouter",
        "OPENROUTER_HOST": OPENROUTER,
        "GOOSE_MODEL": run.model,
        "GOOSE_MODE": "auto",
        "GOOSE_DISABLE_KEYRING": "1",
    }
    options = f"--no-session --output-format json --max-turns {run.max_turns}"
    args = [
        *["docker", "run", "--interactive", "--init", "--name", name],
        *LOCKED_DOWN,
        *HOST_ACCESS,
        *[part for item in settings.items() for part in ("--env", "=".join(item))],
        *["--env", "OPENROUTER_API_KEY"],  # by name, so the key is in no command line
        *[GOOSE_IMAGE, "sh", "-c", f"{_START} {options}"],
    ]
    try:
        done = subprocess.run(
            args,
            input=recipe,
            env={**os.environ, "OPENROUTER_API_KEY": key},
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=run.timeout_s,
        )
    except subprocess.TimeoutExpired as error:
        raise AgentFailed(f"out of time after {run.timeout_s} s") from error
    finally:
        docker("rm", "--force", name)
    _log.info("%s with %s\n%s\n", run.recipe.stem, run.model, done.stdout)
    if done.returncode != 0:
        raise AgentFailed(f"Goose failed: {done.stderr.strip()[-1000:]}")
    return done.stdout


def _read_answer(output: str) -> dict[str, object]:
    """The JSON in the last message. Goose prints a banner before its own JSON."""
    start = output.find("\n{") + 1
    try:
        transcript, _ = json.JSONDecoder().raw_decode(output, start)
        answer = json.loads(transcript["messages"][-1]["content"][-1]["text"])
    except (ValueError, LookupError) as error:
        raise AgentFailed(f"no usable answer: {output[-1000:]}") from error
    if not isinstance(answer, dict):
        raise AgentFailed(f"the answer is not a JSON object: {answer}")
    return answer
