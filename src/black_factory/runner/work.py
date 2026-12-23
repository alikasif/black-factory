"""Works on one ticket, from the issue to the merge."""

import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from black_factory.agents.coder import write_change
from black_factory.agents.goose import AgentFailed
from black_factory.agents.reviewer import Finding, review_change
from black_factory.gate.quality_job import run_stations
from black_factory.github import issues, pulls
from black_factory.quality.report import as_text, stops
from black_factory.repo.clone import Clone
from black_factory.repo.workspace import UnsafeFile, copy_app_back, copy_app_out
from black_factory.rules.change import added_lines
from black_factory.runner.follow import follow_until_closed
from black_factory.sandbox.cargo import (
    DoneTest,
    fetch_crates,
    is_formatted,
    run_checks,
    run_done_test,
)
from black_factory.sandbox.container import CommandResult, Sandbox, SandboxError
from black_factory.settings.app import load_app_settings
from black_factory.settings.runner import RunnerSettings, SettingsError
from black_factory.tickets.ticket import Issue, Ticket, TicketProblem, parse_ticket

_KAREN_TRIES = 2
_REVIEW_ROUNDS = 2
_REVIEWER_TURNS = 60
_MAX_COMMENT = 10_000


class Outcome(Enum):
    """How work on a ticket ended."""

    MERGED = "merged"
    TURNED_DOWN = "turned down"
    NEEDS_HUMAN = "needs the owner"


def work_ticket(
    issue: Issue, repo: str, clone: Clone, settings: RunnerSettings
) -> Outcome:
    """Turn ``issue`` into a merged PR, or tell the owner why that did not work."""
    issues.set_label(repo, issue.number, issues.WORKING)
    branch = f"ticket/{issue.number}"
    clone.start_branch(branch)
    try:
        ticket = parse_ticket(issue, owner=repo.split("/")[0])
        job = _Job(ticket, clone, settings)
        job.check_done_test()
    except (TicketProblem, SettingsError) as problem:
        hand_back(repo, issue, issues.NEEDS_INFO, str(problem))
        return Outcome.TURNED_DOWN
    clone.commit(f"test: done test of #{issue.number}")
    why_not = _deliver(job, repo, branch)
    if why_not is not None:
        hand_back(repo, issue, issues.NEEDS_HUMAN, why_not)
        return Outcome.NEEDS_HUMAN
    issues.set_label(repo, issue.number, None)
    return Outcome.MERGED


def _deliver(job: "_Job", repo: str, branch: str) -> str | None:
    """Build and merge the change; returns why that failed, None if it is merged.

    After a no from Karen, the coder gets one more try with her findings.
    """
    number = job.ticket.number
    why = ""
    feedback = None
    for _ in range(_KAREN_TRIES):
        try:
            job.build_change(feedback)
        except (AgentFailed, SandboxError, UnsafeFile) as failure:
            return str(failure)
        job.clone.commit(f"feat({job.ticket.app}): #{number}")
        job.clone.push_branch(branch)
        pull = pulls.open_or_update(repo, branch, number)
        print(f"PR #{pull} is open; waiting for GitHub and Karen")
        ending = follow_until_closed(repo, job.clone, branch, pull)
        if ending.merged:
            return None
        pulls.stop_auto_merge(repo, pull)
        why = f"PR #{pull} was blocked:\n{ending.why}"
        feedback = ending.karens_findings
        if feedback is None:
            break
    return why


def hand_back(repo: str, issue: Issue, label: str, why: str) -> None:
    """Tell the owner why the factory stopped, and leave the issue to them."""
    # The end matters most: that is where build errors are.
    text = why[-_MAX_COMMENT:].replace("```", "'''")
    issues.comment(repo, issue.number, f"black-factory stopped:\n```text\n{text}\n```")
    issues.set_label(repo, issue.number, label)


