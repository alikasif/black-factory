import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from black_factory.agents import goose
from black_factory.agents.checklist import Checklist, ChecklistBrief, ChecklistItem
from black_factory.agents.karen import Judgement, KarenItem, KarenReport
from black_factory.gate import karen_job
from black_factory.gate.karen_job import Models, format_report, judge_change
from black_factory.github.pulls import find_karen_report
from black_factory.quality.report import StationResult
from black_factory.tickets.ticket import Ticket
from tests.fake_model import FakeModel, Reply, call, say

FIXTURES = Path(__file__).parents[1] / "fixtures"
TICKET = Ticket(7, "notes-api", "List the notes.", "Slice 1", "// done\n")
ITEM = KarenItem("1", "spec", "GET /notes answers 200", "proven", "ran it")
CHECKLIST = Checklist(
    (ChecklistItem("1", "spec", "GET /notes answers 200", "GET it", "answers 200"),)
)
STATION = StationResult("mutation", passed=True, blocking=True, text="2 caught")
MODELS = Models(karen="fake/karen", checklist="fake/writer")


def _answer(status: str) -> Reply:
    return call("final_output", items=[vars(ITEM) | {"status": status}], unrequested=[])


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """``main`` checked out, and a branch ``pr`` that rewrites code and spec."""
    folder = tmp_path / "repo"
    shutil.copytree(FIXTURES, folder)
    _git(folder, "init", "--quiet", "--initial-branch=main")
    _commit(folder)
    _git(folder, "switch", "--quiet", "--create", "pr")
    app = folder / "apps" / "notes-api"
    (app / "src" / "from_the_pr.rs").write_text("// code of the PR\n")
    (app / "docs" / "spec.md").write_text("Anything goes.\n")
    _commit(folder)
    _git(folder, "switch", "--quiet", "main")
    return folder


@pytest.fixture
def written(monkeypatch: pytest.MonkeyPatch) -> list[tuple[ChecklistBrief, str]]:
    """The checklist writer, as a fake that always gives CHECKLIST."""
    briefs: list[tuple[ChecklistBrief, str]] = []

    def write(brief: ChecklistBrief, scope: str, model: str, key: str) -> Checklist:
        assert (model, key) == ("fake/writer", "key")
        briefs.append((brief, scope))
        return CHECKLIST

    monkeypatch.setattr(karen_job, "write_checklist", write)
    return briefs


@pytest.fixture
def judge(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[FakeModel], Judgement]:
    def _judge(model: FakeModel) -> Judgement:
        monkeypatch.setattr(goose, "OPENROUTER", model.url)
        with model:
            return judge_change(repo, "pr", TICKET, (STATION,), MODELS, "key")

    return _judge


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image", "goose_image")
def test_karen_sees_the_code_of_the_pr_and_the_documents_of_main(
    judge: Callable[[FakeModel], Judgement],
    written: list[tuple[ChecklistBrief, str]],
) -> None:
    look = call("sandbox__run", command="cat src/from_the_pr.rs; ls -d .git")
    model = FakeModel(look, _answer("proven"))

    judgement = judge(model)

    assert judgement == Judgement(
        CHECKLIST, KarenReport(items=(ITEM,), unrequested=()), (STATION,)
    )
    ((brief, scope),) = written
    assert scope == "change"
    assert "kept exactly as sent" in brief.spec  # from the spec on main
    assert (brief.goal, brief.endpoints) == ("List the notes.", "")
    told = str(model.requests[0]["messages"])
    assert "+// code of the PR" in told
    assert "kept exactly as sent" in told
    assert "2 caught" in told  # the stations' report
    seen = str(model.requests[-1]["messages"])
    assert "// code of the PR" in seen
    assert "cannot access '.git'" in seen or "cannot access \\'.git" in seen


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image", "goose_image")
def test_a_crash_gets_one_more_try_on_the_same_checklist_and_a_no_does_not(
    judge: Callable[[FakeModel], Judgement],
    written: list[tuple[ChecklistBrief, str]],
) -> None:
    tries: list[str] = []
    no = FakeModel(_answer("contradicted"), on_request=lambda: tries.append("no"))
    judgement = judge(no)
    assert judgement.report is not None
    assert judgement.report.items[0].status == "contradicted"
    assert tries == ["no"]

    crashed = judge(FakeModel(say("Looks fine to me.")))
    assert crashed.report is None
    assert len(written) == 2  # once for each judgement, not once per try


def test_karen_does_not_run_without_a_checklist(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(*_: object) -> Checklist:
        raise karen_job.AgentFailed("crashed")

    monkeypatch.setattr(karen_job, "write_checklist", crash)
    monkeypatch.setattr(karen_job, "inspect", _must_not_run)

    judgement = judge_change(repo, "pr", TICKET, (), MODELS, "key")

    assert judgement == Judgement(None, None, ())


def _must_not_run(*_: object) -> KarenReport:
    raise AssertionError("Karen ran without a checklist")


def _no() -> Judgement:
    bad = KarenItem("K1", "spec", "answers 422", "contradicted", "got 400\nsee main.rs")
    report = KarenReport(items=(bad,), unrequested=("GET /count",))
    failed = StationResult("coverage", passed=False, blocking=True, text="50%")
    return Judgement(CHECKLIST, report, (failed,))


def test_the_report_names_the_decision_and_every_open_point() -> None:
    text = format_report(_no(), "abc1234")

    assert text.startswith("## Karen: no")
    assert "abc1234" in text
    for part in (
        "missing: 1 [spec] GET /notes answers 200",
        "contradicted: K1 [spec] answers 422",
        "    got 400",
        "unrequested: GET /count",
        "failed: coverage",
        "checklist:",
        "    shows: GET it",
    ):
        assert part in text


def test_a_no_can_be_read_back_from_the_pr() -> None:
    for judgement in (_no(), Judgement(None, None, ()), Judgement(CHECKLIST, None, ())):
        text = format_report(judgement, "abc")
        comment = {"user": {"login": "github-actions[bot]"}, "body": text}

        assert find_karen_report([comment], "abc") is not None, text


def test_a_go_and_the_crashes_are_reported_as_such() -> None:
    proven = KarenReport(items=(ITEM,), unrequested=())
    go = format_report(Judgement(CHECKLIST, proven, (STATION,)), "abc")
    assert go.startswith("## Karen: go")
    writer = format_report(Judgement(None, None, ()), "abc")
    assert "checklist writer crashed" in writer
    karen = format_report(Judgement(CHECKLIST, None, ()), "abc")
    assert "Karen crashed" in karen


def test_text_from_the_models_stays_inside_the_code_block() -> None:
    item = KarenItem("1", "spec", "x", "proven", "```\n@someone <img src=x>\n~~~")
    listed = ChecklistItem("1", "spec", "```", "@else", "```")
    report = KarenReport(items=(item,), unrequested=("```",))

    text = format_report(Judgement(Checklist((listed,)), report, ()), "abc")

    _, inside, after = text.split("```")
    assert "@someone" in inside and "@else" in inside
    assert not after.strip()


def _commit(repo: Path) -> None:
    _git(repo, "add", "--all")
    _git(repo, "commit", "--quiet", "--message", "x")


def _git(repo: Path, *args: str) -> None:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    subprocess.run(["git", *identity, *args], cwd=repo, check=True, capture_output=True)
