"""Karen on the running new version, with a fake Karen and a real git repo."""

import subprocess
from pathlib import Path

import pytest

from black_factory.agents.checklist import Checklist, ChecklistBrief, ChecklistItem
from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import Judgement, KarenItem, KarenReport, RunningBrief
from black_factory.agents.uat import UatBrief, UatFlow, UatReport
from black_factory.deploy import karen_check
from black_factory.deploy.app_client import AppClient
from black_factory.deploy.karen_check import Copies, judge_running
from black_factory.gate import karen_job
from black_factory.gate.karen_job import Models
from black_factory.quality.report import StationResult
from black_factory.targets.target import Release
from black_factory.tickets.ticket import Ticket

REPORT = KarenReport((KarenItem("1", "spec", "answers 200", "proven", "saw 200"),), ())
CHECKLIST = Checklist((ChecklistItem("1", "spec", "answers 200", "GET it", "200"),))
TICKET = Ticket(number=7, app="web", goal="a goal", plan_item="an item", done_test="")
MODELS = Models(karen="m", checklist="w")
OPENAPI = '{"paths": {"/notes": {"get": {}, "post": {}}}}'
CONTRACT = StationResult("contract", True, True, "No issues found")
UAT = StationResult("uat", True, True, "works: add a note")


def _copies(*karen: str) -> Copies:
    return Copies(
        karen=[AppClient(url, "login") for url in karen],
        contract=AppClient("https://contract", "login"),
        uat=AppClient("https://uat", "login"),
    )


@pytest.fixture(autouse=True)
def testers(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, object]]:
    """Both testers as fakes that pass; each call is kept."""
    calls: list[tuple[str, object]] = []

    def contract(app: AppClient, openapi: str) -> StationResult:
        calls.append(("contract", (app.url, openapi)))
        return CONTRACT

    def uat(brief: object, call_app: object, model: str, *_: object) -> object:
        calls.append(("uat", (brief, model)))
        return UatReport((UatFlow("add a note", "works", "201"),), ())

    monkeypatch.setattr(karen_check, "run_contract", contract)
    monkeypatch.setattr(karen_check, "try_as_user", uat)
    return calls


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
    copies = _copies("https://one", "https://two")

    judgement = judge_running(
        folder, Release("web", 3, merged), copies, TICKET, MODELS, "u", "k"
    )

    assert judgement == Judgement(CHECKLIST, REPORT, (CONTRACT, UAT))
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
    copies = _copies("https://one", "https://two")

    judgement = judge_running(
        folder, Release("web", 3, merged), copies, None, MODELS, "u", "k"
    )
    assert judgement.report == REPORT
    assert used == [copies.karen[0].call_app, copies.karen[1].call_app]


def test_two_crashes_are_no_report_on_one_checklist(
    main: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
    written: list[tuple[ChecklistBrief, str]],
) -> None:
    folder, merged = main

    def crashes(*_: object) -> KarenReport:
        raise AgentFailed("crashed")

    monkeypatch.setattr(karen_check, "inspect_running", crashes)
    copies = _copies("https://one", "https://two")

    judgement = judge_running(
        folder, Release("web", 3, merged), copies, None, MODELS, "u", "k"
    )
    assert judgement == Judgement(CHECKLIST, None, (CONTRACT, UAT))
    assert len(written) == 1


@pytest.mark.usefixtures("written")
def test_both_testers_run_on_their_own_copies_and_karen_reads_them(
    main: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
    testers: list[tuple[str, object]],
) -> None:
    folder, merged = main
    told: list[str] = []

    def fake_karen(brief: object, checklist: object, text: str, *_: object) -> object:
        told.append(text)
        return REPORT

    monkeypatch.setattr(karen_check, "inspect_running", fake_karen)

    judge_running(
        folder,
        Release("web", 3, merged),
        _copies("https://one"),
        TICKET,
        MODELS,
        "u",
        "k",
    )

    merged_openapi = OPENAPI.replace("/notes", "/merged")
    assert dict(testers) == {
        "contract": ("https://contract", merged_openapi),
        "uat": (UatBrief("spec merged", merged_openapi, "a goal"), "u"),
    }
    (text,) = told
    assert "## contract: passed\nNo issues found" in text
    assert "## uat: passed\nworks: add a note" in text


@pytest.mark.usefixtures("written")
def test_a_crashed_uat_tester_is_a_failed_tester(
    main: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, merged = main

    def crashes(*_: object) -> object:
        raise AgentFailed("crashed")

    monkeypatch.setattr(karen_check, "try_as_user", crashes)
    monkeypatch.setattr(karen_check, "inspect_running", lambda *_: REPORT)

    judgement = judge_running(
        folder,
        Release("web", 3, merged),
        _copies("https://one"),
        None,
        MODELS,
        "u",
        "k",
    )

    assert judgement.testers[1] == StationResult(
        "uat", False, True, "the UAT tester crashed"
    )


def test_without_a_checklist_the_testers_still_count(
    main: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, merged = main
    monkeypatch.setattr(karen_check, "checklist_for", lambda *_: None)

    judgement = judge_running(
        folder,
        Release("web", 3, merged),
        _copies("https://one"),
        None,
        MODELS,
        "u",
        "k",
    )

    assert judgement == Judgement(None, None, (CONTRACT, UAT))


@pytest.mark.usefixtures("written")
def test_the_testers_text_for_karen_is_capped(
    main: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, merged = main
    told: list[str] = []
    long = StationResult("contract", False, True, "x" * 50_000)
    monkeypatch.setattr(karen_check, "run_contract", lambda *_: long)

    def fake_karen(brief: object, checklist: object, text: str, *_: object) -> object:
        told.append(text)
        return REPORT

    monkeypatch.setattr(karen_check, "inspect_running", fake_karen)

    judge_running(
        folder,
        Release("web", 3, merged),
        _copies("https://one"),
        None,
        MODELS,
        "u",
        "k",
    )

    assert len(told[0]) <= 12_000
