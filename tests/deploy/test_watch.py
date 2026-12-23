"""The watch window, against a host whose error counts are scripted."""

from dataclasses import dataclass, field
from datetime import datetime

from black_factory.deploy.watch import watch_errors
from black_factory.targets.target import Version

NEW = Version("web-prod--pr-7", "https://pr-7", "abc")


@dataclass
class Counts:
    """Answers each read with the next count; records what was asked."""

    answers: list[int]
    asked: list[tuple[str, str, datetime]] = field(default_factory=list)

    def server_errors(self, app: str, version: Version, since: datetime) -> int:
        self.asked.append((app, version.name, since))
        return self.answers[len(self.asked) - 1]


def test_a_quiet_window_reads_every_minute_and_past_the_end() -> None:
    """Counts arrive late, so reads go on a few minutes after the window."""
    host = Counts([0] * 13)
    waits: list[int] = []

    assert watch_errors(host, "web", NEW, 10, waits.append) == 0

    assert waits == [60] * 13
    assert {(app, name) for app, name, _ in host.asked} == {("web", NEW.name)}
    assert len({since for _, _, since in host.asked}) == 1  # all from the switch on


def test_the_first_errors_end_the_watch() -> None:
    host = Counts([0, 0, 3, 0])
    waits: list[int] = []

    assert watch_errors(host, "web", NEW, 10, waits.append) == 3

    assert waits == [60] * 3
