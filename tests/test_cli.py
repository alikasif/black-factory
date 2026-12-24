"""The commands that the workflows call. A PR cannot test these on GitHub, because
the workflows run main's code: a mistake here would block every later PR."""

import json
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

import pytest

from black_factory import cli
from black_factory.agents.checklist import Checklist, ChecklistItem
from black_factory.agents.karen import Judgement, KarenItem, KarenReport
from black_factory.commands import cloud, deploy, gate
from black_factory.deploy.karen_check import Copies
from black_factory.deploy.release import Staged
from black_factory.deploy.shipment import NotAllowed
from black_factory.gate.karen_job import Models
from black_factory.quality.report import StationResult
from black_factory.targets.container_apps.account import Account
from black_factory.targets.container_apps.setup import Step
from black_factory.targets.target import Release, Version
from black_factory.tickets.ticket import Ticket

GO_AHEAD = [
    *("gate", "go-ahead", "--rules=success", "--quality=success"),
    "--karen-needed=true",
    *("--human=skipped", "--human-needed=false"),
]
CHECKLIST = Checklist((ChecklistItem("1", "spec", "answers 200", "GET it", "200"),))
PULL = [
    *("--repo=o/r", "--branch=ticket/7", "--head=abc", "--pr=8"),
    *("--model=m", "--checklist-model=w"),
]
STATIONS = StationResult("coverage", passed=True, blocking=True, text="all lines")
ACCOUNT = Account("test subscription", "sub", "tenant", "owner")
SHIPMENT = ["deploy", "shipment", "--repo=o/r", "--head=abc", "--merged=def"]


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
    judged: list[tuple[object, ...]] = []
    item = KarenItem("1", "spec", "answers 200", status, "ran it")
    judgement = Judgement(CHECKLIST, KarenReport((item,), ()), (STATIONS,))

    def fake_judge(*args: object) -> Judgement:
        judged.append(args)
        return judgement

    monkeypatch.setattr(gate, "read_karen_report", lambda *_: None)
    monkeypatch.setattr(
        gate, "read_ticket", lambda *_: Ticket(7, "web", "a goal", "Slice 1", "")
    )
    monkeypatch.setattr(gate, "build_images", lambda _: None)
    monkeypatch.setattr(gate, "judge_change", fake_judge)
    monkeypatch.setattr(gate, "comment", lambda *args: posted.append(args))
    monkeypatch.setenv("KAREN_OPENROUTER_KEY", "key")
    stations = json.dumps({"web": [vars(STATIONS)], "other": []})

    if status == "proven":
        _run(monkeypatch, "gate", "karen", *PULL, f"--stations={stations}")
    else:
        with pytest.raises(SystemExit, match="Karen says no"):
            _run(monkeypatch, "gate", "karen", *PULL, f"--stations={stations}")

    ((_, head, _, given, models, key),) = judged
    assert (head, given, key) == ("abc", [STATIONS], "key")
    assert models == Models(karen="m", checklist="w")
    ((repo, number, text),) = posted
    assert (repo, number) == ("o/r", 8)
    assert "Commit abc." in text


def test_karen_never_answers_twice_about_one_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gate, "read_karen_report", lambda *_: "her earlier findings")
    monkeypatch.setattr(gate, "judge_change", _must_not_run)

    with pytest.raises(SystemExit, match="Karen already said no to abc"):
        _run(monkeypatch, "gate", "karen", *PULL, "--stations={}")


@pytest.mark.parametrize("model", ["--model=", "--checklist-model= "])
def test_karen_needs_both_models(monkeypatch: pytest.MonkeyPatch, model: str) -> None:
    with pytest.raises(SystemExit):
        _run(monkeypatch, "gate", "karen", *PULL, "--stations={}", model)


def test_shipment_tells_the_workflow_which_apps_to_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(deploy, "check_go", lambda *_: None)
    monkeypatch.setattr(deploy, "find_apps", lambda *_: ["one", "two"])

    _run(monkeypatch, *SHIPMENT)

    assert output.read_text() == "apps=one two\n"


