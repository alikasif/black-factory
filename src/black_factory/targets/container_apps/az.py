"""The only place that starts ``az``, Azure's command line, with the owner's login."""

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from black_factory.targets.target import HostError


class AzError(HostError):
    """Azure refused a request, or ``az`` is missing."""


def command() -> list[str]:
    """How to start ``az`` on this machine."""
    program = shutil.which("az")  # finds az.cmd on Windows, which "az" alone does not
    if program is None:
        raise AzError("az is not installed or not on PATH; see the README")
    python = Path(program).parent.parent / "python.exe"
    if program.lower().endswith(".cmd") and python.exists():
        # az.cmd starts this Python inside ( ... ) for cmd.exe, where a ")" in an
        # argument, as in a Microsoft Graph URL, ends the block early.
        return [str(python), "-IBm", "azure.cli"]
    return [program]


def az(*args: str) -> str:
    """Run one ``az`` command and return what it printed."""
    done = subprocess.run(
        [*command(), *args, "--only-show-errors"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        # A missing extension would otherwise wait for an answer nobody gives.
        env={**os.environ, "AZURE_EXTENSION_USE_DYNAMIC_INSTALL": "no"},
    )
    if done.returncode != 0:
        raise AzError(f"az {' '.join(args[:3])} failed: {done.stderr.strip()}")
    return done.stdout


def az_json(*args: str) -> Any:
    """Run one ``az`` command and read its answer as JSON."""
    return json.loads(az(*args, "--output", "json"))


@contextmanager
def json_file(body: dict[str, Any]) -> Generator[Path]:
    """``body`` in a file for as long as it is needed, for options that take one.

    JSON goes through a file, so no shell on any machine can change it.
    """
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "body.json"
        file.write_text(json.dumps(body), encoding="utf-8")
        yield file


def send(method: str, url: str, body: dict[str, Any], prefer: str = "") -> None:
    """Send ``body`` to an Azure or Microsoft Graph ``url``."""
    headers = ("--headers", "Content-Type=application/json")
    if prefer:
        headers = (*headers, f"Prefer={prefer}")
    with json_file(body) as file:
        az("rest", "--method", method, "--url", url, "--body", f"@{file}", *headers)
