"""One result per quality station, for the coder, the PR and Karen."""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class StationResult:
    """``blocking`` False: reported, but a failure stops nothing yet."""

    station: str
    passed: bool
    blocking: bool
    text: str


def stops(results: Sequence[StationResult]) -> list[StationResult]:
    """The results that stop the change."""
    return [result for result in results if result.blocking and not result.passed]


def as_text(results: Sequence[StationResult]) -> str:
    """All results, as a report a person or an agent can read."""
    return "\n\n".join(
        f"## {result.station}: {'passed' if result.passed else 'FAILED'}"
        f"{'' if result.blocking else ' (report only)'}\n{result.text}"
        for result in results
    )
