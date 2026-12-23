from pathlib import Path

import pytest

from black_factory.quality.dependencies import audit
from black_factory.repo.workspace import copy_app_out
from black_factory.sandbox.container import Sandbox

FIXTURES = Path(__file__).parents[1] / "fixtures"

pytestmark = [pytest.mark.docker, pytest.mark.usefixtures("sandbox_image")]


def _app(tmp_path: Path, with_settings: bool) -> Path:
    work = tmp_path / "notes-api"
    copy_app_out(FIXTURES, "notes-api", work)
    if not with_settings:
        (work / "deny.toml").unlink()
    return work


def test_an_app_with_its_audit_settings_passes(tmp_path: Path) -> None:
    with Sandbox(_app(tmp_path, True), network=True) as sandbox:
        result = audit(sandbox)

    assert result.passed, result.text
    assert result.blocking


def test_an_app_without_audit_settings_fails(tmp_path: Path) -> None:
    with Sandbox(_app(tmp_path, False), network=True) as sandbox:
        result = audit(sandbox)

    assert not result.passed
    assert "deny.toml" in result.text
