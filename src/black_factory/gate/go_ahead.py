"""The last word on a merge."""


def allowed(rules: str, human: str, human_needed: str) -> bool:
    """Whether the PR may merge, given how each job ended.

    GitHub counts a skipped job as passed, so every result is checked here, and
    anything unexpected is a no.
    """
    if rules != "success":
        return False
    return human == "success" or (human == "skipped" and human_needed == "false")
