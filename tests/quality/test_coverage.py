"""Coverage of the changed lines: reading lcov and the share, then a real run."""

from pathlib import Path

import pytest

from black_factory.quality.coverage import measure_changed_lines, parse_lcov, share
from black_factory.repo.workspace import copy_app_out
from black_factory.sandbox.cargo import fetch_crates
from black_factory.sandbox.container import Sandbox

FIXTURES = Path(__file__).parents[1] / "fixtures"
LCOV = """SF:/work/src/main.rs
DA:1,3
DA:2,0
DA:5,1
LF:3
LH:2
end_of_record
SF:/work/src/other.rs
DA:7,0
end_of_record
"""


def test_lcov_gives_the_hit_count_of_each_line_by_path_inside_the_app() -> None:
    assert parse_lcov(LCOV) == {
        "src/main.rs": {1: 3, 2: 0, 5: 1},
        "src/other.rs": {7: 0},
    }


def test_only_changed_lines_that_are_code_count() -> None:
    hits = parse_lcov(LCOV)
    changed = {"src/main.rs": {1, 2, 3}, "src/other.rs": {7}, "tests/x.rs": {1}}

    assert share(hits, changed) == (3, 1, ["src/main.rs:2", "src/other.rs:7"])


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image")
@pytest.mark.parametrize(
    ("changed_code", "passed"), [("health", True), ("never", False)]
)
def test_a_real_run_counts_lines_the_started_server_runs(
    tmp_path: Path, changed_code: str, passed: bool
) -> None:
    """The tests start the server and call /health; a handler no test calls fails."""
    work = tmp_path / "notes-api"
    copy_app_out(FIXTURES, "notes-api", work)
    main = work / "src" / "main.rs"
    code = main.read_text(encoding="utf-8").replace(
        '.route("/health", get(health))',
        '.route("/health", get(health)).route("/never", get(never))',
    )
    code += 'async fn never() -> &\'static str {\n    "never"\n}\n'
    main.write_text(code, encoding="utf-8", newline="\n")
    lines = code.splitlines()
    start = next(i for i, line in enumerate(lines, 1) if f"fn {changed_code}()" in line)
    with Sandbox(work, network=True) as sandbox:
        fetch_crates(sandbox)

    with Sandbox(work, network=False) as sandbox:
        result = measure_changed_lines(
            sandbox, {"src/main.rs": set(range(start, start + 3))}, 0.8
        )

    assert result.passed == passed, result.text
    assert result.blocking
