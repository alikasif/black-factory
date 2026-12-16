from pathlib import Path

import pytest

from black_factory.gate.rules_job import Verdict, check_rules
from black_factory.rules.change import Change, ChangedFile
from black_factory.tickets.ticket import Issue

BODY = """### App

notes

### What and why

Goal

### Plan item

Slice 1

### Done test

```rust
#[test]
```
"""
ISSUE = Issue(7, "owner", BODY)
DONE = ChangedFile("apps/notes/tests/done_7.rs", None, "#[test]\n")
CODE = ChangedFile("apps/notes/src/main.rs", "old", "new")


@pytest.fixture
def main(tmp_path: Path) -> Path:
    app = tmp_path / "apps" / "notes"
    app.mkdir(parents=True)
    (app / "factory.toml").write_text("max_turns = 5\nrisky_paths = ['src/auth/**']\n")
    return tmp_path


def _check(
    main: Path, *files: ChangedFile, branch: str = "ticket/7", issue: Issue = ISSUE
) -> Verdict:
    def read_issue(number: int) -> Issue:
        assert number == issue.number
        return issue

    return check_rules(Change(branch, files), main, "owner", read_issue)


def test_an_ordinary_ticket_needs_no_human(main: Path) -> None:
    assert _check(main, DONE, CODE) == Verdict(
        violations=[], risks=[], human_needed=False, karen_needed=True
    )


def test_a_risky_ticket_needs_the_owner(main: Path) -> None:
    risky = ChangedFile("apps/notes/src/auth/x.rs", None, "x")

    verdict = _check(main, DONE, risky)

    assert verdict.violations == []
    assert verdict.human_needed
    assert len(verdict.risks) == 1


def test_a_violation_is_reported(main: Path) -> None:
    assert _check(main, CODE).violations


@pytest.mark.parametrize("author", ["stranger", ""])
def test_a_ticket_not_written_by_the_owner_is_a_violation(
    main: Path, author: str
) -> None:
    assert _check(main, DONE, issue=Issue(7, author, BODY)).violations


@pytest.mark.parametrize("branch", ["ticket/", "ticket/x", "ticket/7/x", "ticket/7 "])
def test_a_ticket_branch_must_name_its_ticket(main: Path, branch: str) -> None:
    assert _check(main, CODE, branch=branch).violations


def test_an_app_that_is_not_on_main_is_a_violation(main: Path) -> None:
    issue = Issue(7, "owner", BODY.replace("notes", "ghost"))
    done = ChangedFile("apps/ghost/tests/done_7.rs", None, "#[test]\n")

    assert _check(main, done, issue=issue).violations


@pytest.mark.parametrize("branch", ["fix/x", "main", "Ticket/7", "my-ticket/7"])
def test_any_other_branch_needs_the_owner(main: Path, branch: str) -> None:
    verdict = _check(main, CODE, branch=branch)

    assert verdict.violations == []
    assert verdict.human_needed
    assert not verdict.karen_needed
