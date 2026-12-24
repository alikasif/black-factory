"""Station ``mutation``: changed code the tests do not notice when it is altered."""

from collections.abc import Mapping

from black_factory.quality.report import StationResult
from black_factory.sandbox.container import Sandbox

_TIMEOUT_S = 900
_DIFF = "/tmp/change.diff"
_OUT = "/tmp/mutants"  # cargo-mutants writes its lists to mutants.out in here
_FINISHED = (0, 2, 3)  # every mutant tried: none missed, some missed, some hung
_KEEP = 4000  # characters of the tool's output kept when it could not finish
_SHOWN = 30  # missed mutants listed at most


def run_mutants(sandbox: Sandbox, diff: str, blocking: bool) -> StationResult:
    """``cargo mutants`` on the functions ``diff`` touches; paths inside the app.

    Each mutant is a small deliberate bug; the tests should fail on every one.
    """
    if not diff.strip():
        return StationResult("mutation", True, blocking, "nothing changed")
    sandbox.run(f"cat > {_DIFF}", 30, stdin=diff)
    command = (
        f"CARGO_NET_OFFLINE=true cargo mutants --in-diff {_DIFF}"
        f" --output {_OUT} --no-shuffle 2>&1"
    )
    run = sandbox.run(command, _TIMEOUT_S)
    if run.timed_out or run.exit_code not in _FINISHED:
        text = f"cargo mutants could not finish:\n{run.output[-_KEEP:].strip()}"
        return StationResult("mutation", False, blocking, text)
    found = {
        outcome: _read_list(sandbox, outcome)
        for outcome in ("caught", "missed", "timeout", "unviable")
    }
    return judge_mutants(found, blocking)


def _read_list(sandbox: Sandbox, outcome: str) -> list[str]:
    """The mutants with ``outcome``.

    With no mutant at all, cargo-mutants writes no list: a missing list is empty,
    not its error message.
    """
    path = f"{_OUT}/mutants.out/{outcome}.txt"
    listed = sandbox.run(f"if [ -f {path} ]; then cat {path}; fi", 30).output
    return listed.strip().splitlines()


def judge_mutants(found: Mapping[str, list[str]], blocking: bool) -> StationResult:
    """The report from the mutants of each outcome; any missed one fails.

    A mutant that made the tests hang counts as noticed: a hang fails the build too.
    """
    missed = found["missed"]
    total = sum(len(mutants) for mutants in found.values())
    text = (
        f"{total} mutants: {len(found['caught'])} caught, {len(missed)} missed,"
        f" {len(found['timeout'])} timed out, {len(found['unviable'])} did not build"
    )
    if missed:
        text += "\nno test failed on:\n" + "\n".join(missed[:_SHOWN])
    return StationResult("mutation", not missed, blocking, text)
