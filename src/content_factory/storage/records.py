"""What the store takes and returns. `New...` types describe what to add."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

DEFAULT_CHANNEL = "default"

SerialStatus = Literal["vision", "production", "finished", "dropped"]
IdeaStatus = Literal["inbox", "started", "dropped"]
IdeaOrigin = Literal["owner", "researcher"]
EpisodeStatus = Literal[
    "pending", "production", "approved", "draft_sent", "published", "dropped"
]
Step = Literal[
    "idea",
    "safety_check",
    "vision",
    "script",
    "voice",
    "sfx",
    "animation",
    "post_production",
    "final_review",
    "publishing",
]
StepResult = Literal["succeeded", "failed"]
StepStatus = Literal["running", "waiting"] | StepResult
AgentOutcome = Literal[
    "success",
    "invalid_result",
    "timeout",
    "plan_limit",
    "not_signed_in",
    "other_error",
]
DecisionKind = Literal["approval", "escalation"]
Verdict = Literal["approve", "reject", "request_changes"]
AnswerChannel = Literal["telegram", "ui"]
UsageOutcome = Literal["bought", "not sent", "rejected", "unknown"]
DraftAttemptState = Literal["started", "refused", "sent", "unknown"]
AnalysisOrigin = Literal["schedule", "owner"]
AnalysisStatus = Literal["requested", "running", "waiting", "succeeded", "failed"]


@dataclass(frozen=True, kw_only=True)
class NewSerial:
    slug: str
    status: SerialStatus
    design_id: str | None = None
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class Serial(NewSerial):
    id: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class NewIdea:
    slug: str
    path: str  # relative to DATA_DIR
    status: IdeaStatus = "inbox"
    origin: IdeaOrigin = "owner"
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class Idea(NewIdea):
    id: int
    serial_id: int | None  # once started
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class NewEpisode:
    serial_id: int
    number: int
    status: EpisodeStatus
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class Episode(NewEpisode):
    id: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class NewStepRun:
    step: Step
    round: int
    serial_id: int | None = None
    episode_id: int | None = None
    idea_id: int | None = None
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class StepRun(NewStepRun):
    id: int
    status: StepStatus
    waiting_reason: str | None
    started_at: datetime
    finished_at: datetime | None
    result: Any  # what the finished step produced, as JSON
    waits_until: datetime | None  # when the last wait ends


@dataclass(frozen=True, kw_only=True)
class NewAgentRun:
    """A line of `agent-runs.jsonl`, and the step run it belongs to."""

    started_at: datetime
    role: str
    attempt: int
    model: str
    duration_seconds: float
    outcome: AgentOutcome
    usage: Any = None
    model_usage: Any = None
    step_run_id: int | None = None
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class AgentRun(NewAgentRun):
    id: int


@dataclass(frozen=True, kw_only=True)
class NewDecision:
    kind: DecisionKind
    subject: str
    reason: str
    material: str | None = None  # a path relative to DATA_DIR
    serial_id: int | None = None
    episode_id: int | None = None
    step_run_id: int | None = None  # unique: a step run opens one decision
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class Answer:
    answer: Verdict
    answered_via: AnswerChannel
    instructions: str | None = None
    choice: str | None = None  # of a design, when approving a vision


@dataclass(frozen=True, kw_only=True)
class Decision(NewDecision):
    """A question for the owner. The answer fields are None while it is open."""

    id: int
    created_at: datetime
    answer: Verdict | None
    instructions: str | None
    answered_via: AnswerChannel | None
    answered_at: datetime | None
    asked_at: datetime | None  # when every notifier was last told
    choice: str | None


@dataclass(frozen=True)
class AnswerResult:
    decision: Decision  # as stored
    recorded: bool  # False: an earlier answer stands and this one was dropped


@dataclass(frozen=True, kw_only=True)
class NewUsage:
    """A paid request. Its outcome is recorded separately."""

    provider: str
    request_id: str
    requested_at: datetime
    key: str
    estimate: int
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class Usage(NewUsage):
    id: int
    outcome: UsageOutcome | None
    credits: int | None


@dataclass(frozen=True, kw_only=True)
class NewPublication:
    episode_id: int
    platform: str
    postiz_post_id: str | None = None
    draft_sent_at: datetime | None = None  # None: the database's current time
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class Publication(NewPublication):
    id: int
    draft_sent_at: datetime
    published_at: datetime | None


@dataclass(frozen=True, kw_only=True)
class NewDraftAttempt:
    """A try to send an episode's draft."""

    episode_id: int
    started_at: datetime
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class DraftAttempt(NewDraftAttempt):
    id: int
    state: DraftAttemptState
    postiz_post_id: str | None  # once Postiz accepted the post


