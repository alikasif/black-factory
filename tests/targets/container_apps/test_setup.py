"""What the setup command does at Azure, seen through a fake ``az``."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from black_factory.targets.container_apps import access, account, setup
from black_factory.targets.container_apps.access import AZURE_CLI
from black_factory.targets.container_apps.account import Account
from black_factory.targets.container_apps.az import AzError
from black_factory.targets.container_apps.setup import create_all, list_steps

ACCOUNT = Account(
    name="test subscription",
    subscription="00000000-0000-0000-0000-00000000000a",
    tenant="00000000-0000-0000-0000-00000000000b",
    owner="00000000-0000-0000-0000-00000000000c",
)
APP_ID = "00000000-0000-0000-0000-00000000000d"
URI = f"api://{ACCOUNT.tenant}/web-prod"
SUBJECTS = {"prod": "repo:o@1/r@2:environment:prod", "prod-test": "repo:o@1/r@2:..."}
METRICS_READ = "Microsoft.Insights/metrics/read"
GROUP_ID = f"/subscriptions/{ACCOUNT.subscription}/resourceGroups/black-factory"


@dataclass
class FakeAzure:
    """Answers ``az`` like Azure would; ``exists`` says whether things are there."""

    exists: bool
    calls: list[tuple[str, ...]] = field(default_factory=list)
    sent: list[tuple[str, str, dict[str, object]]] = field(default_factory=list)
    role: dict[str, object] = field(default_factory=dict)
    role_actions: tuple[str, ...] = access.ROLE_ACTIONS  # the role's, once it exists

    def az(self, *args: str) -> str:
        self.calls.append(args)
        if args[:2] == ("identity", "show") and "--query" in args:
            return f"{args[args.index('--query') + 1]}-of-{_value(args, '--name')}\n"
        if args[:3] in (
            ("role", "definition", "create"),
            ("role", "definition", "update"),
        ):
            file = _value(args, "--role-definition")
            self.role = json.loads(Path(file).read_text(encoding="utf-8"))
        if args[:3] == ("rest", "--method", "GET") and not self.exists:
            raise AzError("not found")
        if args[:2] == ("group", "exists"):
            return "true\n" if self.exists else "false\n"
        if args[:2] == ("provider", "show"):
            return "Registered\n" if self.exists else "NotRegistered\n"
        if args[:3] == ("ad", "app", "show"):
            return f"{APP_ID}\n"
        if "show" in args[:3] and not self.exists:
            raise AzError("not found")
        return ""

    def az_json(self, *args: str) -> object:
        self.calls.append(args)
        if args[:3] == ("containerapp", "ingress", "show"):
            return {"traffic": [{"latestRevision": not self.exists, "weight": 100}]}
        if args[:2] == ("containerapp", "show"):
            return {"properties": {"latestRevisionName": "web-prod--first"}}
        if args[:3] == ("role", "definition", "list"):
            permissions = [{"actions": list(self.role_actions), "notActions": []}]
            return [{"id": "x", "permissions": permissions}] if self.exists else []
        if args[:3] == ("role", "assignment", "list"):
            return [{"id": "x"}] if self.exists else []
        raise AssertionError(f"unexpected az call {args}")

    def send(self, method: str, url: str, body: dict[str, object], **_: str) -> None:
        self.sent.append((method, url, json.loads(json.dumps(body))))

    def created(self) -> list[tuple[str, ...]]:
        return [
            call
            for call in self.calls
            if "create" in call[:3] or call[:2] == ("provider", "register")
        ]


@pytest.fixture
def azure(monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakeAzure]:
    def _make(
        exists: bool, role_actions: tuple[str, ...] = access.ROLE_ACTIONS
    ) -> FakeAzure:
        fake = FakeAzure(exists, role_actions=role_actions)
        for module in (account, access, setup):
            for name in ("az", "az_json", "send"):
                if hasattr(module, name):
                    monkeypatch.setattr(module, name, getattr(fake, name))
        create_all(list_steps(ACCOUNT, "eastus", "web", SUBJECTS))
        return fake

    return _make


def test_everything_is_created_when_nothing_exists(
    azure: Callable[[bool], FakeAzure],
) -> None:
    fake = azure(False)

    assert [call[:2] for call in fake.created()] == [
        ("provider", "register"),
        ("group", "create"),
        ("containerapp", "env"),
        ("identity", "create"),
        ("identity", "federated-credential"),
        ("identity", "create"),
        ("identity", "federated-credential"),
        ("role", "definition"),
        ("ad", "sp"),
        ("containerapp", "create"),
        ("role", "assignment"),
    ]
    assert any(m == "PUT" and "/budgets/" in url for m, url, _ in fake.sent)


def test_a_second_run_creates_nothing(azure: Callable[[bool], FakeAzure]) -> None:
    fake = azure(True)

    assert fake.created() == []
    assert not any("budgets" in url for _, url, _ in fake.sent)
    assert not any(
        call[:3] == ("containerapp", "ingress", "traffic") for call in fake.calls
    )


def test_the_environment_stores_no_logs(azure: Callable[[bool], FakeAzure]) -> None:
    create = _call(azure(False), "containerapp", "env", "create")

    assert _value(create, "--logs-destination") == "none"


def test_the_app_starts_with_the_sample_on_port_8080_and_one_container(
    azure: Callable[[bool], FakeAzure],
) -> None:
    create = _call(azure(False), "containerapp", "create")

    assert _value(create, "--name") == "web-prod"
    assert _value(create, "--target-port") == "8080"
    assert _value(create, "--revisions-mode") == "multiple"
    assert _value(create, "--max-replicas") == "1"
    assert _value(create, "--min-replicas") == "0"


def test_new_versions_get_no_traffic_until_told(
    azure: Callable[[bool], FakeAzure],
) -> None:
    traffic = _call(azure(False), "containerapp", "ingress", "traffic", "set")

    assert _value(traffic, "--revision-weight") == "web-prod--first=100"


def test_every_azure_resource_call_names_the_subscription(
    azure: Callable[[bool], FakeAzure],
) -> None:
    fake = azure(False)

    for call in fake.calls:
        if call[0] == "rest":  # its URL names the subscription
            assert f"/subscriptions/{ACCOUNT.subscription}/" in _value(call, "--url")
        elif call[0] != "ad":
            assert _value(call, "--subscription") == ACCOUNT.subscription, call


def test_the_registration_lets_the_azure_cli_ask_for_logins(
    azure: Callable[[bool], FakeAzure],
) -> None:
    fake = azure(True)

    registration = [
        body for _, url, body in fake.sent if "uniqueName='web-prod'" in url
    ]
    api = registration[-1]["api"]
    assert isinstance(api, dict)
    scope = api["oauth2PermissionScopes"][0]
    assert api["preAuthorizedApplications"] == [
        {"appId": AZURE_CLI, "delegatedPermissionIds": [scope["id"]]}
    ]
    assert api["requestedAccessTokenVersion"] == 2
    assert all(body.get("identifierUris", [URI]) == [URI] for body in registration)


def test_the_app_answers_401_and_admits_only_the_owner_and_the_two_logins(
    azure: Callable[[bool], FakeAzure],
) -> None:
    fake = azure(True)

    method, url, body = next(sent for sent in fake.sent if "authConfigs" in sent[1])
    assert method == "PUT"
    assert f"/subscriptions/{ACCOUNT.subscription}/" in url
    assert url.split("?")[0].endswith("/containerApps/web-prod/authConfigs/current")
    properties = body["properties"]
    assert isinstance(properties, dict)
    assert properties["globalValidation"] == {
        "unauthenticatedClientAction": "Return401"
    }
    entra = properties["identityProviders"]["azureActiveDirectory"]
    assert entra["registration"] == {
        "clientId": APP_ID,
        "openIdIssuer": f"https://login.microsoftonline.com/{ACCOUNT.tenant}/v2.0",
    }
    assert entra["validation"] == {
        "allowedAudiences": [APP_ID, URI],
        "defaultAuthorizationPolicy": {
            "allowedPrincipals": {
                "identities": [
                    ACCOUNT.owner,
                    "principalId-of-black-factory-deployer",
                    "principalId-of-black-factory-tester",
                ]
            }
        },
    }
    assert "clientSecretSettingName" not in json.dumps(body)


def test_each_login_trusts_only_jobs_in_its_own_github_environment(
    azure: Callable[[bool], FakeAzure],
) -> None:
    fake = azure(False)

    trusts = [
        call
        for call in fake.calls
        if call[:3] == ("identity", "federated-credential", "create")
    ]
    assert [(_value(c, "--identity-name"), _value(c, "--subject")) for c in trusts] == [
        ("black-factory-deployer", SUBJECTS["prod"]),
        ("black-factory-tester", SUBJECTS["prod-test"]),
    ]
    for call in trusts:
        assert _value(call, "--issuer") == "https://token.actions.githubusercontent.com"
        assert _value(call, "--audiences") == "api://AzureADTokenExchange"


def test_the_deployer_role_cannot_touch_the_sign_in(
    azure: Callable[[bool], FakeAzure],
) -> None:
    role = azure(False).role

    actions = role["Actions"]
    assert isinstance(actions, list)
    app_actions = [action for action in actions if action != METRICS_READ]
    assert all(
        action.startswith("Microsoft.App/containerApps/") for action in app_actions
    )
    assert not any("authConfigs" in action or "*" in action for action in actions)
    assert role["AssignableScopes"] == [GROUP_ID]


def test_the_deployer_role_may_read_request_counts_for_the_watch_window(
    azure: Callable[..., FakeAzure],
) -> None:
    actions = azure(False).role["Actions"]

    assert isinstance(actions, list)
    assert METRICS_READ in actions


def test_an_older_deployer_role_is_brought_up_to_date(
    azure: Callable[..., FakeAzure],
) -> None:
    older = tuple(action for action in access.ROLE_ACTIONS if action != METRICS_READ)

    fake = azure(True, older)

    assert any(call[:3] == ("role", "definition", "update") for call in fake.calls)
    assert fake.role["Name"] == "black-factory-deployer"
    assert fake.role["Actions"] == list(access.ROLE_ACTIONS)
    assert fake.created() == []


def test_the_deployer_may_release_this_app_only(
    azure: Callable[[bool], FakeAzure],
) -> None:
    assignment = _call(azure(False), "role", "assignment", "create")

    assert _value(assignment, "--role") == "black-factory-deployer"
    assert _value(assignment, "--assignee-object-id") == (
        "principalId-of-black-factory-deployer"
    )
    assert _value(assignment, "--scope") == (
        f"{GROUP_ID}/providers/Microsoft.App/containerApps/web-prod"
    )


def test_a_budget_alert_mails_the_owners_at_400_a_month(
    azure: Callable[[bool], FakeAzure],
) -> None:
    fake = azure(False)

    _, url, body = next(sent for sent in fake.sent if "budgets" in sent[1])
    assert url.startswith(
        f"https://management.azure.com/subscriptions/{ACCOUNT.subscription}/"
        "providers/Microsoft.Consumption/budgets/black-factory?"
    )
    budget = body["properties"]
    assert isinstance(budget, dict)
    assert (budget["amount"], budget["timeGrain"]) == (400, "Monthly")
    alerts = budget["notifications"].values()
    assert sorted(alert["threshold"] for alert in alerts) == [80, 100]
    assert all(alert["contactRoles"] == ["Owner"] for alert in alerts)


def _call(fake: FakeAzure, *start: str) -> tuple[str, ...]:
    return next(call for call in fake.calls if call[: len(start)] == start)


def _value(call: tuple[str, ...], option: str) -> str:
    return call[call.index(option) + 1]