@dataclass(frozen=True)
class _Job:
    """Writes the change for ``ticket`` into ``clone``.

    Agents get copies of the app. What the coder leaves in its copy comes back
    to the clone, except that the approved done test is always restored.
    """

    ticket: Ticket
    clone: Clone
    settings: RunnerSettings

    def check_done_test(self) -> None:
        """Add the done test; raises TicketProblem unless it is formatted,
        compiles and fails."""
        load_app_settings(self._app)
        self._restore_done_test(self._app)
        with self._copy() as work, Sandbox(work, network=True) as sandbox:
            if not is_formatted(sandbox, self.ticket.number):
                raise TicketProblem(
                    "the done test is not formatted as `cargo fmt` would format it; "
                    "paste it as `cargo fmt` writes it, without extra indentation"
                )
            result = run_done_test(sandbox, self.ticket.number)
        if result == DoneTest.PASSES:
            raise TicketProblem("the done test already passes")
        if result == DoneTest.DOES_NOT_COMPILE:
            raise TicketProblem("the done test does not compile")

    def build_change(self, feedback: str | None) -> None:
        """Write, review and check the change, or improve it using ``feedback``.

        Raises AgentFailed if the checks fail, or if nothing was changed: Karen
        must not be asked twice about the same code.
        """
        self._code(feedback)
        for _ in range(_REVIEW_ROUNDS):
            findings = self._review()
            if not findings:
                break
            self._code(_as_feedback(findings))
        result = self._check()
        if result.exit_code:
            self._code(result.output)
            result = self._check()
        if result.exit_code:
            raise AgentFailed(f"the checks still fail:\n{result.output}")
        if not self.clone.has_changes():
            raise AgentFailed(f"the coder changed nothing. It was told:\n{feedback}")

    @property
    def _app(self) -> Path:
        return self.clone.folder / "apps" / self.ticket.app

    def _restore_done_test(self, app: Path) -> None:
        done_test = app / "tests" / f"done_{self.ticket.number}.rs"
        done_test.parent.mkdir(exist_ok=True)
        done_test.write_text(self.ticket.done_test, encoding="utf-8", newline="\n")

    def _code(self, feedback: str | None) -> None:
        print("coder is working")
        max_turns = load_app_settings(self._app).max_turns
        with self._copy() as work:
            with Sandbox(work, network=True) as sandbox:
                write_change(
                    self.ticket,
                    feedback,
                    sandbox,
                    self.settings.coder_model,
                    max_turns,
                    self.settings.openrouter_key,
                )
            copy_app_back(work, self.clone.folder, self.ticket.app)
        self._restore_done_test(self._app)

    def _review(self) -> tuple[Finding, ...]:
        print("reviewer is reading")
        diff = self.clone.diff()
        with self._copy() as work:
            with Sandbox(work, network=True) as sandbox:
                fetch_crates(sandbox)
            with Sandbox(work, network=False) as sandbox:
                return review_change(
                    self.ticket,
                    diff,
                    sandbox,
                    self.settings.reviewer_model,
                    _REVIEWER_TURNS,
                    self.settings.openrouter_key,
                )

    def _check(self) -> CommandResult:
        """Format, lint and tests, then the quality stations; what failed, as text."""
        print("running the checks")
        with self._copy() as work, Sandbox(work, network=True) as sandbox:
            result = run_checks(sandbox)
        if result.exit_code:
            return result
        print("running the quality gates")
        changed = added_lines(self.clone.diff(), self.ticket.app)
        with self._copy() as work:
            stations = run_stations(work, changed, load_app_settings(self._app))
        failed = stops(stations)
        return CommandResult(1, as_text(failed)) if failed else result

    @contextmanager
    def _copy(self) -> Generator[Path]:
        """A copy of the app, thrown away afterwards."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            work = Path(folder) / self.ticket.app
            copy_app_out(self.clone.folder, self.ticket.app, work)
            yield work


def _as_feedback(findings: tuple[Finding, ...]) -> str:
    return "\n".join(
        f"{item.file}:{item.line}: {item.problem} Fix: {item.fix}" for item in findings
    )
