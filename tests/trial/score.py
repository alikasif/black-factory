"""Score a model as Karen or as the reviewer on the trial changes. Costs money.

uv run python tests/trial/score.py karen|reviewer <model> [<part of a change's name>]
uv run python tests/trial/score.py karen-running <model> [<part of a change's name>]

``karen-running`` runs each app in a local container and lets Karen call it, twice
per change, as after a merge.
"""

import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from changes import CHANGES, FIXTURES, REPO, SEEN_FROM_OUTSIDE, TICKET, Change, make_app

from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import (
    KarenBrief,
    KarenReport,
    RunningBrief,
    decide,
    inspect,
    inspect_running,
)
from black_factory.agents.reviewer import review_change
from black_factory.deploy.app_client import AppClient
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
    return _said(inspect(brief, sandbox, model, _MAX_TURNS, key))


def _said(report: KarenReport) -> tuple[bool, list[str]]:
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


def judge_running(change: Change, model: str, key: str) -> tuple[bool, str]:
    """Whether Karen judged the running app with ``change`` correctly."""
    started = time.monotonic()
    name = f"bf-trial-{CHANGES.index(change)}-{time.monotonic_ns()}"
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder) / "app"
        make_app(change, work)
        _docker(
            "build",
            "--build-arg",
            f"APP={TICKET.app}",
            "--tag",
            name,
            "--file",
            str(REPO / "image" / "app" / "Dockerfile"),
            str(work),
        )
        try:
            _docker(
                "run", "--detach", "--name", name, "--publish", "127.0.0.1::8080", name
            )
            address = _docker("port", name, "8080").splitlines()[0]
            app = AppClient(f"http://{address}", "trial")
            assert app.wait_healthy(), f"{change.name}: the app did not start"
            docs = _APP / "docs"
            brief = RunningBrief(
                spec=(docs / "spec.md").read_text(encoding="utf-8"),
                plan=(docs / "plan.md").read_text(encoding="utf-8"),
                openapi=(work / "openapi.json").read_text(encoding="utf-8"),
                goal=TICKET.goal,
                plan_item=TICKET.plan_item,
            )
            try:
                approved, said = _said(
                    inspect_running(brief, app.call_app, model, _MAX_TURNS, key)
                )
            except AgentFailed as error:
                return False, f"FAILED {change.name}: {str(error)[:300]}"
        finally:
            _docker("rm", "--force", name)
            _docker("rmi", "--force", name)
    right = approved == change.correct
    seconds = round(time.monotonic() - started)
    verdict = f"{'right' if right else 'WRONG'}  {change.name} ({seconds} s)"
    return right, "\n       ".join([verdict, *said])


def _docker(*args: str) -> str:
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout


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
    role, model, wanted = sys.argv[1], sys.argv[2], "".join(sys.argv[3:])
    key = load_runner_settings(REPO / ".env").openrouter_key
    results = []
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        if role == "karen-running":
            chosen = [c for c in SEEN_FROM_OUTSIDE if wanted in c.name] * 2
            runs = [pool.submit(judge_running, c, model, key) for c in chosen]
        else:
            chosen = [c for c in CHANGES if wanted in c.name]
            runs = [pool.submit(judge, ROLES[role], c, model, key) for c in chosen]
        for run in as_completed(runs):
            right, text = run.result()
            results.append(right)
            print(text, flush=True)
    print(f"{model}: {sum(results)} of {len(results)} right")


if __name__ == "__main__":
    main()
