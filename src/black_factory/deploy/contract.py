"""The contract tester: Schemathesis checks a copy of the new version against openapi.json.

It runs on the GitHub runner, not in the sandbox: it runs none of the app's code,
it only sends requests to the copy.
"""

import os
import subprocess
import tempfile
from pathlib import Path

from black_factory.deploy.app_client import AppClient
from black_factory.quality.report import StationResult

_SCHEMATHESIS = "schemathesis@4.36.5"
_LOGIN = "BF_APP_LOGIN"
# Schemathesis reads the login from the environment, so no command line holds it.
_CONFIG = f'headers = {{ Authorization = "Bearer ${{{_LOGIN}}}" }}\n'
_MAX_TIME_S = 120  # fuzzing runs until then; 2 minutes is about 15,000 requests
_TIMEOUT_S = _MAX_TIME_S + 120  # to install it and to stop
_SHOWN = 6_000  # characters of the report, its end: the failures and the summary


def run_contract(app: AppClient, openapi: str) -> StationResult:
    """Every Schemathesis check on ``app`` against ``openapi``, the file's text.

    The stateful phase is left out. The result blocks.

    Any exit code but 0 fails: 2 means Schemathesis tested nothing.
    """
    with tempfile.TemporaryDirectory() as folder:
        config = Path(folder) / "schemathesis.toml"
        config.write_text(_CONFIG, encoding="utf-8")
        schema = Path(folder) / "openapi.json"
        schema.write_text(openapi, encoding="utf-8")
        args = [
            "uvx",
            _SCHEMATHESIS,
            "--no-color",
            "--config-file",
            str(config),
            "run",
            str(schema),
            "--url",
            app.url,
            "--checks",
            "all",
            "--phases",
            "examples,coverage,fuzzing",
            "--max-examples",
            "30",
            "--max-time",
            str(_MAX_TIME_S),
        ]
        try:
            done = subprocess.run(
                args,
                check=False,  # its exit code is the verdict
                env={**os.environ, _LOGIN: app.login},
                cwd=folder,  # its own files stay out of the repo
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            return StationResult(
                "contract",
                False,
                True,
                f"Schemathesis did not finish in {_TIMEOUT_S} s",
            )
    output = (done.stdout + done.stderr).strip()
    return StationResult("contract", done.returncode == 0, True, output[-_SHOWN:])
