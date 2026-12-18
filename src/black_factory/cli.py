"""Entry point: ``black-factory``."""

import argparse
import sys

from black_factory.commands import cloud, deploy, gate, run
from black_factory.deploy.release import ReleaseFailed
from black_factory.deploy.shipment import NotAllowed
from black_factory.runner.loop import AlreadyRunning
from black_factory.settings.runner import SettingsError
from black_factory.targets.container_apps.az import AzError


def main() -> None:
    """Run the command given on the command line."""
    parser = argparse.ArgumentParser(prog="black-factory")
    commands = parser.add_subparsers(required=True)
    run.add_commands(commands)
    gate.add_commands(commands)
    deploy.add_commands(commands)
    cloud.add_commands(commands)

    args = parser.parse_args()
    try:
        args.run(args)
    except (
        AlreadyRunning,
        AzError,
        NotAllowed,
        ReleaseFailed,
        SettingsError,
    ) as problem:
        sys.exit(str(problem))
    except KeyboardInterrupt:
        sys.exit("stopped; the next start goes on where this one ended")
