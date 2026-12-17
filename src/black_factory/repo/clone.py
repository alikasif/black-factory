"""The runner's own clone, apart from any folder the owner works in."""

import subprocess
from pathlib import Path

# Git asks this for a password instead of the login saved on the PC, which could
# reach all of the owner's repositories. The token stays in the environment.
_ASK_FACTORY_TOKEN = (
    '!f() { echo username=x-access-token; echo "password=$GH_TOKEN"; }; f'
)
_ONLY_THE_FACTORY_TOKEN = (
    *("-c", "credential.helper="),  # forget the saved login
    *("-c", f"credential.helper={_ASK_FACTORY_TOKEN}"),
)


class Clone:
    """A clone of ``url`` in ``folder``, created when it is first needed."""

    def __init__(self, folder: Path, url: str) -> None:
        self.folder = folder
        self._url = url

    def start_branch(self, name: str) -> None:
        """Start ``name`` afresh from the newest main; anything unfinished is lost."""
        self._check_out(name, "origin/main")

    def resume_branch(self, name: str) -> None:
        """Go on with ``name`` as it is on GitHub."""
        self._check_out(name, f"origin/{name}")

    def commit(self, message: str) -> str:
        """Commit every change and return the commit's id."""
        self._git("add", "--all")
        self._git("commit", "--quiet", "--message", message)
        return self.newest_commit()

    def newest_commit(self) -> str:
        """The id of the branch's newest commit."""
        return self._git("rev-parse", "HEAD").strip()

    def diff(self) -> str:
        """What the branch changes, new files and uncommitted changes included."""
        self._git("add", "--all")
        start = self._git("merge-base", "origin/main", "HEAD").strip()
        return self._git("diff", "--cached", start)

    def has_changes(self) -> bool:
        """Whether there is anything to commit."""
        return self._git("status", "--porcelain") != ""

    def is_behind_main(self) -> bool:
        """Whether main has moved on since the branch last took it in."""
        self._git("fetch", "--quiet", "origin")
        return self._git("rev-list", "--max-count=1", "HEAD..origin/main") != ""

    def merge_main(self) -> bool:
        """Take in main; on a conflict, change nothing and return False."""
        try:
            self._git("merge", "--quiet", "--no-edit", "origin/main")
        except subprocess.CalledProcessError:
            self._git("merge", "--abort")
            return False
        return True

    def push_branch(self, name: str) -> None:
        """Put the branch on GitHub, in place of any earlier attempt."""
        self._git("push", "--quiet", "--force", "origin", name)

    def _check_out(self, name: str, start: str) -> None:
        if not self.folder.exists():
            self.folder.parent.mkdir(parents=True, exist_ok=True)
            self._git("clone", "--quiet", self._url, str(self.folder), at_parent=True)
        self._git("fetch", "--quiet", "--prune", "origin")
        self._git("checkout", "--quiet", "--force", "-B", name, start)
        self._git("clean", "--quiet", "--force", "-d", "-x")

    def _git(self, *args: str, at_parent: bool = False) -> str:
        done = subprocess.run(
            ["git", *_ONLY_THE_FACTORY_TOKEN, *args],
            cwd=self.folder.parent if at_parent else self.folder,
            check=True,
            stdout=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
        )
        return done.stdout
