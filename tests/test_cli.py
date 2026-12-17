"""The commands that the workflows call. A PR cannot test these on GitHub, because
the workflows run main's code: a mistake here would block every later PR."""

import subprocess
from pathlib import Path
from typing import Literal

import pytest

from black_factory import cli
from black_factory.agents.karen import KarenItem, KarenReport
from black_factory.commands import gate

GO_AHEAD = [
    *("gate", "go-ahead", "--rules=success", "--karen-needed=true"),
    *("--human=skipped", "--human-needed=false"),
]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """``main`` checked out, and a branch ``fix/x`` of the owner's."""
    folder = tmp_path / "repo"
    folder.mkdir()
    _git(folder, "init", "--quiet", "--initial-branch=main")
    _git(folder, "commit", "--quiet", "--allow-empty", "--message", "x")
    _git(folder, "switch", "--quiet", "--create", "fix/x")
    (folder / "code.txt").write_text("new\n")
    _git(folder, "add", "--all")
    _git(folder, "commit", "--quiet", "--message", "x")
    _git(folder, "switch", "--quiet", "main")
    monkeypatch.chdir(folder)
    return folder


def _run(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    monkeypatch.setattr("sys.argv", ["black-factory", *args])
    cli.main()


def test_go_ahead_says_go(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(monkeypatch, *GO_AHEAD, "--karen=success")

    assert capsys.readouterr().out == "go-ahead\n"


def test_no_go_ahead_fails_the_job(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(SystemExit, match="no go-ahead"):
        _run(monkeypatch, *GO_AHEAD, "--karen=failure")


@pytest.mark.usefixtures("repo")
def test_rules_tells_the_workflow_who_must_look(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    _run(monkeypatch, "gate", "rules", "--repo=o/r", "--branch=fix/x", "--head=fix/x")

    assert output.read_text().splitlines() == [
        "human_needed=true",
        "karen_needed=false",
    ]


@pytest.mark.parametrize("status", ["proven", "contradicted"])
def test_karen_posts_her_report_and_a_no_fails_the_job(
    monkeypatch: pytest.MonkeyPatch, status: Literal["proven", "contradicted"]
) -> None:
    posted: list[tuple[str, int, str]] = []
    report = KarenReport((KarenItem("spec", "answers 200", status, "ran it"),), ())
    _replace(monkeypatch, "read_ticket", lambda *_: "the ticket")
    _replace(monkeypatch, "build_images", lambda _: None)
    _replace(monkeypatch, "judge_change", lambda *_: report)
    _replace(monkeypatch, "comment", lambda *args: posted.append(args))
    monkeypatch.setenv("KAREN_OPENROUTER_KEY", "key")
    pull = ["--repo=o/r", "--branch=ticket/7", "--head=abc", "--pr=8", "--model=m"]

    if status == "proven":
        _run(monkeypatch, "gate", "karen", *pull)
    else:
        with pytest.raises(SystemExit, match="Karen says no"):
            _run(monkeypatch, "gate", "karen", *pull)

    ((repo, number, text),) = posted
    assert (repo, number) == ("o/r", 8)
    assert "Commit abc." in text


def test_wrong_settings_are_reported_without_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env here

    with pytest.raises(SystemExit) as stopped:
        _run(monkeypatch, "doctor")

    assert "OPENROUTER_API_KEY" in str(stopped.value)


def _replace(monkeypatch: pytest.MonkeyPatch, name: str, stand_in: object) -> None:
    monkeypatch.setattr(gate, name, stand_in)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
