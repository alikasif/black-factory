"""The repo's GitHub settings for releases, set with the owner's own ``gh`` login."""

import json

from black_factory.github.gh import gh
from black_factory.settings.runner import SettingsError


def create_environment(repo: str, name: str) -> None:
    """Environment ``name``: jobs from ``main`` only, no reviewer."""
    path = f"repos/{repo}/environments/{name}"
    gh(
        *("api", "--method", "PUT", path),
        *("-F", "deployment_branch_policy[protected_branches]=false"),
        *("-F", "deployment_branch_policy[custom_branch_policies]=true"),
    )
    policies = f"{path}/deployment-branch-policies"
    existing = json.loads(gh("api", policies))["branch_policies"]
    if not any(rule["name"] == "main" for rule in existing):
        gh("api", "--method", "POST", policies, "-f", "name=main", "-f", "type=branch")


def set_variable(repo: str, name: str, value: str, environment: str = "") -> None:
    """A variable for the whole repo, or for one ``environment`` only."""
    where = ("--env", environment) if environment else ()
    gh("variable", "set", name, "--body", value, "--repo", repo, *where)


def login_subject(repo: str, environment: str) -> str:
    """What GitHub's signed statement names for a job in ``environment``.

    Only the form with the repo's fixed numbers is accepted: a name can be taken
    over after a rename.
    """
    path = f"repos/{repo}/actions/oidc/customization/sub"
    prefix = json.loads(gh("api", path)).get("sub_claim_prefix")
    if not prefix:
        raise SettingsError(f"{repo}: the login statement lacks the fixed numbers")
    return f"{prefix}:environment:{environment}"
