"""Job ``karen``: let Karen judge a ticket's PR, and write down what she found."""

import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from black_factory.agents.checklist import (
    Checklist,
    ChecklistBrief,
    Scope,
    as_text,
    write_checklist,
)
from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import (
    Judgement,
    KarenBrief,
    KarenReport,
    goes,
    inspect,
)
from black_factory.quality.report import StationResult, stops
from black_factory.quality.report import as_text as stations_as_text
from black_factory.repo.workspace import export_app
from black_factory.sandbox.cargo import fetch_crates
from black_factory.sandbox.container import Sandbox
from black_factory.tickets.ticket import Ticket

_MAX_TURNS = 60
_TRIES = 2  # a crash gets a second try; a no from Karen does not


@dataclass(frozen=True)
class Models:
    """The OpenRouter models of Karen and of the checklist writer."""

    karen: str
    checklist: str


def judge_change(
    main: Path,
    head: str,
    ticket: Ticket,
    stations: Sequence[StationResult],
    models: Models,
    key: str,
) -> Judgement:
    """Karen's judgement of commit ``head``, on the stations' results for its app.

    ``main`` is a checkout of main: the documents come from there. The code of
    the PR is only ever run inside the sandbox.
    """
    app = f"apps/{ticket.app}"
    docs = main / app / "docs"
    spec, design, plan = (
        (docs / f"{name}.md").read_text(encoding="utf-8")
        for name in ("spec", "design", "plan")
    )
    listed = ChecklistBrief(spec, design, plan, ticket.goal, ticket.plan_item, "")
    checklist = checklist_for(listed, "change", models.checklist, key)
    if checklist is None:
        return Judgement(None, None, tuple(stations))
    brief = KarenBrief(
        spec=spec,
        design=design,
        plan=plan,
        goal=ticket.goal,
        plan_item=ticket.plan_item,
        diff=_git(main, "diff", f"HEAD...{head}", "--", app).decode("utf-8", "replace"),
    )
    testers = stations_as_text(stations)
    for _ in range(_TRIES):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            work = Path(folder) / ticket.app
            export_app(main, head, app, work)
            with Sandbox(work, network=True) as sandbox:
                fetch_crates(sandbox)
            with Sandbox(work, network=False) as sandbox:
                try:
                    report = inspect(
                        brief,
                        checklist,
                        testers,
                        sandbox,
                        models.karen,
                        _MAX_TURNS,
                        key,
                    )
                    return Judgement(checklist, report, tuple(stations))
                except AgentFailed as error:
                    print(f"Karen crashed: {error}")
    return Judgement(checklist, None, tuple(stations))


def checklist_for(
    brief: ChecklistBrief, scope: Scope, model: str, key: str
) -> Checklist | None:
    """One checklist, frozen for every try of Karen's; None if the writer crashed."""
    for _ in range(_TRIES):
        try:
            return write_checklist(brief, scope, model, key)
        except AgentFailed as error:
            print(f"The checklist writer crashed: {error}")
    return None


def format_report(judgement: Judgement, head: str) -> str:
    """The judgement as a PR comment.

    Everything a model wrote goes in one code block, where GitHub shows it as it
    is: no links, no pictures, nobody notified.
    """
    checklist, report = judgement.checklist, judgement.report
    lines = [f"failed: {result.station}" for result in stops(judgement.testers)]
    if checklist is None:
        summary = f"The checklist writer crashed {_TRIES} times in a row."
    elif report is None:
        summary = f"Karen crashed {_TRIES} times in a row."
    else:
        summary, findings = _findings(checklist, report)
        lines += findings
    if checklist is not None:
        lines += ["", "checklist:", as_text(checklist)]
    block = "\n".join(lines).strip("\n").replace("```", "'''")
    return (
        f"## Karen: {'go' if goes(judgement) else 'no'}\n\n"
        f"Commit {head}. {summary}\n\n"
        f"```text\n{block}\n```\n"
    )


def _findings(checklist: Checklist, report: KarenReport) -> tuple[str, list[str]]:
    """A one-line summary, and every point that is open, first."""
    reported = {item.id for item in report.items}
    missing = [item for item in checklist.items if item.id not in reported]
    lines = [f"missing: {i.id} [{i.source}] {i.requirement}" for i in missing]
    lines += [f"unrequested: {text}" for text in report.unrequested]
    for item in sorted(report.items, key=lambda item: item.status == "proven"):
        lines.append(f"{item.status}: {item.id} [{item.source}] {item.requirement}")
        lines += [f"    {line}" for line in item.evidence.splitlines()]
    proven = {item.id for item in report.items if item.status == "proven"}
    listed = [item for item in checklist.items if item.id in proven]
    summary = (
        f"{len(listed)} of {len(checklist.items)} checklist items proven, "
        f"{len(reported - {item.id for item in checklist.items})} of her own, "
        f"{len(report.unrequested)} things nobody asked for."
    )
    return summary, lines


def _git(repo: Path, *args: str) -> bytes:
    done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    return done.stdout
