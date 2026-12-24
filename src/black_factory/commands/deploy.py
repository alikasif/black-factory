"""Commands that the workflow ``deploy.yml`` uses after a merge."""

import argparse
import json
import os
import sys
from functools import partial
from pathlib import Path

from black_factory.agents.karen import goes
from black_factory.commands.models import (
    add_model_arguments,
    add_uat_model_argument,
    read_models,
)
from black_factory.deploy.app_client import AppClient
from black_factory.deploy.failure import open_issue
from black_factory.deploy.karen_check import Copies, judge_running
from black_factory.deploy.release import COPIES, ReleaseFailed, stage, switch
from black_factory.deploy.shipment import check_go, find_apps, is_older
from black_factory.gate.karen_job import format_report
from black_factory.gate.rules_job import read_ticket
from black_factory.github.issues import read_issue
from black_factory.github.pulls import comment, read_karen_report
from black_factory.sandbox.container import GOOSE_IMAGE, build_image
from black_factory.settings.app import load_app_settings
from black_factory.settings.runner import SettingsError
from black_factory.targets.registry import find_target
from black_factory.targets.target import Release, Target


def add_commands(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Add the ``deploy`` commands, one per job of the workflow."""
    deploy = commands.add_parser("deploy", help="used by the workflow deploy.yml")
    jobs = deploy.add_subparsers(required=True)

    shipment = jobs.add_parser("shipment", help="check the go and list the apps")
    shipment.add_argument("--repo", required=True, help="owner/name")
    shipment.add_argument("--head", required=True, help="the PR's last commit")
    shipment.add_argument("--merged", required=True, help="the PR's merge commit")
    shipment.set_defaults(run=_shipment)

    staging = jobs.add_parser("stage", help="add each app's new version, no traffic")
    staging.add_argument("--pull", type=int, required=True, help="the merged PR")
    staging.add_argument("--merged", required=True, help="the PR's merge commit")
    staging.add_argument("--apps", required=True, help="as deploy shipment listed")
    staging.add_argument("--images", type=Path, default=Path("images"))
    staging.set_defaults(run=_stage)

    karen = jobs.add_parser("karen", help="let Karen test each app's new version")
    karen.add_argument("--repo", required=True, help="owner/name")
    karen.add_argument("--pull", type=int, required=True, help="the merged PR")
    karen.add_argument("--merged", required=True, help="the PR's merge commit")
    karen.add_argument("--branch", required=True, help="the PR's branch")
    karen.add_argument("--copies", required=True, help="as deploy stage wrote them")
    add_model_arguments(karen)
    add_uat_model_argument(karen)
    karen.set_defaults(run=_karen)

    switching = jobs.add_parser("switch", help="after Karen's go: all traffic to it")
    switching.add_argument("--pull", type=int, required=True, help="the merged PR")
    switching.add_argument("--merged", required=True, help="the PR's merge commit")
    switching.add_argument("--apps", required=True, help="as deploy shipment listed")
    switching.set_defaults(run=_switch)

    tidy = jobs.add_parser("tidy", help="switch the testers' copies off")
    tidy.add_argument("--pull", type=int, required=True, help="the merged PR")
    tidy.add_argument("--apps", required=True, help="as deploy shipment listed")
    tidy.set_defaults(run=_tidy)

    report = jobs.add_parser("report", help="tell the owner which steps failed")
    report.add_argument("--repo", required=True, help="owner/name")
    report.add_argument("--pull", type=int, required=True, help="the merged PR")
    report.add_argument("--run-url", required=True)
    report.add_argument("--results", required=True, help="the workflow's needs")
    report.set_defaults(run=_report)


def _shipment(args: argparse.Namespace) -> None:
    main_folder = Path.cwd()
    check_go(args.repo, main_folder, args.head, args.merged)
    apps = find_apps(main_folder, args.merged)
    print(f"to release: {', '.join(apps) or 'nothing'}")
    _output("apps", " ".join(apps))


def _stage(args: argparse.Namespace) -> None:
    copies: dict[str, dict[str, str]] = {}
    for app in args.apps.split():
        target = _target(app)
        release = Release(app, args.pull, args.merged)
        image = target.store_image(release, args.images / f"{app}.tar")
        staged = stage(target, release, image)
        copies[app] = {role: copy.url for role, copy in staged.copies.items()}
        print(
            f"{app}: version {staged.new.name} answers /health and has no traffic yet"
        )
    _output("copies", json.dumps(copies))


def _karen(args: argparse.Namespace) -> None:
    if read_karen_report(args.repo, args.pull, args.merged) is not None:
        sys.exit(f"Karen already said no to {args.merged}; her report is on the PR")
    ticket = None
    if args.branch.startswith("ticket/"):  # the owner's own PRs have none
        owner = args.repo.split("/")[0]
        ticket = read_ticket(args.branch, owner, partial(read_issue, args.repo))
    build_image(GOOSE_IMAGE, Path.cwd() / "image" / "goose")
    key = os.environ["KAREN_OPENROUTER_KEY"]
    for app, urls in json.loads(args.copies).items():
        login = _target(app).login(app)
        copies = Copies(
            karen=[AppClient(urls[role], login) for role in ("try1", "try2")],
            contract=AppClient(urls["contract"], login),
            uat=AppClient(urls["uat"], login),
        )
        release = Release(app, args.pull, args.merged)
        models = read_models(args)
        judgement = judge_running(
            Path.cwd(), release, copies, ticket, models, args.uat_model, key
        )
        text = format_report(judgement, args.merged)
        print(text)
        comment(args.repo, args.pull, text)
        if not goes(judgement):
            sys.exit(f"Karen says no to {app}")


def _switch(args: argparse.Namespace) -> None:
    for app in args.apps.split():
        target = _target(app)
        new = target.find_version(app, f"pr-{args.pull}")
        if new is None:
            raise ReleaseFailed(f"{app}: version pr-{args.pull} is missing")
        release = Release(app, args.pull, args.merged)
        switch(target, release, new, partial(is_older, Path.cwd()))
        print(f"{app}: all traffic is on {new.name}")


def _tidy(args: argparse.Namespace) -> None:
    for app in args.apps.split():
        target = _target(app)
        for role in COPIES:
            copy = target.find_version(app, f"pr-{args.pull}-{role}")
            if copy is not None:  # a failed run may not have made it
                target.switch_off(app, copy)


def _report(args: argparse.Namespace) -> None:
    jobs = json.loads(args.results)
    failed = [name for name, job in jobs.items() if job["result"] == "failure"]
    if failed:
        open_issue(args.repo, args.pull, failed, args.run_url)


def _target(app: str) -> Target:
    deploy = load_app_settings(Path.cwd() / "apps" / app).deploy
    if deploy is None:
        raise SettingsError(f"{app} is not released")
    return find_target(deploy.target)


def _output(name: str, value: str) -> None:
    """Hand ``value`` to the workflow's later jobs."""
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"{name}={value}\n")
