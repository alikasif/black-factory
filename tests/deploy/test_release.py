"""The order of a release, against a fake host."""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pytest

from black_factory.deploy import release
from black_factory.deploy.release import ReleaseFailed, stage, switch
from black_factory.targets.target import HostError, Release, Version

RELEASE = Release(app="web", pull=7, commit="abc")
IMAGE = "image@sha256:1"


OLD = Version("web-prod--pr-6", "https://pr-6", "old")
NEW = Version("web-prod--pr-7", "https://pr-7", "abc")


@dataclass
class FakeHost:
    added: list[str] = field(default_factory=list)
    live: Version = OLD
    moves: list[str] = field(default_factory=list)
    broken_switch_back: bool = False

    def address(self, app: str) -> str:
        return f"https://{app}-live"

    def live_version(self, app: str) -> Version:
        return self.live

    def find_version(self, app: str, name: str) -> Version | None:
        return None

    def switch_off(self, app: str, version: Version) -> None:
        pass

    def send_traffic(self, app: str, version: Version) -> None:
        if self.broken_switch_back and version == OLD:
            raise HostError("Azure refused")
        self.moves.append(version.name)
        self.live = version

    def login(self, app: str) -> str:
        return f"login-for-{app}"

    def server_errors(self, app: str, version: Version, since: datetime) -> int:
        return 0  # the watch itself is replaced; see ``watch``

    def store_image(self, release: Release, archive: Path) -> str:
        return IMAGE

    def add_version(self, release: Release, image: str, name: str) -> Version:
        self.added.append(f"{name} {image}")
        return Version(name=name, url=f"https://{name}", commit=release.commit)


@dataclass
class Watch:
    """Stands in for the watch window: records what was watched, answers ``errors``."""

    errors: int = 0
    unreadable: bool = False
    watched: list[tuple[str, str, int]] = field(default_factory=list)


@pytest.fixture(autouse=True)
def watch(monkeypatch: pytest.MonkeyPatch) -> Watch:
    seen = Watch()

    def _watch(target: object, app: str, version: Version, minutes: int) -> int:
        seen.watched.append((app, version.name, minutes))
        if seen.unreadable:
            raise HostError("no permission to read metrics")
        return seen.errors

    monkeypatch.setattr(release, "watch_errors", _watch)
    return seen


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


def test_the_new_version_and_a_copy_for_each_tester_are_added(health: Health) -> None:
    host = FakeHost()

    staged = stage(host, RELEASE, IMAGE)

    copies = ["try1", "try2", "contract", "uat"]
    assert host.added == [f"pr-7 {IMAGE}", *(f"pr-7-{c} {IMAGE}" for c in copies)]
    assert staged.new.name == "pr-7"
    assert {role: copy.name for role, copy in staged.copies.items()} == {
        role: f"pr-7-{role}" for role in copies
    }
    assert health.checked == [("https://pr-7", "login-for-web")]


def test_a_version_that_never_answers_stops_the_release(health: Health) -> None:
    health.healthy = False
    host = FakeHost()

    with pytest.raises(ReleaseFailed, match="web: the new version never answered"):
        stage(host, RELEASE, IMAGE)

    assert host.added == [f"pr-7 {IMAGE}"]


def _never_older(new: str, live: str) -> bool:
    return False


def test_her_go_moves_all_traffic_to_the_new_version(
    health: Health, watch: Watch
) -> None:
    host = FakeHost()

    switch(host, RELEASE, NEW, _never_older)

    assert host.moves == ["web-prod--pr-7"]
    assert health.checked == [("https://web-live", "login-for-web")]
    assert watch.watched == [("web", "web-prod--pr-7", 10)]


def test_server_errors_in_the_watch_window_bring_the_old_version_back(
    health: Health, watch: Watch
) -> None:
    watch.errors = 2
    host = FakeHost()

    with pytest.raises(
        ReleaseFailed, match="2 server errors .* previous version is back"
    ):
        switch(host, RELEASE, NEW, _never_older)

    assert host.moves == ["web-prod--pr-7", "web-prod--pr-6"]


def test_nothing_moves_when_prod_already_runs_something_newer(health: Health) -> None:
    host = FakeHost()

    with pytest.raises(ReleaseFailed, match="already runs something newer"):
        switch(host, RELEASE, NEW, lambda new, live: (new, live) == ("abc", "old"))

    assert host.moves == []


def test_the_sample_app_counts_as_older_than_anything(health: Health) -> None:
    host = FakeHost(live=Version("web-prod--first", "https://first", None))

    switch(host, RELEASE, NEW, lambda new, live: True)

    assert host.moves == ["web-prod--pr-7"]


def test_a_failed_check_after_the_switch_brings_the_old_version_back(
    health: Health,
) -> None:
    health.healthy = False
    host = FakeHost()

    with pytest.raises(ReleaseFailed, match="the previous version is back"):
        switch(host, RELEASE, NEW, _never_older)

    assert host.moves == ["web-prod--pr-7", "web-prod--pr-6"]


def test_a_version_that_cannot_be_watched_does_not_keep_the_traffic(
    health: Health, watch: Watch
) -> None:
    watch.unreadable = True
    host = FakeHost()

    with pytest.raises(
        ReleaseFailed, match="could not read .* previous version is back"
    ):
        switch(host, RELEASE, NEW, _never_older)

    assert host.moves == ["web-prod--pr-7", "web-prod--pr-6"]


def test_a_failed_switch_back_says_so(health: Health) -> None:
    health.healthy = False
    host = FakeHost(broken_switch_back=True)

    with pytest.raises(ReleaseFailed, match="could not switch back"):
        switch(host, RELEASE, NEW, _never_older)
