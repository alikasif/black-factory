from pathlib import Path

import pytest

from black_factory.settings.app import AppSettings, load_app_settings
from black_factory.settings.runner import SettingsError

REPO = Path(__file__).parents[2]


def test_reads_the_settings(tmp_path: Path) -> None:
    (tmp_path / "factory.toml").write_text('max_turns = 5\nrisky_paths = ["a/**"]\n')

    assert load_app_settings(tmp_path) == AppSettings(5, ("a/**",))


@pytest.mark.parametrize(
    "content",
    ["max_turns = 5\n", "max_turns = 5\nrisky_paths = []\nrisky_path = ['a']\n"],
    ids=["missing", "misspelled extra"],
)
def test_a_wrong_file_is_refused(tmp_path: Path, content: str) -> None:
    (tmp_path / "factory.toml").write_text(content)

    with pytest.raises(SettingsError, match="factory.toml"):
        load_app_settings(tmp_path)


def test_every_app_has_valid_settings() -> None:
    for app in (REPO / "apps").iterdir():
        load_app_settings(app)
