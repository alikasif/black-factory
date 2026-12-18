"""The order of a release: add, check, and later switch and switch back."""

from dataclasses import dataclass

from black_factory.deploy.app_client import AppClient
from black_factory.targets.target import Release, Target, Version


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
