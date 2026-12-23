"""One app's settings, from its ``factory.toml``."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from pydantic import ConfigDict, TypeAdapter, ValidationError, with_config

from black_factory.settings.runner import SettingsError


@with_config(ConfigDict(extra="forbid"))
@dataclass(frozen=True)
class DeploySettings:
    """``target`` names the host that runs the app."""

    target: str


@with_config(ConfigDict(extra="forbid"))
@dataclass(frozen=True)
class AppSettings:
    """``risky_paths`` are patterns inside the app; changes there need the owner.

    An app without ``deploy`` is merged but never released.
    """

    max_turns: int
    risky_paths: tuple[str, ...]
    deploy: DeploySettings | None = None
    coverage_floor: float = 0.8  # share of the changed lines the tests must run
    missed_mutants_block: bool = False  # report only until the trials allow it


def load_app_settings(app_dir: Path) -> AppSettings:
    """Read ``factory.toml``; raises SettingsError if anything is wrong with it."""
    file = app_dir / "factory.toml"
    try:
        content = tomllib.loads(file.read_text(encoding="utf-8"))
        return TypeAdapter(AppSettings).validate_python(content)
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        raise SettingsError(f"{file}: {error}") from error
