import subprocess
from pathlib import Path

import pytest

from black_factory.sandbox.container import Sandbox

pytestmark = [pytest.mark.docker, pytest.mark.usefixtures("sandbox_image")]


def test_run_returns_exit_code_and_output(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        result = sandbox.run("echo hello; exit 3", timeout_s=30)

    assert result.exit_code == 3
    assert result.output.strip() == "hello"


def test_commands_see_the_work_folder(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("from host")

    with Sandbox(tmp_path, network=False) as sandbox:
        result = sandbox.run("cat note.txt", timeout_s=30)

    assert result.output == "from host"


def test_commands_do_not_run_as_root(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        result = sandbox.run("id -u", timeout_s=30)

    assert result.output.strip() != "0"


def test_container_is_removed_on_exit(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        name = sandbox.name

    found = subprocess.run(
        ["docker", "ps", "--all", "--quiet", "--filter", f"name=^{name}$"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert found.stdout.strip() == ""


def test_slow_command_is_stopped(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        result = sandbox.run("sleep 30", timeout_s=2)

    assert result.timed_out


def test_errors_and_output_keep_their_order(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        result = sandbox.run("echo one; echo two >&2; echo three", timeout_s=30)

    assert result.output.split() == ["one", "two", "three"]
