"""A paid model writes real code for a real ticket: -m live."""

import shutil
import subprocess
from pathlib import Path

import pytest

from black_factory.agents.coder import write_change
from black_factory.repo.workspace import copy_app_back, copy_app_out
from black_factory.sandbox.cargo import DoneTest, run_checks, run_done_test
from black_factory.sandbox.container import Sandbox
from black_factory.settings.runner import load_runner_settings
from black_factory.tickets.ticket import Issue, parse_ticket

pytestmark = [
    pytest.mark.docker,
    pytest.mark.live,
    pytest.mark.usefixtures("sandbox_image", "goose_image"),
]

REPO = Path(__file__).parents[2]
MODEL = "deepseek/deepseek-v4.1-flash-1017"
ISSUE = """### App

notes-api

### What and why

Add `GET /notes`. It returns all notes as a JSON list. Notes cannot be added yet,
so for now the list is always empty.

### Plan item

Slice 1: list notes

### Done test

```rust
mod common;

#[test]
fn notes_start_empty() {
    let server = common::start();
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}
```
"""


def test_the_coder_makes_the_done_test_pass(tmp_path: Path) -> None:
    ticket = parse_ticket(Issue(7, "owner", ISSUE), owner="owner")
    clone, work = tmp_path / "clone", tmp_path / "notes-api"
    shutil.copytree(REPO / "tests" / "fixtures", clone)
    _git("init", "--quiet", cwd=clone)
    _git("add", "--all", cwd=clone)
    copy_app_out(clone, ticket.app, work)
    done_test = work / "tests" / "done_7.rs"
    done_test.write_text(ticket.done_test, newline="\n")
    key = load_runner_settings(REPO / ".env").openrouter_key

    with Sandbox(work, network=True) as sandbox:
        assert run_done_test(sandbox, 7) == DoneTest.FAILS
        write_change(ticket, None, sandbox, MODEL, max_turns=80, key=key)

    with Sandbox(work, network=True) as fresh:
        assert run_done_test(fresh, 7) == DoneTest.PASSES
        checks = run_checks(fresh)
    assert checks.exit_code == 0, checks.output
    assert done_test.read_text() == ticket.done_test

    copy_app_back(work, clone, ticket.app)
    changed = _git("status", "--porcelain", "--untracked-files=all", cwd=clone)
    print(changed, _git("diff", cwd=clone))
    assert changed
    assert " M apps/notes-api/tests/" not in changed
    assert all(line[3:].startswith("apps/notes-api/") for line in changed.splitlines())


def _git(*args: str, cwd: Path) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return done.stdout
