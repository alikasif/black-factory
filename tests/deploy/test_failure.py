"""The issue the owner gets when a release stops, through a fake ``gh``."""

import json

import pytest

from black_factory.deploy import failure
from black_factory.deploy.failure import open_issue

RUN = "https://github.com/o/r/actions/runs/1"


def _fake_gh(
    monkeypatch: pytest.MonkeyPatch, open_now: list[dict[str, object]]
) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def gh(*args: str) -> str:
        calls.append(args)
        return json.dumps(open_now) if args[:2] == ("issue", "list") else ""

    monkeypatch.setattr(failure, "gh", gh)
    return calls


def test_a_stopped_release_opens_an_issue_for_the_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _fake_gh(monkeypatch, [])

    open_issue("o/r", 7, ["stage", "karen"], RUN)

    create = calls[-1]
    assert create[:2] == ("issue", "create")
    assert create[create.index("--title") + 1] == "Release of PR #7 stopped"
    assert create[create.index("--label") + 1] == "ready-for-human"
    body = create[create.index("--body") + 1]
    assert "stage, karen" in body
    assert RUN in body
    assert "#7" in body


def test_a_re_run_that_stops_again_adds_to_the_same_issue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _fake_gh(monkeypatch, [{"number": 9, "title": "Release of PR #7 stopped"}])

    open_issue("o/r", 7, ["switch"], RUN)

    comment = calls[-1]
    assert comment[:3] == ("issue", "comment", "9")
    assert "switch" in comment[comment.index("--body") + 1]
    assert not any(call[:2] == ("issue", "create") for call in calls)
