from pathlib import Path

import pytest

from black_factory.sandbox.container import GOOSE_IMAGE, SANDBOX_IMAGE, build_image

IMAGES = Path(__file__).parents[1] / "image"


@pytest.fixture(scope="session")
def sandbox_image() -> None:
    build_image(SANDBOX_IMAGE, IMAGES / "sandbox")


@pytest.fixture(scope="session")
def goose_image() -> None:
    build_image(GOOSE_IMAGE, IMAGES / "goose")


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub's machines have no git user of their own."""
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")