def test_a_pr_without_a_real_go_ships_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise NotAllowed("go-ahead is missing")

    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(deploy, "check_go", refuse)

    with pytest.raises(SystemExit, match="go-ahead is missing"):
        _run(monkeypatch, *SHIPMENT)

    assert not output.exists()


def test_wrong_settings_are_reported_without_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env here

    with pytest.raises(SystemExit) as stopped:
        _run(monkeypatch, "doctor")

    assert "OPENROUTER_API_KEY" in str(stopped.value)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def app_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An app ``web`` released to Container Apps, and ``tool`` that is not."""
    for app, section in (
        ("web", '[deploy]\ntarget = "container-apps"\n'),
        ("tool", ""),
    ):
        folder = tmp_path / "apps" / app
        folder.mkdir(parents=True)
        (folder / "factory.toml").write_text(
            f"max_turns = 5\nrisky_paths = []\n{section}"
        )
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.usefixtures("app_folder")
def test_cloud_setup_changes_nothing_without_a_yes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fake_cloud(monkeypatch, [Step("thing one", None, _must_not_run)], "n")

    _run(monkeypatch, "cloud", "setup", "--app", "web")

    out = capsys.readouterr().out
    assert "subscription: test subscription" in out
    assert "thing one" in out
    assert "nothing changed" in out


@pytest.mark.usefixtures("app_folder")
def test_cloud_setup_sets_the_github_environments_after_azure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    done: list[str] = []
    github = _fake_cloud(
        monkeypatch, [Step("azure", None, lambda: done.append("azure"))], "y"
    )

    _run(monkeypatch, "cloud", "setup", "--app", "web")

    assert done == ["azure"]
    assert github == [
        ("environment", "prod"),
        ("variable", "AZURE_CLIENT_ID", "clientId-of-black-factory-deployer", "prod"),
        ("environment", "prod-test"),
        (
            "variable",
            "AZURE_CLIENT_ID",
            "clientId-of-black-factory-tester",
            "prod-test",
        ),
        ("variable", "AZURE_TENANT_ID", "tenant", ""),
        ("variable", "AZURE_SUBSCRIPTION_ID", "sub", ""),
        ("variable", "AZURE_REGION", "eastus", ""),
    ]


def _fake_cloud(
    monkeypatch: pytest.MonkeyPatch, steps: list[Step], answer: str
) -> list[tuple[str, ...]]:
    """Azure and GitHub as fakes; returns what was set at GitHub."""
    github: list[tuple[str, ...]] = []
    monkeypatch.setattr(cloud, "read_account", lambda: ACCOUNT)
    monkeypatch.setattr(cloud, "list_steps", lambda *_: steps)
    monkeypatch.setattr(cloud, "login_subject", lambda repo, env: f"{repo}:{env}")
    monkeypatch.setattr(
        cloud, "identity_id", lambda _, identity, kind: f"{kind}-of-{identity.name}"
    )
    monkeypatch.setattr(
        cloud,
        "create_environment",
        lambda _, name: github.append(("environment", name)),
    )
    monkeypatch.setattr(
        cloud,
        "set_variable",
        lambda _, name, value, environment="": github.append(
            ("variable", name, value, environment)
        ),
    )
    monkeypatch.setattr("builtins.input", lambda _: answer)
    return github


@pytest.mark.usefixtures("app_folder")
def test_cloud_setup_refuses_an_app_not_released_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(SystemExit, match="tool is not released to container-apps"):
        _run(monkeypatch, "cloud", "setup", "--app", "tool")


def _must_not_run() -> None:
    raise AssertionError("created without a yes")


@pytest.mark.usefixtures("app_folder")
def test_deploy_stage_adds_each_app_without_traffic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    staged: list[tuple[Release, str]] = []

    class _Host:
        def store_image(self, release: Release, archive: Path) -> str:
            return f"image-from-{archive.name}"

    def fake_stage(target: object, release: Release, image: str) -> Staged:
        staged.append((release, image))
        new = Version(f"{release.app}-prod--pr-7", "https://x", release.commit)
        return Staged(new, {"try1": new, "uat": new})

    monkeypatch.setattr(deploy, "find_target", lambda name: _Host())
    monkeypatch.setattr(deploy, "stage", fake_stage)
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    _run(monkeypatch, "deploy", "stage", "--pull=7", "--merged=abc", "--apps=web")

    assert staged == [(Release("web", 7, "abc"), "image-from-web.tar")]
    copies = '{"web": {"try1": "https://x", "uat": "https://x"}}'
    assert output.read_text() == f"copies={copies}\n"
    assert capsys.readouterr().out == (
        "web: version web-prod--pr-7 answers /health and has no traffic yet\n"
    )


KAREN_AFTER = [
    *("deploy", "karen", "--repo=o/r", "--pull=7", "--merged=abc"),
    *("--branch=ticket/3", "--model=m", "--checklist-model=w", "--uat-model=u"),
    (
        '--copies={"web": {"try1": "https://1", "try2": "https://2",'
        ' "contract": "https://c", "uat": "https://u"}}'
    ),
]


@pytest.fixture
def after_merge(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int, str]]:
    """Karen's job after a merge, with GitHub, Azure and Karen as fakes."""
    posted: list[tuple[str, int, str]] = []

    class _Host:
        def login(self, app: str) -> str:
            return f"login-for-{app}"

    monkeypatch.setattr(deploy, "read_karen_report", lambda *_: None)
    monkeypatch.setattr(deploy, "read_ticket", lambda *_: "the ticket")
    monkeypatch.setattr(deploy, "build_image", lambda *_: None)
    monkeypatch.setattr(deploy, "find_target", lambda name: _Host())
    monkeypatch.setattr(deploy, "comment", lambda *args: posted.append(args))
    monkeypatch.setenv("KAREN_OPENROUTER_KEY", "key")
    return posted


