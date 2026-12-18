"""The owner's GitHub settings for releases, through a fake ``gh``."""

import json

import pytest

from black_factory.github import environments
from black_factory.github.environments import (
    create_environment,
    login_subject,
    set_variable,
)
from black_factory.settings.runner import SettingsError


def _fake_gh(
    monkeypatch: pytest.MonkeyPatch, answers: dict[str, object]
) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def gh(*args: str) -> str:
        calls.append(args)
        return json.dumps(answers.get(args[-1], {}))

    monkeypatch.setattr(environments, "gh", gh)
    return calls


def test_an_environment_takes_jobs_from_main_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policies = "repos/o/r/environments/prod/deployment-branch-policies"
    calls = _fake_gh(monkeypatch, {policies: {"branch_policies": []}})

    create_environment("o/r", "prod")

    put = calls[0]
    assert put[:4] == ("api", "--method", "PUT", "repos/o/r/environments/prod")
    assert "deployment_branch_policy[protected_branches]=false" in put
    assert "deployment_branch_policy[custom_branch_policies]=true" in put
    assert not any("reviewers" in arg for arg in put)
    post = calls[-1]
    assert post[:4] == ("api", "--method", "POST", policies)
    assert ("name=main" in post) and ("type=branch" in post)


def test_main_is_not_added_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    policies = "repos/o/r/environments/prod/deployment-branch-policies"
    existing = {"branch_policies": [{"name": "main", "type": "branch"}]}
    calls = _fake_gh(monkeypatch, {policies: existing})

    create_environment("o/r", "prod")

    assert not any("POST" in call for call in calls)


def test_a_variable_is_set_for_the_repo_or_one_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _fake_gh(monkeypatch, {})

    set_variable("o/r", "A", "1")
    set_variable("o/r", "B", "2", environment="prod")

    assert calls == [
        ("variable", "set", "A", "--body", "1", "--repo", "o/r"),
        ("variable", "set", "B", "--body", "2", "--repo", "o/r", "--env", "prod"),
    ]


def test_the_login_subject_uses_the_repos_fixed_numbers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prefix = "repo:o@1/r@2"
    _fake_gh(
        monkeypatch,
        {"repos/o/r/actions/oidc/customization/sub": {"sub_claim_prefix": prefix}},
    )

    assert login_subject("o/r", "prod") == f"{prefix}:environment:prod"


def test_a_subject_by_name_only_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """A name can be taken over after a rename; the numbers cannot."""
    _fake_gh(monkeypatch, {"repos/o/r/actions/oidc/customization/sub": {}})

    with pytest.raises(SettingsError, match="fixed numbers"):
        login_subject("o/r", "prod")
