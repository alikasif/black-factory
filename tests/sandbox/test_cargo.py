import os
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from black_factory.repo.workspace import copy_app_out
from black_factory.sandbox.cargo import (
    DoneTest,
    fetch_crates,
    is_formatted,
    run_checks,
    run_done_test,
)
from black_factory.sandbox.container import CommandResult, Sandbox, SandboxError

pytestmark = [pytest.mark.docker, pytest.mark.usefixtures("sandbox_image")]

# A fixed copy of the sample app, so that tickets for the real one break no test.
FIXTURES = Path(__file__).parents[1] / "fixtures"

PASSES = """mod common;

#[test]
fn health_answers() {
    let server = common::start();
    assert_eq!(server.get("/health").0, 200);
}
"""

FAILS = """mod common;

#[test]
fn notes_are_listed() {
    let server = common::start();
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}
"""

# What a pasted test often looks like: the whole of it indented.
BADLY_FORMATTED = FAILS.replace("#[test]", "  #[test]")

DOES_NOT_COMPILE = """#[test]
fn broken() {
    let x: u8 = "not a number";
}
"""


def app_with_done_test(tmp_path: Path, source: str) -> Path:
    work = tmp_path / "notes-api"
    copy_app_out(FIXTURES, "notes-api", work)
    (work / "tests" / "done_7.rs").write_text(source, newline="\n")
    return work


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (PASSES, DoneTest.PASSES),
        (FAILS, DoneTest.FAILS),
        (DOES_NOT_COMPILE, DoneTest.DOES_NOT_COMPILE),
    ],
)
def test_done_test_outcome(tmp_path: Path, source: str, expected: DoneTest) -> None:
    work = app_with_done_test(tmp_path, source)

    with Sandbox(work, network=True) as sandbox:
        assert run_done_test(sandbox, 7) == expected


@pytest.mark.parametrize(
    "judge",
    [
        lambda sandbox: run_done_test(sandbox, 7) == DoneTest.FAILS,
        lambda sandbox: run_checks(sandbox).exit_code != 0,
        lambda sandbox: (
            fetch_crates(sandbox)
            or sandbox.run("cargo test --test done_7", 300).exit_code != 0
        ),
    ],
    ids=["done test", "checks", "an agent after fetching"],
)
def test_code_that_looks_older_than_the_last_build_is_still_built(
    tmp_path: Path, judge: Callable[[Sandbox], bool]
) -> None:
    """Docker's clock can be ahead of Windows', which dates the files."""
    with Sandbox(app_with_done_test(tmp_path / "1", PASSES), network=True) as sandbox:
        assert run_checks(sandbox).exit_code == 0
        assert run_done_test(sandbox, 7) == DoneTest.PASSES
    work = app_with_done_test(tmp_path / "2", FAILS)
    hour_ago = time.time() - 3600
    for file in work.rglob("*.rs"):
        os.utime(file, (hour_ago, hour_ago))

    with Sandbox(work, network=True) as sandbox:
        assert judge(sandbox)


def test_running_out_of_time_is_not_a_test_result(tmp_path: Path) -> None:
    class SlowSandbox(Sandbox):
        def run(
            self, command: str, timeout_s: int, stdin: str | None = None
        ) -> CommandResult:
            return CommandResult(exit_code=124, output="", timed_out=True)

    with pytest.raises(SandboxError, match="out of time"):
        run_done_test(SlowSandbox(tmp_path, network=False), 7)


@pytest.mark.parametrize(
    ("done_test", "main_suffix", "expected"),
    [
        (PASSES, "", None),
        (PASSES, "fn  badly_formatted() {}\n", "Diff in"),
        (PASSES, "\nfn never_used() {}\n", "never used"),
        (FAILS, "", "notes_are_listed"),
    ],
)
def test_checks_cover_format_lint_and_tests(
    tmp_path: Path, done_test: str, main_suffix: str, expected: str | None
) -> None:
    work = app_with_done_test(tmp_path, done_test)
    main = work / "src" / "main.rs"
    main.write_text(main.read_text() + main_suffix, newline="\n")

    with Sandbox(work, network=True) as sandbox:
        result = run_checks(sandbox)

    assert (result.exit_code == 0) == (expected is None)
    assert expected is None or expected in result.output


def test_a_build_of_abandoned_code_is_not_reused(tmp_path: Path) -> None:
    attempt = tmp_path / "first" / "notes-api"
    copy_app_out(FIXTURES, "notes-api", attempt)
    main = attempt / "src" / "main.rs"
    route = 'Router::new().route("/notes", get(async || "[]"))'
    main.write_text(main.read_text().replace("Router::new()", route), newline="\n")
    (attempt / "tests" / "done_7.rs").write_text(FAILS, newline="\n")
    with Sandbox(attempt, network=True) as sandbox:
        assert run_done_test(sandbox, 7) == DoneTest.PASSES

    again = tmp_path / "second" / "notes-api"
    copy_app_out(FIXTURES, "notes-api", again)
    (again / "tests" / "done_7.rs").write_text(FAILS, newline="\n")
    with Sandbox(again, network=True) as sandbox:
        assert run_done_test(sandbox, 7) == DoneTest.FAILS


@pytest.mark.parametrize(
    ("source", "formatted"), [(FAILS, True), (BADLY_FORMATTED, False)]
)
def test_a_badly_formatted_done_test_is_found(
    tmp_path: Path, source: str, formatted: bool
) -> None:
    with Sandbox(app_with_done_test(tmp_path, source), network=False) as sandbox:
        assert is_formatted(sandbox, 7) == formatted


def test_the_format_check_reads_cargo_toml_with_windows_line_ends(
    tmp_path: Path,
) -> None:
    work = app_with_done_test(tmp_path, FAILS)
    cargo = work / "Cargo.toml"
    cargo.write_bytes(cargo.read_bytes().replace(b"\n", b"\r\n"))

    with Sandbox(work, network=False) as sandbox:
        assert is_formatted(sandbox, 7)
