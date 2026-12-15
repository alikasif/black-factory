import pytest

from black_factory.tickets.ticket import Issue, Ticket, TicketProblem, parse_ticket

BODY = """### App

notes-api

### What and why

List the notes.

### Plan item

Slice 1

### Done test

```rust
/// ### App
#[test]
fn listed() {}
```
"""


def test_reads_the_four_fields() -> None:
    ticket = parse_ticket(Issue(7, "owner", BODY), owner="owner")

    assert ticket == Ticket(
        number=7,
        app="notes-api",
        goal="List the notes.",
        plan_item="Slice 1",
        done_test="/// ### App\n#[test]\nfn listed() {}\n",
    )


def test_windows_line_endings_make_no_difference() -> None:
    windows = Issue(7, "owner", BODY.replace("\n", "\r\n"))

    assert parse_ticket(windows, "owner") == parse_ticket(
        Issue(7, "owner", BODY), "owner"
    )


def test_only_the_owner_can_write_tickets() -> None:
    with pytest.raises(TicketProblem, match="owner"):
        parse_ticket(Issue(7, "stranger", BODY), owner="owner")


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("notes-api", "../../secrets", "App"),
        ("notes-api", "_No response_", "App"),
        ("List the notes.", "_No response_", "What and why"),
        ("Slice 1", "", "Plan item"),
        ("### Done test", "### Other", "Done test"),
        ("#[test]\nfn listed() {}", "", "Done test"),
    ],
)
def test_names_the_field_that_is_wrong(old: str, new: str, problem: str) -> None:
    with pytest.raises(TicketProblem, match=problem):
        parse_ticket(Issue(7, "owner", BODY.replace(old, new)), owner="owner")
