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
from black_factory.tickets.ticket import Issue, TicketProblem, parse_ticket

_TICKET_BRANCH = re.compile(r"ticket/(\d+)")


@dataclass(frozen=True)
class Verdict:
    """A PR with violations is blocked; the owner's click cannot change that."""

    violations: list[str]
    risks: list[str]
    human_needed: bool


def check_rules(
    change: Change, main: Path, owner: str, read_issue: Callable[[int], Issue]
) -> Verdict:
    """Check ``change`` with the settings found in ``main``, never the PR's own."""
    if not change.branch.startswith("ticket/"):
        return Verdict(find_violations(change, None), [], human_needed=True)
    number = _TICKET_BRANCH.fullmatch(change.branch)
    if number is None:
        return _blocked(f"{change.branch} is not a ticket branch, such as ticket/7")
    try:
        ticket = parse_ticket(read_issue(int(number[1])), owner)
        settings = load_app_settings(main / "apps" / ticket.app)
    except (TicketProblem, SettingsError) as problem:
        return _blocked(str(problem))
    violations = find_violations(change, ticket)
    if violations:
        return Verdict(violations, [], human_needed=True)
    risks = find_risks(change, ticket.app, settings)
    return Verdict([], risks, human_needed=bool(risks))


def _blocked(why: str) -> Verdict:
    return Verdict([why], [], human_needed=True)
