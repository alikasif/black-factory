"""Score a model as Karen or as the reviewer on the trial changes. Costs money.

uv run python tests/trial/score.py reviewer <model> [<part of a change's name>]
uv run python tests/trial/score.py karen <model> <checklist model> [<part of a name>]
uv run python tests/trial/score.py karen-running <model> <checklist model> [<part>]

Karen judges each change twice. Up to four checklists are written first and
taken in turn, so the trial shows how much they differ. ``karen-running`` runs
each app in a local container and lets Karen call it, as after a merge.
"""

import functools
import io
import itertools
import json
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from pathlib import Path

from changes import CHANGES, FIXTURES, REPO, SEEN_FROM_OUTSIDE, TICKET, Change, make_app

from black_factory.agents.checklist import (
    Checklist,
    ChecklistBrief,
    Scope,
    as_text,
    write_checklist,
)
from black_factory.agents.goose import AgentFailed
from black_factory.agents.karen import (
    KarenBrief,
    KarenReport,
    RunningBrief,
    decide,
    inspect,
    inspect_running,
)
from black_factory.agents.openrouter import read_spent
from black_factory.agents.reviewer import review_change
from black_factory.deploy.app_client import AppClient
from black_factory.repo.workspace import copy_app_out
from black_factory.rules.endpoints import listed_endpoints
from black_factory.sandbox.cargo import run_checks
from black_factory.sandbox.container import Sandbox
from black_factory.settings.runner import load_runner_settings

_APP = FIXTURES / "apps" / TICKET.app
_MAX_TURNS = 60
_AT_ONCE = 2  # each one needs up to 4 GB


_CHECKLISTS = 4
_DOCS = {
    name: (_APP / "docs" / f"{name}.md").read_text(encoding="utf-8")
    for name in ("spec", "design", "plan")
}
_GOOD_OPENAPI = Path(__file__).parent / "good" / "openapi.json"

# Judges one change in its sandbox: whether it approved, and its findings as text.
Role = Callable[[Path, Sandbox], tuple[bool, list[str]]]


def karen(
    work: Path, sandbox: Sandbox, checklist: Checklist, model: str, key: str
) -> tuple[bool, list[str]]:
    brief = KarenBrief(
        **_DOCS, goal=TICKET.goal, plan_item=TICKET.plan_item, diff=_diff(work)
    )
    report = inspect(brief, checklist, "", sandbox, model, _MAX_TURNS, key)
    return _said(checklist, report)


def _said(checklist: Checklist, report: KarenReport) -> tuple[bool, list[str]]:
    proven = sum(item.status == "proven" for item in report.items)
    reported = {item.id for item in report.items}
    return decide(checklist, report, ()), [
        f"{proven} of {len(report.items)} proven, {len(checklist.items)} listed",
        *(
            f"missing: {i.id} {i.requirement}"
            for i in checklist.items
            if i.id not in reported
        ),
        *(
            f"{item.status}: {item.id} {item.requirement} | {item.evidence[:300]}"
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


def write_checklists(scope: Scope, count: int, model: str, key: str) -> list[Checklist]:
    """``count`` checklists of the trial's documents, each printed with its numbers."""
    endpoints = listed_endpoints(json.loads(_GOOD_OPENAPI.read_text(encoding="utf-8")))
    brief = ChecklistBrief(
        **_DOCS,
        goal=TICKET.goal,
        plan_item=TICKET.plan_item,
        endpoints=endpoints if scope == "running" else "",
    )
    known = _plain("\n".join(vars(brief).values()))
    checklists = []
    for number in range(count):
        checklist = write_checklist(brief, scope, model, key)
        quotes = {_plain(item.quote) for item in checklist.items}
        invented = [
            item.id for item in checklist.items if _plain(item.quote) not in known
        ]
        first = {_plain(item.quote) for item in (checklists or [checklist])[0].items}
        print(
            f"checklist {number + 1}: {len(checklist.items)} items, "
            f"quotes not in the documents: {invented or 'none'}, "
            f"quotes shared with the first: {len(quotes & first)} of {len(quotes | first)}"
        )
        print(as_text(checklist), flush=True)
        checklists.append(checklist)
    return checklists


def _plain(text: str) -> str:
    """Text without backticks and with single spaces, to compare quotes."""
    return " ".join(text.replace("`", "").split()).lower()


def judge(role: Role, change: Change) -> tuple[bool, str]:
    """Whether ``role`` judged ``change`` correctly, and what it said."""
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder) / f"trial-{CHANGES.index(change)}"
        make_app(change, work)
        with Sandbox(work, network=True) as sandbox:
            run_checks(sandbox)  # downloads the crates, which the agent cannot
        with Sandbox(work, network=False) as sandbox:
            try:
                approved, said = role(work, sandbox)
            except AgentFailed as error:
                return False, f"FAILED {change.name}: {str(error)[:300]}"
    right = approved == change.correct
    seconds = round(time.monotonic() - started)
    verdict = f"{'right' if right else 'WRONG'}  {change.name} ({seconds} s)"
    return right, "\n       ".join([verdict, *said])


def judge_running(
    change: Change, checklist: Checklist, model: str, key: str
) -> tuple[bool, str]:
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
            brief = RunningBrief(
                spec=_DOCS["spec"],
                plan=_DOCS["plan"],
                openapi=(work / "openapi.json").read_text(encoding="utf-8"),
                goal=TICKET.goal,
                plan_item=TICKET.plan_item,
            )
            try:
                report = inspect_running(
                    brief, checklist, "", app.call_app, model, _MAX_TURNS, key
                )
                approved, said = _said(checklist, report)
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
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # models write any character
    role, model = sys.argv[1], sys.argv[2]
    key = load_runner_settings(REPO / ".env").openrouter_key
    spent = read_spent(key)
    if role == "reviewer":
        wanted = "".join(sys.argv[3:])
        chosen = [c for c in CHANGES if wanted in c.name]
        runs = [(functools.partial(reviewer, model=model, key=key), c) for c in chosen]
        results = _score(runs)
    else:
        checklist_model, wanted = sys.argv[3], "".join(sys.argv[4:])
        running = role == "karen-running"
        pool = SEEN_FROM_OUTSIDE if running else CHANGES
        chosen = [c for c in pool if wanted in c.name] * 2
        count = min(_CHECKLISTS, len(chosen))
        scope: Scope = "running" if running else "change"
        lists = itertools.cycle(write_checklists(scope, count, checklist_model, key))
        results = _score_karen(chosen, lists, running, model, key)
    print(f"{model}: {sum(results)} of {len(results)} right")
    print(f"spent with the key: ${read_spent(key) - spent:.4f}")


def _score(runs: list[tuple[Role, Change]]) -> list[bool]:
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        futures = [pool.submit(judge, role, change) for role, change in runs]
        return _collect(futures)


def _score_karen(
    chosen: list[Change],
    lists: "itertools.cycle[Checklist]",
    running: bool,
    model: str,
    key: str,
) -> list[bool]:
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        futures = []
        for change, checklist in zip(chosen, lists):
            if running:
                futures.append(
                    pool.submit(judge_running, change, checklist, model, key)
                )
            else:
                role = functools.partial(
                    karen, checklist=checklist, model=model, key=key
                )
                futures.append(pool.submit(judge, role, change))
        return _collect(futures)


def _collect(futures: list["Future[tuple[bool, str]]"]) -> list[bool]:
    results = []
    for future in as_completed(futures):
        right, text = future.result()
        results.append(right)
        print(text, flush=True)
    return results


if __name__ == "__main__":
    main()
