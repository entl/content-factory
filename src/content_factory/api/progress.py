"""Where work stands, told from its step runs and open decisions."""

from collections.abc import Sequence

from content_factory.api.views import (
    Paused,
    Progress,
    StepRunView,
    Waiting,
    WaitingForDecision,
    WaitingForDesign,
    WaitingStep,
    WorkerState,
)
from content_factory.storage.records import Decision, StepRun


def progress_of(
    runs: Sequence[StepRun],
    decisions: Sequence[Decision],
    worker: WorkerState,
    *,
    paused: bool = False,
    awaited_design: str | None = None,
) -> Progress:
    """`runs` and `decisions` are those of the one thing; decisions are open."""
    latest = max(runs, key=lambda run: (run.started_at, run.id), default=None)
    # Without a worker a step still saved as running was cut off.
    active = runs if worker is WorkerState.RUNNING else ()
    return Progress(
        current_step=None if latest is None else StepRunView.of(latest),
        activity=[StepRunView.of(run) for run in active if run.status == "running"],
        waiting=_waiting(runs, decisions, paused, awaited_design),
    )


def _waiting(
    runs: Sequence[StepRun],
    decisions: Sequence[Decision],
    paused: bool,
    awaited_design: str | None,
) -> Waiting | None:
    if decisions:
        return WaitingForDecision(decisions[0].id, decisions[0].subject)
    if awaited_design is not None:
        return WaitingForDesign(awaited_design)
    if paused:
        return Paused()
    waiting = next((run for run in runs if run.status == "waiting"), None)
    if waiting is None:
        return None
    return WaitingStep(waiting.waiting_reason, waiting.waits_until)
