"""The questions a design job asks the owner."""

from content_factory.storage.records import DesignJob, NewDecision

_REASON_LENGTH = 1500


def unexpected(error: Exception) -> str:
    # Only the type: the message of an unexpected error may hold a secret.
    return f"an unexpected error ({type(error).__name__})"


def approval(job: DesignJob, max_rounds: int, material: str) -> NewDecision:
    return NewDecision(
        kind="approval",
        subject=f"Design {job.name}",
        reason=(
            f"The design {job.name} is ready for you: round {job.set_round} of "
            f"{max_rounds}.\n"
            "Approve: publish the design.\n"
            "Request changes: another round with your instructions.\n"
            "Reject: end the design job."
        ),
        material=material,
    )


def rounds_used(job: DesignJob, material: str) -> NewDecision:
    """`job.instructions` holds what the owner last asked for."""
    return NewDecision(
        kind="escalation",
        subject=f"Design {job.name}",
        reason=(
            f"The design {job.name} used all its {job.set_round} rounds, and you "
            f"asked for changes: {job.instructions}\n"
            "Approve: accept the design as it is and publish it.\n"
            "Request changes: a new set of rounds with both instructions.\n"
            "Reject: end the design job."
        ),
        material=material,
    )


def failure(job: DesignJob, reason: str) -> NewDecision:
    # The end of a render's log says the most, so the end is kept.
    if len(reason) > _REASON_LENGTH:
        reason = f"...{reason[-_REASON_LENGTH:]}"
    return NewDecision(
        kind="escalation",
        subject=f"Design {job.name}: {job.step}",
        reason=(
            f"The {job.step} step of the design {job.name} failed: {reason}\n"
            "Approve: run the step again.\n"
            "Request changes: run it again with your instructions.\n"
            "Reject: end the design job."
        ),
    )
