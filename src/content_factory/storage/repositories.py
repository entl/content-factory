"""The interfaces of the store. Every method raises StorageError when it fails."""

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime, timedelta
from typing import Protocol

from content_factory.storage.records import (
    AgentRun,
    Analysis,
    AnalysisOrigin,
    Answer,
    AnswerResult,
    BotChat,
    Decision,
    DesignEntry,
    DesignJob,
    DesignPicture,
    DesignTie,
    DraftAttempt,
    DraftAttemptState,
    Episode,
    EpisodeStatus,
    Idea,
    IdeaStatus,
    NewAgentRun,
    NewDecision,
    NewDesignEntry,
    NewDesignJob,
    NewDesignPicture,
    NewDesignTie,
    NewDraftAttempt,
    NewEpisode,
    NewIdea,
    NewPublication,
    NewSerial,
    NewStepRun,
    NewTelegramMessage,
    NewUsage,
    Publication,
    Serial,
    SerialStatus,
    StepResult,
    StepRun,
    TelegramMessage,
    Usage,
    UsageOutcome,
    WaitingSerial,
)


class SerialRepository(Protocol):
    def add(self, serial: NewSerial) -> Serial:
        """Does not check the limit on open serials.

        Production code starts a serial through `content_factory.serials`.
        """
        ...

    def lock_starts(self) -> None:
        """Make other callers of this wait until the transaction ends.

        A design job is also requested under it, so that a serial starting at the
        same moment misses none.
        """
        ...

    def get_by_slug(self, slug: str) -> Serial | None: ...

    def get_by_id(self, serial_id: int) -> Serial | None: ...

    def list_all(self) -> list[Serial]: ...

    def change_status(self, serial_id: int, status: SerialStatus) -> Serial: ...

    def set_design(self, serial_id: int, design_id: str) -> Serial: ...


class IdeaRepository(Protocol):
    def add(self, idea: NewIdea) -> Idea: ...

    def get(self, idea_id: int) -> Idea | None: ...

    def get_by_slug(self, slug: str) -> Idea | None: ...

    def list_all(self) -> list[Idea]:
        """Oldest first."""
        ...

    def link_serial(self, idea_id: int, serial_id: int) -> Idea:
        """Its serial has started."""
        ...

    def change_status(self, idea_id: int, status: IdeaStatus) -> Idea: ...


class EpisodeRepository(Protocol):
    def add(self, episode: NewEpisode) -> Episode: ...

    def get(self, serial_id: int, number: int) -> Episode | None: ...

    def get_by_id(self, episode_id: int) -> Episode | None: ...

    def list_for_serial(self, serial_id: int) -> list[Episode]:
        """In number order."""
        ...

    def list_all(self) -> list[Episode]:
        """By serial, then in number order."""
        ...

    def change_status(
        self, episode_id: int, status: EpisodeStatus, at: datetime | None = None
    ) -> Episode:
        """`at` is the time of the change; the database's current time without it."""
        ...


class StepRunRepository(Protocol):
    def start(self, run: NewStepRun) -> StepRun: ...

    def find(self, run: NewStepRun) -> StepRun | None:
        """The run of the same work, step and round."""
        ...

    def mark_waiting(
        self, step_run_id: int, reason: str, until: datetime | None = None
    ) -> StepRun:
        """This and the next two refuse a finished run."""
        ...

    def resume(self, step_run_id: int) -> StepRun: ...

    def finish(
        self, step_run_id: int, status: StepResult, result: object = None
    ) -> StepRun: ...

    def latest_wait(self) -> datetime | None:
        """The latest end of any wait, also a past one."""
        ...

    def list_for_serial(self, serial_id: int) -> list[StepRun]: ...

    def list_for_episode(self, episode_id: int) -> list[StepRun]: ...

    def list_all(self) -> list[StepRun]: ...

    def list_unfinished(self) -> list[StepRun]:
        """Every run that is running or waiting."""
        ...


