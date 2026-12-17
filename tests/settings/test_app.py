import tomllib
from pathlib import Path

import pytest

from black_factory.settings.app import AppSettings, DeploySettings, load_app_settings
from black_factory.settings.runner import SettingsError

REPO = Path(__file__).parents[2]
BASIC = "max_turns = 5\nrisky_paths = []\n"


def test_reads_the_settings(tmp_path: Path) -> None:
    (tmp_path / "factory.toml").write_text('max_turns = 5\nrisky_paths = ["a/**"]\n')

    assert load_app_settings(tmp_path) == AppSettings(5, ("a/**",))


def test_an_app_may_say_where_it_is_deployed(tmp_path: Path) -> None:
    (tmp_path / "factory.toml").write_text(f'{BASIC}[deploy]\ntarget = "x"\n')

    assert load_app_settings(tmp_path).deploy == DeploySettings("x")


@pytest.mark.parametrize(
    "content",
    [
        "max_turns = 5\n",
        f"{BASIC}risky_path = ['a']\n",
        f"{BASIC}[deploy]\n",
        f"{BASIC}[deploy]\ntarget = 'x'\nregion = 'y'\n",
    ],
    ids=["missing", "misspelled extra", "no target", "unknown deploy setting"],
)
def test_a_wrong_file_is_refused(tmp_path: Path, content: str) -> None:
    (tmp_path / "factory.toml").write_text(content)

    with pytest.raises(SettingsError, match="factory.toml"):
        load_app_settings(tmp_path)


def test_every_app_has_valid_settings() -> None:
    for app in (REPO / "apps").iterdir():
        load_app_settings(app)


def test_every_deployed_app_has_the_name_of_its_folder() -> None:
    """The image recipe looks for the program under that name."""
    for app in (REPO / "apps").iterdir():
        if load_app_settings(app).deploy:
            cargo = tomllib.loads((app / "Cargo.toml").read_text(encoding="utf-8"))
            assert cargo["package"]["name"] == app.name
