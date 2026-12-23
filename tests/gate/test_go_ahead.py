import pytest

from black_factory.gate.go_ahead import allowed

YES = {
    "rules": "success",
    "quality": "success",
    "karen": "success",
    "karen_needed": "true",
    "human": "skipped",
    "human_needed": "false",
}


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"human": "success", "human_needed": "true"},
        {
            "karen": "skipped",
            "karen_needed": "false",
            "human": "success",
            "human_needed": "true",
        },
    ],
    ids=["ordinary ticket", "risky ticket", "the owner's branch"],
)
def test_go(changes: dict[str, str]) -> None:
    assert allowed(**YES | changes)


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped", "", "Success"])
@pytest.mark.parametrize("job", ["rules", "karen"])
def test_the_owner_cannot_overrule_rules_or_karen(job: str, result: str) -> None:
    clicked = {"human": "success", "human_needed": "true"}

    assert not allowed(**YES | clicked | {job: result})


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped", ""])
def test_a_needed_click_must_be_there(result: str) -> None:
    assert not allowed(**YES | {"human": result, "human_needed": "true"})


@pytest.mark.parametrize("needed", ["", "False", "no"])
@pytest.mark.parametrize("who", ["karen", "human"])
def test_only_a_clear_false_lets_a_skipped_job_pass(who: str, needed: str) -> None:
    assert not allowed(**YES | {who: "skipped", f"{who}_needed": needed})


def test_without_karen_the_owner_must_click() -> None:
    assert not allowed(**YES | {"karen": "skipped", "karen_needed": "false"})


@pytest.mark.parametrize("quality", ["failure", "skipped", "cancelled"])
def test_no_go_without_the_quality_gates(quality: str) -> None:
    assert not allowed(**YES | {"quality": quality})
