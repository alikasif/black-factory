"""Checks that everything the factory relies on is in place."""

import json
import urllib.error
from collections.abc import Mapping
from typing import Any

from black_factory.agents.openrouter import read_key_state
from black_factory.github import issues
from black_factory.github.gh import ACTIONS_APP, GhError, gh
from black_factory.sandbox.container import SandboxError, docker
from black_factory.settings.runner import RunnerSettings

NOT_CHECKED = (
    "the Actions policy that allows only pull_request_target",
    "Karen's key on GitHub",
)
_RULES = ("deletion", "non_fast_forward", "pull_request")
_CHECKS = ("checks", "go-ahead")
_LOW_DOLLARS = 0.5
_RELEASE_ENVIRONMENTS = ("prod", "prod-test")  # their jobs log in to Azure


def find_problems(repo: str, settings: RunnerSettings) -> list[str]:
    """Everything that is wrong with the PC, the keys or the repository."""
    return [*_check_docker(), *_check_key(settings), *_check_repo(repo)]


def _check_docker() -> list[str]:
    try:
        docker("version")
    except SandboxError:
        return ["Docker is not running"]
    return []


def _check_key(settings: RunnerSettings) -> list[str]:
    try:
        left = read_key_state(settings.openrouter_key).left
    except urllib.error.URLError as error:
        return [f"OpenRouter does not accept the key: {error.reason}"]
    if left is not None and left < _LOW_DOLLARS:
        return [f"only ${left:.2f} is left on the OpenRouter key"]
    return []


def _check_repo(repo: str) -> list[str]:
    try:
        settings = _read(f"repos/{repo}")
        rulesets = _read(f"repos/{repo}/rulesets")
        details = [_read(f"repos/{repo}/rulesets/{item['id']}") for item in rulesets]
        environment = _read(f"repos/{repo}/environments/human-review")
        releases = {
            name: (
                _read(f"repos/{repo}/environments/{name}"),
                [
                    item["name"]
                    for item in _read(
                        f"repos/{repo}/environments/{name}/deployment-branch-policies"
                    )["branch_policies"]
                ],
            )
            for name in _RELEASE_ENVIRONMENTS
        }
        labels = {item["name"] for item in _read(f"repos/{repo}/labels?per_page=100")}
    except GhError as error:
        return [str(error)]
    problems = []
    if not settings["allow_auto_merge"]:
        problems.append("auto-merge is off")
    if all(judge_ruleset(ruleset) for ruleset in details):
        problems.append("no complete set of merge rules protects main:")
        problems += [p for ruleset in details for p in judge_ruleset(ruleset)]
    reviewed = any(
        rule["type"] == "required_reviewers" for rule in environment["protection_rules"]
    )
    if not reviewed:
        problems.append("human-review does not wait for the owner")
    for name, (release, branches) in releases.items():
        problems += judge_release_environment(name, release, branches)
    missing = {*issues.STATES, "factory"} - labels
    problems += [f"the label {name} is missing" for name in sorted(missing)]
    return problems


def judge_release_environment(
    name: str, environment: Mapping[str, Any], branches: list[str]
) -> list[str]:
    """Azure trusts any job in this environment, so only main may use it."""
    policy = environment.get("deployment_branch_policy") or {}
    if policy.get("custom_branch_policies") and branches == ["main"]:
        return []
    return [f"{name} must take jobs from main only"]


def judge_ruleset(ruleset: Mapping[str, Any]) -> list[str]:
    """What ``ruleset`` lacks to keep bad merges out of main."""
    rules = {rule["type"]: rule.get("parameters", {}) for rule in ruleset["rules"]}
    checks = rules.get("required_status_checks", {})
    required = {
        item["context"]
        for item in checks.get("required_status_checks", [])
        if item.get("integration_id") == ACTIONS_APP
    }
    problems = [f"the rule {name} is missing" for name in _RULES if name not in rules]
    problems += [f"{name} is not required" for name in _CHECKS if name not in required]
    if ruleset["enforcement"] != "active":
        problems.append("the rules are switched off")
    if ruleset["bypass_actors"]:
        problems.append("somebody may bypass the rules")
    if not checks.get("strict_required_status_checks_policy"):
        problems.append("a PR need not be up to date")
    return problems


def _read(path: str) -> Any:
    return json.loads(gh("api", path))
