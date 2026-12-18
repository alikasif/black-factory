"""Requests to a private app's version, with a login added."""

import time
import urllib.error
import urllib.request

_TRIES = 18
_PAUSE = 10  # seconds; a version that scaled to zero answers 503 while it starts


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class AppClient:
    """One version of an app, at its own address ``url``."""

    def __init__(self, url: str, login: str) -> None:
        self._url = url
        self._login = login

    def wait_healthy(self) -> bool:
        """Whether ``/health`` answers 200 within about three minutes."""
        for _ in range(_TRIES):
            if self._status("/health") == 200:
                return True
            time.sleep(_PAUSE)
        return False

    def _status(self, path: str) -> int:
        request = urllib.request.Request(self._url + path)
        request.add_header("Authorization", f"Bearer {self._login}")
        try:
            with _OPENER.open(request, timeout=60) as answer:
                return answer.status
        except urllib.error.HTTPError as error:
            return error.code
        except urllib.error.URLError:
            return 0  # not reachable yet counts as not healthy yet
