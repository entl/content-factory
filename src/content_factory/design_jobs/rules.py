"""Where a design job goes after a step and after an answer, and its names."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime

from content_factory.pipeline.rules import MAX_FIX_ROUNDS
from content_factory.storage.records import (
    DesignJob,
    DesignQuestion,
    DesignStatus,
    DesignStep,
    Verdict,
)

_NAME_LENGTH = 32
# Names Windows keeps for itself, which no folder can have.
_DEVICES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"{port}{number}" for port in ("com", "lpt") for number in range(10)}
)


def design_name(look: str) -> str:
    """A design id made from the brief's look."""
    plain = unicodedata.normalize("NFKD", look).encode("ascii", "ignore").decode()
    words = "-".join(re.findall(r"[a-z0-9]+", plain.lower()))
    return words[:_NAME_LENGTH].strip("-") or "design"


def free_name(wanted: str, taken: Iterable[str]) -> str:
    """`wanted`, with a number when it is taken. Letter case makes no difference."""
    used = {name.casefold() for name in taken} | _DEVICES
    name, number = wanted, 1
    while name.casefold() in used:
        number += 1
        name = f"{wanted}-{number}"
    return name


def has_ended(status: DesignStatus) -> bool:
    return status in ("approved", "rejected")


def is_open(job: DesignJob) -> bool:
    return not has_ended(job.status)


def started(job: DesignJob) -> DesignJob:
    return replace(job, status="running", waits_until=None)


def waiting(job: DesignJob, until: datetime) -> DesignJob:
    return replace(job, status="waiting", waits_until=until)


def specified(job: DesignJob, specification: str) -> DesignJob:
    """The owner reads a text before the kit builder does, unless they have."""
    step: DesignStep = (
        "kit" if specification == job.approved_specification else "review"
    )
    return replace(job, status="ready", step=step, specification=specification)


def built(job: DesignJob) -> DesignJob:
    return replace(job, status="ready", step="demo")


def filmed(job: DesignJob) -> DesignJob:
    return replace(job, status="ready", step="comparison", feedback="")


def rejected_kit(job: DesignJob, reason: str) -> DesignJob:
    """Back to the kit step with the reason, which uses a fix round."""
    return replace(
        job,
        status="ready",
        step="kit",
        fix_rounds=job.fix_rounds + 1,
        feedback=reason,
    )


def has_fix_round(job: DesignJob) -> bool:
    return job.fix_rounds < MAX_FIX_ROUNDS


def compared(job: DesignJob, comparison: str) -> DesignJob:
    return replace(job, status="ready", step="approval", comparison=comparison)


def published(job: DesignJob, at: datetime) -> DesignJob:
    return replace(job, status="approved", ended_at=at)


def asking(job: DesignJob, question: DesignQuestion, decision_id: int) -> DesignJob:
    return replace(job, status="asking", question=question, decision_id=decision_id)


@dataclass(frozen=True)
class Answered:
    job: DesignJob  # its status is `rejected` when the answer ends it
    ask_rounds: bool = False  # the rounds are used up: ask how to go on


def answered(
    job: DesignJob, verdict: Verdict, instructions: str, max_rounds: int
) -> Answered:
    """The job has the question that `verdict` answers."""
    question = job.question
    job = replace(job, status="ready", question=None, decision_id=None)
    if verdict == "reject":
        return Answered(replace(job, status="rejected"))
    if question == "failure":
        return Answered(_again(job, instructions if verdict != "approve" else ""))
    if verdict == "approve":
        if job.step != "review":
            return Answered(replace(job, step="publishing"))
        return Answered(
            replace(job, step="kit", approved_specification=job.specification)
        )
    if question == "rounds":
        return Answered(_next_round(job, _join(job.instructions, instructions), 1))
    if job.step == "review":
        # No kit was built with the earlier instructions yet.
        instructions = _join(job.instructions, instructions)
    if job.set_round < max_rounds:
        return Answered(_next_round(job, instructions, job.set_round + 1))
    return Answered(replace(job, instructions=instructions), ask_rounds=True)


def _again(job: DesignJob, instructions: str) -> DesignJob:
    """The failed step once more."""
    if not instructions:
        return replace(job, fix_rounds=0)
    # A demo is filmed by code, so only the kit builder can act on them.
    step = "kit" if job.step == "demo" else job.step
    return replace(
        job,
        step=step,
        fix_rounds=0,
        instructions=_join(job.instructions, instructions),
    )


def _next_round(job: DesignJob, instructions: str, set_round: int) -> DesignJob:
    return replace(
        job,
        step="specification",
        round=job.round + 1,
        set_round=set_round,
        fix_rounds=0,
        instructions=instructions,
        feedback="",
    )


def _join(first: str, second: str) -> str:
    return "\n\n".join(text for text in (first, second) if text)
