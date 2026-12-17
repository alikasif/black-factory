import pytest

from black_factory.github.pulls import find_karen_report

REPORT = """## Karen: no

Commit abc. 1 of 2 requirements proven, 0 things nobody asked for.

```text
contradicted: [spec] answers 422
    got 400
```
"""


def _comment(body: str, author: str = "github-actions[bot]") -> dict[str, object]:
    return {"user": {"login": author}, "body": body}


def test_finds_karens_findings_for_this_commit() -> None:
    other = _comment(REPORT.replace("abc", "def").replace("400", "500"))

    found = find_karen_report([other, _comment(REPORT), other], "abc")

    assert found == "contradicted: [spec] answers 422\n    got 400"


@pytest.mark.parametrize(
    "comment",
    [
        _comment(REPORT, author="stranger"),
        _comment(REPORT, author="github-actions"),
        _comment(REPORT.replace("abc", "def")),
        _comment(REPORT.replace("Karen: no", "Karen: go")),
        _comment("## Karen: no\n\nCommit abc. She crashed 2 times in a row.\n"),
        _comment("Commit abc"),
    ],
    ids=["stranger", "look-alike", "other commit", "a go", "a crash", "other text"],
)
def test_anything_else_is_not_her_report(comment: dict[str, object]) -> None:
    assert find_karen_report([comment], "abc") is None
