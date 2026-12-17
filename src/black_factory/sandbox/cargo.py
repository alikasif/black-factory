"""Cargo commands run inside a sandbox."""

from enum import Enum

from black_factory.sandbox.container import CommandResult, Sandbox, SandboxError

_BUILD_TIMEOUT_S = 900
# Sandboxes share their build output. Cargo tells by the files' dates whether it is
# still good, and those come from another clock than its own. So the app itself is
# always built again; the crates it uses are kept.
_FORGET_APP = "cargo clean --quiet --workspace"


class DoneTest(Enum):
    """What a ticket's done test does against the current code."""

    FAILS = "fails"
    PASSES = "passes"
    DOES_NOT_COMPILE = "does_not_compile"


def run_done_test(sandbox: Sandbox, number: int) -> DoneTest:
    """Build and run ``tests/done_<number>.rs`` of the app in the sandbox."""
    target = f"--test done_{number}"
    if _cargo(sandbox, f"{_FORGET_APP} && cargo test {target} --no-run").exit_code:
        return DoneTest.DOES_NOT_COMPILE
    if _cargo(sandbox, f"cargo test {target}").exit_code:
        return DoneTest.FAILS
    return DoneTest.PASSES


def run_checks(sandbox: Sandbox) -> CommandResult:
    """Check format, lint and all tests of the app; stops at the first failure."""
    return _cargo(
        sandbox,
        f"{_FORGET_APP} && cargo fmt --check"
        " && cargo clippy --all-targets -- -D warnings && cargo test",
    )


def fetch_crates(sandbox: Sandbox) -> None:
    """Get ready for a sandbox without a network: download what the app needs."""
    result = _cargo(sandbox, f"cargo fetch --locked && {_FORGET_APP}")
    if result.exit_code:
        raise SandboxError(f"could not download the crates: {result.output}")


def _cargo(sandbox: Sandbox, command: str) -> CommandResult:
    result = sandbox.run(command, _BUILD_TIMEOUT_S)
    if result.timed_out:
        raise SandboxError(f"out of time after {_BUILD_TIMEOUT_S} s: {command}")
    return result
