from pathlib import Path

import pytest

from black_factory.sandbox.container import build_image

IMAGE_DIR = Path(__file__).parents[2] / "image"


@pytest.fixture(scope="session")
def sandbox_image() -> None:
    build_image(IMAGE_DIR)
