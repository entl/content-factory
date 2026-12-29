"""What `GET /api/usage` returns. A null figure could not be read."""

from dataclasses import dataclass
from datetime import datetime

from content_factory.storage.records import AgentOutcome, Step


@dataclass(frozen=True)
class AgentRunView:
    """An attempt of an agent role, without what says which run it belongs to."""

    started_at: datetime
    role: str
    model: str
    attempt: int
    duration_seconds: float
    outcome: AgentOutcome
    input_tokens: int | None  # with the cache's; None: the record has no usage
    output_tokens: int | None


@dataclass(frozen=True)
class RunTotals:
    """Of all of the month's runs, also those the list leaves out."""

    runs: int
    outcomes: dict[AgentOutcome, int]
    duration_seconds: float
    input_tokens: int | None  # None: no run has token figures
    output_tokens: int | None
    runs_without_tokens: int


@dataclass(frozen=True)
class RunRecords:
    runs: list[AgentRunView]  # newest first
    totals: RunTotals
    skipped_lines: int  # of the record; they are in neither of the above


@dataclass(frozen=True)
class PlanWait:
    step: Step
    waits_until: datetime


@dataclass(frozen=True)
class ClaudeUsage:
    records: RunRecords | None
    waits: list[PlanWait]


@dataclass(frozen=True)
class CreditUsage:
    used: int | None
    limit: int | None  # None: no limit is set
    left: int | None  # never below 0; None without `used` or `limit`


@dataclass(frozen=True)
class DiskSpace:
    free_bytes: int
    total_bytes: int


@dataclass(frozen=True)
class Usage:
    month: str  # YYYY-MM, UTC
    claude: ClaudeUsage
    elevenlabs: CreditUsage
    disk: DiskSpace | None
