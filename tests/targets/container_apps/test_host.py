"""Container Apps as a host, through fake ``az`` and ``docker``."""

from pathlib import Path

import pytest

from black_factory.targets.container_apps import host
from black_factory.targets.container_apps.az import AzError
from black_factory.targets.container_apps.host import ContainerApps
from black_factory.targets.target import Release

RELEASE = Release(app="web", pull=7, commit="abc123")
APPS = ContainerApps(subscription="sub", tenant="tenant")
WHERE = ("--resource-group", "black-factory", "--subscription", "sub")


class FakeAzure:
    def __init__(self, existing: set[str]) -> None:
        self.existing = existing
        self.calls: list[tuple[str, ...]] = []

    def az(self, *args: str) -> str:
        self.calls.append(args)
        if args[:3] == ("containerapp", "revision", "show"):
            name = args[args.index("--revision") + 1]
            if name not in self.existing:
                raise AzError("not found")
            return f"{name}.example.io\n"
        if args[:2] == ("containerapp", "update"):
            suffix = args[args.index("--revision-suffix") + 1]
            self.existing.add(f"web-prod--{suffix}")
        if args[:2] == ("account", "get-access-token"):
            return "the-login\n"
        return ""


@pytest.fixture
def azure(monkeypatch: pytest.MonkeyPatch) -> FakeAzure:
    fake = FakeAzure(set())
    monkeypatch.setattr(host, "az", fake.az)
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