class AgentRunRepository(Protocol):
    def add(self, run: NewAgentRun) -> AgentRun: ...

    def list_for_step_run(self, step_run_id: int) -> list[AgentRun]: ...


class DecisionRepository(Protocol):
    def open(self, decision: NewDecision) -> Decision: ...

    def get(self, decision_id: int) -> Decision | None: ...

    def get_for_step_run(self, step_run_id: int) -> Decision | None: ...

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

    def list_month(self) -> list[Usage]:
        """All channels, current UTC month, newest first."""
        ...


class PublicationRepository(Protocol):
    def record_draft(self, publication: NewPublication) -> Publication: ...

    def confirm_published(self, publication_id: int) -> Publication: ...

    def get(self, publication_id: int) -> Publication | None: ...

    def get_for_episode(self, episode_id: int) -> list[Publication]:
        """One per platform."""
        ...

    def list_unpublished(self) -> list[Publication]: ...

    def list_all(self) -> list[Publication]: ...


class DraftAttemptRepository(Protocol):
    def start(self, attempt: NewDraftAttempt) -> DraftAttempt: ...

    def record_post_id(self, attempt_id: int, post_id: str) -> DraftAttempt: ...

    def settle(self, attempt_id: int, state: DraftAttemptState) -> DraftAttempt: ...

    def latest(self, episode_id: int) -> DraftAttempt | None: ...

    def list_possible(self) -> list[DraftAttempt]:
        """Those that were sent or may have been: all but the refused ones."""
        ...


class TelegramMessageRepository(Protocol):
    def record(self, message: NewTelegramMessage) -> TelegramMessage: ...

    def find(self, chat: BotChat, message_id: int) -> TelegramMessage | None: ...

    def list_decisions_to_send(self, chat: BotChat, age: timedelta) -> list[Decision]:
        """Open ones without a message with buttons sent here in the last `age`."""
        ...

    def publications_with_buttons(self, chat: BotChat) -> set[int]: ...

    def told_waits(self, chat: BotChat) -> set[int]:
        """The ids of the design ties whose wait was told here."""
        ...

    def list_outdated(self, chat: BotChat) -> list[TelegramMessage]:
        """Messages whose buttons are left although there is nothing to answer."""
        ...

    def mark_settled(self, telegram_message_id: int) -> None: ...


class ChangeRepository(Protocol):
    def fingerprint(self) -> str:
        """Differs after every committed change to what the API shows."""
        ...


class AnalysisRepository(Protocol):
    def request(
        self, origin: AnalysisOrigin, instructions: str, at: datetime
    ) -> Analysis | None:
        """None, and nothing saved, when one is unfinished."""
        ...

    def unfinished(self) -> Analysis | None: ...

    def start(self, analysis_id: int) -> None: ...

    def wait(self, analysis_id: int, until: datetime) -> None: ...

    def accept(
        self, analysis_id: int, result: object, read_until: Mapping[str, datetime]
    ) -> Analysis: ...

    def keep_changes(
        self,
        analysis_id: int,
        changes: Sequence[Mapping[str, object]],
        ideas: Sequence[Mapping[str, object]],
        designs: Sequence[Mapping[str, object]],
    ) -> None:
        """The trend writes, ideas and proposed designs to save, fixed before the
        first write.
        """
        ...

    def kept_idea_slugs(self) -> set[str]:
        """The slugs of the ideas of every analysis, saved or not yet."""
        ...

    def succeed(self, analysis_id: int, at: datetime) -> None: ...

    def fail(
        self, analysis_id: int, at: datetime, reason: str, decision_id: int | None
    ) -> None:
        """`reason` holds nothing the role or the web said. `decision_id` is the
        question this failure opened, if it did.
        """
        ...

    def discard_scheduled(self) -> None:
        """Delete an unfinished scheduled one that has no accepted result."""
        ...

    def last_ended(self) -> datetime | None: ...

    def latest_ended(self) -> Analysis | None:
        """The one that ended last."""
        ...

    def last_read(self) -> dict[str, datetime]:
        """What the last successful analysis read up to, by source."""
        ...

    def latest_wait(self) -> datetime | None:
        """The latest end of any wait, also a past one."""
        ...

    def has_open_question(self) -> bool: ...

    def next_answered(self) -> tuple[int, Decision] | None:
        """An analysis and its answered question, not yet acted on."""
        ...

    def mark_answered(self, analysis_id: int, at: datetime) -> None: ...


