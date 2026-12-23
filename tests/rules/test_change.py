import subprocess
from pathlib import Path

import pytest

from black_factory.rules.change import ChangedFile, added_lines, app_diff, read_change


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "--quiet", "--initial-branch=main")
    (tmp_path / "keep.txt").write_text("old\n", newline="\n")
    (tmp_path / "gone.txt").write_text("x\n", newline="\n")
    _commit(tmp_path)
    _git(tmp_path, "switch", "--quiet", "--create", "ticket/7")
    return tmp_path


def test_reads_added_changed_and_removed_files(repo: Path) -> None:
    (repo / "keep.txt").write_text("new\n", newline="\n")
    (repo / "gone.txt").unlink()
    (repo / "añadido file.txt").write_text("é\n", encoding="utf-8", newline="\n")
    _commit(repo)

    change = read_change(repo, "main", "ticket/7", branch="ticket/7")

    assert change.branch == "ticket/7"
    assert set(change.files) == {
        ChangedFile("keep.txt", before="old\n", after="new\n"),
        ChangedFile("gone.txt", before="x\n", after=None),
        ChangedFile("añadido file.txt", before=None, after="é\n"),
    }


def test_a_renamed_file_is_a_removed_and_an_added_one(repo: Path) -> None:
    _git(repo, "mv", "gone.txt", "moved.txt")
    _commit(repo)

    paths = {file.path for file in read_change(repo, "main", "HEAD", "b").files}

    assert paths == {"gone.txt", "moved.txt"}


def test_later_work_on_main_is_not_part_of_the_change(repo: Path) -> None:
    (repo / "mine.txt").write_text("mine\n", newline="\n")
    _commit(repo)
    _git(repo, "switch", "--quiet", "main")
    (repo / "theirs.txt").write_text("theirs\n", newline="\n")
    _commit(repo)

    files = read_change(repo, "main", "ticket/7", "ticket/7").files

    assert [file.path for file in files] == ["mine.txt"]


def test_a_link_is_not_a_plain_file(repo: Path) -> None:
    blob = _git(repo, "hash-object", "-w", "keep.txt").strip()
    _git(repo, "update-index", "--add", "--cacheinfo", f"120000,{blob},link")
    _git(repo, "commit", "--quiet", "--message", "x")

    (link,) = read_change(repo, "main", "HEAD", "b").files

    assert link.path == "link"
    assert not link.plain


def _commit(repo: Path) -> None:
    _git(repo, "add", "--all")
    _git(repo, "commit", "--quiet", "--message", "x")


def _git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    done = subprocess.run(
        ["git", *identity, "-c", "core.autocrlf=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    return done.stdout


DIFF = """diff --git a/apps/web/src/main.rs b/apps/web/src/main.rs
index 1..2 100644
--- a/apps/web/src/main.rs
+++ b/apps/web/src/main.rs
@@ -3,2 +3,3 @@ fn main() {
 kept
-old
+new one
+new two
@@ -20,0 +22 @@
+added later
diff --git a/apps/web/docs/spec.md b/apps/web/docs/spec.md
--- a/apps/web/docs/spec.md
+++ b/apps/web/docs/spec.md
@@ -1 +1 @@
-x
+y
diff --git a/apps/web/src/gone.rs b/apps/web/src/gone.rs
--- a/apps/web/src/gone.rs
+++ /dev/null
@@ -1 +0,0 @@
-bye
"""


def test_added_lines_are_read_from_a_diff_by_path_inside_the_app() -> None:
    assert added_lines(DIFF, "web") == {"src/main.rs": {4, 5, 22}, "docs/spec.md": {1}}


OUTSIDE = """diff --git a/src/tool.py b/src/tool.py
--- a/src/tool.py
+++ b/src/tool.py
@@ -1 +1 @@
-a/apps/web/x
+b/apps/web/y
"""


def test_the_apps_part_of_a_diff_names_paths_inside_the_app() -> None:
    part = app_diff(OUTSIDE + DIFF, "web")

    assert part == DIFF.replace("a/apps/web/", "a/").replace("b/apps/web/", "b/")
