"""Commands that the workflow ``deploy.yml`` uses after a merge."""

import argparse
import os
from pathlib import Path

from black_factory.deploy.release import stage
from black_factory.deploy.shipment import check_go, find_apps
from black_factory.settings.app import load_app_settings
from black_factory.settings.runner import SettingsError
from black_factory.targets.registry import find_target
from black_factory.targets.target import Release


def add_commands(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Add ``deploy shipment`` and ``deploy stage``."""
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


def _shipment(args: argparse.Namespace) -> None:
    main_folder = Path.cwd()
    check_go(args.repo, main_folder, args.head, args.merged)
    apps = find_apps(main_folder, args.merged)
    print(f"to release: {', '.join(apps) or 'nothing'}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"apps={' '.join(apps)}\n")


def _stage(args: argparse.Namespace) -> None:
    for app in args.apps.split():
        deploy = load_app_settings(Path.cwd() / "apps" / app).deploy
        if deploy is None:
            raise SettingsError(f"{app} is not released")
        target = find_target(deploy.target)
        release = Release(app, args.pull, args.merged)
        image = target.store_image(release, args.images / f"{app}.tar")
        new = stage(target, release, image).new
        print(f"{app}: version {new.name} answers /health and has no traffic yet")
