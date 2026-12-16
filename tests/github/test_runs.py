import pytest

from black_factory.github.runs import Progress, judge_progress


def _run(status: str, conclusion: str = "") -> dict[str, str]:
    return {"status": status, "conclusion": conclusion}


DONE = _run("completed", "success")


@pytest.mark.parametrize(
    ("state", "runs", "expected"),
    [
        ("MERGED", [DONE, DONE], Progress.MERGED),
        ("CLOSED", [DONE], Progress.BLOCKED),
        ("OPEN", [], Progress.WAITING),
        ("OPEN", [DONE, _run("in_progress")], Progress.WAITING),
        ("OPEN", [DONE, _run("waiting")], Progress.WAITING),
        ("OPEN", [DONE, DONE], Progress.WAITING),
        ("OPEN", [DONE, _run("completed", "failure")], Progress.BLOCKED),
        (
            "OPEN",
            [_run("in_progress"), _run("completed", "cancelled")],
            Progress.BLOCKED,
        ),
    ],
)
def test_progress(state: str, runs: list[dict[str, str]], expected: Progress) -> None:
    assert judge_progress(state, runs) == expected
