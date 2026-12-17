from pathlib import Path

import pytest

from black_factory.github.gh import GhError
from black_factory.github.runs import Progress
from black_factory.repo.clone import Clone
from black_factory.runner import loop
from black_factory.runner.loop import AlreadyRunning, Factory, only_one
from black_factory.runner.work import Outcome
from black_factory.settings.runner import RunnerSettings
from black_factory.tickets.ticket import Issue
from tests.runner.conftest import FakeGitHub

ISSUE = Issue(7, "owner", "body")
SETTINGS = RunnerSettings("key", "token", "fake/coder", "fake/reviewer")


@pytest.fixture
def worked(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The tickets worked on; the work itself has its own tests."""
    numbers: list[int] = []

    def work_ticket(issue: Issue, *_: object) -> Outcome:
        numbers.append(issue.number)
        return Outcome.MERGED

    monkeypatch.setattr(loop, "work_ticket", work_ticket)
    monkeypatch.setattr(loop, "read_spent", lambda key: 1.5)
    return numbers


@pytest.fixture
def factory(clone: Clone, tmp_path: Path) -> Factory:
    return Factory("owner/repo", clone, SETTINGS, tmp_path / "runs", lambda: None)


def test_takes_one_ticket_at_a_time(
    factory: Factory, github: FakeGitHub, worked: list[int]
) -> None:
    github.ready = [ISSUE, Issue(8, "owner", "body")]

    assert factory.work_next()
    assert worked == [7]
    assert factory.work_next()
    assert worked == [7, 8]
    assert not factory.work_next()


def test_a_ticket_stopped_before_its_pr_goes_to_the_owner(
    factory: Factory, github: FakeGitHub, worked: list[int]
) -> None:
    github.working = [ISSUE]

    factory.work_next()

    assert github.labels == ["ready-for-human"]
    assert "stopped" in github.comments[0]
    assert worked == []


@pytest.mark.parametrize(
    ("progress", "label"),
    [(Progress.MERGED, "none"), (Progress.BLOCKED, "ready-for-human")],
)
def test_a_ticket_stopped_after_its_pr_is_followed_to_the_end(
    factory: Factory,
    github: FakeGitHub,
    clone: Clone,
    tmp_path: Path,
    progress: Progress,
    label: str,
) -> None:
    clone.start_branch("ticket/7")
    (clone.folder / "x.txt").write_text("x")
    commit = clone.commit("x")
    clone.push_branch("ticket/7")
    clone.start_branch("ticket/99")
    github.working, github.open_pull, github.progress = [ISSUE], 70, [progress]

    factory.work_next()

    assert github.labels == [label]
    assert github.commits == [commit]


def test_an_error_does_not_stop_the_factory(
    factory: Factory,
    github: FakeGitHub,
    worked: list[int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Stop(Exception):
        pass

    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 2:
            raise Stop

    def fail_once() -> None:
        factory.prepare = lambda: None
        raise GhError("no internet")

    factory.prepare = fail_once
    github.ready = [ISSUE]
    monkeypatch.setattr(loop.time, "sleep", sleep)

    def ready_again(repo: str) -> Issue | None:
        return ISSUE if not worked else None

    monkeypatch.setattr(loop.issues, "next_ready", ready_again)
    with pytest.raises(Stop):
        factory.run_forever()

    assert worked == [7]


def test_nothing_is_marked_as_working_if_the_pc_is_not_ready(
    factory: Factory, github: FakeGitHub, worked: list[int]
) -> None:
    def fail() -> None:
        raise GhError("Docker is not running")

    factory.prepare = fail
    github.ready = [ISSUE]

    with pytest.raises(GhError):
        factory.work_next()

    assert github.labels == []
    assert worked == []


def test_each_ticket_gets_a_log_and_a_line_with_its_cost(
    factory: Factory,
    github: FakeGitHub,
    worked: list[int],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    spent = iter([1.5, 1.75])
    monkeypatch.setattr(loop, "read_spent", lambda key: next(spent))
    github.ready = [ISSUE]

    factory.work_next()

    (log,) = (tmp_path / "runs").glob("7-*.log")
    assert log.exists()
    header, line = (tmp_path / "runs" / "costs.csv").read_text().splitlines()
    assert header == "ticket,started,minutes,outcome,dollars"
    assert line.startswith("7,")
    assert line.endswith(",merged,0.2500")


def test_only_one_factory_can_run() -> None:
    with only_one(), pytest.raises(AlreadyRunning), only_one():
        pass
    with only_one():
        pass
