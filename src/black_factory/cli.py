"""Entry point: ``black-factory``."""

import argparse
import os
import sys
from functools import partial
from pathlib import Path

from black_factory.agents.karen import decide
from black_factory.gate.go_ahead import allowed
from black_factory.gate.karen_job import format_report, judge_change
from black_factory.gate.rules_job import check_rules, read_ticket
from black_factory.github.issues import read_issue
from black_factory.github.pulls import comment
from black_factory.repo.clone import Clone
from black_factory.rules.change import read_change
from black_factory.runner.doctor import NOT_CHECKED, find_problems
from black_factory.runner.loop import AlreadyRunning, Factory, only_one
from black_factory.sandbox.container import (
    GOOSE_IMAGE,
    PREFIX,
    SANDBOX_IMAGE,
    build_image,
    remove_containers,
)
from black_factory.settings.runner import (
    RunnerSettings,
    SettingsError,
    load_runner_settings,
)

_REPO = "alikasif/black-factory"
_HOME = Path.home() / ".black-factory"


def main() -> None:
    """Run the command given on the command line."""
    parser = argparse.ArgumentParser(prog="black-factory")
    commands = parser.add_subparsers(required=True)
    run = commands.add_parser("run", help="work on tickets; start it in this folder")
    run.add_argument("--once", action="store_true", help="stop after one ticket")
    run.set_defaults(run=_run)

    doctor = commands.add_parser("doctor", help="check the PC, keys and repository")
    doctor.set_defaults(run=_doctor)
    for command in (run, doctor):
        command.add_argument("--repo", default=_REPO, help="owner/name")

    gate = commands.add_parser("gate", help="used by the workflow karen.yml")
    jobs = gate.add_subparsers(required=True)

    rules = jobs.add_parser("rules", help="check a PR's files against the rules")
    _add_pull_request(rules)
    rules.set_defaults(run=_rules)

    karen = jobs.add_parser("karen", help="let Karen judge a ticket's PR")
    _add_pull_request(karen)
    karen.add_argument("--pr", required=True, type=int, help="the PR's number")
    karen.add_argument("--model", required=True, help="Karen's OpenRouter model")
    karen.set_defaults(run=_karen)

    go_ahead = jobs.add_parser("go-ahead", help="decide from the other jobs' results")
    for name in ("--rules", "--karen", "--karen-needed", "--human", "--human-needed"):
        go_ahead.add_argument(name, required=True)
    go_ahead.set_defaults(run=_go_ahead)

    args = parser.parse_args()
    try:
        args.run(args)
    except (AlreadyRunning, SettingsError) as problem:
        sys.exit(str(problem))
    except KeyboardInterrupt:
        sys.exit("stopped; the next start goes on where this one ended")


def _run(args: argparse.Namespace) -> None:
    settings = _load_settings()
    factory = Factory(
        repo=args.repo,
        clone=Clone(
            _HOME / "clones" / args.repo, f"https://github.com/{args.repo}.git"
        ),
        settings=settings,
        runs_folder=_HOME / "runs",
        prepare=partial(_build_images, Path.cwd()),
    )
    with only_one():
        remove_containers(PREFIX)  # left behind if the PC or the factory crashed
        if not args.once:
            print("waiting for tickets; stop with Ctrl+C")
            factory.run_forever()
        elif not factory.work_next():
            print("no ticket is ready")


def _doctor(args: argparse.Namespace) -> None:
    problems = find_problems(args.repo, _load_settings())
    for problem in problems:
        print(f"problem: {problem}")
    for item in NOT_CHECKED:
        print(f"cannot be checked with the factory's token: {item}")
    if problems:
        sys.exit(1)
    print("everything else is in place")


def _load_settings() -> RunnerSettings:
    settings = load_runner_settings(Path.cwd() / ".env")
    # gh and git take this token instead of the login saved on this machine.
    os.environ["GH_TOKEN"] = settings.github_token
    return settings


def _build_images(folder: Path) -> None:
    build_image(SANDBOX_IMAGE, folder / "image" / "sandbox")
    build_image(GOOSE_IMAGE, folder / "image" / "goose")


def _add_pull_request(job: argparse.ArgumentParser) -> None:
    job.add_argument("--repo", required=True, help="owner/name")
    job.add_argument("--branch", required=True, help="the PR's branch")
    job.add_argument("--head", required=True, help="the PR's newest commit")


def _rules(args: argparse.Namespace) -> None:
    main_folder = Path.cwd()
    change = read_change(main_folder, "HEAD", args.head, args.branch)
    owner = args.repo.split("/")[0]
    verdict = check_rules(change, main_folder, owner, partial(read_issue, args.repo))
    for violation in verdict.violations:
        print(f"blocked: {violation}")
    for risk in verdict.risks:
        print(f"needs the owner: {risk}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"human_needed={str(verdict.human_needed).lower()}\n")
        output.write(f"karen_needed={str(verdict.karen_needed).lower()}\n")
    if verdict.violations:
        sys.exit(1)


def _karen(args: argparse.Namespace) -> None:
    main_folder = Path.cwd()
    owner = args.repo.split("/")[0]
    ticket = read_ticket(args.branch, owner, partial(read_issue, args.repo))
    _build_images(main_folder)
    key = os.environ["KAREN_OPENROUTER_KEY"]
    report = judge_change(main_folder, args.head, ticket, args.model, key)
    text = format_report(report, args.head)
    print(text)
    comment(args.repo, args.pr, text)
    if report is None or not decide(report):
        sys.exit("Karen says no")


def _go_ahead(args: argparse.Namespace) -> None:
    if not allowed(
        rules=args.rules,
        karen=args.karen,
        karen_needed=args.karen_needed,
        human=args.human,
        human_needed=args.human_needed,
    ):
        sys.exit("no go-ahead")
    print("go-ahead")