@dataclass(frozen=True)
class BotChat:
    """One bot's chat. Message ids mean something only within it."""

    bot_id: str
    chat_id: int


@dataclass(frozen=True, kw_only=True)
class NewTelegramMessage:
    """A sent message about a decision, a publication or a wait for a design."""

    bot_id: str
    chat_id: int
    message_id: int
    has_buttons: bool
    decision_id: int | None = None
    publication_id: int | None = None
    design_tie_id: int | None = None


@dataclass(frozen=True, kw_only=True)
class TelegramMessage(NewTelegramMessage):
    id: int
    sent_at: datetime
    settled_at: datetime | None


@dataclass(frozen=True, kw_only=True)
class Analysis:
    """One analysis of the trends."""

    id: int
    channel_id: str
    origin: AnalysisOrigin
    status: AnalysisStatus
    instructions: str
    requested_at: datetime
    waits_until: datetime | None
    ended_at: datetime | None
    result: Any  # the accepted result, as JSON
    changes: Any  # what it writes, as JSON
    ideas: Any  # the ideas it saves, as JSON
    read_until: Any  # by source, the time of the newest collection read
    decision_id: int | None
    answered_at: datetime | None
    failure_reason: str | None
    designs: Any  # the proposed designs it saves, as JSON


DesignTieState = Literal["tied", "waiting", "ended"]


@dataclass(frozen=True, kw_only=True)
class NewDesignTie:
    """A serial and the design its vision is written for.

    It has the design job of its idea, or a design of the library, which gets a
    job only once the vision is approved.
    """

    serial_id: int
    design_job_id: int | None = None
    design_id: str | None = None  # of the library
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class DesignTie(NewDesignTie):
    id: int
    state: DesignTieState  # `waiting`: only the design keeps it from production
    decision_id: int | None  # the question after a job that was rejected


@dataclass(frozen=True, kw_only=True)
class WaitingSerial:
    """A tie that is `waiting`, with what people are told about it."""

    tie_id: int
    serial_id: int
    serial_slug: str
    design_name: str
    job_status: "DesignStatus"


DesignEntryStatus = Literal["proposed", "being_made", "ready", "archived"]
PictureKind = Literal["still", "reference"]


@dataclass(frozen=True, kw_only=True)
class NewDesignEntry:
    """What is stored about a design of the library."""

    design_id: str
    status: DesignEntryStatus
    name: str | None = None  # for display
    description: str | None = None
    brief: Any = None  # a design brief as JSON; a proposed entry needs one
    origin: IdeaOrigin | None = None
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class DesignEntry(NewDesignEntry):
    id: int


@dataclass(frozen=True, kw_only=True)
class NewDesignPicture:
    entry_id: int
    kind: PictureKind
    file_name: str
    position: int  # among the entry's pictures of its kind
    source: str | None = None  # of a reference
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class DesignPicture(NewDesignPicture):
    id: int


DesignStep = Literal[
    "specification", "review", "kit", "demo", "comparison", "approval", "publishing"
]
DesignStatus = Literal["ready", "running", "waiting", "asking", "approved", "rejected"]
DesignQuestion = Literal["approval", "rounds", "failure"]


@dataclass(frozen=True, kw_only=True)
class NewDesignJob:
    """For the brief of an idea, or for a proposed design of the library."""

    idea_slug: str | None = None
    design_id: str | None = None
    name: str  # of the design; its id once published
    brief: Any  # the job's own copy of the idea's design brief, as JSON
    requested_at: datetime
    channel_id: str = DEFAULT_CHANNEL


@dataclass(frozen=True, kw_only=True)
class DesignJob(NewDesignJob):
    """A design from its brief to the owner's approval."""

    id: int
    step: DesignStep  # the one that runs next, or that the question is about
    status: DesignStatus
    round: int  # counted over the whole job
    set_round: int  # within the set that DESIGN_MAX_ROUNDS limits
    fix_rounds: int
    instructions: str  # the owner's, blank without any
    feedback: str  # why the last kit was rejected, blank without
    specification: str  # the text of DESIGN.md, blank before the first
    approved_specification: str  # blank until the owner approves one
    comparison: str  # of the last demo with the references
    question: DesignQuestion | None  # the open one
    decision_id: int | None
    waits_until: datetime | None
    ended_at: datetime | None
