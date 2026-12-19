import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from black_factory.deploy import shipment
from black_factory.deploy.shipment import NotAllowed, check_go, find_apps, is_older

ACTIONS = 15368
DEPLOYED = 'max_turns = 5\nrisky_paths = []\n[deploy]\ntarget = "container-apps"\n'
NOT_DEPLOYED = "max_turns = 5\nrisky_paths = []\n"

type Run = dict[str, object]


def _result(conclusion: str | None, at: str = "2026-01-01", app: int = ACTIONS) -> Run:
    return {"conclusion": conclusion, "started_at": at, "app": {"id": app}}


GO = [_result("success")]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """``main`` with a deployed app ``web`` and an app ``tool`` that is not."""
    _git(tmp_path, "init", "--quiet", "--initial-branch=main")
    for app, settings in (("web", DEPLOYED), ("tool", NOT_DEPLOYED)):
        _write(tmp_path, f"apps/{app}/factory.toml", settings)
        _write(tmp_path, f"apps/{app}/src/main.rs", "old")
    _commit(tmp_path)
    return tmp_path


@pytest.fixture
def results(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Sets what GitHub reports for ``checks`` and ``go-ahead``."""

    def _set(checks: list[Run], go_ahead: list[Run]) -> None:
        reported = {"checks": checks, "go-ahead": go_ahead}

        def gh(_command: str, path: str) -> str:
            name = path.split("check_name=")[1].split("&")[0]
            return json.dumps({"check_runs": reported[name]})

        monkeypatch.setattr(shipment, "gh", gh)

    return _set


def _merge(repo: Path, *paths: str) -> None:
    """Change ``paths`` on a branch ``pr`` and merge it into ``main``."""
    _git(repo, "switch", "--quiet", "--create", "pr")
    for path in paths:
        _write(repo, path, "new")
    _commit(repo)
    _git(repo, "switch", "--quiet", "main")
    _git(repo, "merge", "--quiet", "--no-ff", "--no-edit", "pr")


def test_a_pr_with_both_results_may_ship(
    repo: Path, results: Callable[..., None]
) -> None:
    _merge(repo, "apps/web/src/main.rs")
    results(GO, GO)

    check_go("o/r", repo, head=_id(repo, "pr"), merged=_id(repo, "main"))


@pytest.mark.parametrize(
    "bad",
    [
        [],
        [_result("failure")],
        [_result("skipped")],
        [_result(None)],
        [_result("success", app=1)],
        [_result("success", at="2026-01-01"), _result("failure", at="2026-01-02")],
        [_result("failure", at="2026-01-02"), _result("success", at="2026-01-01")],
    ],
    ids=["none", "failed", "skipped", "running", "foreign", "newer no", "order"],
)
@pytest.mark.parametrize("name", ["checks", "go-ahead"])
def test_without_both_results_nothing_ships(
    repo: Path, results: Callable[..., None], name: str, bad: list[Run]
) -> None:
    _merge(repo, "apps/web/src/main.rs")
    results(*((bad, GO) if name == "checks" else (GO, bad)))

    with pytest.raises(NotAllowed, match=name):
        check_go("o/r", repo, head=_id(repo, "pr"), merged=_id(repo, "main"))


def test_a_newer_yes_replaces_an_older_no(
    repo: Path, results: Callable[..., None]
) -> None:
    _merge(repo, "apps/web/src/main.rs")
    results(GO, [_result("failure", "2026-01-01"), _result("success", "2026-01-02")])

    check_go("o/r", repo, head=_id(repo, "pr"), merged=_id(repo, "main"))


def test_files_nobody_judged_do_not_ship(
    repo: Path, results: Callable[..., None]
) -> None:
    _git(repo, "switch", "--quiet", "--create", "other")
    _write(repo, "apps/web/src/other.rs", "not in the PR")
    _commit(repo)
    _git(repo, "switch", "--quiet", "main")
    _merge(repo, "apps/web/src/main.rs")
    _git(repo, "switch", "--quiet", "--detach", "main^1")
    _git(repo, "merge", "--quiet", "--no-ff", "--no-edit", "other")
    _git(repo, "merge", "--quiet", "--no-ff", "--no-edit", "pr")
    results(GO, GO)

    with pytest.raises(NotAllowed, match="files"):
        check_go("o/r", repo, head=_id(repo, "pr"), merged=_id(repo, "HEAD"))


@pytest.mark.parametrize("how", ["--squash", "--ff-only"])
def test_only_a_merge_commit_shows_all_that_changed(
    repo: Path, results: Callable[..., None], how: str
) -> None:
    _git(repo, "switch", "--quiet", "--create", "pr")
    _write(repo, "apps/web/src/main.rs", "new")
    _commit(repo)
    _git(repo, "switch", "--quiet", "main")
    _git(repo, "merge", "--quiet", how, "pr")
    if how == "--squash":
        _git(repo, "commit", "--quiet", "--message", "x")
    results(GO, GO)

    with pytest.raises(NotAllowed, match="merge commit"):
        check_go("o/r", repo, head=_id(repo, "pr"), merged=_id(repo, "main"))


@pytest.mark.parametrize(
    ("paths", "apps"),
    [
        (["apps/web/src/main.rs"], ["web"]),
        (["apps/web/docs/spec.md"], []),
        (["apps/web/docs/spec.md", "apps/web/Cargo.lock"], ["web"]),
        (["apps/tool/src/main.rs"], []),
        (["README.md", "apps/README.md", "src/apps/web/x.py"], []),
    ],
    ids=["code", "documents", "both", "no [deploy]", "outside the apps"],
)
def test_finds_the_apps_to_ship(repo: Path, paths: list[str], apps: list[str]) -> None:
    _merge(repo, *paths)

    assert find_apps(repo, _id(repo, "main")) == apps


def test_a_file_moved_out_of_an_app_changes_it(repo: Path) -> None:
    _git(repo, "switch", "--quiet", "--create", "pr")
    _git(repo, "mv", "apps/web/src/main.rs", "apps/tool/src/moved.rs")
    _commit(repo)
    _git(repo, "switch", "--quiet", "main")
    _git(repo, "merge", "--quiet", "--no-ff", "--no-edit", "pr")

    assert find_apps(repo, _id(repo, "main")) == ["web"]


def test_a_removed_app_is_not_shipped(repo: Path) -> None:
    _git(repo, "switch", "--quiet", "--create", "pr")
    _git(repo, "rm", "--quiet", "-r", "apps/web")
    _commit(repo)
    _git(repo, "switch", "--quiet", "main")
    _git(repo, "merge", "--quiet", "--no-ff", "--no-edit", "pr")

    assert find_apps(repo, _id(repo, "main")) == []


def test_later_merges_are_not_part_of_the_shipment(repo: Path) -> None:
    _merge(repo, "README.md")
    merged = _id(repo, "main")
    _write(repo, "apps/web/src/main.rs", "newer")
    _commit(repo)

    assert find_apps(repo, merged) == []


def _write(repo: Path, path: str, content: str) -> None:
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content, newline="\n")


def _commit(repo: Path) -> None:
    _git(repo, "add", "--all")
    _git(repo, "commit", "--quiet", "--message", "x")


def _id(repo: Path, name: str) -> str:
    return _git(repo, "rev-parse", name).strip()


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, encoding="utf-8"
    )
    return done.stdout


def test_a_commit_is_older_only_if_it_came_before_on_main(repo: Path) -> None:
    first = _git(repo, "rev-parse", "HEAD").strip()
    _write(repo, "apps/web/src/main.rs", "new")
    _commit(repo)
    second = _git(repo, "rev-parse", "HEAD").strip()

    assert is_older(repo, first, second)
    assert not is_older(repo, second, first)
    assert not is_older(repo, first, first)
