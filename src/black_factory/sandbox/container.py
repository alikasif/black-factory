"""One Docker container holding a copy of one app. All app code runs here."""

import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

IMAGE = "black-factory-sandbox"
_WORK = "/work"
_LIMITS = ["--memory", "4g", "--cpus", "4", "--pids-limit", "512"]
_HARDENING = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges"]


class SandboxError(Exception):
    """Docker could not build, start or remove a sandbox."""


@dataclass(frozen=True)
class CommandResult:
    """What one command in the sandbox produced."""

    exit_code: int
    output: str
    timed_out: bool = False


def build_image(image_dir: Path) -> None:
    """Build the sandbox image from ``image_dir``; Docker reuses unchanged layers."""
    _docker("build", "--quiet", "--tag", IMAGE, str(image_dir))


class Sandbox:
    """A container with ``work`` mounted at /work, removed when the block ends.

    Build output and downloaded crates are kept in volumes named after the work
    folder, so the next sandbox for the same app starts warm.
    """

    def __init__(self, work: Path, network: bool) -> None:
        self.name = f"bf-{uuid.uuid4().hex[:12]}"
        self._work = work.resolve()
        self._network = network

    def __enter__(self) -> Self:
        _docker(*self._run_args())
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        _docker("rm", "--force", self.name)

    def run(self, command: str, timeout_s: int) -> CommandResult:
        """Run ``command`` with bash in /work, with stderr merged into stdout."""
        args = [
            "docker",
            "exec",
            self.name,
            "timeout",
            "--kill-after=5",
            str(timeout_s),
            "bash",
            "-c",
            f"exec 2>&1\n{command}",
        ]
        done = subprocess.run(
            args,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return CommandResult(
            exit_code=done.returncode,
            output=done.stdout + done.stderr,
            timed_out=done.returncode in (124, 137),
        )

    def _run_args(self) -> list[str]:
        cache = self._work.name
        args = [
            "run",
            "--detach",
            "--init",
            "--name",
            self.name,
            *_LIMITS,
            *_HARDENING,
            "--mount",
            f"type=bind,source={self._work},target={_WORK}",
            "--volume",
            "bf-registry:/home/agent/.cargo/registry",
            "--volume",
            f"bf-target-{cache}:/target",
        ]
        if not self._network:
            args += ["--network", "none"]
        return [*args, IMAGE, "sleep", "infinity"]


def _docker(*args: str) -> str:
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
