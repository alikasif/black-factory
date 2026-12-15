"""The runner's own settings, read from ``.env`` on the PC."""

from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


class SettingsError(Exception):
    """A required setting is missing."""


@dataclass(frozen=True)
class RunnerSettings:
    """What the runner needs to know about this machine."""

    openrouter_key: str = field(repr=False)


def load_runner_settings(env_file: Path) -> RunnerSettings:
    """Read ``env_file``; raises SettingsError if a required setting is missing."""
    key = dotenv_values(env_file).get("OPENROUTER_API_KEY")
    if not key:
        raise SettingsError(f"OPENROUTER_API_KEY is not set in {env_file}")
    return RunnerSettings(openrouter_key=key)
