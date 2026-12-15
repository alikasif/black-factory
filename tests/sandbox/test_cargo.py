import shutil
from pathlib import Path

import pytest

from black_factory.sandbox.cargo import DoneTest, run_done_test
from black_factory.sandbox.container import Sandbox

pytestmark = [pytest.mark.docker, pytest.mark.usefixtures("sandbox_image")]

APP = Path(__file__).parents[2] / "apps" / "notes-api"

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

DOES_NOT_COMPILE = """#[test]
fn broken() {
    let x: u8 = "not a number";
}
"""


def app_with_done_test(tmp_path: Path, source: str) -> Path:
    work = tmp_path / "notes-api"
    shutil.copytree(APP, work, ignore=shutil.ignore_patterns("target"))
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
