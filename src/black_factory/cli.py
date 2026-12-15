"""Entry point: ``black-factory``."""

import argparse
import os
import sys
from functools import partial
from pathlib import Path

from black_factory.gate.go_ahead import allowed
from black_factory.gate.rules_job import check_rules
from black_factory.github.issues import read_issue
from black_factory.rules.change import read_change


def main() -> None:
    """Run the command given on the command line."""
    parser = argparse.ArgumentParser(prog="black-factory")
    commands = parser.add_subparsers(required=True)
    gate = commands.add_parser("gate", help="used by the workflow karen.yml")
    jobs = gate.add_subparsers(required=True)

    rules = jobs.add_parser("rules", help="check a PR's files against the rules")
    rules.add_argument("--repo", required=True, help="owner/name")
    rules.add_argument("--branch", required=True, help="the PR's branch")
    rules.add_argument("--head", required=True, help="the PR's newest commit")
    rules.set_defaults(run=_rules)

    go_ahead = jobs.add_parser("go-ahead", help="decide from the other jobs' results")
    go_ahead.add_argument("--rules", required=True)
    go_ahead.add_argument("--human", required=True)
    go_ahead.add_argument("--human-needed", required=True)
    go_ahead.set_defaults(run=_go_ahead)

    args = parser.parse_args()
    args.run(args)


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
        output.write(f"human_needed={'true' if verdict.human_needed else 'false'}\n")
    if verdict.violations:
        sys.exit(1)


def _go_ahead(args: argparse.Namespace) -> None:
    if not allowed(args.rules, args.human, args.human_needed):
        sys.exit("no go-ahead")
    print("go-ahead")
