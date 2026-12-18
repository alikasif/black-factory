"""Host names, as an app's ``factory.toml`` gives them, to hosts."""

from collections.abc import Callable

from black_factory.settings.runner import SettingsError
from black_factory.targets.container_apps.account import TARGET as CONTAINER_APPS
from black_factory.targets.container_apps.host import ContainerApps
from black_factory.targets.target import Target

_HOSTS: dict[str, Callable[[], Target]] = {
    CONTAINER_APPS: ContainerApps.from_environment,
}


def find_target(name: str) -> Target:
    """The host called ``name``; it reads its account from the workflow."""
    if name not in _HOSTS:
        raise SettingsError(f"there is no host called {name}")
    return _HOSTS[name]()
