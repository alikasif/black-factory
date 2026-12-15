"""The only place that starts ``gh``. It finds its token in ``GH_TOKEN``."""

import subprocess


class GhError(Exception):
    """GitHub refused a request or could not be reached."""


def gh(*args: str) -> str:
    """Run one ``gh`` command and return what it printed."""
    done = subprocess.run(
        ["gh", *args], check=False, capture_output=True, text=True, encoding="utf-8"
    )
    if done.returncode != 0:
        raise GhError(f"gh {args[0]} failed: {done.stderr.strip()}")
    return done.stdout
