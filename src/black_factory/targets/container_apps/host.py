"""Azure Container Apps as a host, used by the release jobs with their own login."""

import os
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Self

from black_factory.targets.container_apps.account import (
    GROUP,
    PORT,
    audience,
    copy_name,
)
from black_factory.targets.container_apps.az import AzError, az, az_json
from black_factory.targets.target import Release, Version

_IMAGES = "ghcr.io/alikasif/black-factory"  # public: Azure fetches without a key
_COMMIT = "RELEASE_COMMIT"  # a version's setting that names the build's commit


@dataclass(frozen=True)
class ContainerApps:
    """The apps in one subscription and directory."""

    subscription: str
    tenant: str

    @classmethod
    def from_environment(cls) -> Self:
        """The account the workflow's variables name."""
        return cls(os.environ["AZURE_SUBSCRIPTION_ID"], os.environ["AZURE_TENANT_ID"])

    def login(self, app: str) -> str:
        """A login for ``app``'s copy, as the identity ``az`` is signed in as."""
        return az(
            *("account", "get-access-token"),
            *("--scope", f"{audience(self.tenant, app)}/.default"),
            *("--query", "accessToken", "--output", "tsv"),
        ).strip()

    def store_image(self, release: Release, archive: Path) -> str:
        """Push the image to GitHub's image store; returns it by its fingerprint."""
        named = f"{_IMAGES}/{release.app}:pr-{release.pull}"
        _docker("load", "--input", str(archive))
        _docker("tag", release.app, named)  # the build job tags it with the app's name
        _docker("push", named)
        return _docker("inspect", "--format", "{{index .RepoDigests 0}}", named).strip()

    def add_version(self, release: Release, image: str, name: str) -> Version:
        """Add ``image`` as a version without traffic; traffic is pinned by name."""
        found = self.find_version(release.app, name)
        if found is not None:  # a re-run keeps what it made
            return found
        az(
            *("containerapp", "update", "--name", copy_name(release.app)),
            *self._where(),
            *("--image", image, "--revision-suffix", name),
            *("--set-env-vars", f"PORT={PORT}", f"{_COMMIT}={release.commit}"),
        )
        added = self.find_version(release.app, name)
        if added is None:
            raise AzError(f"{release.app}: version {name} was added but is missing")
        return added

    def find_version(self, app: str, name: str) -> Version | None:
        """Version ``name`` (``pr-7``) or its full name (``web-prod--pr-7``)."""
        full = (
            name
            if name.startswith(f"{copy_name(app)}--")
            else (f"{copy_name(app)}--{name}")
        )
        try:
            shown = az_json(
                *("containerapp", "revision", "show", "--name", copy_name(app)),
                *("--revision", full, *self._where()),
            )
        except AzError:
            return None
        settings = shown["properties"]["template"]["containers"][0].get("env", [])
        commit = next((s["value"] for s in settings if s["name"] == _COMMIT), None)
        return Version(full, f"https://{shown['properties']['fqdn']}", commit)

    def live_version(self, app: str) -> Version:
        """The version that has all traffic; setup pins traffic by name."""
        ingress = az_json(
            "containerapp", "ingress", "show", "--name", copy_name(app), *self._where()
        )
        name = next(
            rule["revisionName"] for rule in ingress["traffic"] if rule["weight"]
        )
        live = self.find_version(app, name)
        if live is None:
            raise AzError(f"{app}: the live version {name} is missing")
        return live

    def address(self, app: str) -> str:
        """The app's own address."""
        host = az(
            *("containerapp", "show", "--name", copy_name(app), *self._where()),
            *("--query", "properties.configuration.ingress.fqdn", "--output", "tsv"),
        )
        return f"https://{host.strip()}"

    def send_traffic(self, app: str, version: Version) -> None:
        """All traffic to ``version``, by its name."""
        az(
            *("containerapp", "ingress", "traffic", "set", "--name", copy_name(app)),
            *self._where(),
            *("--revision-weight", f"{version.name}=100"),
        )

    def switch_off(self, app: str, version: Version) -> None:
        """Deactivate ``version``; it can be switched on again later."""
        az(
            *("containerapp", "revision", "deactivate", "--name", copy_name(app)),
            *("--revision", version.name, *self._where()),
        )

    def server_errors(self, app: str, version: Version, since: datetime) -> int:
        """From Azure's request counts, by version and status category."""
        found = az_json(
            *("monitor", "metrics", "list", "--resource", copy_name(app)),
            *("--resource-type", "Microsoft.App/containerApps", *self._where()),
            *("--metric", "Requests", "--interval", "PT1M", "--aggregation", "Total"),
            *("--start-time", since.strftime("%Y-%m-%dT%H:%M:%SZ")),
            *(
                "--filter",
                f"revisionName eq '{version.name}' and statusCodeCategory eq '5xx'",
            ),
        )
        return int(
            sum(
                point.get("total", 0)
                for series in found["value"][0]["timeseries"]
                for point in series["data"]
            )
        )

    def _where(self) -> tuple[str, ...]:
        return ("--resource-group", GROUP, "--subscription", self.subscription)


def _docker(*args: str) -> str:
    done = subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, encoding="utf-8"
    )
    return done.stdout
