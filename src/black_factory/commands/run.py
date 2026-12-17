"""Commands for the owner's PC: ``run`` and ``doctor``."""

import argparse
import os
import sys
from functools import partial
from pathlib import Path

from black_factory.repo.clone import Clone
from black_factory.runner.doctor import NOT_CHECKED, find_problems
from black_factory.runner.loop import Factory, only_one
from black_factory.sandbox.container import PREFIX, build_images, remove_containers
from black_factory.settings.runner import RunnerSettings, load_runner_settings

_REPO = "alikasif/black-factory"
_HOME = Path.home() / ".black-factory"


def add_commands(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Add ``run`` and ``doctor`` to the command line."""
    run = commands.add_parser("run", help="work on tickets; start it in this folder")
    run.add_argument("--once", action="store_true", help="stop after one ticket")
    run.set_defaults(run=_run)

    doctor = commands.add_parser("doctor", help="check the PC, keys and repository")
    doctor.set_defaults(run=_doctor)
    for command in (run, doctor):
        command.add_argument("--repo", default=_REPO, help="owner/name")


def _run(args: argparse.Namespace) -> None:
    settings = _load_settings()
    factory = Factory(
        repo=args.repo,
        clone=Clone(
            _HOME / "clones" / args.repo, f"https://github.com/{args.repo}.git"
        ),
        settings=settings,
        runs_folder=_HOME / "runs",
        prepare=partial(build_images, Path.cwd()),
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
