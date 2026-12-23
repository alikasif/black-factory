"""The watch window: server errors of a new version right after it gets traffic."""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from black_factory.targets.target import Version

# Hosts count requests late (Azure: about 2 minutes), so reads go on this long
# after the window, and the requests of its last minutes count too.
_LATE_MINUTES = 3


class ErrorCounts(Protocol):
    """The part of a host the watch needs."""

    def server_errors(self, app: str, version: Version, since: datetime) -> int: ...


def watch_errors(
    target: ErrorCounts,
    app: str,
    version: Version,
    minutes: int,
    sleep: Callable[[int], object] = time.sleep,
) -> int:
    """The server errors (5xx) of ``version`` from now on, read once a minute.

    Returns at the first read that finds any; 0 if the window stays quiet.
    """
    since = datetime.now(UTC)
    for _ in range(minutes + _LATE_MINUTES):
        sleep(60)
        if errors := target.server_errors(app, version, since):
            return errors
    return 0
