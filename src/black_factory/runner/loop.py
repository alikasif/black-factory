"""Keeps the factory running: one ticket after the other, whatever goes wrong."""

import logging
import socket
import subprocess
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.error import URLError

from black_factory.agents.openrouter import read_spent
from black_factory.github import issues, pulls
from black_factory.github.gh import GhError
from black_factory.repo.clone import Clone
from black_factory.runner.follow import follow_until_closed
from black_factory.runner.work import Outcome, hand_back, work_ticket
from black_factory.sandbox.container import SandboxError
from black_factory.settings.runner import RunnerSettings
from black_factory.tickets.ticket import Issue

_POLL_S = 60
# Such as no internet or Docker not running: worth another try later.
_PASSING_TROUBLE = (GhError, SandboxError, subprocess.CalledProcessError, URLError)
_LOCK_PORT = 47615  # any free port; it only has to be the same every time
_COSTS_HEADER = "ticket,started,minutes,outcome,dollars\n"


class AlreadyRunning(Exception):
    """Another factory is running on this machine."""


@contextmanager
def only_one() -> Generator[None]:
    """Hold a port while the factory runs; the system frees it after any crash.

    A second factory would take the first one's ticket for one left half done.
    """
    with socket.socket() as lock:
        try:
            lock.bind(("127.0.0.1", _LOCK_PORT))
        except OSError as error:
            raise AlreadyRunning("the factory is already running") from error
        yield


@dataclass
class Factory:
    """Works on the tickets of ``repo``. ``prepare`` fails if the PC is not ready."""

    repo: str
    clone: Clone
    settings: RunnerSettings
    runs_folder: Path
    prepare: Callable[[], None]

    def run_forever(self) -> None:
        """Work on tickets until stopped; after an error, wait and go on."""
        while True:
            try:
                worked = self.work_next()
            except _PASSING_TROUBLE as error:
                print(f"{error}\ntrying again in {_POLL_S} s")
                worked = False
            if not worked:
                time.sleep(_POLL_S)

    def work_next(self) -> bool:
        """Finish what was interrupted, then work on one ticket, if there is one."""
        for issue in issues.find_working(self.repo):
            self._resume(issue)
        issue = issues.next_ready(self.repo)
        if issue is None:
            return False
        self.prepare()
        print(f"ticket #{issue.number}")
        with self._logged(issue) as outcomes:
            outcomes.append(work_ticket(issue, self.repo, self.clone, self.settings))
        print(f"ticket #{issue.number}: {outcomes[0].value}")
        return True

    def _resume(self, issue: Issue) -> None:
        branch = f"ticket/{issue.number}"
        pull = pulls.find_open(self.repo, branch)
        if pull is None:
            why = "The factory was stopped before it could open a PR."
            hand_back(self.repo, issue, issues.NEEDS_HUMAN, why)
            return
        print(f"ticket #{issue.number}: back to PR #{pull}")
        self.clone.resume_branch(branch)
        ending = follow_until_closed(self.repo, self.clone, branch, pull)
        if ending.merged:
            issues.set_label(self.repo, issue.number, None)
            return
        pulls.stop_auto_merge(self.repo, pull)
        hand_back(self.repo, issue, issues.NEEDS_HUMAN, ending.why)

    @contextmanager
    def _logged(self, issue: Issue) -> Generator[list[Outcome]]:
        """Write the agents' conversations to a file, and the cost to a table."""
        self.runs_folder.mkdir(parents=True, exist_ok=True)
        started = datetime.now()
        name = f"{issue.number}-{started:%Y%m%d-%H%M%S}.log"
        handler = logging.FileHandler(self.runs_folder / name, encoding="utf-8")
        logger = logging.getLogger("black_factory")
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)
        spent = read_spent(self.settings.openrouter_key)
        outcomes: list[Outcome] = []
        try:
            yield outcomes
        finally:
            logger.removeHandler(handler)
            handler.close()
        cost = read_spent(self.settings.openrouter_key) - spent
        minutes = (datetime.now() - started).total_seconds() / 60
        table = self.runs_folder / "costs.csv"
        if not table.exists():
            table.write_text(_COSTS_HEADER, encoding="utf-8")
        with table.open("a", encoding="utf-8") as lines:
            lines.write(
                f"{issue.number},{started:%Y-%m-%d %H:%M},{minutes:.0f},"
                f"{outcomes[0].value},{cost:.4f}\n"
            )
