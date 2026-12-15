from pathlib import Path

import pytest

from black_factory.repo.workspace import UnsafeFile, copy_app_back, copy_app_out
from black_factory.sandbox.container import Sandbox


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    app = tmp_path / "clone" / "apps" / "notes"
    (app / "src").mkdir(parents=True)
    (app / "src" / "main.rs").write_text("old")
    (app / "gone.txt").write_text("x")
    (tmp_path / "clone" / "secret.txt").write_text("not part of the app")
    return tmp_path / "clone"


def test_only_the_app_is_copied_out(clone: Path, tmp_path: Path) -> None:
    copy_app_out(clone, "notes", tmp_path / "work")

    assert _files(tmp_path / "work") == {"src/main.rs": "old", "gone.txt": "x"}


def test_changes_new_files_and_deletions_come_back(clone: Path, tmp_path: Path) -> None:
    work = tmp_path / "work"
    copy_app_out(clone, "notes", work)
    (work / "src" / "main.rs").write_text("new")
    (work / "src" / "notes.rs").write_text("added")
    (work / "gone.txt").unlink()

    copy_app_back(work, clone, "notes")

    expected = {"src/main.rs": "new", "src/notes.rs": "added"}
    assert _files(clone / "apps" / "notes") == expected


@pytest.mark.docker
@pytest.mark.usefixtures("sandbox_image")
@pytest.mark.parametrize(
    "command",
    [
        "ln -s /etc/passwd bad",
        "ln -s /etc bad",
        "ln -s src bad",
        "mkfifo bad",
        "mkdir -p src/.GIT && touch src/.GIT/config",
    ],
)
def test_unsafe_files_are_refused_and_change_nothing(
    clone: Path, tmp_path: Path, command: str
) -> None:
    work = tmp_path / "work"
    copy_app_out(clone, "notes", work)
    with Sandbox(work, network=False) as sandbox:
        assert sandbox.run(f"rm gone.txt && {command}", timeout_s=30).exit_code == 0

        with pytest.raises(UnsafeFile):
            copy_app_back(work, clone, "notes")

        sandbox.run("rm -rf bad", timeout_s=30)  # Windows cannot delete these

    assert (clone / "apps" / "notes" / "gone.txt").exists()


def _files(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): path.read_text()
        for path in folder.rglob("*")
        if path.is_file()
    }
