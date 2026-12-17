import subprocess
import time
from pathlib import Path

import pytest

from black_factory.sandbox.container import SANDBOX_IMAGE, Sandbox, remove_containers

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


@pytest.mark.parametrize(
    "command",
    ["sleep 40 & echo started", "timeout 1 bash -c 'sleep 40 & wait'; echo started"],
    ids=["left running on purpose", "left behind by a stopped command"],
)
def test_a_process_left_running_does_not_hold_up_the_command(
    tmp_path: Path, command: str
) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        started = time.monotonic()
        result = sandbox.run(command, timeout_s=30)

    assert result.output.strip().endswith("started")
    assert time.monotonic() - started < 15


def test_the_output_before_running_out_of_time_is_kept(tmp_path: Path) -> None:
    with Sandbox(tmp_path, network=False) as sandbox:
        result = sandbox.run("echo so far; (setsid sleep 40 | cat)", timeout_s=2)

    assert result.timed_out
    assert result.output.strip() == "so far"


def test_containers_left_by_a_crash_can_be_removed() -> None:
    def names() -> str:
        args = ["docker", "ps", "--all", "--format", "{{.Names}}"]
        return subprocess.run(args, check=True, capture_output=True, text=True).stdout

    for name in ("left-1", "left-2"):
        start = ["docker", "run", "--detach", "--name", f"test-{name}", SANDBOX_IMAGE]
        subprocess.run([*start, "sleep", "60"], check=True, capture_output=True)

    remove_containers("test-left-")
    remove_containers("test-left-")  # nothing left to remove

    assert "test-left-" not in names()
