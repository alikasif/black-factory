"""Cargo commands run inside a sandbox."""

from enum import Enum

from black_factory.sandbox.container import Sandbox

_BUILD_TIMEOUT_S = 900


class DoneTest(Enum):
    """What a ticket's done test does against the current code."""

    FAILS = "fails"
    PASSES = "passes"
    DOES_NOT_COMPILE = "does_not_compile"


def run_done_test(sandbox: Sandbox, number: int) -> DoneTest:
    """Build and run ``tests/done_<number>.rs`` of the app in the sandbox."""
    target = f"--test done_{number}"
    if sandbox.run(f"cargo test {target} --no-run", _BUILD_TIMEOUT_S).exit_code:
        return DoneTest.DOES_NOT_COMPILE
    if sandbox.run(f"cargo test {target}", _BUILD_TIMEOUT_S).exit_code:
        return DoneTest.FAILS
    return DoneTest.PASSES
