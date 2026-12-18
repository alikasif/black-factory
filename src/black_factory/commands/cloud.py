"""The owner's commands for Azure: ``cloud setup`` and ``open``."""

import argparse
from pathlib import Path

from black_factory.commands.run import REPO
from black_factory.github.environments import (
    create_environment,
    login_subject,
    set_variable,
)
from black_factory.settings.app import load_app_settings
from black_factory.settings.runner import SettingsError
from black_factory.targets.container_apps.access import IDENTITIES, identity_id
from black_factory.targets.container_apps.account import (
    TARGET,
    Account,
    read_account,
)
from black_factory.targets.container_apps.open import open_app
from black_factory.targets.container_apps.setup import create_all, list_steps

_REGION = "eastus"


def add_commands(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Add ``cloud setup`` and ``open``."""
    cloud = commands.add_parser("cloud", help="the owner's setup at Azure")
    steps = cloud.add_subparsers(required=True)
    setup = steps.add_parser("setup", help="create what an app needs at Azure")
    setup.add_argument("--app", required=True, help="a folder in apps/")
    setup.add_argument("--repo", default=REPO, help="owner/name")
    setup.set_defaults(run=_setup)

    open_ = commands.add_parser("open", help="the private app, on this PC")
    open_.add_argument("app", help="a folder in apps/")
    open_.add_argument("--port", type=int, default=8080)
    open_.set_defaults(run=_open)


def _setup(args: argparse.Namespace) -> None:
    _check_target(args.app)
    account = read_account()
    subjects = {
        i.environment: login_subject(args.repo, i.environment) for i in IDENTITIES
    }
    steps = list_steps(account, _REGION, args.app, subjects)
    print(f"subscription: {account.name}")
    for step in steps:
        print(f"  {step.what}")
    print(f"  GitHub environments {', '.join(subjects)}: main only; Azure variables")
    if input("create what is missing? [y/N] ").strip().lower() != "y":
        print("nothing changed")
        return
    create_all(steps)
    _set_up_github(args.repo, account)


def _set_up_github(repo: str, account: Account) -> None:
    """The environments that log in to Azure, and where they log in to."""
    for identity in IDENTITIES:
        create_environment(repo, identity.environment)
        client_id = identity_id(account, identity, "clientId")
        set_variable(repo, "AZURE_CLIENT_ID", client_id, identity.environment)
    set_variable(repo, "AZURE_TENANT_ID", account.tenant)
    set_variable(repo, "AZURE_SUBSCRIPTION_ID", account.subscription)
    set_variable(repo, "AZURE_REGION", _REGION)
    print("done: GitHub environments and variables")


def _open(args: argparse.Namespace) -> None:
    _check_target(args.app)
    open_app(read_account(), args.app, args.port)


def _check_target(app: str) -> None:
    deploy = load_app_settings(Path.cwd() / "apps" / app).deploy
    if deploy is None or deploy.target != TARGET:
        raise SettingsError(f"{app} is not released to {TARGET}")
