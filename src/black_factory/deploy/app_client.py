"""Requests to a private app's version, with a login added."""

import time
import urllib.error
import urllib.request

_HEALTHY_WITHIN_S = 240  # a version that scaled to zero needs a while to start
_HEALTH_WAIT_S = 20  # for one answer to /health
_PAUSE = 10  # seconds between two asks
_MAX_ANSWER = 20_000
_WAIT_S = 60  # for one answer to Karen


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class AppClient:
    """One version of an app, at its own address ``url``."""

    def __init__(self, url: str, login: str) -> None:
        self._url = url
        self._login = login

    @property
    def url(self) -> str:
        return self._url

    @property
    def login(self) -> str:
        """For a tool that sends its own requests; never print it."""
        return self._login

    def wait_healthy(self) -> bool:
        """Whether ``/health`` answers 200 within four minutes."""
        deadline = time.monotonic() + _HEALTHY_WITHIN_S
        while True:
            if self._send("GET", "/health", b"", "", _HEALTH_WAIT_S)[0] == 200:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(_PAUSE)

    def call_app(
        self,
        method: str,
        path: str,
        body: str = "",
        content_type: str = "application/json",
    ) -> str:
        """Send one HTTP request to the running app and return its answer.

        ``path`` starts with "/" and may carry a query, such as "/notes?id=1".
        Returns the status, the content type and the body. A redirect is
        returned, not followed.
        """
        if not path.startswith("/"):
            return "refused: the path must start with /"
        status, kind, answer = self._send(
            method, path, body.encode(), content_type, _WAIT_S
        )
        text = answer.decode("utf-8", errors="replace")
        if len(text) > _MAX_ANSWER:
            text = f"{text[:_MAX_ANSWER]}\n[... cut at {_MAX_ANSWER} characters]"
        return f"status {status}\ncontent-type: {kind}\n\n{text}"

    def _send(
        self, method: str, path: str, body: bytes, content_type: str, wait_s: float
    ) -> tuple[int, str, bytes]:
        request = urllib.request.Request(
            self._url + path,  # joined as text: "//other.host" stays on the app
            data=body or None,
            method=method.upper(),
        )
        request.add_header("Authorization", f"Bearer {self._login}")
        if body:
            request.add_header("Content-Type", content_type)
        try:
            with _OPENER.open(request, timeout=wait_s) as answer:
                return answer.status, answer.headers.get_content_type(), answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers.get_content_type(), error.read()
        except urllib.error.URLError as error:
            return 0, "", f"not reachable: {error.reason}".encode()
        except (TimeoutError, ConnectionError) as error:  # once connected
            return 0, "", f"no answer: {error}".encode()
