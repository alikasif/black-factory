"""The tool server as a container sees it: over HTTP, with a password."""

import json
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from black_factory.sandbox.container import GOOSE_IMAGE, HOST_ACCESS, Sandbox
from black_factory.sandbox.tool_server import ToolAddress, ToolBox, serve_tools

pytestmark = [
    pytest.mark.docker,
    pytest.mark.usefixtures("sandbox_image", "goose_image"),
]


def test_a_container_with_the_password_can_call_a_tool(tmp_path: Path) -> None:
    with (
        Sandbox(tmp_path, network=False) as sandbox,
        serve_tools([ToolBox(sandbox.name).run]) as tools,
    ):
        answer = _call_from_container(tools, tools.password, "run", "echo hi")

    assert "200 OK" in answer
    assert "hi\\n[exit code 0]" in answer


def test_a_wrong_password_is_refused(tmp_path: Path) -> None:
    with (
        Sandbox(tmp_path, network=False) as sandbox,
        serve_tools([ToolBox(sandbox.name).run]) as tools,
    ):
        answer = _call_from_container(tools, "guess", "run", "touch /work/made")

    assert "401 Unauthorized" in answer
    assert not (tmp_path / "made").exists()


def test_only_the_named_tools_are_offered(tmp_path: Path) -> None:
    with (
        Sandbox(tmp_path, network=False) as sandbox,
        serve_tools([ToolBox(sandbox.name).write_file]) as tools,
    ):
        _call_from_container(tools, tools.password, "run", "touch /work/made")

    assert not (tmp_path / "made").exists()


def test_the_server_stops_when_the_block_ends(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        with serve_tools([ToolBox(sandbox.name).run]) as tools:
            pass
        answer = _call_from_container(tools, tools.password, "run", "touch /work/made")

    assert "HTTP/1.1" not in answer
    assert not (tmp_path / "made").exists()


def _call_from_container(
    tools: ToolAddress, password: str, tool: str, command: str
) -> str:
    """Call ``tool`` from a Goose container, with plain bash as the HTTP client."""
    url = urlsplit(tools.url)
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": {"command": command}},
        }
    )
    request = "\r\n".join(
        [
            f"POST {url.path} HTTP/1.1",
            f"Host: {url.netloc}",
            f"Authorization: Bearer {password}",
            "Content-Type: application/json",
            "Accept: application/json, text/event-stream",
            f"Content-Length: {len(body)}",
            "Connection: close",
            "",
            body,
        ]
    )
    script = f"exec 3<>/dev/tcp/{url.hostname}/{url.port} && cat >&3 && cat <&3"
    done = subprocess.run(
        ["docker", "run", "--rm", "--interactive", *HOST_ACCESS, GOOSE_IMAGE]
        + ["timeout", "20", "bash", "-c", script],
        input=request.encode(),
        check=False,
        capture_output=True,
    )
    return (done.stdout + done.stderr).decode()
