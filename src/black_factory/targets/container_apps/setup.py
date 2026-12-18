"""Everything that has to exist at Azure for one app, made with the owner's login."""

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial

from black_factory.targets.container_apps.az import AzError, az, az_json, send

TARGET = "container-apps"  # the name in an app's factory.toml
GROUP = "black-factory"
ENVIRONMENT = "black-factory"
PORT = 8080  # every version listens here; the image runs as a user, so not below 1024
SAMPLE_IMAGE = "mcr.microsoft.com/dotnet/samples:aspnetapp"  # listens on 8080
AZURE_CLI = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"  # Azure CLI's fixed client id
_GRAPH = "https://graph.microsoft.com/v1.0"
_ARM = "https://management.azure.com"
_AUTH_API = "2024-03-01"


@dataclass(frozen=True)
class Account:
    """The subscription and directory ``az`` is signed in to, and the owner's id."""

    name: str
    subscription: str
    tenant: str
    owner: str  # the owner's object id in the directory


@dataclass(frozen=True)
class Step:
    """One thing setup makes sure of. ``exists`` None: it is set again every run,
    to the same values, so a second run still changes nothing."""

    what: str
    exists: Callable[[], bool] | None
    create: Callable[[], None]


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


def list_steps(account: Account, region: str, app: str) -> list[Step]:
    """What setup makes sure of for ``app``, in order."""
    name = copy_name(app)
    where = ("--subscription", account.subscription)
    group = ("--resource-group", GROUP, *where)
    return [
        Step(
            "Container Apps registered in the subscription",
            partial(_registered, where),
            partial(_register_provider, where),
        ),
        Step(
            f"resource group {GROUP} in {region}",
            partial(_group_exists, where),
            partial(_create_group, region, where),
        ),
        Step(
            f"environment {ENVIRONMENT}, storing no logs",
            partial(
                _found, "containerapp", "env", "show", "--name", ENVIRONMENT, *group
            ),
            partial(_create_environment, region, group),
        ),
        Step(
            f"app registration {name}, for logins to the app",
            None,
            partial(_register, account, app),
        ),
        Step(
            f"{name} with Microsoft's sample app, at most 1 container",
            partial(_found, "containerapp", "show", "--name", name, *group),
            partial(_create_copy, name, group),
        ),
        Step(
            f"new versions of {name} get no traffic until told",
            partial(_traffic_pinned, name, group),
            partial(_pin_traffic, name, group),
        ),
        Step(
            f"sign-in on {name}: 401 without a login, only the owner admitted",
            None,
            partial(_require_login, account, app),
        ),
    ]


def create_all(steps: Iterable[Step]) -> None:
    """Make sure of each step in turn; one that exists is left alone."""
    for step in steps:
        if step.exists is not None and step.exists():
            print(f"exists: {step.what}")
            continue
        step.create()
        print(f"done: {step.what}")


def _found(*show: str) -> bool:
    try:
        az(*show)
    except AzError:
        return False
    return True


def _registered(where: tuple[str, ...]) -> bool:
    state = az(
        "provider",
        "show",
        "--namespace",
        "Microsoft.App",
        "--query",
        "registrationState",
        "--output",
        "tsv",
        *where,
    )
    return state.strip() == "Registered"


def _group_exists(where: tuple[str, ...]) -> bool:
    return az("group", "exists", "--name", GROUP, *where).strip() == "true"


def _register_provider(where: tuple[str, ...]) -> None:
    az("provider", "register", "--namespace", "Microsoft.App", "--wait", *where)


def _create_group(region: str, where: tuple[str, ...]) -> None:
    az("group", "create", "--name", GROUP, "--location", region, *where)


def _create_environment(region: str, group: tuple[str, ...]) -> None:
    az(
        *("containerapp", "env", "create", "--name", ENVIRONMENT, *group),
        *("--location", region, "--logs-destination", "none"),
    )


def _create_copy(name: str, group: tuple[str, ...]) -> None:
    az(
        *("containerapp", "create", "--name", name, *group),
        *("--environment", ENVIRONMENT, "--image", SAMPLE_IMAGE),
        *("--ingress", "external", "--target-port", str(PORT)),
        *("--revisions-mode", "multiple", "--min-replicas", "0", "--max-replicas", "1"),
    )


def _traffic_pinned(name: str, group: tuple[str, ...]) -> bool:
    ingress = az_json("containerapp", "ingress", "show", "--name", name, *group)
    return not any(rule.get("latestRevision") for rule in ingress["traffic"])


def _pin_traffic(name: str, group: tuple[str, ...]) -> None:
    """Gives all traffic to today's version by its name, so a new one gets none."""
    shown = az_json("containerapp", "show", "--name", name, *group)
    version = shown["properties"]["latestRevisionName"]
    az(
        "containerapp",
        "ingress",
        "traffic",
        "set",
        "--name",
        name,
        *group,
        "--revision-weight",
        f"{version}=100",
    )


def _register(account: Account, app: str) -> None:
    """The app registration, with a scope the Azure CLI may ask logins for."""
    name = copy_name(app)
    uri = audience(account, app)
    scope_id = str(uuid.uuid5(uuid.NAMESPACE_URL, uri))
    scope = {
        "id": scope_id,
        "value": "user_impersonation",
        "type": "User",
        "isEnabled": True,
        "adminConsentDisplayName": f"Call {name}",
        "adminConsentDescription": f"Call {name} as the signed-in user",
        "userConsentDisplayName": f"Call {name}",
        "userConsentDescription": f"Call {name} as you",
    }
    api = {"requestedAccessTokenVersion": 2, "oauth2PermissionScopes": [scope]}
    url = f"{_GRAPH}/applications(uniqueName='{name}')"
    send(
        "PATCH",
        url,
        {
            "displayName": name,
            "signInAudience": "AzureADMyOrg",
            "identifierUris": [uri],
            "api": api,
        },
        prefer="create-if-missing",
    )
    # A scope can only be pre-authorized once it exists, so this comes second.
    send(
        "PATCH",
        url,
        {
            "api": {
                **api,
                "preAuthorizedApplications": [
                    {"appId": AZURE_CLI, "delegatedPermissionIds": [scope_id]}
                ],
            }
        },
    )
    if not _found("ad", "sp", "show", "--id", uri):
        az("ad", "sp", "create", "--id", uri)


def _require_login(account: Account, app: str) -> None:
    """Azure's sign-in: 401 before the app sees a request without a valid login."""
    uri = audience(account, app)
    app_id = az(
        "ad", "app", "show", "--id", uri, "--query", "appId", "--output", "tsv"
    ).strip()
    entra = {
        "enabled": True,
        "registration": {
            "clientId": app_id,
            "openIdIssuer": f"https://login.microsoftonline.com/{account.tenant}/v2.0",
        },
        "validation": {
            "allowedAudiences": [app_id, uri],
            "defaultAuthorizationPolicy": {
                "allowedPrincipals": {"identities": [account.owner]}
            },
        },
    }
    config = {
        "properties": {
            "platform": {"enabled": True},
            "globalValidation": {"unauthenticatedClientAction": "Return401"},
            "identityProviders": {"azureActiveDirectory": entra},
        }
    }
    url = (
        f"{_ARM}/subscriptions/{account.subscription}/resourceGroups/{GROUP}"
        f"/providers/Microsoft.App/containerApps/{copy_name(app)}"
        f"/authConfigs/current?api-version={_AUTH_API}"
    )
    send("PUT", url, config)
