"""What the key has cost so far, according to OpenRouter."""

import json
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class KeyState:
    """In dollars. ``left`` is None for a key without a limit."""

    spent: float
    left: float | None


def read_key_state(key: str) -> KeyState:
    """Ask OpenRouter about ``key``."""
    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.load(response)["data"]
    return KeyState(spent=data["usage"], left=data["limit_remaining"])


def read_spent(key: str) -> float:
    """Dollars spent with ``key`` so far, by anyone who uses it."""
    return read_key_state(key).spent
