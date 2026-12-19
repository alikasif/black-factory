"""One ticket from start to finish: real git, Docker and Goose, fake GitHub."""

from pathlib import Path

import pytest

from black_factory.agents import goose
from black_factory.github.runs import Progress
from black_factory.repo.clone import Clone
from black_factory.runner.work import Outcome, work_ticket
from black_factory.settings.runner import RunnerSettings
from black_factory.tickets.ticket import Issue
from tests.fake_model import FakeModel, call
from tests.runner.conftest import FakeGitHub, git

pytestmark = [
    pytest.mark.docker,
    pytest.mark.usefixtures("sandbox_image", "goose_image"),
]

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
MORE_TEST = "#[test]\nfn more() {}\n"
MORE = call("sandbox__write_file", path="tests/more.rs", content=MORE_TEST)
MAIN_RS = "apps/notes-api/src/main.rs"


def _work(
    clone: Clone, monkeypatch: pytest.MonkeyPatch, model: FakeModel, body: str = BODY
) -> Outcome:
    monkeypatch.setattr(goose, "OPENROUTER", model.url)
    with model:
        return work_ticket(Issue(7, "owner", body), "owner/repo", clone, SETTINGS)


def test_a_ticket_is_coded_reviewed_pushed_and_merged(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    outcome = _work(clone, monkeypatch, FakeModel(CODE, WEAKEN, FINISHED, NOTHING))

    assert outcome == Outcome.MERGED
    assert github.pull_requests == ["ticket/7"]
    assert github.labels == ["factory-working", "none"]
    origin = tmp_path / "origin.git"
    app = "ticket/7:apps/notes-api"
    assert '"/notes"' in git(origin, "show", f"{app}/src/main.rs")
    # The coder emptied the done test. The approved one is back.
    assert git(origin, "show", f"{app}/tests/done_7.rs") == DONE_TEST + "\n"


def test_the_coder_gets_the_reviewers_findings(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    finding = {"file": "src/main.rs", "line": 1, "problem": "no test", "fix": "add"}
    review = call("final_output", findings=[finding])

    outcome = _work(
        clone,
        monkeypatch,
        FakeModel(CODE, FINISHED, review, MORE, FINISHED, NOTHING),
    )

    assert outcome == Outcome.MERGED
    pushed = git(
        tmp_path / "origin.git", "show", "ticket/7:apps/notes-api/tests/more.rs"
    )
    assert "fn more" in pushed


def test_code_that_fails_the_checks_twice_goes_to_the_owner(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    outcome = _work(clone, monkeypatch, FakeModel(FINISHED, NOTHING, FINISHED))

    assert outcome == Outcome.NEEDS_HUMAN
    assert github.labels[-1] == "ready-for-human"
    assert github.pull_requests == []
    assert "notes_start_empty" in github.comments[-1]


def test_a_pr_that_is_blocked_goes_to_the_owner(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    github.progress = [Progress.BLOCKED]

    outcome = _work(clone, monkeypatch, FakeModel(CODE, FINISHED, NOTHING))

    assert outcome == Outcome.NEEDS_HUMAN
    assert github.labels[-1] == "ready-for-human"
    assert not github.auto_merge


def test_karens_no_gets_a_second_try_with_her_report(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    github.progress = [Progress.BLOCKED, Progress.MERGED]
    github.report = "contradicted: there must be one more test"
    model = FakeModel(CODE, FINISHED, NOTHING, MORE, FINISHED, NOTHING)

    outcome = _work(clone, monkeypatch, model)

    assert outcome == Outcome.MERGED
    assert github.pull_requests == ["ticket/7", "ticket/7"]
    first, second = github.commits
    assert first != second
    told = [str(request["messages"]) for request in model.requests]
    assert any("there must be one more test" in text for text in told)


def test_karens_second_no_is_final(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    github.progress = [Progress.BLOCKED]
    github.report = "contradicted: something"

    outcome = _work(
        clone,
        monkeypatch,
        FakeModel(CODE, FINISHED, NOTHING, MORE, FINISHED, NOTHING),
    )

    assert outcome == Outcome.NEEDS_HUMAN
    assert len(github.pull_requests) == 2
    assert github.labels[-1] == "ready-for-human"
    assert "contradicted: something" in github.comments[-1]


def test_karen_is_not_asked_again_about_the_same_code(
    clone: Clone, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    github.progress = [Progress.BLOCKED, Progress.MERGED]
    github.report = "contradicted: something"

    outcome = _work(
        clone, monkeypatch, FakeModel(CODE, FINISHED, NOTHING, FINISHED, NOTHING)
    )

    assert outcome == Outcome.NEEDS_HUMAN
    assert len(github.pull_requests) == 1


@pytest.mark.parametrize(
    ("file", "outcome"),
    [("later.txt", Outcome.MERGED), (MAIN_RS, Outcome.NEEDS_HUMAN)],
    ids=["no conflict", "conflict"],
)
def test_the_branch_follows_main_while_it_waits(
    clone: Clone,
    github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    file: str,
    outcome: Outcome,
) -> None:
    def change_main_once() -> None:
        github.on_ask = lambda: None
        seed = tmp_path / "seed"
        (seed / file).write_text("theirs\n")
        git(seed, "add", ".")
        git(seed, "commit", "-m", "later")
        git(seed, "push", str(tmp_path / "origin.git"), "main")

    github.on_ask = change_main_once
    github.progress = [Progress.WAITING, Progress.WAITING, Progress.MERGED]

    assert _work(clone, monkeypatch, FakeModel(CODE, FINISHED, NOTHING)) == outcome

    if outcome == Outcome.MERGED:
        origin = tmp_path / "origin.git"
        assert git(origin, "show", "ticket/7:later.txt") == "theirs\n"
        assert github.commits[-1] == git(origin, "rev-parse", "ticket/7").strip()


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ('"/notes"), (200, "[]"', '"/health"), (200, "ok"', "already passes"),
        ("server.get", "server.no_such_thing", "does not compile"),
        ("#[test]", "  #[test]", "cargo fmt"),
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
    outcome = _work(
        clone, monkeypatch, FakeModel(FINISHED), body=BODY.replace(old, new)
    )

    assert outcome == Outcome.TURNED_DOWN
    assert github.labels[-1] == "needs-info"
    assert reason in github.comments[-1]
    assert github.pull_requests == []
