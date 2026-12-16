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
from black_factory.rules.change import read_change
from black_factory.sandbox.container import GOOSE_IMAGE, SANDBOX_IMAGE, build_image


def main() -> None:
    """Run the command given on the command line."""
    parser = argparse.ArgumentParser(prog="black-factory")
    commands = parser.add_subparsers(required=True)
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
    args.run(args)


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
    build_image(SANDBOX_IMAGE, main_folder / "image" / "sandbox")
    build_image(GOOSE_IMAGE, main_folder / "image" / "goose")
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
