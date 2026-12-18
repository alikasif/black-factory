"""Where an app lives at Azure: the subscription, the names and the ids."""

from dataclasses import dataclass

from black_factory.targets.container_apps.az import AzError, az, az_json

ARM = "https://management.azure.com"  # Azure's own API
TARGET = "container-apps"  # the name in an app's factory.toml
GROUP = "black-factory"
ENVIRONMENT = "black-factory"
PORT = 8080  # every version listens here; the image runs as a user, so not below 1024


@dataclass(frozen=True)
class Account:
    """The subscription and directory ``az`` is signed in to, and the owner's id."""

    name: str
    subscription: str
    tenant: str
    owner: str  # the owner's object id in the directory


def read_account() -> Account:
    """Read who ``az`` is signed in as; every later call names this subscription."""
    shown = az_json("account", "show")
    owner = az("ad", "signed-in-user", "show", "--query", "id", "--output", "tsv")
    return Account(shown["name"], shown["id"], shown["tenantId"], owner.strip())


def copy_name(app: str) -> str:
    """The name of the app's one copy at Azure."""
    return f"{app}-prod"


def audience(account: Account, app: str) -> str:
    """The id that logins for the app's copy are issued for."""
    return f"api://{account.tenant}/{copy_name(app)}"


def group_id(account: Account) -> str:
    return f"/subscriptions/{account.subscription}/resourceGroups/{GROUP}"


def app_id(account: Account, app: str) -> str:
    return f"{group_id(account)}/providers/Microsoft.App/containerApps/{copy_name(app)}"


def found(*show: str) -> bool:
    """Whether the ``az ... show`` command ``show`` finds what it names."""
    try:
        az(*show)
    except AzError:
        return False
    return True
