"""Commands that the workflow ``deploy.yml`` uses after a merge."""

import argparse
import os
from pathlib import Path

from black_factory.deploy.shipment import check_go, find_apps


def add_commands(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Add ``deploy shipment``."""
    deploy = commands.add_parser("deploy", help="used by the workflow deploy.yml")
    jobs = deploy.add_subparsers(required=True)

    shipment = jobs.add_parser("shipment", help="check the go and list the apps")
    shipment.add_argument("--repo", required=True, help="owner/name")
    shipment.add_argument("--head", required=True, help="the PR's last commit")
    shipment.add_argument("--merged", required=True, help="the PR's merge commit")
    shipment.set_defaults(run=_shipment)


def _shipment(args: argparse.Namespace) -> None:
    main_folder = Path.cwd()
    check_go(args.repo, main_folder, args.head, args.merged)
    apps = find_apps(main_folder, args.merged)
    print(f"to release: {', '.join(apps) or 'nothing'}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"apps={' '.join(apps)}\n")
