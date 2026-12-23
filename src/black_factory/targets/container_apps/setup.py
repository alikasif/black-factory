"""Everything that has to exist at Azure for one app, made with the owner's login."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

from black_factory.targets.container_apps.access import (
    DEPLOYER,
    IDENTITIES,
    ROLE,
    Identity,
    assign_deployer,
    create_identity,
    deployer_assigned,
    register_app,
    require_login,
    role_current,
    trust_github,
    write_role,
)
from black_factory.targets.container_apps.account import (
    ARM,
    ENVIRONMENT,
    GROUP,
    PORT,
    Account,
    copy_name,
    found,
)
from black_factory.targets.container_apps.az import az, az_json, send

SAMPLE_IMAGE = "mcr.microsoft.com/dotnet/samples:aspnetapp"  # listens on 8080
BUDGET = 400  # a month, in the billing currency: INR for this subscription
_BUDGET_API = "2023-11-01"


@dataclass(frozen=True)
class Step:
    """One thing setup makes sure of. ``exists`` None: it is set again every run,
    to the same values, so a second run still changes nothing."""

    what: str
    exists: Callable[[], bool] | None
    create: Callable[[], None]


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
                found, "containerapp", "env", "show", "--name", ENVIRONMENT, *group
            ),
            partial(_create_environment, region, group),
        ),
        *[
            step
            for identity in IDENTITIES
            for step in _login_steps(identity, region, group, subjects)
        ],
        Step(
            f"role {ROLE}: versions, traffic and request counts; not the sign-in",
            partial(role_current, account),
            partial(write_role, account),
        ),
        Step(
            f"app registration {name}, for logins to the app",
            None,
            partial(register_app, account, app),
        ),
        Step(
            f"{name} with Microsoft's sample app, at most 1 container",
            partial(found, "containerapp", "show", "--name", name, *group),
            partial(_create_copy, name, group),
        ),
        Step(
            f"new versions of {name} get no traffic until told",
            partial(_traffic_pinned, name, group),
            partial(_pin_traffic, name, group),
        ),
        Step(
            f"{DEPLOYER.name} may release {name}, nothing else",
            partial(deployer_assigned, account, app),
            partial(assign_deployer, account, app),
        ),
        Step(
            f"sign-in on {name}: 401 without a login; admits the owner and both logins",
            None,
            partial(require_login, account, app),
        ),
        Step(
            f"budget alert: email to the subscription's owners at {BUDGET} a month",
            partial(found, "rest", "--method", "GET", "--url", _budget(account)),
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
            partial(found, "identity", "show", "--name", identity.name, *group),
            partial(create_identity, identity, region, group),
        ),
        Step(
            f"{identity.name} trusts jobs in GitHub environment {identity.environment}",
            partial(found, "identity", "federated-credential", "show", *trust),
            partial(trust_github, trust, subjects[identity.environment]),
        ),
    ]


def _budget(account: Account) -> str:
    return (
        f"{ARM}/subscriptions/{account.subscription}/providers/Microsoft.Consumption"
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
