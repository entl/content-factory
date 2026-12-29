"""What a cleanup would delete, and deleting it."""

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from content_factory.cleanup.rules import (
    Candidate,
    DueEpisode,
    FailedFile,
    FoundFile,
    due_episodes,
)
from content_factory.locking import Locked


class EpisodeFolder(Protocol):
    def reason_to_leave(self) -> str | None:
        """Why nothing in the folder may be deleted."""
        ...

    def intermediate_files(self) -> list[FoundFile]: ...

    def lock(self) -> AbstractContextManager[None]:
        """Hold the serial's lock, or raise `Locked` at once."""
        ...

    def delete(self, file: FoundFile) -> bool:
        """False when it is already gone. `OSError` when it cannot be deleted."""
        ...


class Record(Protocol):
    """What was deleted. Both raise `OSError` when it cannot be written."""

    def started(
        self, at: datetime, episode: DueEpisode, files: Sequence[FoundFile]
    ) -> None: ...

    def finished(
        self,
        at: datetime,
        episode: DueEpisode,
        deleted: Sequence[FoundFile],
        failed: Sequence[FailedFile],
    ) -> None: ...


@dataclass(frozen=True)
class EpisodePlan:
    episode: DueEpisode
    files: tuple[FoundFile, ...]


@dataclass(frozen=True)
class LeftAlone:
    episode: DueEpisode
    reason: str


@dataclass
class Plan:
    episodes: list[EpisodePlan] = field(default_factory=list)  # with files only
    left_alone: list[LeftAlone] = field(default_factory=list)


@dataclass
class Report:
    left_alone: list[LeftAlone] = field(default_factory=list)
    failed: list[FailedFile] = field(default_factory=list)


class _LeaveAlone(Exception):
    """Nothing of this episode is deleted, for the reason given."""


def _why(error: OSError) -> str:
    return error.strerror or str(error) or type(error).__name__


class Cleaner:
    def __init__(
        self,
        candidates: Callable[[], Sequence[Candidate]],
        folder_of: Callable[[DueEpisode], EpisodeFolder],
        record: Record,
        clock: Callable[[], datetime],
        checkpoint: Callable[[], None],
    ) -> None:
        """`checkpoint` is called between two files and raises to stop there."""
        self._candidates = candidates
        self._folder_of = folder_of
        self._record = record
        self._clock = clock
        self._checkpoint = checkpoint

    def plan(self) -> Plan:
        """What `clean` would delete now. Changes nothing."""
        plan = Plan()
        for episode in self._due():
            try:
                files = self._files(episode, self._folder_of(episode))
            except _LeaveAlone as left:
                plan.left_alone.append(LeftAlone(episode, str(left)))
                continue
            if files:
                plan.episodes.append(EpisodePlan(episode, tuple(files)))
        return plan

    def clean(self) -> Report:
        report = Report()
        for episode in self._due():
            self._checkpoint()
            try:
                self._clean_episode(episode, report)
            except _LeaveAlone as left:
                report.left_alone.append(LeftAlone(episode, str(left)))
        return report

    def _due(self) -> list[DueEpisode]:
        return due_episodes(self._candidates(), self._clock())

    def _files(self, episode: DueEpisode, folder: EpisodeFolder) -> list[FoundFile]:
        if episode.reason_to_leave:
            raise _LeaveAlone(episode.reason_to_leave)
        try:
            if reason := folder.reason_to_leave():
                raise _LeaveAlone(reason)
            return folder.intermediate_files()
        except OSError as error:
            raise _LeaveAlone(f"its folder cannot be read: {_why(error)}") from None

    def _clean_episode(self, episode: DueEpisode, report: Report) -> None:
        folder = self._folder_of(episode)
        # Looked at first without the lock: the folders above it must be no
        # links, and an episode with nothing to delete needs none.
        if not self._files(episode, folder):
            return
        try:
            with folder.lock():
                # Listed again, as it may have changed before the lock was held.
                if files := self._files(episode, folder):
                    self._delete(episode, folder, files, report)
        except Locked:
            raise _LeaveAlone("another process is working on its serial") from None
        except OSError as error:
            raise _LeaveAlone(f"its serial cannot be locked: {_why(error)}") from None

    def _delete(
        self,
        episode: DueEpisode,
        folder: EpisodeFolder,
        files: Sequence[FoundFile],
        report: Report,
    ) -> None:
        try:
            self._record.started(self._clock(), episode, files)
        except OSError as error:
            raise _LeaveAlone(
                f"the cleanup record cannot be written: {_why(error)}"
            ) from None
        deleted: list[FoundFile] = []
        failed: list[FailedFile] = []
        try:
            for file in files:
                self._checkpoint()
                try:
                    if folder.delete(file):
                        deleted.append(file)
                except OSError as error:
                    failed.append(FailedFile(file.path, _why(error)))
        finally:
            report.failed.extend(failed)
            self._finish(episode, deleted, failed, report)

    def _finish(
        self,
        episode: DueEpisode,
        deleted: Sequence[FoundFile],
        failed: Sequence[FailedFile],
        report: Report,
    ) -> None:
        try:
            self._record.finished(self._clock(), episode, deleted, failed)
        # The files are gone already, and the other episodes still follow.
        except OSError as error:
            report.failed.append(
                FailedFile("cleanup.jsonl", f"no finished line: {_why(error)}")
            )
