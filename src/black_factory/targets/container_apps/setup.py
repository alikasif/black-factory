"""Everything that has to exist at Azure for one app, made with the owner's login."""

import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

from black_factory.targets.container_apps.az import (
    AzError,
    az,
    az_json,
    json_file,
    send,
)

TARGET = "container-apps"  # the name in an app's factory.toml
GROUP = "black-factory"
ENVIRONMENT = "black-factory"
PORT = 8080  # every version listens here; the image runs as a user, so not below 1024
SAMPLE_IMAGE = "mcr.microsoft.com/dotnet/samples:aspnetapp"  # listens on 8080
AZURE_CLI = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"  # Azure CLI's fixed client id
_GRAPH = "https://graph.microsoft.com/v1.0"
_ARM = "https://management.azure.com"
_AUTH_API = "2024-03-01"
_BUDGET_API = "2023-11-01"
BUDGET = 400  # a month, in the billing currency: INR for this subscription
ROLE = "black-factory-deployer"
# Add versions, move traffic and labels, switch versions off. Nothing on the
# sign-in (authConfigs), so no job can make an app public.
_ROLE_ACTIONS = (
    "Microsoft.App/containerApps/read",
    "Microsoft.App/containerApps/write",
    "Microsoft.App/containerApps/revisions/read",
    "Microsoft.App/containerApps/revisions/activate/action",
    "Microsoft.App/containerApps/revisions/deactivate/action",
)
_GITHUB = "https://token.actions.githubusercontent.com"
_TOKEN_EXCHANGE = "api://AzureADTokenExchange"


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


@dataclass(frozen=True)
class Identity:
    """A login without a key, for jobs in one GitHub ``environment`` only."""

    name: str
    environment: str


DEPLOYER = Identity("black-factory-deployer", "prod")
TESTER = Identity("black-factory-tester", "prod-test")
IDENTITIES = (DEPLOYER, TESTER)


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


def identity_id(account: Account, identity: Identity, kind: str) -> str:
    """``kind`` is ``clientId`` (to log in as it) or ``principalId`` (to admit it)."""
    return az(
        *("identity", "show", "--name", identity.name, "--resource-group", GROUP),
        *("--subscription", account.subscription, "--query", kind, "--output", "tsv"),
    ).strip()


def list_steps(
    account: Account, region: str, app: str, subjects: Mapping[str, str]
) -> list[Step]:
    """What setup makes sure of for ``app``, in order.

    ``subjects``: what GitHub's signed statement names, by environment.
    """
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
        *[
            step
            for identity in IDENTITIES
            for step in _login_steps(identity, region, group, subjects)
        ],
        Step(
            f"role {ROLE}: versions and traffic only, nothing on the sign-in",
            partial(_role_exists, account),
            partial(_create_role, account),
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
            f"{DEPLOYER.name} may release {name}, nothing else",
            partial(_deployer_assigned, account, app),
            partial(_assign_deployer, account, app),
        ),
        Step(
            f"sign-in on {name}: 401 without a login; admits the owner and both logins",
            None,
            partial(_require_login, account, app),
        ),
        Step(
            f"budget alert: email to the subscription's owners at {BUDGET} a month",
            partial(_found, "rest", "--method", "GET", "--url", _budget(account)),
            partial(_create_budget, account),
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
        f"{_ARM}/subscriptions/{account.subscription}/resourceGroups/{GROUP}"
        f"/providers/Microsoft.App/containerApps/{copy_name(app)}"
        f"/authConfigs/current?api-version={_AUTH_API}"
    )
    send("PUT", url, config)


def _login_steps(
    identity: Identity,
    region: str,
    group: tuple[str, ...],
    subjects: Mapping[str, str],
) -> list[Step]:
    trust = (
        *("--name", f"github-{identity.environment}"),
        *("--identity-name", identity.name, *group),
    )
    return [
        Step(
            f"login {identity.name}, without a key",
            partial(_found, "identity", "show", "--name", identity.name, *group),
            partial(_create_identity, identity, region, group),
        ),
        Step(
            f"{identity.name} trusts jobs in GitHub environment {identity.environment}",
            partial(_found, "identity", "federated-credential", "show", *trust),
            partial(_trust_github, trust, subjects[identity.environment]),
        ),
    ]


def _create_identity(identity: Identity, region: str, group: tuple[str, ...]) -> None:
    az("identity", "create", "--name", identity.name, *group, "--location", region)


def _trust_github(trust: tuple[str, ...], subject: str) -> None:
    """Jobs whose signed statement names exactly ``subject`` may log in."""
    az(
        *("identity", "federated-credential", "create", *trust),
        *("--issuer", _GITHUB, "--subject", subject, "--audiences", _TOKEN_EXCHANGE),
    )


def _group_id(account: Account) -> str:
    return f"/subscriptions/{account.subscription}/resourceGroups/{GROUP}"


def _role_exists(account: Account) -> bool:
    found = az_json(
        *("role", "definition", "list", "--name", ROLE),
        *("--scope", _group_id(account), "--subscription", account.subscription),
    )
    return bool(found)


def _create_role(account: Account) -> None:
    role = {
        "Name": ROLE,
        "Description": "Adds versions of a black-factory app and moves its traffic",
        "Actions": list(_ROLE_ACTIONS),
        "NotActions": [],
        "AssignableScopes": [_group_id(account)],
    }
    with json_file(role) as file:
        az(
            *("role", "definition", "create", "--role-definition", str(file)),
            *("--subscription", account.subscription),
        )


def _app_id(account: Account, app: str) -> str:
    return (
        f"{_group_id(account)}/providers/Microsoft.App/containerApps/{copy_name(app)}"
    )


def _deployer_assigned(account: Account, app: str) -> bool:
    found = az_json(
        *(
            "role",
            "assignment",
            "list",
            "--role",
            ROLE,
            "--scope",
            _app_id(account, app),
        ),
        *("--assignee", identity_id(account, DEPLOYER, "principalId")),
        *("--subscription", account.subscription),
    )
    return bool(found)


def _assign_deployer(account: Account, app: str) -> None:
    az(
        *("role", "assignment", "create", "--role", ROLE),
        *("--scope", _app_id(account, app)),
        *("--assignee-object-id", identity_id(account, DEPLOYER, "principalId")),
        *("--assignee-principal-type", "ServicePrincipal"),
        *("--subscription", account.subscription),
    )


def _budget(account: Account) -> str:
    return (
        f"{_ARM}/subscriptions/{account.subscription}/providers/Microsoft.Consumption"
        f"/budgets/{GROUP}?api-version={_BUDGET_API}"
    )


def _create_budget(account: Account) -> None:
    month = datetime.now(UTC).strftime("%Y-%m-01T00:00:00Z")
    alerts = {
        f"actual_{share}": {
            "enabled": True,
            "operator": "GreaterThanOrEqualTo",
            "threshold": share,
            "thresholdType": "Actual",
            "contactRoles": ["Owner"],  # no email address needed in code or logs
            "contactEmails": [],
        }
        for share in (80, 100)
    }
    budget = {
        "properties": {
            "category": "Cost",
            "amount": BUDGET,
            "timeGrain": "Monthly",
            "timePeriod": {"startDate": month},
            "notifications": alerts,
        }
    }
    send("PUT", _budget(account), budget)
