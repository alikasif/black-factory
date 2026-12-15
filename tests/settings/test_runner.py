from pathlib import Path

import pytest

from black_factory.settings.runner import SettingsError, load_runner_settings


def test_reads_the_key_without_quotes(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('# keys\nOPENROUTER_API_KEY="sk-1"\nOTHER=x\n')

    assert load_runner_settings(env_file).openrouter_key == "sk-1"


@pytest.mark.parametrize("content", ["", "OPENROUTER_API_KEY=\n"])
def test_names_a_missing_key(tmp_path: Path, content: str) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(content)

    with pytest.raises(SettingsError, match="OPENROUTER_API_KEY"):
        load_runner_settings(env_file)


def test_the_key_is_not_shown_when_printed(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OPENROUTER_API_KEY=sk-1\n")

    assert "sk-1" not in repr(load_runner_settings(env_file))
