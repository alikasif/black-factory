"""Score a model as Karen or as the reviewer on the trial changes. Costs money.

uv run python tests/trial/score.py reviewer <model> [<part of a change's name>]
uv run python tests/trial/score.py karen <model> <checklist model> [<part of a name>]
uv run python tests/trial/score.py karen-running <model> <checklist model> <uat model> [<part>]
uv run python tests/trial/score.py uat <model> [<part>]
uv run python tests/trial/score.py contract [<part>]   (free)

Before the merge, Karen judges each change twice. Up to four checklists are
written first and taken in turn, so the trial shows how much they differ.
The other roles run each app in local containers and call it, as after a merge,
each change once: ``karen-running`` runs both testers, each on a container of
its own, then Karen on a third with their reports.
"""

import contextlib
import functools
import io
import itertools
import json
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator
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
from black_factory.agents.uat import UatBrief, as_result, try_as_user
from black_factory.deploy.app_client import AppClient
from black_factory.deploy.contract import run_contract
from black_factory.quality.report import StationResult
from black_factory.quality.report import as_text as report_as_text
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


def _said(
    checklist: Checklist, report: KarenReport, testers: tuple[StationResult, ...] = ()
) -> tuple[bool, list[str]]:
    proven = sum(item.status == "proven" for item in report.items)
    reported = {item.id for item in report.items}
    return decide(checklist, report, testers), [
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


# Plays one role on the running apps: each gets a copy of its own, all from one image.
RunningRole = Callable[[list[AppClient], str], tuple[bool, list[str]]]


def judge_running(role: RunningRole, copies: int, change: Change) -> tuple[bool, str]:
    """Whether ``role`` judged the running app with ``change`` correctly."""
    started = time.monotonic()
    with _running(change, copies) as (apps, openapi):
        try:
            approved, said = role(apps, openapi)
        except AgentFailed as error:
            return False, f"FAILED {change.name}: {str(error)[:300]}"
    right = approved == change.correct
    seconds = round(time.monotonic() - started)
    verdict = f"{'right' if right else 'WRONG'}  {change.name} ({seconds} s)"
    return right, "\n       ".join([verdict, *said])


@contextlib.contextmanager
def _running(change: Change, copies: int) -> Generator[tuple[list[AppClient], str]]:
    """``copies`` containers of the app with ``change``, and its openapi.json."""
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
        names = [f"{name}-{n}" for n in range(copies)]
        try:
            apps = []
            for copy in names:
                _docker(
                    "run",
                    "--detach",
                    "--name",
                    copy,
                    "--publish",
                    "127.0.0.1::8080",
                    name,
                )
                address = _docker("port", copy, "8080").splitlines()[0]
                app = AppClient(f"http://{address}", "trial")
                assert app.wait_healthy(), f"{change.name}: the app did not start"
                apps.append(app)
            yield apps, (work / "openapi.json").read_text(encoding="utf-8")
        finally:
            for copy in names:
                subprocess.run(
                    ["docker", "rm", "--force", copy], check=False, capture_output=True
                )
            _docker("rmi", "--force", name)


def contract(apps: list[AppClient], openapi: str) -> tuple[bool, list[str]]:
    result = run_contract(apps[0], openapi)
    return result.passed, [] if result.passed else [result.text[-1_500:]]


def uat(
    apps: list[AppClient], openapi: str, model: str, key: str
) -> tuple[bool, list[str]]:
    result = _uat(apps[0], openapi, model, key)
    return result.passed, result.text.splitlines()


def karen_running(
    apps: list[AppClient],
    openapi: str,
    checklist: Checklist,
    model: str,
    uat_model: str,
    key: str,
) -> tuple[bool, list[str]]:
    """Both testers on copies of their own, then Karen on a third, as after a merge."""
    testers = (run_contract(apps[0], openapi), _uat(apps[1], openapi, uat_model, key))
    brief = RunningBrief(
        spec=_DOCS["spec"],
        plan=_DOCS["plan"],
        openapi=openapi,
        goal=TICKET.goal,
        plan_item=TICKET.plan_item,
    )
    told = report_as_text(testers)[:12_000]
    report = inspect_running(
        brief, checklist, told, apps[2].call_app, model, _MAX_TURNS, key
    )
    approved, said = _said(checklist, report, testers)
    passed = [f"{t.station}: {'passed' if t.passed else 'FAILED'}" for t in testers]
    return approved, [", ".join(passed), *said]


def _uat(app: AppClient, openapi: str, model: str, key: str) -> StationResult:
    brief = UatBrief(spec=_DOCS["spec"], openapi=openapi, goal=TICKET.goal)
    try:
        return as_result(try_as_user(brief, app.call_app, model, _MAX_TURNS, key))
    except AgentFailed as error:
        print(f"the UAT tester crashed: {str(error)[:300]}")
        return as_result(None)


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
    role = sys.argv[1]
    if role == "contract":
        chosen = _chosen(SEEN_FROM_OUTSIDE, sys.argv[2:])
        results = _score_running([(contract, 1, c) for c in chosen])
        print(f"contract: {sum(results)} of {len(results)} right")
        return
    model = sys.argv[2]
    key = load_runner_settings(REPO / ".env").openrouter_key
    spent = read_spent(key)
    if role == "reviewer":
        chosen = _chosen(CHANGES, sys.argv[3:])
        reviews = [
            (functools.partial(reviewer, model=model, key=key), c) for c in chosen
        ]
        results = _score(reviews)
    elif role == "uat":
        chosen = _chosen(SEEN_FROM_OUTSIDE, sys.argv[3:])
        tester = functools.partial(uat, model=model, key=key)
        results = _score_running([(tester, 1, c) for c in chosen])
    elif role == "karen-running":
        checklist_model, uat_model = sys.argv[3], sys.argv[4]
        chosen = _chosen(SEEN_FROM_OUTSIDE, sys.argv[5:])
        count = min(_CHECKLISTS, len(chosen))
        lists = itertools.cycle(
            write_checklists("running", count, checklist_model, key)
        )
        runs: list[tuple[RunningRole, int, Change]] = [
            (
                functools.partial(
                    karen_running,
                    checklist=checklist,
                    model=model,
                    uat_model=uat_model,
                    key=key,
                ),
                3,
                change,
            )
            for change, checklist in zip(chosen, lists)
        ]
        results = _score_running(runs)
    else:
        checklist_model = sys.argv[3]
        chosen = _chosen(CHANGES, sys.argv[4:]) * 2
        count = min(_CHECKLISTS, len(chosen))
        lists = itertools.cycle(write_checklists("change", count, checklist_model, key))
        results = _score_karen(chosen, lists, model, key)
    print(f"{model}: {sum(results)} of {len(results)} right")
    print(f"spent with the key: ${read_spent(key) - spent:.4f}")


def _chosen(pool: tuple[Change, ...], wanted: list[str]) -> list[Change]:
    """The changes whose name holds ``wanted``; every change when it is empty."""
    return [change for change in pool if "".join(wanted) in change.name]


def _score_running(runs: list[tuple[RunningRole, int, Change]]) -> list[bool]:
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        futures = [pool.submit(judge_running, *run) for run in runs]
        return _collect(futures)


def _score(runs: list[tuple[Role, Change]]) -> list[bool]:
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        futures = [pool.submit(judge, role, change) for role, change in runs]
        return _collect(futures)


def _score_karen(
    chosen: list[Change],
    lists: "itertools.cycle[Checklist]",
    model: str,
    key: str,
) -> list[bool]:
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        futures = []
        for change, checklist in zip(chosen, lists):
            role = functools.partial(karen, checklist=checklist, model=model, key=key)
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
