from copy import deepcopy
from typing import Any

import pytest

from black_factory.runner.doctor import judge_ruleset

APP = 15368
GOOD: dict[str, Any] = {
    "enforcement": "active",
    "bypass_actors": [],
    "rules": [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {"type": "pull_request"},
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": True,
                "required_status_checks": [
                    {"context": "checks", "integration_id": APP},
                    {"context": "go-ahead", "integration_id": APP},
                ],
            },
        },
    ],
}


def test_the_rules_as_they_should_be() -> None:
    assert judge_ruleset(GOOD) == []


def _with(**changes: object) -> dict[str, object]:
    return deepcopy(GOOD) | changes


def _with_checks(**changes: object) -> dict[str, object]:
    broken = deepcopy(GOOD)
    broken["rules"][3]["parameters"] |= changes
    return broken


@pytest.mark.parametrize(
    ("ruleset", "problem"),
    [
        (_with(enforcement="disabled"), "switched off"),
        (_with(bypass_actors=[{"actor_id": 5}]), "bypass"),
        (_with(rules=GOOD["rules"][1:]), "deletion"),
        (_with(rules=GOOD["rules"][:3]), "go-ahead"),
        (
            _with_checks(
                required_status_checks=[{"context": "checks", "integration_id": APP}]
            ),
            "go-ahead",
        ),
        (
            _with_checks(
                required_status_checks=[
                    {"context": "checks", "integration_id": APP},
                    {"context": "go-ahead", "integration_id": None},
                ]
            ),
            "go-ahead",
        ),
        (_with_checks(strict_required_status_checks_policy=False), "up to date"),
    ],
)
def test_names_what_is_missing(ruleset: dict[str, object], problem: str) -> None:
    assert any(problem in found for found in judge_ruleset(ruleset))
