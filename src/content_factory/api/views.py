"""What the reads return."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from content_factory.collection.status import SourceStatus
from content_factory.storage.records import (
    AnalysisOrigin,
    AnalysisStatus,
    Decision,
    DesignEntryStatus,
    DesignStatus,
    DesignStep,
    DraftAttemptState,
    EpisodeStatus,
    IdeaOrigin,
    IdeaStatus,
    PictureKind,
    Publication,
    SerialStatus,
    Step,
    StepRun,
    StepStatus,
)
from content_factory.trends.model import Stage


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


@dataclass(frozen=True)
class WaitingForDesign:
    """Production starts once the design is approved; nothing is asked."""

    design: str
    kind: Literal["design"] = "design"


Waiting = WaitingForDecision | WaitingForDesign | WaitingStep | Paused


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
    id: int
    name: str
    idea_slug: str | None  # None: the job is for a design of the library
    design_id: str | None  # of the library
    status: DesignStatus
    step: DesignStep
    round: int  # within the set that DESIGN_MAX_ROUNDS limits
    waiting_for: Literal["production", "plan", "owner"] | None  # None: nothing
    waits_until: datetime | None  # when the plan wait ends
    decision_id: int | None


@dataclass(frozen=True)
class DesignPictureView:
    id: int
    kind: PictureKind
    source: str | None  # the address of a reference


@dataclass(frozen=True)
class DesignView:
    """A design of the library."""

    id: str
    name: str  # the id when it has no display name
    description: str | None
    status: DesignEntryStatus
    pictures: list[DesignPictureView]
    links: list[str]  # of its brief
    job: DesignJobView | None  # the newest one that builds it


TrendState = Literal["active", "archived", "not_found"]


@dataclass(frozen=True)
class IdeaTrendView:
    """A trend an idea was made from."""

    id: str  # of the trend's place on the Memory page
    name: str
    state: TrendState


@dataclass(frozen=True)
class InboxIdea(Progress):
    slug: str
    origin: IdeaOrigin
    text: str | None  # None: the idea's file is missing
    created_at: datetime
    design_brief: bool  # whether its text has a usable one
    design_job: DesignJobView | None  # the newest one
    trends: list[IdeaTrendView]  # none for an owner's idea
    design_needs_image: str | None  # the proposed design that holds it back


@dataclass(frozen=True)
class EvidenceView:
    seen: date
    address: str
    text: str


@dataclass(frozen=True)
class TrendIdeaView:
    """A researcher's idea that was made from a trend."""

    slug: str
    status: IdeaStatus
    serial_slug: str | None  # None: it was not started


@dataclass(frozen=True)
class TrendView:
    id: str
    name: str
    stage: Stage
    last_seen: date
    evidence: list[EvidenceView]
    ideas: list[TrendIdeaView]


@dataclass(frozen=True)
class UnreadableTrendView:
    name: str  # of the file or folder
    archived: bool
    reason: str


@dataclass(frozen=True)
class TrendsView:
    active: list[TrendView]
    archived: list[TrendView]
    unreadable: list[UnreadableTrendView]


@dataclass(frozen=True)
class UnfinishedAnalysisView:
    status: AnalysisStatus
    origin: AnalysisOrigin
    requested_at: datetime
    waits_until: datetime | None  # when the plan wait that holds it ends


@dataclass(frozen=True)
class EndedAnalysisView:
    status: AnalysisStatus
    ended_at: datetime
    failure_reason: str | None  # None also for a failure from before it was saved
    decision_id: int | None
    decision_open: bool


@dataclass(frozen=True)
class AnalysisState:
    unfinished: UnfinishedAnalysisView | None
    last: EndedAnalysisView | None
    scheduled: bool
    next_due: datetime | None  # None: the schedule is off
    worker: WorkerState


@dataclass(frozen=True)
class ResearchStatus:
    analysis: AnalysisState
    sources: list[SourceStatus]
