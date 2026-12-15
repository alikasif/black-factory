import pytest

from black_factory.rules.change import Change, ChangedFile
from black_factory.rules.limits import find_violations
from black_factory.tickets.ticket import Ticket

TICKET = Ticket(7, "notes", "goal", "plan item", "// the done test\n")
DONE = ChangedFile("apps/notes/tests/done_7.rs", None, "// the done test\n")
CODE = ChangedFile("apps/notes/src/main.rs", "old", "new")


def test_a_ticket_may_change_its_own_app() -> None:
    assert find_violations(Change("ticket/7", (DONE, CODE)), TICKET) == []


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        ".github/workflows/karen.yml",
        "src/black_factory/cli.py",
        "apps/other/src/main.rs",
        "apps/notes-evil/src/main.rs",
        "apps/notes/factory.toml",
        "apps/notes/docs/spec.md",
    ],
)
def test_a_ticket_may_not_touch_anything_else(path: str) -> None:
    files = (DONE, ChangedFile(path, "old", "new"))

    (violation,) = find_violations(Change("ticket/7", files), TICKET)

    assert path in violation


@pytest.mark.parametrize("after", ["// weakened\n", None])
def test_the_done_test_must_be_the_one_in_the_ticket(after: str | None) -> None:
    done = ChangedFile(DONE.path, None, after)

    (violation,) = find_violations(Change("ticket/7", (done, CODE)), TICKET)

    assert "done test" in violation


def test_the_done_test_must_be_there() -> None:
    (violation,) = find_violations(Change("ticket/7", (CODE,)), TICKET)

    assert "done test" in violation


def test_links_are_refused() -> None:
    link = ChangedFile("apps/notes/src/x.rs", None, "/etc/passwd", plain=False)

    (violation,) = find_violations(Change("ticket/7", (DONE, link)), TICKET)

    assert "apps/notes/src/x.rs" in violation


def test_the_owner_may_change_anything_on_another_branch() -> None:
    files = (CODE, ChangedFile(".github/workflows/karen.yml", "old", "new"))

    assert find_violations(Change("fix/x", files), None) == []


@pytest.mark.parametrize("docs", ["docs/spec.md", "apps/notes/docs/plan.md"])
def test_approved_documents_change_on_their_own(docs: str) -> None:
    doc = ChangedFile(docs, "old", "new")

    assert find_violations(Change("docs/x", (doc,)), None) == []
    assert len(find_violations(Change("docs/x", (doc, CODE)), None)) == 1
