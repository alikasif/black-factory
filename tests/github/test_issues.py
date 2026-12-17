"""GitHub's lists lag behind, so an issue's own label is what counts."""

import json

import pytest

from black_factory.github import issues

NOW = {1: "needs-info", 2: "ready-for-agent", 3: "factory-working"}


def _item(number: int) -> dict[str, object]:
    labels = [{"name": NOW[number]}]
    user = {"login": "owner"}
    return {"number": number, "user": user, "body": "text", "labels": labels}


@pytest.fixture(autouse=True)
def late_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    def gh(*args: str) -> str:
        last = args[1].rsplit("/", 1)[1]
        one = last.isdigit()
        return json.dumps(_item(int(last)) if one else [_item(n) for n in NOW])

    monkeypatch.setattr(issues, "gh", gh)


def test_only_a_ticket_that_is_still_ready_is_taken() -> None:
    issue = issues.next_ready("owner/repo")

    assert issue is not None
    assert issue.number == 2


def test_only_a_ticket_that_is_still_being_worked_on_is_resumed() -> None:
    assert [issue.number for issue in issues.find_working("owner/repo")] == [3]
