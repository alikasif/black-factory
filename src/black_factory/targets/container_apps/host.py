"""Azure Container Apps as a host, used by the release jobs with their own login."""

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from black_factory.targets.container_apps.account import (
    GROUP,
    PORT,
    audience,
    copy_name,
)
from black_factory.targets.container_apps.az import AzError, az
from black_factory.targets.target import Release, Version

_IMAGES = "ghcr.io/alikasif/black-factory"  # public: Azure fetches without a key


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
        version = f"{copy_name(release.app)}--{name}"
        if not self._exists(release.app, version):  # a re-run keeps what it made
            az(
                *("containerapp", "update", "--name", copy_name(release.app)),
                *self._where(),
                *("--image", image, "--revision-suffix", name),
                *("--set-env-vars", f"PORT={PORT}", f"RELEASE_COMMIT={release.commit}"),
            )
        host = self._show(release.app, version, "properties.fqdn")
        return Version(version, f"https://{host}", release.commit)

    def _exists(self, app: str, version: str) -> bool:
        try:
            self._show(app, version, "name")
        except AzError:
            return False
        return True

    def _show(self, app: str, version: str, field: str) -> str:
        return az(
            *("containerapp", "revision", "show", "--name", copy_name(app)),
            *("--revision", version, *self._where()),
            *("--query", field, "--output", "tsv"),
        ).strip()

    def _where(self) -> tuple[str, ...]:
        return ("--resource-group", GROUP, "--subscription", self.subscription)


def _docker(*args: str) -> str:
    done = subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, encoding="utf-8"
    )
    return done.stdout
