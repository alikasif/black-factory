"""The only tools an agent gets. Each one acts inside the sandbox container.

Goose, in its own container, calls them over HTTP with a password made for one
run. The server runs here, because only this machine may run docker commands.
"""

import hmac
import platform
import posixpath
import secrets
import shlex
import socket
import threading
import time
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass

import uvicorn
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from black_factory.sandbox.container import HOST_NAME, docker, run_in

_WORK = "/work"
_COMMAND_TIMEOUT_S = 180  # also told to the agent, in ``ToolBox.run``
_FILE_TIMEOUT_S = 30
_MAX_ANSWER = 20_000


class ToolBox:
    """The tools for one sandbox container, named ``container``."""

    def __init__(self, container: str) -> None:
        self._container = container

    def run(self, command: str) -> str:
        """Run a bash command in /work, the app's folder. Returns its output.

        A command is stopped after 3 minutes. Stop every server you start: one
        left running keeps a command such as `... | tail` waiting until then.
        """
        result = run_in(self._container, command, _COMMAND_TIMEOUT_S)
        status = "timed out" if result.timed_out else f"exit code {result.exit_code}"
        return _cut(f"{result.output}[{status}]")

    def write_file(self, path: str, content: str) -> str:
        """Create or overwrite a file under /work with exactly ``content``."""
        full = _inside_work(path)
        if full is None:
            return f"refused: {path} is outside {_WORK}"
        quoted = shlex.quote(full)
        command = f"mkdir -p $(dirname {quoted}) && cat > {quoted}"
        result = run_in(self._container, command, _FILE_TIMEOUT_S, stdin=content)
        return f"wrote {path}" if result.exit_code == 0 else _cut(result.output)

    def replace_text(self, path: str, old: str, new: str) -> str:
        """Replace ``old`` with ``new`` in a file; ``old`` must occur exactly once."""
        full = _inside_work(path)
        if full is None:
            return f"refused: {path} is outside {_WORK}"
        read = run_in(self._container, f"cat {shlex.quote(full)}", _FILE_TIMEOUT_S)
        if read.exit_code != 0:
            return _cut(read.output)
        count = read.output.count(old)
        if count != 1:
            found = "not found" if count == 0 else f"found {count} times"
            return f"not changed: the text was {found}; it must occur exactly once"
        return self.write_file(path, read.output.replace(old, new))


@dataclass(frozen=True)
class ToolAddress:
    """Where a container finds the tool server, and the password it needs."""

    url: str
    password: str


@contextmanager
def serve_tools(container: str, tool_names: Sequence[str]) -> Generator[ToolAddress]:
    """Offer only ``tool_names`` for ``container`` until the block ends."""
    password = secrets.token_urlsafe(32)
    app = _PasswordGate(_build_app(container, tool_names), password)
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=5)
    )
    with socket.socket() as listener:
        listener.bind((_listen_address(), 0))
        port = listener.getsockname()[1]
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]})
        thread.start()
        try:
            while thread.is_alive() and not server.started:
                time.sleep(0.05)
            yield ToolAddress(f"http://{HOST_NAME}:{port}/mcp", password)
        finally:
            server.should_exit = True
            thread.join()


class _PasswordGate:
    """Passes a request on only if it carries the password."""

    def __init__(self, app: ASGIApp, password: str) -> None:
        self._app = app
        self._expected = f"Bearer {password}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            given = Headers(scope=scope).get("authorization", "").encode()
            if not hmac.compare_digest(given, self._expected):
                refusal = PlainTextResponse("wrong password", status_code=401)
                await refusal(scope, receive, send)
                return
        await self._app(scope, receive, send)


def _build_app(container: str, tool_names: Sequence[str]) -> ASGIApp:
    tools = ToolBox(container)
    server = MCPServer("sandbox", log_level="WARNING")
    for name in tool_names:
        server.tool()(getattr(tools, name))
    return server.streamable_http_app(
        json_response=True,
        stateless_http=True,
        transport_security=TransportSecuritySettings(allowed_hosts=[f"{HOST_NAME}:*"]),
    )


def _listen_address() -> str:
    """An address containers can reach but the home network cannot.

    Docker Desktop passes calls on to 127.0.0.1. Docker on Linux does not, so
    there the server listens on Docker's own bridge.
    """
    if platform.system() != "Linux":
        return "127.0.0.1"
    gateway = "{{(index .IPAM.Config 0).Gateway}}"
    return docker("network", "inspect", "bridge", "--format", gateway).strip()


def _inside_work(path: str) -> str | None:
    full = posixpath.normpath(posixpath.join(_WORK, path))
    return full if full.startswith(f"{_WORK}/") else None


def _cut(text: str) -> str:
    if len(text) <= _MAX_ANSWER:
        return text
    half = _MAX_ANSWER // 2
    return f"{text[:half]}\n[... output cut ...]\n{text[-half:]}"
