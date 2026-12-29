"""This month's use of the Claude plan and ElevenLabs, and the disk space."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from content_factory.api.usage_views import (
    AgentRunView,
    ClaudeUsage,
    CreditUsage,
    DiskSpace,
    PlanWait,
    RunRecords,
    RunTotals,
    Usage,
)
from content_factory.errors import VoiceError
from content_factory.pipeline.journal import PLAN_WAIT_REASON
from content_factory.pipeline.ports import Clock
from content_factory.storage.repositories import OpenStore

LISTED_RUNS = 100


@dataclass(frozen=True)
class RecordedRuns:
    """What could be read of the record of agent runs."""

    runs: list[AgentRunView]  # of all time, in any order
    skipped_lines: int


class UsageSources(Protocol):
    """What is measured outside the database.

    Each raises `OSError` or `VoiceError` when it cannot be read; nothing
    recorded yet is no failure.
    """

    def agent_runs(self) -> RecordedRuns: ...

    def credits_used(self, now: datetime) -> int:
        """ElevenLabs credits of the month of `now`, as the buyers count them."""
        ...

    def disk_space(self) -> DiskSpace: ...


def _read[T](source: Callable[[], T]) -> T | None:
    """None marks the figure as unreadable, so that the others are still shown."""
    try:
        return source()
    except (OSError, VoiceError):
        return None


class UsageReader:
    def __init__(
        self,
        open_store: OpenStore,
        clock: Clock,
        sources: UsageSources,
        monthly_credits: int | None,
    ) -> None:
        self._open_store = open_store
        self._clock = clock
        self._sources = sources
        self._monthly_credits = monthly_credits

    def this_month(self) -> Usage:
        now = self._clock().astimezone(UTC)
        recorded = _read(self._sources.agent_runs)
        return Usage(
            month=f"{now:%Y-%m}",
            claude=ClaudeUsage(
                records=None if recorded is None else _of_month(recorded, now),
                waits=self._plan_waits(),
            ),
            elevenlabs=self._credits(now),
            disk=_read(self._sources.disk_space),
        )

    def _plan_waits(self) -> list[PlanWait]:
        with self._open_store() as store:
            unfinished = store.step_runs.list_unfinished()
        return [
            PlanWait(run.step, run.waits_until)
            for run in unfinished
            if run.status == "waiting"
            and run.waiting_reason == PLAN_WAIT_REASON
            and run.waits_until is not None
        ]

    def _credits(self, now: datetime) -> CreditUsage:
        used = _read(lambda: self._sources.credits_used(now))
        limit = self._monthly_credits
        left = None if used is None or limit is None else max(limit - used, 0)
        return CreditUsage(used, limit, left)


def _of_month(recorded: RecordedRuns, now: datetime) -> RunRecords:
    runs = sorted(
        (run for run in recorded.runs if _in_month(run.started_at, now)),
        key=lambda run: run.started_at,
        reverse=True,
    )
    return RunRecords(runs[:LISTED_RUNS], _totals(runs), recorded.skipped_lines)


def _in_month(time: datetime, now: datetime) -> bool:
    time = time.astimezone(UTC)
    return (time.year, time.month) == (now.year, now.month)


def _totals(runs: list[AgentRunView]) -> RunTotals:
    inputs = [run.input_tokens for run in runs if run.input_tokens is not None]
    outputs = [run.output_tokens for run in runs if run.output_tokens is not None]
    return RunTotals(
        runs=len(runs),
        outcomes=dict(Counter(run.outcome for run in runs)),
        duration_seconds=sum(run.duration_seconds for run in runs),
        input_tokens=sum(inputs) if inputs else None,
        output_tokens=sum(outputs) if outputs else None,
        runs_without_tokens=len(runs) - len(inputs),
    )
