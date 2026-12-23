"""One Docker container holding a copy of one app. All app code runs here."""

import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

SANDBOX_IMAGE = "black-factory-sandbox"
GOOSE_IMAGE = "black-factory-goose"

PREFIX = "bf-"  # every container of the factory has a name that starts with this

# What every container of the factory is started with.
LOCKED_DOWN = [
    *["--memory", "4g", "--cpus", "4", "--pids-limit", "512"],
    *["--cap-drop", "ALL", "--security-opt", "no-new-privileges"],
]
# Lets a container reach servers on this machine as ``HOST_NAME``.
HOST_NAME = "host.docker.internal"
HOST_ACCESS = ["--add-host", f"{HOST_NAME}:host-gateway"]

_WORK = "/work"


class SandboxError(Exception):
    """Docker could not build, start or remove a sandbox."""


@dataclass(frozen=True)
class CommandResult:
    """What one command in the sandbox produced."""

    exit_code: int
    output: str
    timed_out: bool = False


def build_image(tag: str, image_dir: Path) -> None:
    """Build image ``tag`` from ``image_dir``; Docker reuses unchanged layers."""
    docker("build", "--quiet", "--tag", tag, *_same_user(), str(image_dir))


def build_images(factory: Path) -> None:
    """Build every image the agents need; ``factory`` is a checkout of this repo."""
    build_image(SANDBOX_IMAGE, factory / "image" / "sandbox")
    build_image(GOOSE_IMAGE, factory / "image" / "goose")


def remove_containers(prefix: str) -> None:
    """Remove every container whose name starts with ``prefix``."""
    found = docker("ps", "--all", "--quiet", "--filter", f"name=^{prefix}").split()
    if found:
        docker("rm", "--force", *found)


def listen_address() -> str:
    """An address containers can reach but the home network cannot.

    Docker Desktop passes calls on to 127.0.0.1. Docker on Linux does not, so
    there a server must listen on Docker's own bridge.
    """
    if sys.platform != "linux":
        return "127.0.0.1"
    gateway = "{{(index .IPAM.Config 0).Gateway}}"
    return docker("network", "inspect", "bridge", "--format", gateway).strip()


def _same_user() -> list[str]:
    """On Linux, only the user who owns a mounted folder can write to it."""
    if sys.platform != "win32":
        return ["--build-arg", f"AGENT_UID={os.getuid()}"]
    return []


class Sandbox:
    """A container with ``work`` mounted at /work, removed when the block ends.

    Build output and downloaded crates are kept in volumes named after the work
    folder, so the next sandbox for the same app starts warm.
    """

    def __init__(self, work: Path, network: bool) -> None:
        self.name = f"{PREFIX}{uuid.uuid4().hex[:12]}"
        self._work = work.resolve()
        self._network = network

    def __enter__(self) -> Self:
        docker(*self._run_args())
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        docker("rm", "--force", self.name)

    def run(
        self, command: str, timeout_s: int, stdin: str | None = None
    ) -> CommandResult:
        """Run ``command`` with bash in /work, with stderr merged into stdout."""
        return run_in(self.name, command, timeout_s, stdin)

    def _run_args(self) -> list[str]:
        cache = self._work.name
        args = [
            "run",
            "--detach",
            "--init",
            "--name",
            self.name,
            *LOCKED_DOWN,
            "--mount",
            f"type=bind,source={self._work},target={_WORK}",
            "--volume",
            "bf-registry:/home/agent/.cargo/registry",
            "--volume",
            f"bf-target-{cache}:/target",
        ]
        if not self._network:
            args += ["--network", "none"]
        return [*args, SANDBOX_IMAGE, "sleep", "infinity"]


def run_in(
    name: str, command: str, timeout_s: int, stdin: str | None = None
) -> CommandResult:
    """Run ``command`` with bash in container ``name``; ``stdin`` is its input."""
    args = [
        "docker",
        "exec",
        *(["--interactive"] if stdin is not None else []),
        name,
        "timeout",
        "--kill-after=5",
        str(timeout_s),
        "bash",
        "-c",
        f"exec 2>&1\n{command}",
    ]
    # Bytes, because in text mode Windows would change the line endings.
    done = subprocess.run(
        args,
        input=None if stdin is None else stdin.encode(),
        check=False,
        capture_output=True,
    )
    return CommandResult(
        exit_code=done.returncode,
        output=(done.stdout + done.stderr).decode("utf-8", errors="replace"),
        timed_out=done.returncode in (124, 137),
    )


def docker(*args: str) -> str:
    """Run one docker command and return what it printed."""
    done = subprocess.run(
        ["docker", *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if done.returncode != 0:
        raise SandboxError(f"docker {args[0]} failed: {done.stderr.strip()}")
    return done.stdout
