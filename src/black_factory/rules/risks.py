"""What a ticket's PR may do only with the owner's click."""

import json
import re
from pathlib import PurePosixPath

from black_factory.rules.change import Change, ChangedFile
from black_factory.rules.endpoints import broken_endpoints
from black_factory.settings.app import AppSettings

# They run code during the build, add other people's code, or weaken the checks.
_ALWAYS_RISKY = (
    "build.rs",
    "**/Cargo.toml",
    "**/Cargo.lock",
    "**/rust-toolchain*",
    "**/.cargo/**",
    "**/clippy.toml",
    "**/.clippy.toml",
    "**/rustfmt.toml",
    "**/.rustfmt.toml",
    "**/migrations/**",
)
_UNSAFE = re.compile(r"\bunsafe\b")


def find_risks(change: Change, app: str, settings: AppSettings) -> list[str]:
    """Why the owner must look at ``change``; empty if there is no reason to."""
    risks = []
    for file in change.files:
        inside = PurePosixPath(file.path).relative_to(f"apps/{app}")
        risks += [f"{file.path}: {why}" for why in _why_risky(file, inside, settings)]
    return risks


def _why_risky(
    file: ChangedFile, inside: PurePosixPath, settings: AppSettings
) -> list[str]:
    if any(inside.full_match(p) for p in (*_ALWAYS_RISKY, *settings.risky_paths)):
        return ["changes there need the owner"]
    if inside.full_match("tests/**") and file.before is not None:
        return ["changes an existing test"]
    if inside.suffix == ".rs" and _count_unsafe(file.after) > _count_unsafe(
        file.before
    ):
        return ["adds unsafe code"]
    if str(inside) == "openapi.json" and file.before is not None:
        return _broken(file.before, file.after)
    return []


def _count_unsafe(code: str | None) -> int:
    return len(_UNSAFE.findall(code or ""))


def _broken(before: str, after: str | None) -> list[str]:
    try:
        new = json.loads(after or "")
    except json.JSONDecodeError:
        new = None
    if not isinstance(new, dict):
        return ["removed, or not a valid description of the endpoints"]
    return broken_endpoints(json.loads(before), new)
