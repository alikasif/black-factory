"""Commands that the workflow ``karen.yml`` uses to judge a PR."""

import argparse
import os
import sys
from functools import partial
from pathlib import Path

from pydantic import TypeAdapter

from black_factory.agents.karen import goes
from black_factory.commands.models import add_model_arguments, read_models
from black_factory.gate.go_ahead import allowed
from black_factory.gate.karen_job import format_report, judge_change
from black_factory.gate.quality_job import judge_quality
from black_factory.gate.rules_job import check_rules, read_ticket
from black_factory.github.issues import read_issue
from black_factory.github.pulls import comment, read_karen_report
from black_factory.quality.report import StationResult, as_text, stops
from black_factory.rules.change import read_change
from black_factory.sandbox.container import SANDBOX_IMAGE, build_image, build_images

# The quality job's results by app, handed to Karen's job.
_STATIONS = TypeAdapter(dict[str, list[StationResult]])


def add_commands(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Add ``gate rules``, ``gate quality``, ``gate karen`` and ``gate go-ahead``."""
    gate = commands.add_parser("gate", help="used by the workflow karen.yml")
    jobs = gate.add_subparsers(required=True)

    rules = jobs.add_parser("rules", help="check a PR's files against the rules")
    _add_pull_request(rules)
    rules.set_defaults(run=_rules)

    quality = jobs.add_parser("quality", help="run the code-quality stations")
    quality.add_argument("--head", required=True, help="the PR's last commit")
    quality.set_defaults(run=_quality)

    karen = jobs.add_parser("karen", help="let Karen judge a ticket's PR")
    _add_pull_request(karen)
    karen.add_argument("--pr", required=True, type=int, help="the PR's number")
    add_model_arguments(karen)
    karen.add_argument(
        "--stations", required=True, help="the quality job's results, as JSON"
    )
    karen.set_defaults(run=_karen)

    go_ahead = jobs.add_parser("go-ahead", help="decide from the other jobs' results")
    for name in (
        *("--rules", "--quality", "--karen", "--karen-needed"),
        *("--human", "--human-needed"),
    ):
        go_ahead.add_argument(name, required=True)
    go_ahead.set_defaults(run=_go_ahead)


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
    # A no stands: a re-run must not fish for a yes. To go on, change the code.
    if read_karen_report(args.repo, args.pr, args.head) is not None:
        sys.exit(f"Karen already said no to {args.head}; her report is on the PR")
    main_folder = Path.cwd()
    owner = args.repo.split("/")[0]
    ticket = read_ticket(args.branch, owner, partial(read_issue, args.repo))
    build_images(main_folder)
    key = os.environ["KAREN_OPENROUTER_KEY"]
    stations = _STATIONS.validate_json(args.stations).get(ticket.app, [])
    models = read_models(args)
    judgement = judge_change(main_folder, args.head, ticket, stations, models, key)
    text = format_report(judgement, args.head)
    print(text)
    comment(args.repo, args.pr, text)
    if not goes(judgement):
        sys.exit("Karen says no")


def _quality(args: argparse.Namespace) -> None:
    main_folder = Path.cwd()
    build_image(SANDBOX_IMAGE, main_folder / "image" / "sandbox")
    results = judge_quality(main_folder, args.head)
    for app, stations in results.items():
        print(f"# {app}\n{as_text(stations)}\n")
    if not results:
        print("no app changed beyond its documents")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"results={_STATIONS.dump_json(results).decode()}\n")
    if any(stops(stations) for stations in results.values()):
        sys.exit("a quality gate failed")


def _go_ahead(args: argparse.Namespace) -> None:
    if not allowed(
        rules=args.rules,
        quality=args.quality,
        karen=args.karen,
        karen_needed=args.karen_needed,
        human=args.human,
        human_needed=args.human_needed,
    ):
        sys.exit("no go-ahead")
    print("go-ahead")
