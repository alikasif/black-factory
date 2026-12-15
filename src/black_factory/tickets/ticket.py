"""What a ticket is, and how to read one from a GitHub issue."""

import re
from dataclasses import dataclass


class TicketProblem(Exception):
    """The issue cannot be worked on; the message tells the owner why."""


@dataclass(frozen=True)
class Issue:
    """A GitHub issue as it arrives."""

    number: int
    author: str
    body: str


@dataclass(frozen=True)
class Ticket:
    """One piece of work. ``done_test`` is the Rust source that proves it done."""

    number: int
    app: str
    goal: str
    plan_item: str
    done_test: str


# The issue form writes its fields in this order. The done test comes last and is
# read to the end, so its code may contain anything, headings included.
_FORM = re.compile(
    r"### App\n(?P<app>.*?)\n### What and why\n(?P<goal>.*?)"
    r"\n### Plan item\n(?P<plan_item>.*?)\n### Done test\n(?P<done_test>.*)",
    re.DOTALL,
)
_APP_NAME = re.compile(r"[a-z][a-z0-9-]*")
_RUST_BLOCK = re.compile(r"```rust\n(?P<code>.*)\n```", re.DOTALL)
_EMPTY = ("", "_No response_")


def parse_ticket(issue: Issue, owner: str) -> Ticket:
    """Read ``issue``; raises TicketProblem unless it is complete and the owner's."""
    if issue.author != owner:
        raise TicketProblem("only the owner can write tickets")
    form = _FORM.search(issue.body.replace("\r\n", "\n"))
    if form is None:
        raise TicketProblem(
            "the issue must have the fields App, What and why, Plan item, Done test"
        )
    app, goal, plan_item, done_test = (text.strip() for text in form.groups())
    if not _APP_NAME.fullmatch(app):
        raise TicketProblem("App must be the name of a folder under apps/")
    if goal in _EMPTY:
        raise TicketProblem("What and why is empty")
    if plan_item in _EMPTY:
        raise TicketProblem("Plan item is empty")
    block = _RUST_BLOCK.fullmatch(done_test)
    if block is None or "#[test]" not in block["code"]:
        raise TicketProblem("Done test must be a Rust code block with a #[test]")
    return Ticket(issue.number, app, goal, plan_item, block["code"] + "\n")
