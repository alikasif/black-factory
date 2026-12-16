from pathlib import Path

import pytest

from black_factory.settings.runner import (
    RunnerSettings,
    SettingsError,
    load_runner_settings,
)

COMPLETE = {
    "OPENROUTER_API_KEY": "sk-1",
    "GITHUB_FACTORY_TOKEN": "gh-1",
    "CODER_MODEL": "a/coder",
    "REVIEWER_MODEL": "b/reviewer",
}


def _write(folder: Path, values: dict[str, str]) -> Path:
    env_file = folder / ".env"
    env_file.write_text("".join(f'{name}="{text}"\n' for name, text in values.items()))
    return env_file


def test_reads_the_settings_without_quotes(tmp_path: Path) -> None:
    settings = load_runner_settings(_write(tmp_path, COMPLETE | {"OTHER": "x"}))

    assert settings == RunnerSettings("sk-1", "gh-1", "a/coder", "b/reviewer")


@pytest.mark.parametrize("name", COMPLETE)
def test_names_a_missing_or_empty_setting(tmp_path: Path, name: str) -> None:
    without = {key: text for key, text in COMPLETE.items() if key != name}

    for values in (without, COMPLETE | {name: ""}):
        with pytest.raises(SettingsError, match=name):
            load_runner_settings(_write(tmp_path, values))


def test_secrets_are_not_shown_when_printed(tmp_path: Path) -> None:
    shown = repr(load_runner_settings(_write(tmp_path, COMPLETE)))

    assert "sk-1" not in shown
    assert "gh-1" not in shown
