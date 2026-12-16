"""Score a model as Karen or as the reviewer on the trial changes. Costs money.

uv run python tests/trial/score.py karen|reviewer <model> [<part of a change's name>]
"""

import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from changes import CHANGES, FIXTURES, REPO, TICKET, Change, make_app

from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import KarenBrief, decide, inspect
from black_factory.agents.reviewer import review_change
from black_factory.repo.workspace import copy_app_out
from black_factory.sandbox.cargo import run_checks
from black_factory.sandbox.container import Sandbox
from black_factory.settings.runner import load_runner_settings

_APP = FIXTURES / "apps" / TICKET.app
_MAX_TURNS = 60
_AT_ONCE = 2  # each one needs up to 4 GB


# Judges one change: whether it approved, and its findings as text.
Role = Callable[[Path, Sandbox, str, str], tuple[bool, list[str]]]


def karen(work: Path, sandbox: Sandbox, model: str, key: str) -> tuple[bool, list[str]]:
    docs = {
        name: (_APP / "docs" / f"{name}.md").read_text(encoding="utf-8")
        for name in ("spec", "design", "plan")
    }
    brief = KarenBrief(
        **docs, goal=TICKET.goal, plan_item=TICKET.plan_item, diff=_diff(work)
    )
    report = inspect(brief, sandbox, model, _MAX_TURNS, key)
    proven = sum(item.status == "proven" for item in report.items)
    return decide(report), [
        f"{proven} of {len(report.items)} proven",
        *(
            f"{item.status}: {item.requirement} | {item.evidence[:300]}"
            for item in report.items
            if item.status != "proven"
        ),
        *(f"unrequested: {text}" for text in report.unrequested),
    ]


def reviewer(
    work: Path, sandbox: Sandbox, model: str, key: str
) -> tuple[bool, list[str]]:
    findings = review_change(TICKET, _diff(work), sandbox, model, _MAX_TURNS, key)
    return not findings, [f"{f.file}:{f.line} {f.problem[:300]}" for f in findings]


ROLES: dict[str, Role] = {"karen": karen, "reviewer": reviewer}


def judge(role: Role, change: Change, model: str, key: str) -> tuple[bool, str]:
    """Whether ``role`` judged ``change`` correctly, and what it said."""
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder) / f"trial-{CHANGES.index(change)}"
        make_app(change, work)
        with Sandbox(work, network=True) as sandbox:
            run_checks(sandbox)  # downloads the crates, which the agent cannot
        with Sandbox(work, network=False) as sandbox:
            try:
                approved, said = role(work, sandbox, model, key)
            except AgentFailed as error:
                return False, f"FAILED {change.name}: {str(error)[:300]}"
    right = approved == change.correct
    seconds = round(time.monotonic() - started)
    verdict = f"{'right' if right else 'WRONG'}  {change.name} ({seconds} s)"
    return right, "\n       ".join([verdict, *said])


def _diff(work: Path) -> str:
    copy_app_out(FIXTURES, TICKET.app, work.parent / "before")
    return subprocess.run(
        ["git", "diff", "--no-index", "--no-prefix", "before", work.name],
        cwd=work.parent,  # short paths: the model need not know this machine's
        check=False,  # 1 means that they differ
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.replace(f"{work.name}/", "after/")


def main() -> None:
    role, model, wanted = ROLES[sys.argv[1]], sys.argv[2], "".join(sys.argv[3:])
    key = load_runner_settings(REPO / ".env").openrouter_key
    changes = [change for change in CHANGES if wanted in change.name]
    results = []
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        runs = [pool.submit(judge, role, change, model, key) for change in changes]
        for run in as_completed(runs):
            right, text = run.result()
            results.append(right)
            print(text, flush=True)
    print(f"{model}: {sum(results)} of {len(results)} right")


if __name__ == "__main__":
    main()
