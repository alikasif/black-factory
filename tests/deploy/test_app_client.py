"""Requests to a private app's version, against a fake app on this PC."""

import threading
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
    _App.starting = 1000

    assert not AppClient(app, "login").wait_healthy()
    assert len(_App.seen) == app_client._TRIES
