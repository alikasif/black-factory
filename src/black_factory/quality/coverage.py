"""Station ``coverage``: how many of the changed lines the tests run."""

from collections.abc import Mapping

from black_factory.quality.report import StationResult
from black_factory.sandbox.container import Sandbox

_TIMEOUT_S = 900
_REPORT = "/tmp/lcov.info"
_ROOT = "/work/"  # where the sandbox holds the app
_SHOWN = 30  # missed lines listed at most


def measure_changed_lines(
    sandbox: Sandbox, changed: Mapping[str, set[int]], floor: float
) -> StationResult:
    """Run every test under ``cargo llvm-cov`` and compare the changed lines.

    The tests start the app's own binary; it writes its counts when it stops.
    """
    command = f"cargo llvm-cov --offline --lcov --output-path {_REPORT} 2>&1"
    run = sandbox.run(command, _TIMEOUT_S)
    if run.exit_code or run.timed_out:
        return StationResult(
            "coverage", False, True, f"the tests failed:\n{run.output}"
        )
    counted, hit, missed = share(
        parse_lcov(sandbox.run(f"cat {_REPORT}", 60).output), changed
    )
    if counted == 0:
        return StationResult("coverage", True, True, "no changed line is code")
    passed = hit / counted >= floor
    text = f"{hit} of {counted} changed lines run by the tests; at least {floor:.0%}"
    if missed:
        text += "\nnever run:\n" + "\n".join(missed[:_SHOWN])
    return StationResult("coverage", passed, True, text)


def parse_lcov(report: str) -> dict[str, dict[int, int]]:
    """Hit counts by line, by path inside the app."""
    hits: dict[str, dict[int, int]] = {}
    current: dict[int, int] = {}
    for line in report.splitlines():
        if line.startswith("SF:"):
            current = hits.setdefault(line[3:].removeprefix(_ROOT), {})
        elif line.startswith("DA:"):
            number, count = line[3:].split(",")[:2]
            current[int(number)] = int(count)
    return hits


def share(
    hits: Mapping[str, Mapping[int, int]], changed: Mapping[str, set[int]]
) -> tuple[int, int, list[str]]:
    """Changed lines that are code, how many ran, and those that never ran."""
    counted, hit, missed = 0, 0, []
    for path in sorted(changed):
        lines = hits.get(path, {})
        for number in sorted(changed[path] & lines.keys()):
            counted += 1
            if lines[number]:
                hit += 1
            else:
                missed.append(f"{path}:{number}")
    return counted, hit, missed
