"""Copies one app out of the clone for an agent, and back again.

What comes back was written by an agent, so only plain files and folders are
accepted: a link could point at any file of this machine, and a ``.git`` folder
could make git run a command here.
"""

import io
import os
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path


class UnsafeFile(Exception):
    """The agent left something other than plain files and folders."""


def copy_app_out(clone: Path, app: str, to: Path) -> None:
    """Copy ``app`` from ``clone`` to the new folder ``to``.

    The copies are dated now. Cargo rebuilds only what is newer than its last
    build, so with the old dates it could reuse a build of abandoned code.
    """
    source = clone / "apps" / app
    _refuse_unsafe(source)
    shutil.copytree(source, to, copy_function=shutil.copy)


def copy_app_back(work: Path, clone: Path, app: str) -> None:
    """Replace ``app`` in ``clone`` with ``work``; on UnsafeFile nothing changes.

    Call it once the sandbox is gone, so nothing can change ``work`` meanwhile.
    """
    _refuse_unsafe(work)
    target = clone / "apps" / app
    shutil.rmtree(target)
    shutil.copytree(work, target)


def _refuse_unsafe(folder: Path) -> None:
    for entry in os.scandir(folder):
        status = entry.stat(follow_symlinks=False)
        # Links made in the sandbox look like plain files to Python on Windows.
        # Only this tag, which plain files do not have, gives them away.
        special = getattr(status, "st_reparse_tag", 0) != 0
        is_folder = stat.S_ISDIR(status.st_mode)
        plain = not special and (is_folder or stat.S_ISREG(status.st_mode))
        if not plain or entry.name.lower() == ".git":
            raise UnsafeFile(entry.path)
        if is_folder:
            _refuse_unsafe(Path(entry.path))


def export_app(repo: Path, commit: str, app: str, to: Path) -> None:
    """Write ``app`` (``apps/<name>``) as it is in ``commit`` to the new folder ``to``.

    Only the files git holds are written: no history, no links outside the folder.
    """
    archive = subprocess.run(
        ["git", "archive", "--format=tar", f"{commit}:{app}"],
        cwd=repo,
        check=True,
        capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(to, filter="data")