@pytest.mark.usefixtures("app_folder")
@pytest.mark.parametrize("status", ["proven", "contradicted"])
def test_deploy_karen_posts_her_report_and_a_no_stops_the_release(
    monkeypatch: pytest.MonkeyPatch,
    after_merge: list[tuple[str, int, str]],
    status: Literal["proven", "contradicted"],
) -> None:
    judged: list[tuple[object, ...]] = []
    item = KarenItem("1", "spec", "answers 200", status, "saw it")
    judgement = Judgement(CHECKLIST, KarenReport((item,), ()), ())

    def fake_judge(*args: object) -> Judgement:
        judged.append(args)
        return judgement

    monkeypatch.setattr(deploy, "judge_running", fake_judge)

    if status == "proven":
        _run(monkeypatch, *KAREN_AFTER)
    else:
        with pytest.raises(SystemExit, match="Karen says no"):
            _run(monkeypatch, *KAREN_AFTER)

    ((_, release, copies, ticket, models, uat_model, key),) = judged
    assert release == Release("web", 7, "abc")
    assert (ticket, uat_model, key) == ("the ticket", "u", "key")
    assert models == Models(karen="m", checklist="w")
    assert isinstance(copies, Copies)
    assert [copy.url for copy in copies.karen] == ["https://1", "https://2"]
    assert (copies.contract.url, copies.uat.url) == ("https://c", "https://u")
    assert copies.uat.login == "login-for-web"
    ((repo, number, text),) = after_merge
    assert (repo, number) == ("o/r", 7)
    assert "Commit abc." in text


