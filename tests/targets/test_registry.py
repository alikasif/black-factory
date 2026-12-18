import pytest

from black_factory.settings.runner import SettingsError
from black_factory.targets.container_apps.host import ContainerApps
from black_factory.targets.registry import find_target


def test_container_apps_is_found_by_its_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AZURE_SUBSCRIPTION_ID", "sub")
    monkeypatch.setenv("AZURE_TENANT_ID", "tenant")

    assert isinstance(find_target("container-apps"), ContainerApps)


def test_an_unknown_host_is_a_settings_error() -> None:
    with pytest.raises(SettingsError, match="no host called moon"):
        find_target("moon")
