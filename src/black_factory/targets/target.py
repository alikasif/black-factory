"""What any host that runs an app must be able to do."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol


class HostError(Exception):
    """The host refused a request or could not be reached."""


@dataclass(frozen=True)
class Release:
    """One app from one merged PR."""

    app: str
    pull: int
    commit: str  # the merge commit


@dataclass(frozen=True)
class Version:
    """One deployed version of an app."""

    name: str
    url: str  # its own address, with or without traffic
    commit: str | None  # None: the host's sample app


class Target(Protocol):
    """A host. Every version it adds gets no traffic until told."""

    def login(self, app: str) -> str:
        """A short login for ``app``'s copy, sent as ``Authorization: Bearer``."""
        ...

    def store_image(self, release: Release, archive: Path) -> str:
        """Store the image in ``archive``; returns it by its fingerprint."""
        ...

    def add_version(self, release: Release, image: str, name: str) -> Version:
        """Add ``image`` as version ``name`` without traffic; reuses one that exists."""
        ...

    def find_version(self, app: str, name: str) -> Version | None:
        """Version ``name`` of ``app``; None if there is none."""
        ...

    def live_version(self, app: str) -> Version:
        """The version that has all of ``app``'s traffic."""
        ...

    def address(self, app: str) -> str:
        """``app``'s own address, which leads to the live version."""
        ...

    def send_traffic(self, app: str, version: Version) -> None:
        """Give all of ``app``'s traffic to ``version``."""
        ...

    def switch_off(self, app: str, version: Version) -> None:
        """Switch ``version`` off; it keeps nothing running and costs nothing."""
        ...

    def server_errors(self, app: str, version: Version, since: datetime) -> int:
        """Requests ``version`` answered with a server error (5xx) since ``since``."""
        ...
