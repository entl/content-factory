"""The interfaces of the store. Every method raises StorageError when it fails."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import timedelta
from typing import Protocol

from content_factory.storage.records import (
    AgentRun,
    Answer,
    AnswerResult,
    Decision,
    Episode,
    EpisodeStatus,
    NewAgentRun,
    NewDecision,
    NewEpisode,
    NewPublication,
    NewSerial,
    NewStepRun,
    NewUsage,
    Publication,
    Serial,
    SerialStatus,
    StepResult,
    StepRun,
    Usage,
    UsageOutcome,
)


class SerialRepository(Protocol):
    def add(self, serial: NewSerial) -> Serial:
        """Does not check the limit on open serials.

        Production code starts a serial through `content_factory.serials`.
        """
        ...

    def lock_starts(self) -> None:
        """Make other callers of this wait until the transaction ends."""
        ...

    def get_by_slug(self, slug: str) -> Serial | None: ...

    def list_all(self) -> list[Serial]: ...

    def change_status(self, serial_id: int, status: SerialStatus) -> Serial: ...

    def set_design(self, serial_id: int, design_id: str) -> Serial: ...


class EpisodeRepository(Protocol):
    def add(self, episode: NewEpisode) -> Episode: ...

    def get(self, serial_id: int, number: int) -> Episode | None: ...

    def list_for_serial(self, serial_id: int) -> list[Episode]:
        """In number order."""
        ...

    def change_status(self, episode_id: int, status: EpisodeStatus) -> Episode: ...


class StepRunRepository(Protocol):
    def start(self, run: NewStepRun) -> StepRun: ...

    def mark_waiting(self, step_run_id: int, reason: str) -> StepRun: ...

    def resume(self, step_run_id: int) -> StepRun: ...

    def finish(self, step_run_id: int, result: StepResult) -> StepRun: ...

    def list_for_serial(self, serial_id: int) -> list[StepRun]: ...

    def list_for_episode(self, episode_id: int) -> list[StepRun]: ...

    def list_unfinished(self) -> list[StepRun]:
        """Every run that is running or waiting."""
        ...


class AgentRunRepository(Protocol):
    def add(self, run: NewAgentRun) -> AgentRun: ...

    def list_for_step_run(self, step_run_id: int) -> list[AgentRun]: ...


class DecisionRepository(Protocol):
    def open(self, decision: NewDecision) -> Decision: ...

    def get(self, decision_id: int) -> Decision | None: ...

    def list_open(self) -> list[Decision]: ...

    def list_open_for_serial(self, serial_id: int) -> list[Decision]: ...

    def answer(self, decision_id: int, answer: Answer) -> AnswerResult:
        """The first answer wins."""
        ...

    def list_due(self, age: timedelta) -> list[Decision]:
        """The open ones never asked, or last asked at least `age` ago."""
        ...

    def mark_asked(self, decision_id: int) -> Decision:
        """Set `asked_at` to the database's current time."""
        ...


class UsageRepository(Protocol):
    def record(self, usage: NewUsage) -> Usage: ...

    def find(self, provider: str, request_id: str) -> Usage | None: ...

    def record_outcome(
        self, provider: str, request_id: str, outcome: UsageOutcome, credits: int
    ) -> Usage:
        """Once per request: a recorded outcome is never changed."""
        ...

    def month_credits(self, provider: str) -> int:
        """All channels, current UTC month, the estimate where there are no credits."""
        ...


class PublicationRepository(Protocol):
    def record_draft(self, publication: NewPublication) -> Publication: ...

    def confirm_published(self, publication_id: int) -> Publication: ...

    def get_for_episode(self, episode_id: int) -> list[Publication]:
        """One per platform."""
        ...

    def list_unpublished(self) -> list[Publication]: ...


class Store(Protocol):
    @property
    def serials(self) -> SerialRepository: ...

    @property
    def episodes(self) -> EpisodeRepository: ...

    @property
    def step_runs(self) -> StepRunRepository: ...

    @property
    def agent_runs(self) -> AgentRunRepository: ...

    @property
    def decisions(self) -> DecisionRepository: ...

    @property
    def usage(self) -> UsageRepository: ...

    @property
    def publications(self) -> PublicationRepository: ...


# Each call gives a store of its own, which commits when its block ends.
type OpenStore = Callable[[], AbstractContextManager[Store]]
