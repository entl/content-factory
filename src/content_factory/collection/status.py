"""Where each source of the collection stands, for whoever asks."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from content_factory.collection import rules
from content_factory.collection.ports import CollectionStore, Failures, Source


class SourceState(StrEnum):
    OFF = "off"  # a setting is missing
    FAILING = "failing"
    OK = "ok"
    NOT_CHECKED = "not_checked"  # due, with no attempt known since the start
    NOT_RUNNING = "not_running"  # this process runs no collection


@dataclass(frozen=True)
class SourceStatus:
    name: str
    state: SourceState
    newest: datetime | None  # when the newest saved collection was made
    next_due: datetime | None  # None: there is no such time, or it never collected
    missing_setting: str | None = None  # its name, when off
    failure: str | None = None  # why, when failing


class CollectionStatus:
    def __init__(
        self,
        sources: Sequence[Source],
        store: CollectionStore,
        clock: Callable[[], datetime],
        failures: Failures | None,
    ) -> None:
        """`failures` is None when this process runs no collection."""
        self._sources = sources
        self._store = store
        self._clock = clock
        self._failures = failures

    def of_sources(self) -> list[SourceStatus]:
        now = self._clock()
        return [self._of(source, now) for source in self._sources]

    def fingerprint(self) -> str:
        """Differs after every change of where a source stands."""
        return repr(self.of_sources())

    def _of(self, source: Source, now: datetime) -> SourceStatus:
        name = source.name
        newest = self._newest_time(name, now)
        if self._failures is None:
            return SourceStatus(name, SourceState.NOT_RUNNING, newest, None)
        setting = source.missing_setting()
        if setting is not None:
            return SourceStatus(
                name, SourceState.OFF, newest, None, missing_setting=setting
            )
        failure = self._failures.failure(name)
        if failure is not None:
            retry = failure.at + rules.RETRY_AFTER
            return SourceStatus(
                name, SourceState.FAILING, newest, retry, failure=failure.reason
            )
        state = (
            SourceState.NOT_CHECKED
            if rules.is_due(now, newest, None)
            else SourceState.OK
        )
        due = None if newest is None else newest + rules.DUE_AFTER
        return SourceStatus(name, state, newest, due)

    def _newest_time(self, source: str, now: datetime) -> datetime | None:
        # The collection meets the same error and reports the source as failing.
        try:
            return self._store.newest_time(source, now)
        except OSError:
            return None
