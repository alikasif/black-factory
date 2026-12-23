"""Who may reach an app: its sign-in, and the logins the release jobs use."""

import uuid
from dataclasses import dataclass
from typing import Any

from black_factory.targets.container_apps.account import (
    ARM,
    GROUP,
    Account,
    app_id,
    audience,
    copy_name,
    found,
    group_id,
)
from black_factory.targets.container_apps.az import az, az_json, json_file, send

AZURE_CLI = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"  # Azure CLI's fixed client id
ROLE = "black-factory-deployer"
# Add versions, move traffic, switch versions off, and read the request counts
# for the watch window. Nothing on the sign-in (authConfigs), so no job can make
# an app public.
ROLE_ACTIONS = (
    "Microsoft.App/containerApps/read",
    "Microsoft.App/containerApps/write",
    "Microsoft.App/containerApps/revisions/read",
    "Microsoft.App/containerApps/revisions/activate/action",
    "Microsoft.App/containerApps/revisions/deactivate/action",
    "Microsoft.Insights/metrics/read",
)
_GITHUB = "https://token.actions.githubusercontent.com"
_TOKEN_EXCHANGE = "api://AzureADTokenExchange"
_GRAPH = "https://graph.microsoft.com/v1.0"
_AUTH_API = "2024-03-01"


@dataclass(frozen=True)
class Identity:
    """A login without a key, for jobs in one GitHub ``environment`` only."""

    name: str
    environment: str


DEPLOYER = Identity("black-factory-deployer", "prod")
TESTER = Identity("black-factory-tester", "prod-test")
IDENTITIES = (DEPLOYER, TESTER)


def identity_id(account: Account, identity: Identity, kind: str) -> str:
    """``kind`` is ``clientId`` (to log in as it) or ``principalId`` (to admit it)."""
    return az(
        *("identity", "show", "--name", identity.name, "--resource-group", GROUP),
        *("--subscription", account.subscription, "--query", kind, "--output", "tsv"),
    ).strip()


def register_app(account: Account, app: str) -> None:
    """The app registration, with a scope the Azure CLI may ask logins for."""
    name = copy_name(app)
    uri = audience(account.tenant, app)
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
    if not found("ad", "sp", "show", "--id", uri):
        az("ad", "sp", "create", "--id", uri)


def require_login(account: Account, app: str) -> None:
    """Azure's sign-in: 401 before the app sees a request without a valid login."""
    uri = audience(account.tenant, app)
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
                "allowedPrincipals": {
                    "identities": [
                        account.owner,
                        *(identity_id(account, i, "principalId") for i in IDENTITIES),
                    ]
                }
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
        f"{ARM}/subscriptions/{account.subscription}/resourceGroups/{GROUP}"
        f"/providers/Microsoft.App/containerApps/{copy_name(app)}"
        f"/authConfigs/current?api-version={_AUTH_API}"
    )
    send("PUT", url, config)


def create_identity(identity: Identity, region: str, group: tuple[str, ...]) -> None:
    az("identity", "create", "--name", identity.name, *group, "--location", region)


def trust_github(trust: tuple[str, ...], subject: str) -> None:
    """Jobs whose signed statement names exactly ``subject`` may log in."""
    az(
        *("identity", "federated-credential", "create", *trust),
        *("--issuer", _GITHUB, "--subject", subject, "--audiences", _TOKEN_EXCHANGE),
    )


def role_current(account: Account) -> bool:
    """Whether the role exists with exactly today's actions."""
    found = _find_role(account)
    if not found:
        return False
    (permissions,) = found[0]["permissions"]
    return sorted(permissions["actions"]) == sorted(ROLE_ACTIONS)


def write_role(account: Account) -> None:
    """Create the role, or bring an older one up to today's actions."""
    role = {
        "Name": ROLE,
        "Description": "Adds versions of a black-factory app and moves its traffic",
        "Actions": list(ROLE_ACTIONS),
        "NotActions": [],
        "AssignableScopes": [group_id(account)],
    }
    verb = "update" if _find_role(account) else "create"
    with json_file(role) as file:
        az(
            *("role", "definition", verb, "--role-definition", str(file)),
            *("--subscription", account.subscription),
        )


def _find_role(account: Account) -> list[dict[str, Any]]:
    return az_json(
        *("role", "definition", "list", "--name", ROLE),
        *("--scope", group_id(account), "--subscription", account.subscription),
    )


def deployer_assigned(account: Account, app: str) -> bool:
    found = az_json(
        *(
            "role",
            "assignment",
            "list",
            "--role",
            ROLE,
            "--scope",
            app_id(account, app),
        ),
        *("--assignee", identity_id(account, DEPLOYER, "principalId")),
        *("--subscription", account.subscription),
    )
    return bool(found)


def assign_deployer(account: Account, app: str) -> None:
    az(
        *("role", "assignment", "create", "--role", ROLE),
        *("--scope", app_id(account, app)),
        *("--assignee-object-id", identity_id(account, DEPLOYER, "principalId")),
        *("--assignee-principal-type", "ServicePrincipal"),
        *("--subscription", account.subscription),
    )
