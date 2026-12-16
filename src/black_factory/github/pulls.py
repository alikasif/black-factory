"""Pull requests on GitHub."""

from black_factory.github.gh import gh


def comment(repo: str, number: int, text: str) -> None:
    """Write ``text`` under PR ``number`` of ``repo`` (``owner/name``)."""
    gh("pr", "comment", str(number), "--repo", repo, "--body", text)
