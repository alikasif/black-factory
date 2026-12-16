import subprocess
from pathlib import Path

import pytest

from black_factory.repo.clone import Clone


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    """A repository on disk that stands in for GitHub."""
    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "--quiet", "--initial-branch=main")
    (seed / "a.txt").write_text("one\n", newline="\n")
    _git(seed, "add", "--all")
    _git(seed, "commit", "--quiet", "--message", "x")
    _git(tmp_path, "clone", "--quiet", "--bare", "seed", "origin.git")
    return tmp_path / "origin.git"


@pytest.fixture
def clone(origin: Path, tmp_path: Path) -> Clone:
    return Clone(tmp_path / "clone", origin.as_uri())


def test_a_branch_is_committed_and_pushed(clone: Clone, origin: Path) -> None:
    clone.start_branch("ticket/7")
    (clone.folder / "b.txt").write_text("new\n", newline="\n")

    commit = clone.commit("add b")
    clone.push_branch("ticket/7")

    assert _git(origin, "rev-parse", "ticket/7").strip() == commit
    assert _git(origin, "show", "ticket/7:b.txt") == "new\n"


def test_a_new_start_forgets_an_unfinished_attempt(clone: Clone, origin: Path) -> None:
    clone.start_branch("ticket/7")
    (clone.folder / "a.txt").write_text("half done\n")
    (clone.folder / "junk.txt").write_text("junk\n")
    clone.commit("abandoned")
    clone.push_branch("ticket/7")
    (clone.folder / "more.txt").write_text("junk\n")

    clone.start_branch("ticket/7")

    files = {path.name for path in clone.folder.iterdir()} - {".git"}
    assert files == {"a.txt"}
    assert (clone.folder / "a.txt").read_text() == "one\n"
    clone.push_branch("ticket/7")  # although GitHub still has the old attempt


def test_a_branch_starts_from_the_newest_main(
    clone: Clone, origin: Path, tmp_path: Path
) -> None:
    clone.start_branch("ticket/7")
    seed = tmp_path / "seed"
    (seed / "later.txt").write_text("x\n")
    _git(seed, "add", "--all")
    _git(seed, "commit", "--quiet", "--message", "later")
    _git(seed, "push", "--quiet", str(origin), "main")

    clone.start_branch("ticket/8")

    assert (clone.folder / "later.txt").exists()


def test_the_diff_shows_new_files_too(clone: Clone) -> None:
    clone.start_branch("ticket/7")
    (clone.folder / "a.txt").write_text("two\n", newline="\n")
    (clone.folder / "b.txt").write_text("new\n", newline="\n")

    diff = clone.diff()

    assert "-one\n+two" in diff
    assert "+new" in diff


def _git(folder: Path, *args: str) -> str:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    done = subprocess.run(
        ["git", *identity, *args], cwd=folder, check=True, capture_output=True
    )
    return done.stdout.decode()
