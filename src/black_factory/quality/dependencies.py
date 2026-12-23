"""Station ``dependencies``: known vulnerabilities, licenses and sources."""

from black_factory.quality.report import StationResult
from black_factory.sandbox.container import Sandbox

_TIMEOUT_S = 600
_SETTINGS = "deny.toml"
_KEEP = 4000  # characters of the tool's output kept in the report


def audit(sandbox: Sandbox) -> StationResult:
    """``cargo deny check`` with the app's own settings.

    Needs the network, for the advisory database; it reads only the lock file
    and runs none of the app's code.
    """
    if sandbox.run(f"test -f {_SETTINGS}", 30).exit_code:
        return StationResult(
            "dependencies", False, True, f"{_SETTINGS} is missing; the owner adds it"
        )
    run = sandbox.run("cargo deny check 2>&1", _TIMEOUT_S)
    passed = run.exit_code == 0 and not run.timed_out
    return StationResult("dependencies", passed, True, run.output[-_KEEP:].strip())
