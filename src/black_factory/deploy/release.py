"""The order of a release: add, check, and later switch and switch back."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import NoReturn

from black_factory.deploy.app_client import AppClient
from black_factory.deploy.watch import watch_errors
from black_factory.targets.target import HostError, Release, Target, Version

WATCH_MINUTES = 10  # after the switch; any server error moves traffic back


class ReleaseFailed(Exception):
    """A release stopped; the message says where, and what runs now."""


@dataclass(frozen=True)
class Staged:
    """A new version without traffic, and Karen's two copies of it."""

    new: Version
    karen_copies: tuple[Version, Version]


def stage(target: Target, release: Release, image: str) -> Staged:
    """Add the new version without traffic, check it, then add Karen's copies.

    Her copies are separate, so her test notes never reach the version that later
    gets traffic, and each of her two tries starts empty.
    """
    name = f"pr-{release.pull}"
    new = target.add_version(release, image, name)
    if not AppClient(new.url, target.login(release.app)).wait_healthy():
        raise ReleaseFailed(
            f"{release.app}: the new version never answered /health; "
            "the previous one still has all traffic"
        )
    copies = tuple(target.add_version(release, image, f"{name}-try{n}") for n in (1, 2))
    return Staged(new, (copies[0], copies[1]))


def switch(
    target: Target,
    release: Release,
    new: Version,
    is_older: Callable[[str, str], bool],
) -> None:
    """After Karen's go: all traffic to ``new``, and back if it fails right after.

    Right after: ``/health`` fails, or it answers any server error in the watch.

    ``is_older(a, b)``: whether commit ``a`` came before commit ``b`` on main.
    """
    app = release.app
    before = target.live_version(app)
    if before.commit is not None and is_older(release.commit, before.commit):
        raise ReleaseFailed(f"{app}: prod already runs something newer; nothing moved")
    target.send_traffic(app, new)
    if not AppClient(target.address(app), target.login(app)).wait_healthy():
        _switch_back(target, app, before, "the new version failed after the switch")
    try:
        errors = watch_errors(target, app, new, WATCH_MINUTES)
    except HostError as error:
        reason = f"could not read the new version's error counts ({error})"
        _switch_back(target, app, before, reason)
    if errors:
        reason = f"{errors} server errors in the watch after the switch"
        _switch_back(target, app, before, reason)


def _switch_back(target: Target, app: str, before: Version, reason: str) -> NoReturn:
    try:
        target.send_traffic(app, before)
    except HostError as error:
        raise ReleaseFailed(
            f"{app}: {reason}, and it could not switch back to {before.name}: {error}"
        ) from error
    raise ReleaseFailed(f"{app}: {reason}; the previous version is back")
