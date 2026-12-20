"""Job ``rules``: is this PR allowed at all, and must the owner look at it?"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from black_factory.rules.change import Change
from black_factory.rules.endpoints import unlisted_routes, unnamed_endpoints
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
    violations = [*find_violations(change, ticket), *_endpoints(change, main, ticket)]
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


def _endpoints(change: Change, main: Path, ticket: Ticket) -> list[str]:
    """Endpoints of the app as the PR leaves it that no approved document covers."""
    app = f"apps/{ticket.app}"
    after = {file.path: file.after for file in change.files}

    def read(path: str) -> str | None:
        if path in after:
            return after[path]
        file = main / path
        return file.read_text(encoding="utf-8") if file.is_file() else None

    openapi = json.loads(read(f"{app}/openapi.json") or "{}")
    spec = read(f"{app}/docs/spec.md") or ""  # tickets may not change documents
    sources = {
        path: code
        for path in {*_sources_in(main / app, app), *after}
        if path.startswith(f"{app}/src/")
        and path.endswith(".rs")
        and (code := read(path)) is not None
    }
    return [
        *(
            f"{app}/openapi.json: {problem}"
            for problem in unnamed_endpoints(openapi, spec)
        ),
        *unlisted_routes(sources, openapi),
    ]


def _sources_in(folder: Path, app: str) -> list[str]:
    return [
        f"{app}/{file.relative_to(folder).as_posix()}"
        for file in (folder / "src").rglob("*.rs")
    ]