@pytest.mark.usefixtures("app_folder", "after_merge")
def test_deploy_karen_never_answers_twice_about_one_build(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(deploy, "read_karen_report", lambda *_: "earlier findings")
    monkeypatch.setattr(deploy, "judge_running", _must_not_run)

    with pytest.raises(SystemExit, match="Karen already said no to abc"):
        _run(monkeypatch, *KAREN_AFTER)


@pytest.mark.usefixtures("app_folder", "after_merge")
def test_deploy_karen_needs_no_ticket_for_the_owners_own_pr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tickets: list[object] = []
    item = KarenItem("1", "spec", "answers 200", "proven", "saw it")
    judgement = Judgement(CHECKLIST, KarenReport((item,), ()), ())
    monkeypatch.setattr(deploy, "read_ticket", _must_not_run)
    monkeypatch.setattr(
        deploy, "judge_running", lambda *args: tickets.append(args[3]) or judgement
    )
    owners = [arg.replace("ticket/3", "fix/typo") for arg in KAREN_AFTER]

    _run(monkeypatch, *owners)

    assert tickets == [None]


NEW_VERSION = Version("web-prod--pr-7", "https://new", "abc")


@dataclass
class _Versions:
    """A host that knows some versions by name, and what was switched off."""

    known: dict[str, Version]
    off: list[str] = field(default_factory=list)

    def find_version(self, app: str, name: str) -> Version | None:
        return self.known.get(name)

    def switch_off(self, app: str, version: Version) -> None:
        self.off.append(version.name)


@pytest.mark.usefixtures("app_folder")
def test_deploy_switch_moves_traffic_to_the_version_karen_tested(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    switched: list[tuple[object, ...]] = []
    host = _Versions({"pr-7": NEW_VERSION})
    monkeypatch.setattr(deploy, "find_target", lambda name: host)
    monkeypatch.setattr(deploy, "switch", lambda *args: switched.append(args))

    _run(monkeypatch, "deploy", "switch", "--pull=7", "--merged=abc", "--apps=web")

    ((target, release, new, _),) = switched
    assert (target, release, new) == (host, Release("web", 7, "abc"), NEW_VERSION)
    assert capsys.readouterr().out == "web: all traffic is on web-prod--pr-7\n"


@pytest.mark.usefixtures("app_folder")
def test_deploy_switch_without_the_new_version_moves_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(deploy, "find_target", lambda name: _Versions({}))
    monkeypatch.setattr(deploy, "switch", _must_not_run)

    with pytest.raises(SystemExit, match="web: version pr-7 is missing"):
        _run(monkeypatch, "deploy", "switch", "--pull=7", "--merged=abc", "--apps=web")


@pytest.mark.usefixtures("app_folder")
def test_deploy_tidy_switches_off_the_copies_that_exist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = _Versions(
        {
            name: replace(NEW_VERSION, name=f"web-prod--{name}")
            for name in ("pr-7-try1", "pr-7-uat")
        }
    )
    monkeypatch.setattr(deploy, "find_target", lambda name: host)

    _run(monkeypatch, "deploy", "tidy", "--pull=7", "--apps=web")

    assert host.off == ["web-prod--pr-7-try1", "web-prod--pr-7-uat"]


def test_deploy_report_names_the_jobs_that_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reported: list[tuple[object, ...]] = []
    monkeypatch.setattr(deploy, "open_issue", lambda *args: reported.append(args))
    results = {
        "shipment": {"result": "success"},
        "stage": {"result": "success"},
        "karen": {"result": "failure"},
        "switch": {"result": "skipped"},
    }

    _run(
        monkeypatch,
        *("deploy", "report", "--repo=o/r", "--pull=7", "--run-url=https://run"),
        f"--results={json.dumps(results)}",
    )

    assert reported == [("o/r", 7, ["karen"], "https://run")]


@pytest.mark.parametrize("passed", [True, False])
def test_gate_quality_fails_the_job_when_a_station_stops_the_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    passed: bool,
) -> None:
    result = StationResult("coverage", passed, True, "3 of 4 changed lines")
    monkeypatch.setattr(gate, "build_image", lambda *_: None)
    monkeypatch.setattr(gate, "judge_quality", lambda *_: {"web": [result]})
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    if passed:
        _run(monkeypatch, "gate", "quality", "--head=abc")
    else:
        with pytest.raises(SystemExit, match="a quality gate failed"):
            _run(monkeypatch, "gate", "quality", "--head=abc")

    assert "3 of 4 changed lines" in capsys.readouterr().out
    name, _, value = output.read_text().strip().partition("=")
    assert name == "results"
    assert json.loads(value) == {"web": [vars(result)]}
