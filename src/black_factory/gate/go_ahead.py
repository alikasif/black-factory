"""The last word on a merge."""


def allowed(
    rules: str,
    quality: str,
    karen: str,
    karen_needed: str,
    human: str,
    human_needed: str,
) -> bool:
    """Whether the PR may merge, given how each job ended.

    GitHub counts a skipped job as passed, so every result is checked here, and
    anything unexpected is a no. Nobody's click makes up for a no from Karen.
    """
    if "success" not in (karen, human):
        return False
    return (
        rules == "success"
        and quality == "success"
        and _passed(karen, karen_needed)
        and _passed(human, human_needed)
    )


def _passed(result: str, needed: str) -> bool:
    return result == "success" or (result == "skipped" and needed == "false")
