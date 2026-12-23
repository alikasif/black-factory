"""What a PR changes, read from git as plain data. Nothing of the PR is run."""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

_PLAIN_MODES = ("100644", "100755", "000000")  # zeros: the file is not there


@dataclass(frozen=True)
class ChangedFile:
    """``before`` is None for a new file, ``after`` for a removed one.

    A link or a submodule is not ``plain``.
    """

    path: str
    before: str | None
    after: str | None
    plain: bool = True


@dataclass(frozen=True)
class Change:
    """Everything one branch changes compared with ``main``."""

    branch: str
    files: tuple[ChangedFile, ...]


def read_change(repo: Path, main: str, head: str, branch: str) -> Change:
    """What commit ``head`` changes since it left ``main``."""
    base = _git(repo, "merge-base", main, head).strip()
    # One record per file: ":<old mode> <new mode> <old id> <new id> <status>\0<path>\0"
    raw = _git(repo, "diff", "--raw", "--no-renames", "--no-abbrev", "-z", base, head)
    parts = raw.split("\0")[:-1]
    files = [
        _read_file(repo, record, path)
        for record, path in zip(parts[::2], parts[1::2], strict=True)
    ]
    return Change(branch, tuple(files))


def _read_file(repo: Path, record: str, path: str) -> ChangedFile:
    old_mode, new_mode, old_id, new_id, _ = record.removeprefix(":").split(" ")
    plain = old_mode in _PLAIN_MODES and new_mode in _PLAIN_MODES
    if not plain:
        return ChangedFile(path, before=None, after=None, plain=False)
    return ChangedFile(path, _read_blob(repo, old_id), _read_blob(repo, new_id))


def _read_blob(repo: Path, blob: str) -> str | None:
    return None if set(blob) == {"0"} else _git(repo, "cat-file", "blob", blob)


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    return done.stdout.decode("utf-8", errors="replace")


_NEW_FILE = re.compile(r"^\+\+\+ b/(.+)$")
_HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,\d+)? @@")


def added_lines(diff: str, app: str) -> dict[str, set[int]]:
    """The lines a unified ``diff`` adds or changes, by path inside ``apps/<app>/``.

    Removed files and files outside the app are left out.
    """
    prefix = f"apps/{app}/"
    lines: dict[str, set[int]] = {}
    path: str | None = None
    number = 0
    for line in diff.splitlines():
        if new_file := _NEW_FILE.match(line):
            name = new_file[1]
            path = name.removeprefix(prefix) if name.startswith(prefix) else None
        elif line.startswith("+++ "):
            path = None  # /dev/null: the file was removed
        elif hunk := _HUNK.match(line):
            number = int(hunk[1])
        elif path is not None and line.startswith("+"):
            lines.setdefault(path, set()).add(number)
            number += 1
        elif line.startswith(" "):
            number += 1
    return lines


def app_diff(diff: str, app: str) -> str:
    """The part of a git ``diff`` inside ``apps/<app>/``, naming paths inside the app.

    Only the headers of each file are rewritten, never the changed lines.
    """
    prefix = f"apps/{app}/"
    kept: list[str] = []
    inside = header = False
    for line in diff.splitlines(keepends=True):
        if line.startswith("diff --git "):
            inside, header = f" b/{prefix}" in line, True
        elif line.startswith("@@"):
            header = False
        if inside:
            if header:
                line = line.replace(f"a/{prefix}", "a/").replace(f"b/{prefix}", "b/")
            kept.append(line)
    return "".join(kept)
