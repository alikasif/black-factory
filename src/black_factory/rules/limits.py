"""What a PR may never do. A violation blocks it; nobody can approve it."""

from pathlib import PurePosixPath

from black_factory.rules.change import Change
from black_factory.tickets.ticket import Ticket


def find_violations(change: Change, ticket: Ticket | None) -> list[str]:
    """Limits broken by ``change``; ``ticket`` is None for the owner's own branches."""
    if ticket is None:
        return _mixed_documents(change)
    return [*_out_of_bounds(change, ticket), *_wrong_done_test(change, ticket)]


def _out_of_bounds(change: Change, ticket: Ticket) -> list[str]:
    app = f"apps/{ticket.app}/"
    violations = []
    for file in change.files:
        if not file.plain:
            violations.append(f"{file.path}: links and submodules are not allowed")
        elif not file.path.startswith(app):
            violations.append(f"{file.path}: outside the ticket's app {app}")
        elif file.path == f"{app}factory.toml" or _is_document(file.path):
            violations.append(f"{file.path}: only the owner may change this")
    return violations


def _wrong_done_test(change: Change, ticket: Ticket) -> list[str]:
    path = f"apps/{ticket.app}/tests/done_{ticket.number}.rs"
    found = [file.after for file in change.files if file.path == path]
    if found == [ticket.done_test]:
        return []
    return [f"{path}: must be exactly the done test from the ticket"]


def _mixed_documents(change: Change) -> list[str]:
    """Otherwise one PR could rewrite the spec to fit its own code."""
    documents = [file.path for file in change.files if _is_document(file.path)]
    if not documents or len(documents) == len(change.files):
        return []
    return [f"{documents[0]}: approved documents must change in a PR of their own"]


def _is_document(path: str) -> bool:
    pure = PurePosixPath(path)
    return pure.full_match("docs/**") or pure.full_match("apps/*/docs/**")
