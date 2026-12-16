"""One ticket from start to finish: real git, Docker and Goose, fake GitHub."""

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from black_factory.agents import goose
from black_factory.github import issues, pulls, runs
from black_factory.github.runs import Progress
from black_factory.repo.clone import Clone
from black_factory.runner.work import Outcome, work_ticket
from black_factory.settings.runner import RunnerSettings
from black_factory.tickets.ticket import Issue
from tests.fake_model import FakeModel, Reply, call

pytestmark = [
    pytest.mark.docker,
    pytest.mark.usefixtures("sandbox_image", "goose_image"),
]

FIXTURES = Path(__file__).parents[1] / "fixtures"
SETTINGS = RunnerSettings("key", "token", "fake/coder", "fake/reviewer")
DONE_TEST = """mod common;

#[test]
fn notes_start_empty() {
    let server = common::start();
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}"""
BODY = f"""### App

notes-api

### What and why

List the notes.

### Plan item

Slice 1

### Done test

```rust
{DONE_TEST}
```
"""
OLD = 'Router::new().route("/health", get(health))'
NEW = """Router::new()
        .route("/health", get(health))
        .route("/notes", get(async || "[]"))"""
CODE = call("sandbox__replace_text", path="src/main.rs", old=OLD, new=NEW)
WEAKEN = call("sandbox__write_file", path="tests/done_7.rs", content="// gone\n")
FINISHED = call("final_output", summary="Did it.")
NOTHING = call("final_output", findings=[])


@dataclass
class FakeGitHub:
    """Remembers what the factory did; stands in for issues, pulls and runs."""

    progress: Progress = Progress.MERGED
    labels: list[str] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)
    pull_requests: list[str] = field(default_factory=list)
    auto_merge: bool = False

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

    def wait_for_merge(self, repo: str, pull: int, commit: str) -> Progress:
        return self.progress


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    fake = FakeGitHub()
    monkeypatch.setattr(issues, "set_label", fake.set_label)
    monkeypatch.setattr(issues, "comment", fake.comment)
    monkeypatch.setattr(pulls, "open_or_update", fake.open_or_update)
    monkeypatch.setattr(pulls, "stop_auto_merge", fake.stop_auto_merge)
    monkeypatch.setattr(runs, "wait_for_merge", fake.wait_for_merge)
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
        _git(seed, *args)
    _git(tmp_path, "clone", "--bare", "seed", "origin.git")
    return Clone(tmp_path / "clone", (tmp_path / "origin.git").as_uri())


def _work(
    clone: Clone, monkeypatch: pytest.MonkeyPatch, *replies: Reply, body: str = BODY
) -> Outcome:
    model = FakeModel(*replies)
    monkeypatch.setattr(goose, "OPENROUTER", model.url)
    with model:
        return work_ticket(Issue(7, "owner", body), "owner/repo", clone, SETTINGS)


def test_a_ticket_is_coded_reviewed_pushed_and_merged(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    outcome = _work(clone, monkeypatch, CODE, WEAKEN, FINISHED, NOTHING)

    assert outcome == Outcome.MERGED
    assert github.pull_requests == ["ticket/7"]
    assert github.labels == ["factory-working", "none"]
    origin = tmp_path / "origin.git"
    app = "ticket/7:apps/notes-api"
    assert '"/notes"' in _git(origin, "show", f"{app}/src/main.rs")
    # The coder emptied the done test. The approved one is back.
    assert _git(origin, "show", f"{app}/tests/done_7.rs") == DONE_TEST + "\n"


def test_the_coder_gets_the_reviewers_findings(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    finding = {"file": "src/main.rs", "line": 1, "problem": "no test", "fix": "add"}
    test = call(
        "sandbox__write_file", path="tests/more.rs", content="#[test]\nfn more() {}\n"
    )
    review = call("final_output", findings=[finding])

    outcome = _work(clone, monkeypatch, CODE, FINISHED, review, test, FINISHED, NOTHING)

    assert outcome == Outcome.MERGED
    pushed = _git(
        tmp_path / "origin.git", "show", "ticket/7:apps/notes-api/tests/more.rs"
    )
    assert "fn more" in pushed


def test_code_that_fails_the_checks_twice_goes_to_the_owner(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    outcome = _work(clone, monkeypatch, FINISHED, NOTHING, FINISHED)

    assert outcome == Outcome.NEEDS_HUMAN
    assert github.labels[-1] == "ready-for-human"
    assert github.pull_requests == []
    assert "notes_start_empty" in github.comments[-1]


def test_a_pr_that_is_blocked_goes_to_the_owner(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    github.progress = Progress.BLOCKED

    outcome = _work(clone, monkeypatch, CODE, FINISHED, NOTHING)

    assert outcome == Outcome.NEEDS_HUMAN
    assert github.labels[-1] == "ready-for-human"
    assert not github.auto_merge


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ('"/notes"), (200, "[]"', '"/health"), (200, "ok"', "already passes"),
        ("server.get", "server.no_such_thing", "does not compile"),
        ("notes-api", "ghost", "ghost"),
        ("### Plan item", "### Other", "Plan item"),
    ],
)
def test_a_ticket_that_cannot_be_worked_on_is_turned_down(
    clone: Clone,
    github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    old: str,
    new: str,
    reason: str,
) -> None:
    outcome = _work(clone, monkeypatch, FINISHED, body=BODY.replace(old, new))

    assert outcome == Outcome.TURNED_DOWN
    assert github.labels[-1] == "needs-info"
    assert reason in github.comments[-1]
    assert github.pull_requests == []


def _git(folder: Path, *args: str) -> str:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    done = subprocess.run(
        ["git", *identity, *args], cwd=folder, check=True, capture_output=True
    )
    return done.stdout.decode()
