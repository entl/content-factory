"""What the reads return."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from content_factory.storage.records import (
    Decision,
    DesignStatus,
    DesignStep,
    DraftAttemptState,
    EpisodeStatus,
    IdeaOrigin,
    Publication,
    SerialStatus,
    Step,
    StepRun,
    StepStatus,
)


class WorkerState(StrEnum):
    RUNNING = "running"
    STOPPED = "stopped"
    NOT_CONNECTED = "not_connected"  # there is no worker to run


@dataclass(frozen=True)
class StepRunView:
    """A step run without what it produced."""

    id: int
    step: Step
    round: int
    status: StepStatus
    started_at: datetime
    finished_at: datetime | None
    waiting_reason: str | None
    waits_until: datetime | None

    @classmethod
    def of(cls, run: StepRun) -> "StepRunView":
        return cls(
            id=run.id,
            step=run.step,
            round=run.round,
            status=run.status,
            started_at=run.started_at,
            finished_at=run.finished_at,
            waiting_reason=run.waiting_reason,
            waits_until=run.waits_until,
        )


@dataclass(frozen=True)
class WaitingForDecision:
    decision_id: int
    subject: str
    kind: Literal["decision"] = "decision"


@dataclass(frozen=True)
class WaitingStep:
    waiting_reason: str | None
    waits_until: datetime | None
    kind: Literal["step"] = "step"


@dataclass(frozen=True)
class Paused:
    """An open escalation on an earlier episode holds this one back."""

    kind: Literal["paused"] = "paused"


Waiting = WaitingForDecision | WaitingStep | Paused


@dataclass(frozen=True)
class Progress:
    current_step: StepRunView | None
    activity: list[StepRunView]
    waiting: Waiting | None


@dataclass(frozen=True)
class EpisodeEntry(Progress):
    number: int
    status: EpisodeStatus


@dataclass(frozen=True)
class SerialEntry(Progress):
    slug: str
    status: SerialStatus
    design_id: str | None
    episodes: list[EpisodeEntry]


@dataclass(frozen=True)
class Board:
    worker: WorkerState
    serials: list[SerialEntry]


@dataclass(frozen=True)
class SerialDetail(SerialEntry):
    step_runs: list[StepRunView]  # the serial's own, not its episodes'
    decisions: list[Decision]  # open


@dataclass(frozen=True)
class DraftAttemptView:
    """The latest try to send the draft. One that is not `refused` may have
    reached TikTok, also while there is no publication.
    """

    state: DraftAttemptState
    started_at: datetime


@dataclass(frozen=True)
class RenderView:
    """A render that waits for its turn or runs; its log stays on disk."""

    render: str
    state: Literal["waiting", "running"]
    started_at: datetime  # when this state began
    updated_at: datetime  # old: the render was killed
    seconds: float


@dataclass(frozen=True)
class EpisodeDetail(EpisodeEntry):
    step_runs: list[StepRunView]
    decisions: list[Decision]  # open
    publications: list[Publication]  # one per platform
    draft_attempt: DraftAttemptView | None
    render: RenderView | None


@dataclass(frozen=True)
class DesignJobView:
    name: str
    idea_slug: str
    status: DesignStatus
    step: DesignStep
    round: int  # within the set that DESIGN_MAX_ROUNDS limits
    waiting_for: Literal["production", "plan", "owner"] | None  # None: nothing
    waits_until: datetime | None  # when the plan wait ends
    decision_id: int | None


@dataclass(frozen=True)
class InboxIdea(Progress):
    slug: str
    origin: IdeaOrigin
    text: str | None  # None: the idea's file is missing
    created_at: datetime
    design_brief: bool  # whether its text has a usable one
    design_job: DesignJobView | None  # the newest one
