"""A stand-in for OpenRouter that answers Goose from a script, for free."""

import json
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import TracebackType
from typing import Any, Self

from black_factory.sandbox.container import HOST_NAME, listen_address

Reply = dict[str, Any]


def say(text: str) -> Reply:
    """The model answers with plain text."""
    return {"role": "assistant", "content": text}


def call(tool: str, **arguments: object) -> Reply:
    """The model calls ``tool``."""
    function = {"name": tool, "arguments": json.dumps(arguments)}
    wanted = {"index": 0, "id": f"call_{tool}", "type": "function"}
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [{**wanted, "function": function}],
    }


class FakeModel:
    """Gives ``replies`` in order, repeating the last, and keeps every request."""

    def __init__(
        self,
        *replies: Reply,
        delay_s: float = 0,
        on_request: Callable[[], None] = lambda: None,
    ) -> None:
        self.requests: list[dict[str, Any]] = []
        self._replies = list(replies)
        self._delay_s = delay_s
        self._on_request = on_request
        self._server = ThreadingHTTPServer((listen_address(), 0), self._handler())
        self.url = f"http://{HOST_NAME}:{self._server.server_port}"

    def __enter__(self) -> Self:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._server.shutdown()
        self._server.server_close()

    def offered_tools(self) -> set[str]:
        """Every tool Goose offered the model, in any request."""
        return {
            tool["function"]["name"]
            for request in self.requests
            for tool in request.get("tools", [])
        }

    def _next_reply(self, request: dict[str, Any]) -> Reply:
        self.requests.append(request)
        self._on_request()
        time.sleep(self._delay_s)
        return self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        model = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self._answer("application/json", json.dumps({"data": []}))

            def do_POST(self) -> None:
                size = int(self.headers["Content-Length"])
                reply = model._next_reply(json.loads(self.rfile.read(size)))
                finish = "tool_calls" if "tool_calls" in reply else "stop"
                chunk = {
                    "id": "1",
                    "object": "chat.completion.chunk",
                    "created": 0,
                    "model": "fake",
                    "choices": [{"index": 0, "delta": reply, "finish_reason": finish}],
                }
                stream = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
                self._answer("text/event-stream", stream)

            def _answer(self, kind: str, body: str) -> None:
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, format: str, *args: object) -> None:
                """Keep test output quiet."""

        return Handler
