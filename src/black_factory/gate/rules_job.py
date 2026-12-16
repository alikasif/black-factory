"""Job ``rules``: is this PR allowed at all, and must the owner look at it?"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from black_factory.rules.change import Change
from black_factory.rules.limits import find_violations
from black_factory.rules.risks import find_risks
from black_factory.settings.app import load_app_settings
from black_factory.settings.runner import SettingsError
from black_factory.tickets.ticket import Issue, Ticket, TicketProblem, parse_ticket

_TICKET_BRANCH = re.compile(r"ticket/(\d+)")


@dataclass(frozen=True)
class Verdict:
    """A PR with violations is blocked; the owner's click cannot change that.

    Karen judges tickets. Every other branch is the owner's and needs the click.
    """

    violations: list[str]
    risks: list[str]
    human_needed: bool
    karen_needed: bool


def check_rules(
    change: Change, main: Path, owner: str, read_issue: Callable[[int], Issue]
) -> Verdict:
    """Check ``change`` with the settings found in ``main``, never the PR's own."""
    if not change.branch.startswith("ticket/"):
        violations = find_violations(change, None)
        return Verdict(violations, [], human_needed=True, karen_needed=False)
    try:
        ticket = read_ticket(change.branch, owner, read_issue)
        settings = load_app_settings(main / "apps" / ticket.app)
    except (TicketProblem, SettingsError) as problem:
        return _blocked(str(problem))
    violations = find_violations(change, ticket)
    if violations:
        return Verdict(violations, [], human_needed=True, karen_needed=True)
    risks = find_risks(change, ticket.app, settings)
    return Verdict([], risks, human_needed=bool(risks), karen_needed=True)


def read_ticket(branch: str, owner: str, read_issue: Callable[[int], Issue]) -> Ticket:
    """The ticket that ``branch`` is for; raises TicketProblem if there is none."""
    number = _TICKET_BRANCH.fullmatch(branch)
    if number is None:
        raise TicketProblem(f"{branch} is not a ticket branch, such as ticket/7")
    return parse_ticket(read_issue(int(number[1])), owner)


def _blocked(why: str) -> Verdict:
    return Verdict([why], [], human_needed=True, karen_needed=True)
