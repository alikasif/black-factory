"""The runner's own settings, read from ``.env`` on the PC."""

from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


class SettingsError(Exception):
    """A required setting is missing or wrong."""


@dataclass(frozen=True)
class RunnerSettings:
    """The keys and models the runner works with."""

    openrouter_key: str = field(repr=False)
    github_token: str = field(repr=False)
    coder_model: str
    reviewer_model: str


def load_runner_settings(env_file: Path) -> RunnerSettings:
    """Read ``env_file``; raises SettingsError if a required setting is missing."""
    values = dotenv_values(env_file)

    def read(name: str) -> str:
        value = values.get(name)
        if not value:
            raise SettingsError(f"{name} is not set in {env_file}")
        return value

    return RunnerSettings(
        openrouter_key=read("OPENROUTER_API_KEY"),
        github_token=read("GITHUB_FACTORY_TOKEN"),
        coder_model=read("CODER_MODEL"),
        reviewer_model=read("REVIEWER_MODEL"),
    )
