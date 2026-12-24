import subprocess
from pathlib import Path

import pytest

from black_factory.deploy import contract
from black_factory.deploy.app_client import AppClient
from black_factory.deploy.contract import run_contract
from black_factory.quality.report import StationResult

APP = AppClient("https://copy.example", "the-login")
OPENAPI = '{"openapi": "3.1.0"}'


class FakeRun:
    """Stands in for ``subprocess.run``; keeps what it was asked to run."""

    def __init__(self, exit_code: int = 0, output: str = "", hangs: bool = False):
        self.exit_code, self.output, self.hangs = exit_code, output, hangs
        self.args: list[str] = []
        self.env: dict[str, str] = {}
        self.config = ""
        self.schema = ""

    def __call__(
        self, args: list[str], env: dict[str, str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        self.args, self.env = args, env
        self.config = Path(args[args.index("--config-file") + 1]).read_text()
        self.schema = Path(args[args.index("run") + 1]).read_text()
        if self.hangs:
            raise subprocess.TimeoutExpired(args, 1)
        return subprocess.CompletedProcess(args, self.exit_code, self.output, "")


@pytest.fixture
def fake(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> FakeRun:
    run = FakeRun(**getattr(request, "param", {}))
    monkeypatch.setattr(contract.subprocess, "run", run)
    return run


def test_schemathesis_runs_pinned_with_every_check_on_the_copy(fake: FakeRun) -> None:
    run_contract(APP, OPENAPI)

    assert fake.args[:2] == ["uvx", "schemathesis@4.36.5"]
    assert fake.schema == OPENAPI
    assert fake.args[fake.args.index("--url") + 1] == "https://copy.example"
    assert fake.args[fake.args.index("--checks") + 1] == "all"
    assert "stateful" not in fake.args[fake.args.index("--phases") + 1]


def test_the_login_is_only_in_the_environment(fake: FakeRun) -> None:
    run_contract(APP, OPENAPI)

    assert not any("the-login" in arg for arg in fake.args)
    assert "the-login" not in fake.config
    assert "${" in fake.config
    name = fake.config.split("${")[1].split("}")[0]
    assert fake.env[name] == "the-login"


@pytest.mark.parametrize("fake", [{"output": "No issues found"}], indirect=True)
def test_no_issues_passes(fake: FakeRun) -> None:
    assert run_contract(APP, OPENAPI) == StationResult(
        "contract", True, True, "No issues found"
    )


@pytest.mark.parametrize(
    "fake",
    [{"exit_code": 1, "output": "ST103"}, {"exit_code": 2, "output": "no schema"}],
    indirect=True,
    ids=["a check failed", "nothing was tested"],
)
def test_any_exit_code_but_0_fails_and_blocks(fake: FakeRun) -> None:
    result = run_contract(APP, OPENAPI)

    assert (result.passed, result.blocking) == (False, True)
    assert fake.output in result.text


@pytest.mark.parametrize("fake", [{"hangs": True}], indirect=True)
def test_a_run_past_its_time_fails(fake: FakeRun) -> None:
    result = run_contract(APP, OPENAPI)

    assert (result.passed, result.blocking) == (False, True)
    assert "did not finish" in result.text


@pytest.mark.parametrize(
    "fake", [{"exit_code": 1, "output": "x" * 50_000 + "the summary"}], indirect=True
)
def test_a_long_report_keeps_its_end(fake: FakeRun) -> None:
    text = run_contract(APP, OPENAPI).text

    assert len(text) < 7_000
    assert text.endswith("the summary")
