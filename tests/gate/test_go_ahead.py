import pytest

from black_factory.gate.go_ahead import allowed


@pytest.mark.parametrize(
    ("rules", "human", "human_needed"),
    [("success", "skipped", "false"), ("success", "success", "true")],
)
def test_go(rules: str, human: str, human_needed: str) -> None:
    assert allowed(rules, human, human_needed)


@pytest.mark.parametrize(
    ("rules", "human", "human_needed"),
    [
        ("failure", "skipped", "false"),
        ("cancelled", "skipped", "false"),
        ("skipped", "skipped", "false"),
        ("", "", ""),
        ("failure", "success", "true"),
        ("success", "skipped", "true"),
        ("success", "failure", "true"),
        ("success", "cancelled", "true"),
        ("success", "failure", "false"),
        ("success", "skipped", ""),
        ("success", "skipped", "False"),
    ],
)
def test_no_go(rules: str, human: str, human_needed: str) -> None:
    assert not allowed(rules, human, human_needed)
