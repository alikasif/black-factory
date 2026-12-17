import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from black_factory.github import issues, pulls, runs
from black_factory.github.runs import Progress
from black_factory.repo.clone import Clone
from black_factory.runner import follow
from black_factory.tickets.ticket import Issue

FIXTURES = Path(__file__).parents[1] / "fixtures"


@dataclass
class FakeGitHub:
    """Remembers what the factory did; stands in for issues, pulls and runs."""

    # What GitHub says each time the factory asks; the last one is repeated.
    progress: list[Progress] = field(default_factory=lambda: [Progress.MERGED])
    report: str | None = None
    on_ask: Callable[[], None] = lambda: None
    commits: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)
    pull_requests: list[str] = field(default_factory=list)
    auto_merge: bool = False
    ready: list[Issue] = field(default_factory=list)
    working: list[Issue] = field(default_factory=list)
    open_pull: int | None = None

    def next_ready(self, repo: str) -> Issue | None:
        return self.ready.pop(0) if self.ready else None

    def find_working(self, repo: str) -> list[Issue]:
        working, self.working = self.working, []
        return working

    def find_open(self, repo: str, branch: str) -> int | None:
        return self.open_pull

    def set_label(self, repo: str, number: int, label: str | None) -> None:
        self.labels.append(label or "none")

    def comment(self, repo: str, number: int, text: str) -> None:
        self.comments.append(text)

    def open_or_update(self, repo: str, branch: str, number: int) -> int:
        self.pull_requests.append(branch)
        self.auto_merge = True
        return 70

    def stop_auto_merge(self, repo: str, pull: int) -> None:
        self.auto_merge = False

    def read_progress(self, repo: str, pull: int, commit: str) -> Progress:
        self.commits.append(commit)
        self.on_ask()
        return self.progress.pop(0) if len(self.progress) > 1 else self.progress[0]

    def read_karen_report(self, repo: str, pull: int, commit: str) -> str | None:
        return self.report


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    fake = FakeGitHub()
    monkeypatch.setattr(issues, "next_ready", fake.next_ready)
    monkeypatch.setattr(issues, "find_working", fake.find_working)
    monkeypatch.setattr(issues, "set_label", fake.set_label)
    monkeypatch.setattr(issues, "comment", fake.comment)
    monkeypatch.setattr(pulls, "find_open", fake.find_open)
    monkeypatch.setattr(pulls, "open_or_update", fake.open_or_update)
    monkeypatch.setattr(pulls, "stop_auto_merge", fake.stop_auto_merge)
    monkeypatch.setattr(pulls, "read_karen_report", fake.read_karen_report)
    monkeypatch.setattr(runs, "read_progress", fake.read_progress)
    monkeypatch.setattr(follow, "POLL_S", 0)
    return fake


@pytest.fixture
def clone(tmp_path: Path) -> Clone:
    seed = tmp_path / "seed"
    shutil.copytree(FIXTURES, seed)
    for args in (
        ["init", "--initial-branch=main"],
        ["add", "."],
        ["commit", "-m", "x"],
    ):
        git(seed, *args)
    git(tmp_path, "clone", "--bare", "seed", "origin.git")
    return Clone(tmp_path / "clone", (tmp_path / "origin.git").as_uri())


def git(folder: Path, *args: str) -> str:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    done = subprocess.run(
        ["git", *identity, *args], cwd=folder, check=True, capture_output=True
    )
    return done.stdout.decode()
