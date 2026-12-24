"""The models a Karen job needs, as command-line arguments."""

import argparse

from black_factory.gate.karen_job import Models


def add_model_arguments(job: argparse.ArgumentParser) -> None:
    """``--model`` for Karen and ``--checklist-model`` for the checklist writer."""
    job.add_argument("--model", required=True, type=_named, help="Karen's model")
    job.add_argument(
        "--checklist-model", required=True, type=_named, help="the writer's model"
    )


def add_uat_model_argument(job: argparse.ArgumentParser) -> None:
    """``--uat-model``: only the job after a merge has a UAT tester."""
    job.add_argument(
        "--uat-model", required=True, type=_named, help="the UAT tester's model"
    )


def read_models(args: argparse.Namespace) -> Models:
    """The models given with ``add_model_arguments``."""
    return Models(karen=args.model, checklist=args.checklist_model)


def _named(text: str) -> str:
    """A model id; empty means a repository variable is missing."""
    if not text.strip():
        raise argparse.ArgumentTypeError("is empty: set the repository variable")
    return text
