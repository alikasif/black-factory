"""What the setup command does at Azure, seen through a fake ``az``."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest

from black_factory.targets.container_apps import setup
from black_factory.targets.container_apps.az import AzError
from black_factory.targets.container_apps.setup import (
    AZURE_CLI,
    Account,
    create_all,
    list_steps,
)

ACCOUNT = Account(
    name="test subscription",
    subscription="00000000-0000-0000-0000-00000000000a",
    tenant="00000000-0000-0000-0000-00000000000b",
    owner="00000000-0000-0000-0000-00000000000c",
)
APP_ID = "00000000-0000-0000-0000-00000000000d"
URI = f"api://{ACCOUNT.tenant}/web-prod"


@dataclass
class FakeAzure:
    """Answers ``az`` like Azure would; ``exists`` says whether things are there."""

    exists: bool
    calls: list[tuple[str, ...]] = field(default_factory=list)
    sent: list[tuple[str, str, dict[str, object]]] = field(default_factory=list)

    def az(self, *args: str) -> str:
        self.calls.append(args)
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
def azure(monkeypatch: pytest.MonkeyPatch) -> Callable[[bool], FakeAzure]:
    def _make(exists: bool) -> FakeAzure:
        fake = FakeAzure(exists)
        monkeypatch.setattr(setup, "az", fake.az)
        monkeypatch.setattr(setup, "az_json", fake.az_json)
        monkeypatch.setattr(setup, "send", fake.send)
        create_all(list_steps(ACCOUNT, "eastus", "web"))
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
        ("ad", "sp"),
        ("containerapp", "create"),
    ]


def test_a_second_run_creates_nothing(azure: Callable[[bool], FakeAzure]) -> None:
    fake = azure(True)

    assert fake.created() == []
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
        if call[0] != "ad":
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


def test_the_app_answers_401_without_a_login_and_admits_only_the_owner(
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
            "allowedPrincipals": {"identities": [ACCOUNT.owner]}
        },
    }
    assert "clientSecretSettingName" not in json.dumps(body)


def _call(fake: FakeAzure, *start: str) -> tuple[str, ...]:
    return next(call for call in fake.calls if call[: len(start)] == start)


def _value(call: tuple[str, ...], option: str) -> str:
    return call[call.index(option) + 1]
