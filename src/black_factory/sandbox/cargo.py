"""Cargo commands run inside a sandbox."""

from enum import Enum

from black_factory.sandbox.container import CommandResult, Sandbox, SandboxError

_BUILD_TIMEOUT_S = 900


class DoneTest(Enum):
    """What a ticket's done test does against the current code."""

    FAILS = "fails"
    PASSES = "passes"
    DOES_NOT_COMPILE = "does_not_compile"


def run_done_test(sandbox: Sandbox, number: int) -> DoneTest:
    """Build and run ``tests/done_<number>.rs`` of the app in the sandbox."""
    target = f"--test done_{number}"
    if _cargo(sandbox, f"cargo test {target} --no-run").exit_code:
        return DoneTest.DOES_NOT_COMPILE
    if _cargo(sandbox, f"cargo test {target}").exit_code:
        return DoneTest.FAILS
    return DoneTest.PASSES


def run_checks(sandbox: Sandbox) -> CommandResult:
    """Check format, lint and all tests of the app; stops at the first failure."""
    return _cargo(
        sandbox,
        "cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test",
    )


def fetch_crates(sandbox: Sandbox) -> None:
    """Download what the app needs, so that it can be built without a network."""
    result = _cargo(sandbox, "cargo fetch --locked")
    if result.exit_code:
        raise SandboxError(f"could not download the crates: {result.output}")


def _cargo(sandbox: Sandbox, command: str) -> CommandResult:
    result = sandbox.run(command, _BUILD_TIMEOUT_S)
    if result.timed_out:
        raise SandboxError(f"out of time after {_BUILD_TIMEOUT_S} s: {command}")
    return result
