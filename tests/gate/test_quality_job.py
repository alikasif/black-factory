"""Which apps a PR changed, and what the stations get for each, in a real repo."""

import subprocess
from pathlib import Path

import pytest

from black_factory.gate import quality_job
from black_factory.gate.quality_job import changed_apps, judge_quality
from black_factory.quality.report import StationResult
from black_factory.rules.change import added_lines
from black_factory.settings.app import AppSettings

SETTINGS = "max_turns = 5\nrisky_paths = []\ncoverage_floor = 0.6\n"


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str]:
    """main with apps web and tool; a branch that changes web's code and tool's docs."""
    _git(tmp_path, "init", "--quiet", "--initial-branch=main")
    for app in ("web", "tool"):
        _write(tmp_path, f"apps/{app}/factory.toml", SETTINGS)
        _write(tmp_path, f"apps/{app}/src/main.rs", "one\ntwo\n")
        _write(tmp_path, f"apps/{app}/docs/spec.md", "spec\n")
    _commit(tmp_path)
    _git(tmp_path, "switch", "--quiet", "--create", "change")
    _write(tmp_path, "apps/web/src/main.rs", "one\ntwo\nthree\n")
    _write(tmp_path, "apps/tool/docs/spec.md", "new spec\n")
    _commit(tmp_path)
    head = _git(tmp_path, "rev-parse", "HEAD").strip()
    _git(tmp_path, "switch", "--quiet", "main")
    return tmp_path, head


def test_only_apps_whose_files_beyond_docs_changed(repo: tuple[Path, str]) -> None:
    main, head = repo

    assert changed_apps(main, head) == ["web"]


def test_the_stations_get_the_prs_app_its_diff_and_mains_settings(
    repo: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    main, head = repo
    seen: list[tuple[str, str, dict[str, set[int]], float]] = []

    def stations(
        work: Path, app: str, diff: str, settings: AppSettings
    ) -> list[StationResult]:
        main_rs = (work / "src" / "main.rs").read_text()
        seen.append((main_rs, app, added_lines(diff, app), settings.coverage_floor))
        return [StationResult("coverage", True, True, "fine")]

    monkeypatch.setattr(quality_job, "run_stations", stations)

    results = judge_quality(main, head)

    assert seen == [("one\ntwo\nthree\n", "web", {"src/main.rs": {3}}, 0.6)]
    assert results == {"web": [StationResult("coverage", True, True, "fine")]}


def _write(repo: Path, path: str, text: str) -> None:
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, newline="\n")


def _commit(repo: Path) -> None:
    _git(repo, "add", "--all")
    _git(repo, "commit", "--quiet", "--message", "x")


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, encoding="utf-8"
    )
    return done.stdout
