"""When `serve` collects: each source at its start, then daily."""

import logging
import threading
from collections.abc import Callable, Sequence
from datetime import datetime

from content_factory.background import Stopped
from content_factory.collection import rules
from content_factory.collection.items import Collection, PreviousCollection
from content_factory.collection.ports import (
    CollectionStore,
    Failure,
    Source,
    SourceError,
    UnusableCollection,
)

_log = logging.getLogger(__name__)


class ScheduledCollection:
    def __init__(
        self,
        sources: Sequence[Source],
        store: CollectionStore,
        clock: Callable[[], datetime],
        checkpoint: Callable[[], None],
    ) -> None:
        self._sources = sources
        self._store = store
        self._clock = clock
        self._checkpoint = checkpoint
        # The API's threads read these while the collection's thread writes.
        self._failures: dict[str, Failure] = {}
        self._failures_lock = threading.Lock()
        self._said_missing: set[str] = set()

    def failure(self, source: str) -> Failure | None:
        with self._failures_lock:
            return self._failures.get(source)

    def run(self) -> None:
        self._delete_expired()
        for source in self._sources:
            self._checkpoint()
            setting = source.missing_setting()
            if setting is None:
                self._collect_if_due(source)
            else:
                self._say_missing(source.name, setting)

    def _delete_expired(self) -> None:
        try:
            failed = self._store.delete_expired(self._clock())
        except OSError as error:
            failed = [type(error).__name__]
        for reason in failed:
            _log.warning("old collected data was not deleted: %s", reason)

    def _say_missing(self, name: str, setting: str) -> None:
        if name not in self._said_missing:
            self._said_missing.add(name)
            _log.info("%s is not collected: %s is not set", name, setting)

    def _collect_if_due(self, source: Source) -> None:
        now = self._clock()
        try:
            newest = self._store.newest_time(source.name, now)
            failure = self.failure(source.name)
            failed_at = None if failure is None else failure.at
            if not rules.is_due(now, newest, failed_at):
                return
            self._collect(source, now)
        except Stopped:
            raise
        except SourceError as error:
            self._failed(source.name, now, str(error))
        # Whatever it was, the other sources and `serve` go on. Only the class is
        # named: a message could repeat what a stranger sent.
        except Exception as error:  # noqa: BLE001
            self._failed(source.name, now, type(error).__name__)
        else:
            with self._failures_lock:
                self._failures.pop(source.name, None)

    def _collect(self, source: Source, now: datetime) -> None:
        previous = self._previous(source.name, now)
        items = source.collect(previous, self._checkpoint)
        # `serve` may have been stopped during the last request.
        self._checkpoint()
        entries = rules.with_growth(items, previous if source.shows_growth else None)
        self._store.save(Collection(source.name, now, source.attribution, entries))
        _log.info("collected %d items from %s", len(entries), source.name)

    def _previous(self, name: str, now: datetime) -> PreviousCollection | None:
        try:
            return self._store.newest(name, now)
        except UnusableCollection as error:
            _log.warning("the previous collection %s cannot be used", error)
            return None

    def _failed(self, name: str, now: datetime, reason: str) -> None:
        with self._failures_lock:
            self._failures[name] = Failure(now, reason)
        _log.warning("the collection from %s failed: %s", name, reason)
