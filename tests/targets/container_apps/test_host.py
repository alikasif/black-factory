"""Container Apps as a host, through fake ``az`` and ``docker``."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from black_factory.targets.container_apps import host
from black_factory.targets.container_apps.az import AzError
from black_factory.targets.container_apps.host import ContainerApps
from black_factory.targets.target import Release, Version

RELEASE = Release(app="web", pull=7, commit="abc123")
APPS = ContainerApps(subscription="sub", tenant="tenant")
WHERE = ("--resource-group", "black-factory", "--subscription", "sub")


class FakeAzure:
    def __init__(self, existing: set[str]) -> None:
        self.existing = existing
        self.commits: dict[str, str] = {}
        self.calls: list[tuple[str, ...]] = []

    def az(self, *args: str) -> str:
        self.calls.append(args)
        if args[:3] == ("containerapp", "revision", "show"):
            name = args[args.index("--revision") + 1]
            if name not in self.existing:
                raise AzError("not found")
            return f"{name}.example.io\n"
        if args[:2] == ("containerapp", "update"):
            name = f"web-prod--{args[args.index('--revision-suffix') + 1]}"
            self.existing.add(name)
            self.commits[name] = args[-1].removeprefix("RELEASE_COMMIT=")
        if args[:2] == ("account", "get-access-token"):
            return "the-login\n"
        if args[:2] == ("containerapp", "show"):
            return "web-prod.example.io\n"
        return ""

    def az_json(self, *args: str) -> object:
        self.calls.append(args)
        if args[:3] == ("containerapp", "ingress", "show"):
            return {"traffic": [{"revisionName": "web-prod--pr-6", "weight": 100}]}
        if args[:3] == ("containerapp", "revision", "show"):
            name = args[args.index("--revision") + 1]
            if name not in self.existing:
                raise AzError("not found")
            env = [{"name": "PORT", "value": "8080"}]
            if name != "web-prod--first":
                commit = self.commits.get(name, f"commit-of-{name}")
                env.append({"name": "RELEASE_COMMIT", "value": commit})
            return {
                "name": name,
                "properties": {
                    "fqdn": f"{name}.example.io",
                    "template": {"containers": [{"env": env}]},
                },
            }
        if args[:3] == ("monitor", "metrics", "list"):
            return {"value": [{"timeseries": [{"data": [{"total": 2.0}, {}]}]}]}
        raise AssertionError(f"unexpected az call {args}")


@pytest.fixture
def azure(monkeypatch: pytest.MonkeyPatch) -> FakeAzure:
    fake = FakeAzure(set())
    monkeypatch.setattr(host, "az", fake.az)
    monkeypatch.setattr(host, "az_json", fake.az_json)
    return fake


def test_a_version_is_added_without_traffic_and_knows_its_commit(
    azure: FakeAzure,
) -> None:
    version = APPS.add_version(RELEASE, "ghcr.io/o/web@sha256:1", "pr-7")

    update = azure.calls[1]
    assert update == (
        *("containerapp", "update", "--name", "web-prod", *WHERE),
        *("--image", "ghcr.io/o/web@sha256:1", "--revision-suffix", "pr-7"),
        *("--set-env-vars", "PORT=8080", "RELEASE_COMMIT=abc123"),
    )
    assert version.name == "web-prod--pr-7"
    assert version.url == "https://web-prod--pr-7.example.io"
    assert version.commit == "abc123"


def test_a_version_that_exists_is_reused_on_a_re_run(azure: FakeAzure) -> None:
    azure.existing.add("web-prod--pr-7")

    version = APPS.add_version(RELEASE, "ghcr.io/o/web@sha256:1", "pr-7")

    assert not any(call[:2] == ("containerapp", "update") for call in azure.calls)
    assert version.url == "https://web-prod--pr-7.example.io"


def test_the_login_is_for_this_apps_copy_only(azure: FakeAzure) -> None:
    assert APPS.login("web") == "the-login"
    assert azure.calls == [
        (
            *("account", "get-access-token"),
            *("--scope", "api://tenant/web-prod/.default"),
            *("--query", "accessToken", "--output", "tsv"),
        )
    ]


def test_the_image_is_pushed_and_named_by_its_fingerprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran: list[tuple[str, ...]] = []

    def docker(*args: str) -> str:
        ran.append(args)
        return (
            "ghcr.io/alikasif/black-factory/web@sha256:f00\n"
            if args[0] == "inspect"
            else ""
        )

    monkeypatch.setattr(host, "_docker", docker)

    image = APPS.store_image(RELEASE, Path("images/web.tar"))

    named = "ghcr.io/alikasif/black-factory/web:pr-7"
    assert ran == [
        ("load", "--input", str(Path("images/web.tar"))),
        ("tag", "web", named),
        ("push", named),
        ("inspect", "--format", "{{index .RepoDigests 0}}", named),
    ]
    assert image == "ghcr.io/alikasif/black-factory/web@sha256:f00"


def test_the_account_comes_from_the_workflow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AZURE_SUBSCRIPTION_ID", "s")
    monkeypatch.setenv("AZURE_TENANT_ID", "t")

    assert ContainerApps.from_environment() == ContainerApps("s", "t")


def test_the_live_version_is_the_one_with_all_traffic(azure: FakeAzure) -> None:
    azure.existing.add("web-prod--pr-6")

    assert APPS.live_version("web") == Version(
        "web-prod--pr-6",
        "https://web-prod--pr-6.example.io",
        "commit-of-web-prod--pr-6",
    )


def test_the_sample_app_has_no_commit(azure: FakeAzure) -> None:
    azure.existing.add("web-prod--first")

    assert APPS.find_version("web", "first") == Version(
        "web-prod--first", "https://web-prod--first.example.io", None
    )


def test_a_missing_version_is_none(azure: FakeAzure) -> None:
    assert APPS.find_version("web", "pr-7-try1") is None


def test_traffic_goes_to_one_version_by_name(azure: FakeAzure) -> None:
    APPS.send_traffic("web", Version("web-prod--pr-7", "https://x", "abc"))

    assert azure.calls == [
        (
            *("containerapp", "ingress", "traffic", "set", "--name", "web-prod"),
            *WHERE,
            *("--revision-weight", "web-prod--pr-7=100"),
        )
    ]


def test_a_version_is_switched_off_by_name(azure: FakeAzure) -> None:
    APPS.switch_off("web", Version("web-prod--pr-7-try1", "https://x", "abc"))

    assert azure.calls == [
        (
            *("containerapp", "revision", "deactivate", "--name", "web-prod"),
            *("--revision", "web-prod--pr-7-try1", *WHERE),
        )
    ]


def test_the_live_address_is_the_apps_own(azure: FakeAzure) -> None:
    assert APPS.address("web") == "https://web-prod.example.io"


def test_server_errors_are_the_new_versions_5xx_since_the_switch(
    azure: FakeAzure,
) -> None:
    since = datetime(2026, 12, 23, 11, 30, 5, tzinfo=UTC)
    version = Version("web-prod--pr-7", "https://pr-7", "abc")

    assert APPS.server_errors("web", version, since) == 2

    (read,) = azure.calls
    assert read == (
        *("monitor", "metrics", "list", "--resource", "web-prod"),
        *("--resource-type", "Microsoft.App/containerApps", *WHERE),
        *("--metric", "Requests", "--interval", "PT1M", "--aggregation", "Total"),
        *("--start-time", "2026-12-23T11:30:05Z"),
        *(
            "--filter",
            "revisionName eq 'web-prod--pr-7' and statusCodeCategory eq '5xx'",
        ),
    )
