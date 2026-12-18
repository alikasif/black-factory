"""The order of a release, against a fake host."""

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from black_factory.deploy import release
from black_factory.deploy.release import ReleaseFailed, stage
from black_factory.targets.target import Release, Version

RELEASE = Release(app="web", pull=7, commit="abc")
IMAGE = "image@sha256:1"


@dataclass
class FakeHost:
    added: list[str] = field(default_factory=list)

    def login(self, app: str) -> str:
        return f"login-for-{app}"

    def store_image(self, release: Release, archive: Path) -> str:
        return IMAGE

    def add_version(self, release: Release, image: str, name: str) -> Version:
        self.added.append(f"{name} {image}")
        return Version(name=name, url=f"https://{name}", commit=release.commit)


@dataclass
class Health:
    """Stands in for AppClient: records what was checked, answers ``healthy``."""

    healthy: bool = True
    checked: list[tuple[str, str]] = field(default_factory=list)


@pytest.fixture
def health(monkeypatch: pytest.MonkeyPatch) -> Health:
    seen = Health()

    class _Client:
        def __init__(self, url: str, login: str) -> None:
            seen.checked.append((url, login))

        def wait_healthy(self) -> bool:
            return seen.healthy

    monkeypatch.setattr(release, "AppClient", _Client)
    return seen


def test_the_new_version_and_karens_two_copies_are_added(health: Health) -> None:
    host = FakeHost()

    staged = stage(host, RELEASE, IMAGE)

    assert host.added == [f"pr-7 {IMAGE}", f"pr-7-try1 {IMAGE}", f"pr-7-try2 {IMAGE}"]
    assert staged.new.name == "pr-7"
    assert [copy.name for copy in staged.karen_copies] == ["pr-7-try1", "pr-7-try2"]
    assert health.checked == [("https://pr-7", "login-for-web")]


def test_a_version_that_never_answers_stops_the_release(health: Health) -> None:
    health.healthy = False
    host = FakeHost()

    with pytest.raises(ReleaseFailed, match="web: the new version never answered"):
        stage(host, RELEASE, IMAGE)

    assert host.added == [f"pr-7 {IMAGE}"]
