"""``black-factory open``: the private app on this PC, with the owner's login added."""

import time
import urllib.error
import urllib.request
from collections.abc import Callable
from functools import partial
from http.client import HTTPResponse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from black_factory.targets.container_apps.account import (
    GROUP,
    Account,
    audience,
    copy_name,
)
from black_factory.targets.container_apps.az import az, az_json

_RENEW_BEFORE = 300  # seconds before a login runs out
# Set by each side's own connection, never passed on.
_HOP_BY_HOP = {"connection", "keep-alive", "transfer-encoding", "upgrade", "host"}


class Login:
    """A login fetched when needed, and fetched again shortly before it runs out."""

    def __init__(
        self,
        fetch: Callable[[], tuple[str, float]],
        now: Callable[[], float] = time.time,
    ) -> None:
        self._fetch = fetch
        self._now = now
        self._token = ""
        self._expires = 0.0

    def __call__(self) -> str:
        if self._now() > self._expires - _RENEW_BEFORE:
            self._token, self._expires = self._fetch()
        return self._token


def open_app(account: Account, app: str, port: int) -> None:
    """Serve ``app``'s live copy at ``localhost:port`` until Ctrl+C."""
    host = az(
        "containerapp",
        "show",
        "--name",
        copy_name(app),
        "--resource-group",
        GROUP,
        "--subscription",
        account.subscription,
        "--query",
        "properties.configuration.ingress.fqdn",
        "--output",
        "tsv",
    )
    login = Login(partial(_owner_login, audience(account.tenant, app)))
    server = make_server(f"https://{host.strip()}", login, port)
    print(f"{app} is at http://localhost:{port} (Ctrl+C to stop)")
    with server:
        server.serve_forever()


def make_server(
    address: str, login: Callable[[], str], port: int
) -> ThreadingHTTPServer:
    """A forwarder on this PC only, sending each request on to ``address``."""

    class Forward(_Forward):
        target = address

        def login(self) -> str:
            return login()

    return ThreadingHTTPServer(("127.0.0.1", port), Forward)


def _owner_login(scope_of: str) -> tuple[str, float]:
    login = az_json(
        "account", "get-access-token", "--scope", f"{scope_of}/user_impersonation"
    )
    return login["accessToken"], float(login["expires_on"])


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect goes back to the caller as it is."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class _Forward(BaseHTTPRequestHandler):
    """Sends each request on to ``target`` with a login; ``make_server`` sets both."""

    target = ""

    def login(self) -> str:
        raise NotImplementedError

    def _forward(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        request = urllib.request.Request(
            self.target + self.path,  # joined as text: stays on the app's host
            data=self.rfile.read(length) if length else None,
            method=self.command,
        )
        for name, value in self.headers.items():
            if name.lower() not in _HOP_BY_HOP | {"authorization"}:
                request.add_header(name, value)
        request.add_header("Authorization", f"Bearer {self.login()}")
        try:
            answer: HTTPResponse = _OPENER.open(request, timeout=60)
        except urllib.error.HTTPError as error:  # 3xx, 4xx and 5xx carry an answer
            self._answer(error.code, error.headers.items(), error.read())
            return
        with answer:
            self._answer(answer.status, answer.getheaders(), answer.read())

    def _answer(self, status: int, headers: list[tuple[str, str]], body: bytes) -> None:
        self.send_response(status)
        for name, value in headers:
            if name.lower() not in _HOP_BY_HOP | {"content-length"}:
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _forward
