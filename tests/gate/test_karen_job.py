import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from black_factory.agents import goose
from black_factory.agents.karen import KarenItem, KarenReport
from black_factory.gate.karen_job import format_report, judge_change
from black_factory.tickets.ticket import Ticket
from tests.fake_model import FakeModel, Reply, call, say

FIXTURES = Path(__file__).parents[1] / "fixtures"
TICKET = Ticket(7, "notes-api", "List the notes.", "Slice 1", "// done\n")
ITEM = KarenItem("spec", "GET /notes answers 200", "proven", "ran it")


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
def judge(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[FakeModel], KarenReport | None]:
    def _judge(model: FakeModel) -> KarenReport | None:
        monkeypatch.setattr(goose, "OPENROUTER", model.url)
        with model:
            return judge_change(repo, "pr", TICKET, "fake/model", "key")

    return _judge


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image", "goose_image")
def test_karen_sees_the_code_of_the_pr_and_the_documents_of_main(
    judge: Callable[[FakeModel], KarenReport | None],
) -> None:
    look = call("sandbox__run", command="cat src/from_the_pr.rs; ls -d .git")
    model = FakeModel(look, _answer("proven"))

    report = judge(model)

    assert report == KarenReport(items=(ITEM,), unrequested=())
    told = str(model.requests[0]["messages"])
    assert "+// code of the PR" in told
    assert "kept exactly as sent" in told  # from the spec on main
    seen = str(model.requests[-1]["messages"])
    assert "// code of the PR" in seen
    assert "cannot access '.git'" in seen or "cannot access \\'.git" in seen


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image", "goose_image")
def test_a_crash_gets_one_more_try_and_a_no_does_not(
    judge: Callable[[FakeModel], KarenReport | None],
) -> None:
    tries: list[str] = []

    def count(name: str) -> Callable[[], None]:
        return lambda: tries.append(name)

    no = FakeModel(_answer("contradicted"), on_request=count("no"))
    report = judge(no)
    assert report is not None
    assert report.items[0].status == "contradicted"
    assert tries.count("no") == 1

    assert judge(FakeModel(say("Looks fine to me."))) is None


def test_the_report_names_the_decision_and_every_open_point() -> None:
    bad = KarenItem("spec", "answers 422", "contradicted", "got 400\nsee src/main.rs")
    report = KarenReport(items=(ITEM, bad), unrequested=("GET /count",))

    text = format_report(report, "abc1234")

    assert text.startswith("## Karen: no")
    assert "abc1234" in text
    for part in ("GET /notes answers 200", "answers 422", "got 400", "GET /count"):
        assert part in text


def test_a_go_and_a_crash_are_reported_as_such() -> None:
    go = format_report(KarenReport(items=(ITEM,), unrequested=()), "abc")
    assert go.startswith("## Karen: go")
    assert format_report(None, "abc").startswith("## Karen: no")


def test_text_from_the_model_stays_inside_the_code_block() -> None:
    item = KarenItem("spec", "x", "proven", "```\n@someone <img src=x>\n~~~")

    text = format_report(KarenReport(items=(item,), unrequested=("```",)), "abc")

    _, inside, after = text.split("```")
    assert "@someone" in inside
    assert not after.strip()


def _commit(repo: Path) -> None:
    _git(repo, "add", "--all")
    _git(repo, "commit", "--quiet", "--message", "x")


def _git(repo: Path, *args: str) -> None:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    subprocess.run(["git", *identity, *args], cwd=repo, check=True, capture_output=True)
