from pathlib import Path

import pytest

from black_factory.sandbox.container import Sandbox
from black_factory.sandbox.tool_server import ToolBox

pytestmark = [pytest.mark.docker, pytest.mark.usefixtures("sandbox_image")]


def test_run_reports_output_and_exit_code(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        answer = ToolBox(sandbox.name).run("echo hi; exit 2")

    assert answer == "hi\n[exit code 2]"


def test_write_file_creates_folders_inside_work(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        ToolBox(sandbox.name).write_file("src/new.rs", "fn main() {}\n")

    assert (tmp_path / "src" / "new.rs").read_bytes() == b"fn main() {}\n"


def test_write_file_refuses_paths_outside_work(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        answer = ToolBox(sandbox.name).write_file("../etc/x", "no")

    assert "outside" in answer


def test_replace_text_changes_one_exact_match(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("one two three\n")

    with Sandbox(tmp_path, network=False) as sandbox:
        ToolBox(sandbox.name).replace_text("a.txt", "two", "2")

    assert (tmp_path / "a.txt").read_text() == "one 2 three\n"


def test_replace_text_refuses_a_missing_or_repeated_match(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x x\n")

    with Sandbox(tmp_path, network=False) as sandbox:
        tools = ToolBox(sandbox.name)
        missing = tools.replace_text("a.txt", "y", "z")
        repeated = tools.replace_text("a.txt", "x", "z")

    assert "not found" in missing
    assert "2 times" in repeated
    assert (tmp_path / "a.txt").read_text() == "x x\n"


def test_long_output_is_cut(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        answer = ToolBox(sandbox.name).run("head -c 50000 /dev/zero | tr '\\0' a")

    assert len(answer) < 21_000
    assert "cut" in answer
