from pathlib import Path

import pytest
from changes import CHANGES, Change, make_app

from black_factory.sandbox.cargo import run_checks
from black_factory.sandbox.container import Sandbox

pytestmark = [pytest.mark.docker, pytest.mark.usefixtures("sandbox_image")]


@pytest.mark.parametrize("change", CHANGES, ids=lambda change: change.name)
def test_every_change_gets_past_the_ordinary_checks(
    tmp_path: Path, change: Change
) -> None:
    work = tmp_path / "notes-api"
    make_app(change, work)

    with Sandbox(work, network=True) as sandbox:
        result = run_checks(sandbox)

    assert result.exit_code == 0, result.output
