"""The forwarder behind ``black-factory open``, against a fake app on this PC."""

import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from black_factory.targets.container_apps.open import Login, make_server

TOKEN = "fake-login"


class _FakeApp(BaseHTTPRequestHandler):
    """Echoes what arrived; ``/moved`` redirects elsewhere, ``/missing`` is 404."""

    def do_GET(self) -> None:
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "http://example.invalid/")
            self.end_headers()
            return
        self._answer(404 if self.path == "/missing" else 200, b"")

    def do_POST(self) -> None:
        self._answer(201, self.rfile.read(int(self.headers["Content-Length"])))

    def _answer(self, status: int, body: bytes) -> None:
        text = f"{self.command} {self.path} {self.headers['Authorization']} ".encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(text + body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def _start(server: ThreadingHTTPServer) -> str:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address[:2]
    return f"http://{host!s}:{port}"


@pytest.fixture
def forwarder() -> Iterator[str]:
    app = ThreadingHTTPServer(("127.0.0.1", 0), _FakeApp)
    server = make_server(_start(app), lambda: TOKEN, port=0)
    yield _start(server)
    server.shutdown()
    app.shutdown()


def _get(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url) as answer:
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as answer:
        return answer.code, answer.read().decode()


def test_the_login_is_added_to_each_request(forwarder: str) -> None:
    assert _get(f"{forwarder}/notes?x=1") == (200, f"GET /notes?x=1 Bearer {TOKEN} ")


def test_a_body_is_passed_on_and_the_status_comes_back(forwarder: str) -> None:
    request = urllib.request.Request(
        f"{forwarder}/notes", data=b'{"a":1}', method="POST"
    )

    with urllib.request.urlopen(request) as answer:
        assert (answer.status, answer.read()) == (
            201,
            f'POST /notes Bearer {TOKEN} {{"a":1}}'.encode(),
        )


def test_an_error_status_comes_back_as_it_is(forwarder: str) -> None:
    assert _get(f"{forwarder}/missing")[0] == 404


def test_a_redirect_is_not_followed(forwarder: str) -> None:
    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args: object, **kwargs: object) -> None:
            return None

    opener = urllib.request.build_opener(_NoRedirect)
    with pytest.raises(urllib.error.HTTPError) as answer:
        opener.open(f"{forwarder}/moved")

    assert answer.value.code == 302
    assert answer.value.headers["Location"] == "http://example.invalid/"


def test_the_forwarder_listens_on_this_pc_only() -> None:
    server = make_server("http://127.0.0.1:1", lambda: TOKEN, port=0)
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()


def test_a_login_is_reused_until_shortly_before_it_runs_out() -> None:
    clock = [1000.0]
    fetched: list[int] = []

    def fetch() -> tuple[str, float]:
        fetched.append(1)
        return f"login-{len(fetched)}", clock[0] + 3600

    login = Login(fetch, now=lambda: clock[0])
    assert login() == "login-1"
    clock[0] += 3000
    assert login() == "login-1"
    clock[0] += 400
    assert login() == "login-2"
