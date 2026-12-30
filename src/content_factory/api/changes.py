"""Tells every listener that something changed, by reading until it differs."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from enum import Enum, auto

from content_factory.api.views import WorkerState
from content_factory.errors import StorageError
from content_factory.storage.repositories import OpenStore

POLL_SECONDS = 2.0

_log = logging.getLogger(__name__)


class Signal(Enum):
    CHANGED = auto()
    QUIET = auto()  # nothing changed for a while


class Fingerprint:
    """Differs after every change of what is stored, of the worker's state or of
    what else is watched.
    """

    def __init__(
        self,
        open_store: OpenStore,
        worker: Callable[[], WorkerState],
        *watched: Callable[[], str],
    ) -> None:
        self._open_store = open_store
        self._worker = worker
        self._watched = watched

    def __call__(self) -> str:
        with self._open_store() as store:
            stored = store.changes.fingerprint()
        watched = " ".join(read() for read in self._watched)
        return f"{stored} {self._worker()} {watched}"


class ChangeFeed:
    """One poller for all listeners, running only while there are any."""

    def __init__(self, read: Callable[[], str], interval: float = POLL_SECONDS) -> None:
        self._read = read
        self._interval = interval
        self._listeners: set[asyncio.Event] = set()
        self._poller: asyncio.Task[None] | None = None
        self._first_reading = asyncio.Event()
        self._closed = False

    async def listen(self, quiet_after: float) -> AsyncIterator[Signal]:
        """`CHANGED` at once and after every change, `QUIET` when nothing
        happened for `quiet_after` seconds; ends when the feed is closed.
        """
        wake = asyncio.Event()
        self._join(wake)
        try:
            # What changes after the listener first looks is compared with this.
            await self._first_reading.wait()
            signal = Signal.CHANGED
            while not self._closed:
                yield signal
                try:
                    async with asyncio.timeout(quiet_after):
                        await wake.wait()
                except TimeoutError:
                    signal = Signal.QUIET
                else:
                    wake.clear()
                    signal = Signal.CHANGED
        finally:
            self._leave(wake)

    def close(self) -> None:
        """End every listener, so that the server can stop."""
        self._closed = True
        self._first_reading.set()
        for wake in self._listeners:
            wake.set()

    def _join(self, wake: asyncio.Event) -> None:
        self._listeners.add(wake)
        if self._poller is None:
            self._first_reading.clear()
            if self._closed:
                self._first_reading.set()
            self._poller = asyncio.create_task(self._poll())

    def _leave(self, wake: asyncio.Event) -> None:
        self._listeners.discard(wake)
        if not self._listeners and self._poller is not None:
            self._poller.cancel()
            self._poller = None

    async def _poll(self) -> None:
        last: str | None = None
        while True:
            try:
                current = await asyncio.to_thread(self._read)
            except StorageError as error:
                _log.warning("reading for changes failed: %s", type(error).__name__)
            else:
                # The very first reading only sets what later ones are compared
                # with; after a failed one, listeners have looked already.
                looked = last is not None or self._first_reading.is_set()
                if looked and current != last:
                    for wake in self._listeners:
                        wake.set()
                last = current
            self._first_reading.set()
            await asyncio.sleep(self._interval)


async def server_sent_events(
    feed: ChangeFeed, quiet_after: float = 10.0
) -> AsyncIterator[bytes]:
    """The body of a `text/event-stream`; a comment keeps a quiet one open."""
    async for signal in feed.listen(quiet_after):
        if signal is Signal.CHANGED:
            yield b"event: changed\ndata: \n\n"
        else:
            yield b": quiet\n\n"
