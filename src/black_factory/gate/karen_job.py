"""Job ``karen``: let Karen judge a ticket's PR, and write down what she found."""

import io
import subprocess
import tarfile
import tempfile
from pathlib import Path

from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import KarenBrief, KarenReport, decide, inspect
from black_factory.sandbox.cargo import fetch_crates
from black_factory.sandbox.container import Sandbox
from black_factory.tickets.ticket import Ticket

_MAX_TURNS = 60
_TRIES = 2  # a crash gets a second try; a no from Karen does not


def judge_change(
    main: Path, head: str, ticket: Ticket, model: str, key: str
) -> KarenReport | None:
    """Karen's report on commit ``head``, or None if she crashed on every try.

    ``main`` is a checkout of main: the documents come from there. The code of
    the PR is only ever run inside the sandbox.
    """
    app = f"apps/{ticket.app}"
    docs = main / app / "docs"
    brief = KarenBrief(
        spec=(docs / "spec.md").read_text(encoding="utf-8"),
        design=(docs / "design.md").read_text(encoding="utf-8"),
        plan=(docs / "plan.md").read_text(encoding="utf-8"),
        goal=ticket.goal,
        plan_item=ticket.plan_item,
        diff=_git(main, "diff", f"HEAD...{head}", "--", app).decode("utf-8", "replace"),
    )
    for _ in range(_TRIES):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            work = Path(folder) / ticket.app
            _export(main, head, app, work)
            with Sandbox(work, network=True) as sandbox:
                fetch_crates(sandbox)
            with Sandbox(work, network=False) as sandbox:
                try:
                    return inspect(brief, sandbox, model, _MAX_TURNS, key)
                except AgentFailed as error:
                    print(f"Karen crashed: {error}")
    return None


def format_report(report: KarenReport | None, head: str) -> str:
    """The report as a PR comment.

    Everything the model wrote goes in one code block, where GitHub shows it as
    it is: no links, no pictures, nobody notified.
    """
    if report is None:
        return f"## Karen: no\n\nCommit {head}. She crashed {_TRIES} times in a row.\n"
    lines = [f"unrequested: {text}" for text in report.unrequested]
    for item in sorted(report.items, key=lambda item: item.status == "proven"):
        lines.append(f"{item.status}: [{item.source}] {item.requirement}")
        lines += [f"    {line}" for line in item.evidence.splitlines()]
    block = "\n".join(lines).replace("```", "'''")
    proven = sum(item.status == "proven" for item in report.items)
    return (
        f"## Karen: {'go' if decide(report) else 'no'}\n\n"
        f"Commit {head}. {proven} of {len(report.items)} requirements proven, "
        f"{len(report.unrequested)} things nobody asked for.\n\n"
        f"```text\n{block}\n```\n"
    )


def _export(repo: Path, head: str, app: str, to: Path) -> None:
    """Write the app as it is in commit ``head`` to the new folder ``to``."""
    archive = _git(repo, "archive", "--format=tar", f"{head}:{app}")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(to, filter="data")


def _git(repo: Path, *args: str) -> bytes:
    done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    return done.stdout
