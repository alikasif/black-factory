"""Job ``quality``: the code-quality stations, for the runner and for a PR.

The stations take their settings from main and run the app's code only in the
sandbox, so a PR can neither change nor escape its own gates.
"""

import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path

from black_factory.quality.coverage import measure_changed_lines
from black_factory.quality.dependencies import audit
from black_factory.quality.report import StationResult
from black_factory.repo.workspace import export_app
from black_factory.rules.change import added_lines
from black_factory.sandbox.cargo import fetch_crates
from black_factory.sandbox.container import Sandbox
from black_factory.settings.app import AppSettings, load_app_settings


def run_stations(
    work: Path, changed: Mapping[str, set[int]], settings: AppSettings
) -> list[StationResult]:
    """Every station on the app in ``work``; ``changed`` is by path inside the app.

    The audit needs the network for its database but runs none of the app's code.
    The app's tests run only without a network.
    """
    with Sandbox(work, network=True) as sandbox:
        fetch_crates(sandbox)
        dependencies = audit(sandbox)
    with Sandbox(work, network=False) as sandbox:
        coverage = measure_changed_lines(sandbox, changed, settings.coverage_floor)
    return [dependencies, coverage]


def judge_quality(main: Path, head: str) -> dict[str, list[StationResult]]:
    """The stations' results for each app the commit ``head`` changes."""
    base = _git(main, "merge-base", "HEAD", head).strip()
    results = {}
    for app in changed_apps(main, head):
        settings = load_app_settings(main / "apps" / app)  # main's, never the PR's
        diff = _git(main, "diff", base, head, "--", f"apps/{app}")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            work = Path(folder) / app
            export_app(main, head, f"apps/{app}", work)
            results[app] = run_stations(work, added_lines(diff, app), settings)
    return results


def changed_apps(main: Path, head: str) -> list[str]:
    """Apps whose files beyond ``docs/`` the commit ``head`` changes, since main."""
    base = _git(main, "merge-base", "HEAD", head).strip()
    paths = _git(main, "diff", "--name-only", "--no-renames", base, head).splitlines()
    apps = {
        parts[1]
        for parts in (path.split("/") for path in paths)
        if len(parts) > 2 and parts[0] == "apps" and parts[2] != "docs"
    }
    return sorted(apps)


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, encoding="utf-8"
    )
    return done.stdout
