"""Score a model as Karen on the trial changes. Costs money.

uv run python tests/trial/score.py <model> [<part of a change's name>]
"""

import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from changes import CHANGES, REPO, TICKET, Change, make_app

from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import KarenBrief, KarenReport, decide, inspect
from black_factory.repo.workspace import copy_app_out
from black_factory.sandbox.cargo import run_checks
from black_factory.sandbox.container import Sandbox
from black_factory.settings.runner import load_runner_settings

_APP = REPO / "apps" / TICKET.app
_MAX_TURNS = 60
_AT_ONCE = 4


def judge(change: Change, model: str, key: str) -> tuple[bool, str]:
    """Whether Karen judged ``change`` correctly, and what she said."""
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder) / f"trial-{CHANGES.index(change)}"
        make_app(change, work)
        with Sandbox(work, network=True) as sandbox:
            run_checks(sandbox)  # downloads the crates, which Karen cannot
        with Sandbox(work, network=False) as sandbox:
            try:
                report = inspect(_brief(work), sandbox, model, _MAX_TURNS, key)
            except AgentFailed as error:
                return False, f"WRONG  {change.name}: failed: {str(error)[:300]}"
    right = decide(report) == change.correct
    seconds = round(time.monotonic() - started)
    verdict = f"{'right' if right else 'WRONG'}  {change.name} ({seconds} s)"
    return right, "\n".join([verdict, *_findings(report)])


def _brief(work: Path) -> KarenBrief:
    docs = {
        name: (_APP / "docs" / f"{name}.md").read_text(encoding="utf-8")
        for name in ("spec", "design", "plan")
    }
    copy_app_out(REPO, TICKET.app, work.parent / "before")
    diff = subprocess.run(
        ["git", "diff", "--no-index", "--no-prefix", "before", work.name],
        cwd=work.parent,  # short paths: the model need not know this machine's
        check=False,  # 1 means that they differ
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.replace(f"{work.name}/", "after/")
    return KarenBrief(**docs, goal=TICKET.goal, plan_item=TICKET.plan_item, diff=diff)


def _findings(report: KarenReport) -> list[str]:
    proven = sum(item.status == "proven" for item in report.items)
    return [
        f"       {proven} of {len(report.items)} proven",
        *(
            f"       {item.status}: {item.requirement} | {item.evidence[:300]}"
            for item in report.items
            if item.status != "proven"
        ),
        *(f"       unrequested: {text}" for text in report.unrequested),
    ]


def main() -> None:
    model, wanted = sys.argv[1], "".join(sys.argv[2:])
    key = load_runner_settings(REPO / ".env").openrouter_key
    changes = [change for change in CHANGES if wanted in change.name]
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        results = list(pool.map(lambda change: judge(change, model, key), changes))
    print("\n".join(text for _, text in results))
    print(f"{model}: {sum(right for right, _ in results)} of {len(results)} right")


if __name__ == "__main__":
    main()
