"""What a merged PR ships, and whether it may."""

import json
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from black_factory.github.gh import ACTIONS_APP, gh
from black_factory.settings.app import load_app_settings

_NEEDED = ("checks", "go-ahead")


class NotAllowed(Exception):
    """What was merged is not what was judged, so it must not ship."""


def check_go(repo: str, main: Path, head: str, merged: str) -> None:
    """Raise NotAllowed unless commit ``merged`` is exactly what got the go.

    ``head`` is the PR's last commit, ``main`` a checkout with all of main.
    """
    for name in _NEEDED:
        if not _has_passed(_read_results(repo, head, name)):
            raise NotAllowed(f"{name} did not pass on {head}")
    # A rebase would leave commits behind that nobody looks at here.
    parents = _git(main, "rev-list", "--parents", "--max-count=1", merged).split()[1:]
    if len(parents) != 2 or parents[1] != head:
        raise NotAllowed(f"{merged} is not a merge commit of {head}")
    if _git(main, "diff", "--name-only", head, merged):
        raise NotAllowed(f"the files of {merged} differ from those of {head}")


def _has_passed(results: Iterable[Mapping[str, Any]]) -> bool:
    """Whether the newest of GitHub's own ``results`` for one check is a yes."""
    own = [result for result in results if result["app"]["id"] == ACTIONS_APP]
    newest = max(own, key=lambda result: result["started_at"], default=None)
    return newest is not None and newest["conclusion"] == "success"


def find_apps(main: Path, merged: str) -> list[str]:
    """The apps to release because the merge commit ``merged`` changed them."""
    listed = _git(
        main, "diff", "--name-only", "--no-renames", "-z", f"{merged}^1", merged
    )
    paths = [PurePosixPath(path) for path in listed.split("\0")[:-1]]
    changed = {
        path.parts[1]
        for path in paths
        if path.full_match("apps/*/**/*") and not path.full_match("apps/*/docs/**")
    }
    return [app for app in sorted(changed) if _is_deployed(main / "apps" / app)]


def is_older(main: Path, commit: str, other: str) -> bool:
    """Whether ``commit`` came before ``other`` on main."""
    if commit == other:
        return False
    done = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, other], cwd=main, check=False
    )
    return done.returncode == 0


def _is_deployed(app: Path) -> bool:
    """A removed app has no folder any more."""
    return app.is_dir() and load_app_settings(app).deploy is not None


def _read_results(repo: str, commit: str, name: str) -> list[dict[str, Any]]:
    path = f"repos/{repo}/commits/{commit}/check-runs?check_name={name}&per_page=100"
    return json.loads(gh("api", path))["check_runs"]


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, encoding="utf-8"
    )
    return done.stdout
