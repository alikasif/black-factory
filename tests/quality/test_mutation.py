"""The mutation report from cargo-mutants' lists, then a real run."""

from pathlib import Path

import pytest

from black_factory.quality.mutation import judge_mutants, run_mutants
from black_factory.repo.workspace import copy_app_out
from black_factory.sandbox.cargo import fetch_crates
from black_factory.sandbox.container import Sandbox

FIXTURES = Path(__file__).parents[1] / "fixtures"
MISSED = 'src/main.rs:9:5: replace never -> &\'static str with "xyzzy"'


def test_a_missed_mutant_fails_the_station_and_is_listed() -> None:
    found = {"caught": ["c1", "c2"], "missed": [MISSED], "timeout": [], "unviable": []}

    result = judge_mutants(found, blocking=False)

    assert not result.passed
    assert not result.blocking
    assert result.text.startswith("3 mutants: 2 caught, 1 missed, 0 timed out")
    assert MISSED in result.text


def test_timed_out_mutants_count_as_noticed() -> None:
    """The tests hung on them: a hang fails the build as surely as an error."""
    found = {"caught": [], "missed": [], "timeout": ["t1"], "unviable": ["u1"]}

    assert judge_mutants(found, blocking=True).passed


def test_a_change_without_code_has_nothing_to_mutate(tmp_path: Path) -> None:
    """No container is started: the sandbox is never entered."""
    result = run_mutants(Sandbox(tmp_path, network=False), diff="", blocking=False)

    assert result.passed
    assert result.text == "nothing changed"


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image")
@pytest.mark.parametrize(("handler", "passed"), [("health", True), ("never", False)])
def test_a_real_run_finds_changed_code_no_test_notices(
    tmp_path: Path, handler: str, passed: bool
) -> None:
    """The tests call /health; a handler no test calls leaves a missed mutant."""
    work = tmp_path / "notes-api"
    copy_app_out(FIXTURES, "notes-api", work)
    main = work / "src" / "main.rs"
    before = main.read_text(encoding="utf-8")
    after = (
        before.replace(
            '.route("/health", get(health))',
            '.route("/health", get(health)).route("/never", get(never))',
        )
        + 'async fn never() -> &\'static str {\n    "never"\n}\n'
    )
    main.write_text(after, encoding="utf-8", newline="\n")
    lines = after.splitlines()
    start = next(i for i, line in enumerate(lines, 1) if f"fn {handler}()" in line)
    diff = (
        "--- a/src/main.rs\n+++ b/src/main.rs\n"
        f"@@ -{start},0 +{start},3 @@\n"
        + "".join(f"+{line}\n" for line in lines[start - 1 : start + 2])
    )
    with Sandbox(work, network=True) as sandbox:
        fetch_crates(sandbox)

    with Sandbox(work, network=False) as sandbox:
        result = run_mutants(sandbox, diff, blocking=False)

    assert result.passed == passed, result.text
    assert not result.text.startswith("0 mutants"), result.text


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image")
def test_a_change_with_no_function_to_mutate_passes(tmp_path: Path) -> None:
    """cargo-mutants then writes none of its lists; a missing list is empty."""
    work = tmp_path / "notes-api"
    copy_app_out(FIXTURES, "notes-api", work)
    main = work / "src" / "main.rs"
    main.write_text(
        main.read_text(encoding="utf-8") + "\n// a comment, no code\n",
        encoding="utf-8",
        newline="\n",
    )
    end = len(main.read_text(encoding="utf-8").splitlines())
    diff = (
        "--- a/src/main.rs\n+++ b/src/main.rs\n"
        f"@@ -{end - 1},0 +{end - 1},2 @@\n+\n+// a comment, no code\n"
    )
    with Sandbox(work, network=True) as sandbox:
        fetch_crates(sandbox)

    with Sandbox(work, network=False) as sandbox:
        result = run_mutants(sandbox, diff, blocking=True)

    assert result.passed, result.text
    assert result.text.startswith("0 mutants"), result.text
