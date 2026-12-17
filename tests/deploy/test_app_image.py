"""``image/app/Dockerfile``: the one recipe that builds every app."""

import http.client
import subprocess
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).parents[2]
PORT = "9123"  # not the app's own default, so PORT must have been used

pytestmark = pytest.mark.docker


@pytest.fixture(scope="module")
def container() -> Iterator[str]:
    """A running container with the test app."""
    name = "test-app-image"
    _docker(
        *("build", "--quiet", "--tag", name, "--build-arg", "APP=notes-api"),
        *("--file", str(REPO / "image" / "app" / "Dockerfile")),
        str(REPO / "tests" / "fixtures" / "apps" / "notes-api"),
    )
    _docker(
        *("run", "--detach", "--rm", "--name", name),
        *("--env", f"PORT={PORT}", "--publish", f"127.0.0.1::{PORT}", name),
    )
    yield name
    _docker("rm", "--force", name)


def test_the_app_answers_on_the_given_port(container: str) -> None:
    address = _docker("port", container, PORT).strip()

    assert _read_when_up(f"http://{address}/health") == "ok"


def test_the_app_does_not_run_as_root(container: str) -> None:
    _, server = _docker("top", container, "-eo", "pid,uid").splitlines()

    assert server.split()[1] != "0"


def _read_when_up(url: str) -> str:
    for _ in range(50):
        try:
            with urllib.request.urlopen(url, timeout=5) as answer:
                return answer.read().decode()
        except (OSError, http.client.HTTPException):
            time.sleep(0.2)
    raise AssertionError(f"no answer from {url}")


def _docker(*args: str) -> str:
    done = subprocess.run(
        ["docker", *args], check=True, capture_output=True, encoding="utf-8"
    )
    return done.stdout
