"""The question a failed analysis asks the owner.

Written by code only: nothing the role or the web said is in it.
"""

from content_factory.storage.records import NewDecision

REFUSED = "its result was refused, also on the second attempt"
ROLE_FAILED = "the researcher did not finish. agent-runs.jsonl says how it ended"
NOT_STORED = "its result could not be stored in the database"
NOT_APPLIED = (
    "its result could not be saved to the trends, perhaps only in part. Check "
    "memory/trends"
)


def unexpected(error: Exception) -> str:
    # Only the type: the message of an unexpected error may hold a secret.
    return f"an unexpected error ({type(error).__name__})"


def question(cause: str) -> NewDecision:
    return NewDecision(
        kind="escalation",
        subject="Trend analysis",
        reason=(
            f"The trend analysis failed: {cause}.\n"
            "Approve: run an analysis again.\n"
            "Request changes: run one with your instructions.\n"
            "Reject: do nothing until the next scheduled analysis."
        ),
    )
