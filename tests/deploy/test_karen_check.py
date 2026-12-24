"""Karen on the running new version, with a fake Karen and a real git repo."""

import subprocess
from pathlib import Path

import pytest

from black_factory.agents.checklist import Checklist, ChecklistBrief, ChecklistItem
from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import Judgement, KarenItem, KarenReport, RunningBrief
from black_factory.deploy import karen_check
from black_factory.deploy.app_client import AppClient
from black_factory.deploy.karen_check import judge_running
from black_factory.gate import karen_job
from black_factory.gate.karen_job import Models
from black_factory.targets.target import Release
from black_factory.tickets.ticket import Ticket

REPORT = KarenReport((KarenItem("1", "spec", "answers 200", "proven", "saw 200"),), ())
CHECKLIST = Checklist((ChecklistItem("1", "spec", "answers 200", "GET it", "200"),))
TICKET = Ticket(number=7, app="web", goal="a goal", plan_item="an item", done_test="")
MODELS = Models(karen="m", checklist="w")
OPENAPI = '{"paths": {"/notes": {"get": {}, "post": {}}}}'


@pytest.fixture
def written(monkeypatch: pytest.MonkeyPatch) -> list[tuple[ChecklistBrief, str]]:
    """The checklist writer, as a fake that always gives CHECKLIST."""
    briefs: list[tuple[ChecklistBrief, str]] = []

    def write(brief: ChecklistBrief, scope: str, *_: object) -> Checklist:
        briefs.append((brief, scope))
        return CHECKLIST

    monkeypatch.setattr(karen_job, "write_checklist", write)
    return briefs


@pytest.fixture
def main(tmp_path: Path) -> tuple[Path, str]:
    """main, whose documents changed again after the merge commit."""
    _git(tmp_path, "init", "--quiet", "--initial-branch=main")
    merged = _commit(tmp_path, "merged")
    _commit(tmp_path, "newer")
    return tmp_path, merged


def _write_docs(repo: Path, word: str) -> None:
    docs = repo / "apps" / "web" / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    for name in ("spec", "design", "plan"):
        (docs / f"{name}.md").write_text(f"{name} {word}")
    openapi = OPENAPI.replace("/notes", f"/{word}")
    (repo / "apps" / "web" / "openapi.json").write_text(openapi)


def _commit(repo: Path, word: str) -> str:
    _write_docs(repo, word)
    _git(repo, "add", "--all")
    _git(repo, "commit", "--quiet", "--message", word)
    return _git(repo, "rev-parse", "HEAD").strip()


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    return done.stdout.decode()


def test_the_documents_come_from_the_merge_commit(
    main: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
    written: list[tuple[ChecklistBrief, str]],
) -> None:
    folder, merged = main
    briefs: list[RunningBrief] = []

    def fake_karen(brief: RunningBrief, *_: object) -> KarenReport:
        briefs.append(brief)
        return REPORT

    monkeypatch.setattr(karen_check, "inspect_running", fake_karen)
    copies = [AppClient("https://one", "login"), AppClient("https://two", "login")]

    judgement = judge_running(
        folder, Release("web", 3, merged), copies, TICKET, MODELS, "k"
    )

    assert judgement == Judgement(CHECKLIST, REPORT, ())
    (brief,) = briefs
    assert (brief.spec, brief.plan) == ("spec merged", "plan merged")
    assert brief.openapi == OPENAPI.replace("/notes", "/merged")
    assert (brief.goal, brief.plan_item) == ("a goal", "an item")
    ((listed, scope),) = written
    assert scope == "running"
    assert (listed.spec, listed.design, listed.plan) == (
        "spec merged",
        "design merged",
        "plan merged",
    )
    assert listed.endpoints == "GET /merged\nPOST /merged"


@pytest.mark.usefixtures("written")
def test_a_crash_gets_one_more_try_on_the_second_copy(
    main: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, merged = main
    used: list[object] = []

    def crashes_once(
        brief: RunningBrief,
        checklist: object,
        testers: str,
        call_app: object,
        *_: object,
    ) -> KarenReport:
        used.append(call_app)
        if len(used) == 1:
            raise AgentFailed("crashed")
        return REPORT

    monkeypatch.setattr(karen_check, "inspect_running", crashes_once)
    copies = [AppClient("https://one", "l"), AppClient("https://two", "l")]

    judgement = judge_running(
        folder, Release("web", 3, merged), copies, None, MODELS, "k"
    )
    assert judgement.report == REPORT
    assert used == [copies[0].call_app, copies[1].call_app]


def test_two_crashes_are_no_report_on_one_checklist(
    main: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
    written: list[tuple[ChecklistBrief, str]],
) -> None:
    folder, merged = main

    def crashes(*_: object) -> KarenReport:
        raise AgentFailed("crashed")

    monkeypatch.setattr(karen_check, "inspect_running", crashes)
    copies = [AppClient("https://one", "l"), AppClient("https://two", "l")]

    judgement = judge_running(
        folder, Release("web", 3, merged), copies, None, MODELS, "k"
    )
    assert judgement == Judgement(CHECKLIST, None, ())
    assert len(written) == 1
