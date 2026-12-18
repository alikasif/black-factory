import json
from pathlib import Path

import pytest

from black_factory.targets.container_apps import az
from black_factory.targets.container_apps.az import AzError, send


def test_a_missing_az_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(az.shutil, "which", lambda _: None)

    with pytest.raises(AzError, match="az is not installed"):
        az.az("account", "show")


def test_a_body_goes_through_a_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """No shell on any machine can change the JSON on its way."""
    seen: dict[str, object] = {}

    def fake_az(*args: str) -> str:
        file = args[args.index("--body") + 1].removeprefix("@")
        seen["body"] = json.loads(Path(file).read_text(encoding="utf-8"))
        seen["args"] = args
        return ""

    monkeypatch.setattr(az, "az", fake_az)
    send("PATCH", "https://graph.example/x", {"a": "b&c"}, prefer="create-if-missing")

    assert seen["body"] == {"a": "b&c"}
    args = seen["args"]
    assert isinstance(args, tuple)
    assert args[:5] == ("rest", "--method", "PATCH", "--url", "https://graph.example/x")
    assert "Prefer=create-if-missing" in args


def test_az_cmd_is_bypassed_for_its_own_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """az.cmd puts every argument inside ( ... ) for cmd.exe, so a ")" in a URL
    ends the block early. Its own Python takes the arguments as they are."""
    (tmp_path / "wbin").mkdir()
    (tmp_path / "python.exe").touch()
    monkeypatch.setattr(az.shutil, "which", lambda _: str(tmp_path / "wbin" / "az.CMD"))

    assert az.command() == [str(tmp_path / "python.exe"), "-IBm", "azure.cli"]


def test_az_elsewhere_is_run_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(az.shutil, "which", lambda _: "/usr/bin/az")

    assert az.command() == ["/usr/bin/az"]