class DesignJobRepository(Protocol):
    def request(self, job: NewDesignJob) -> DesignJob | None:
        """None, and nothing saved, when the idea has one that is not rejected, or
        the library design has an unfinished one.
        """
        ...

    def get(self, job_id: int) -> DesignJob | None: ...

    def latest(self, idea_slug: str) -> DesignJob | None:
        """The idea's newest job: the only one that may not be rejected."""
        ...

    def open_for_design(self, design_id: str) -> DesignJob | None:
        """The unfinished job of a design of the library."""
        ...

    def list_all(self) -> list[DesignJob]:
        """Oldest first."""
        ...

    def save(self, job: DesignJob) -> None:
        """Keep the job's new state."""
        ...

    def latest_wait(self) -> datetime | None:
        """The latest end of any wait, also a past one."""
        ...


class DesignTieRepository(Protocol):
    def add(self, tie: NewDesignTie) -> DesignTie:
        """A new one is `tied` and has no question."""
        ...

    def get(self, serial_id: int) -> DesignTie | None:
        """The serial's tie: it has at most one."""
        ...

    def save(self, tie: DesignTie) -> None:
        """Keep the tie's new state, design and question."""
        ...

    def list_waiting(self) -> list[WaitingSerial]:
        """Oldest tie first."""
        ...


class DesignLibraryRepository(Protocol):
    """An entry's design id is set when it is added and never changes."""

    def add(self, entry: NewDesignEntry) -> DesignEntry: ...

    def ensure(self, entry: NewDesignEntry) -> DesignEntry:
        """The stored entry of the design, which is added when there is none."""
        ...

    def mark_ready(self, design_id: str, description: str) -> DesignEntry:
        """Add or change the entry; `description` is kept only when it has none."""
        ...

    def lock(self) -> None:
        """Make other callers of this wait until the transaction ends.

        Names, statuses and design jobs of the library are changed under it.
        """
        ...

    def get(self, design_id: str) -> DesignEntry | None: ...

    def save(self, entry: DesignEntry) -> None:
        """Keep the entry's name, description and status."""
        ...

    def list_all(self) -> list[DesignEntry]: ...

    def add_picture(self, picture: NewDesignPicture) -> DesignPicture: ...

    def replace_stills(self, entry: DesignEntry, file_names: Sequence[str]) -> None:
        """The entry's stills are these, in this order."""
        ...

    def remove_picture(self, picture_id: int) -> None: ...

    def list_pictures(self) -> list[DesignPicture]:
        """Each entry's in their order."""
        ...


class Store(Protocol):
    @property
    def serials(self) -> SerialRepository: ...

    @property
    def ideas(self) -> IdeaRepository: ...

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

    @property
    def draft_attempts(self) -> DraftAttemptRepository: ...

    @property
    def telegram_messages(self) -> TelegramMessageRepository: ...

    @property
    def analyses(self) -> AnalysisRepository: ...

    @property
    def design_jobs(self) -> DesignJobRepository: ...

    @property
    def design_ties(self) -> DesignTieRepository: ...

    @property
    def design_library(self) -> DesignLibraryRepository: ...

    @property
    def changes(self) -> ChangeRepository: ...


# Each call gives a store of its own, which commits when its block ends.
type OpenStore = Callable[[], AbstractContextManager[Store]]
