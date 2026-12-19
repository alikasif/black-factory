"""Requests to a private app's version, against a fake app on this PC."""

import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pytest

from black_factory.deploy import app_client
from black_factory.deploy.app_client import AppClient


class _App(BaseHTTPRequestHandler):
    """Answers 503 ``starting`` times, then 200 with the login it got."""

    starting = 0
    seen: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        _App.seen.append(f"{self.path} {self.headers['Authorization']}")
        status = 503 if len(_App.seen) <= _App.starting else 200
        self.send_response(status)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setattr(app_client, "_PAUSE", 0)
    monkeypatch.setattr(app_client, "_HEALTHY_WITHIN_S", 1)
    _App.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address[:2]
    yield f"http://{host!s}:{port}"
    server.shutdown()


def test_healthy_once_health_answers_200(app: str) -> None:
    _App.starting = 2  # a version that scaled to zero answers 503 while it starts

    assert AppClient(app, "login").wait_healthy()
    assert _App.seen == ["/health Bearer login"] * 3


def test_not_healthy_if_it_never_answers_200(app: str) -> None:
    _App.starting = 10**9  # never, however fast the machine asks

    assert not AppClient(app, "login").wait_healthy()
    assert len(_App.seen) > 1  # it kept asking until the deadline


class _Echo(BaseHTTPRequestHandler):
    """Answers with what it got; ``/moved`` redirects, ``/big`` is huge."""

    def do_GET(self) -> None:
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "http://example.invalid/")
            self.end_headers()
            return
        body = b"a" * 50_000 if self.path == "/big" else self.path.encode()
        self._answer(200, "text/plain", body)

    def do_POST(self) -> None:
        sent = self.rfile.read(int(self.headers["Content-Length"]))
        kind = self.headers["Content-Type"]
        self._answer(201, "application/json", f"{kind} {sent.decode()}".encode())

    def _answer(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def echo() -> Iterator[AppClient]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Echo)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address[:2]
    yield AppClient(f"http://{host!s}:{port}", "secret-login")
    server.shutdown()


def test_call_app_returns_status_type_and_body(echo: AppClient) -> None:
    answer = echo.call_app("POST", "/notes", '{"text":"x"}')

    assert answer == (
        'status 201\ncontent-type: application/json\n\napplication/json {"text":"x"}'
    )


def test_a_path_that_does_not_start_with_a_slash_is_refused(echo: AppClient) -> None:
    assert echo.call_app("GET", "http://example.invalid/") == (
        "refused: the path must start with /"
    )


def test_a_path_cannot_leave_the_app(echo: AppClient) -> None:
    """The echo answers, so the request reached the app, not example.invalid."""
    assert echo.call_app("GET", "//example.invalid/x").endswith("example.invalid/x")


def test_a_redirect_is_returned_not_followed(echo: AppClient) -> None:
    assert echo.call_app("GET", "/moved").startswith("status 302\n")


def test_a_huge_answer_is_cut(echo: AppClient) -> None:
    answer = echo.call_app("GET", "/big")

    assert len(answer) < 20_200
    assert answer.endswith("[... cut at 20000 characters]")


def test_the_login_is_never_in_an_answer(echo: AppClient) -> None:
    assert "secret-login" not in echo.call_app("GET", "/anything")


class _Silent(BaseHTTPRequestHandler):
    """Takes the request and never answers in time, like a version still starting."""

    def do_GET(self) -> None:
        time.sleep(1)

    def log_message(self, format: str, *args: object) -> None:
        pass


def test_a_version_that_never_answers_is_not_healthy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app_client, "_PAUSE", 0)
    monkeypatch.setattr(app_client, "_HEALTHY_WITHIN_S", 0.5)
    monkeypatch.setattr(app_client, "_HEALTH_WAIT_S", 0.2)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Silent)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address[:2]
    started = time.monotonic()
    try:
        assert not AppClient(f"http://{host!s}:{port}", "login").wait_healthy()
        assert time.monotonic() - started < 2  # the deadline holds, however slow
    finally:
        server.shutdown()
