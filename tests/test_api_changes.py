"""Noticing changes made by any connection, for the event stream."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from collection_fakes import FakeSource
from pipeline_fakes import Factory

from content_factory.analysis.asking import AnalysisRequests
from content_factory.api.changes import (
    ChangeFeed,
    Fingerprint,
    Signal,
    server_sent_events,
)
from content_factory.api.views import WorkerState
from content_factory.collection.ports import SourceError
from content_factory.collection.schedule import ScheduledCollection
from content_factory.collection.status import CollectionStatus
from content_factory.collection.store import DiskCollectionStore
from content_factory.errors import StorageError
from content_factory.settings import Secret
from content_factory.storage.records import (
    Answer,
    NewDecision,
    NewDesignEntry,
    NewDesignPicture,
    NewStepRun,
    NewUsage,
)

INTERVAL = 0.02
QUIET = 0.5


def test_fingerprint_follows_every_change(database: Secret, tmp_path: Path) -> None:
    factory = Factory(database, tmp_path)
    state = WorkerState.RUNNING
    read = Fingerprint(factory.open_store, lambda: state, lambda: "")
    seen = [read()]

    def changed() -> None:
        current = read()
        assert current not in seen
        seen.append(current)

    factory.submit()
    changed()
    with factory.open_store() as store:
        run = store.step_runs.start(NewStepRun(step="idea", round=2))
    changed()
    with factory.open_store() as store:
        store.step_runs.mark_waiting(run.id, "plan")
    changed()
    with factory.open_store() as store:
        decision = store.decisions.open(
            NewDecision(kind="approval", subject="s", reason="r")
        )
    changed()
    factory.decisions.answer(
        decision.id, Answer(answer="approve", answered_via="telegram")
    )
    changed()
    with factory.open_store() as store:
        store.usage.record(
            NewUsage(
                provider="p",
                request_id="1",
                requested_at=factory.clock(),
                key="k",
                estimate=1,
            )
        )
    changed()
    assert read() == seen[-1]
    state = WorkerState.STOPPED
    changed()
    AnalysisRequests(factory.open_store, factory.clock, scheduled=True).request()
    changed()
    with factory.open_store() as store:
        analysis = store.analyses.unfinished()
        assert analysis is not None
        store.analyses.start(analysis.id)
    changed()


def test_fingerprint_follows_a_failing_source(database: Secret, tmp_path: Path) -> None:
    factory = Factory(database, tmp_path)
    source = FakeSource("news")
    store = DiskCollectionStore(factory.data_dir)
    collection = ScheduledCollection([source], store, factory.clock, lambda: None)
    status = CollectionStatus([source], store, factory.clock, collection)
    read = Fingerprint(
        factory.open_store, lambda: WorkerState.RUNNING, status.fingerprint
    )
    before = read()

    source.failure = SourceError("made up")
    collection.run()
    failing = read()
    source.failure = None
    factory.clock.advance(3600)
    collection.run()

    assert len({before, failing, read()}) == 3


class Source:
    def __init__(self) -> None:
        self.value = "a"
        self.failing = False
        self.reads = 0

    def __call__(self) -> str:
        self.reads += 1
        if self.failing:
            raise StorageError("down")
        return self.value


async def following(events: AsyncIterator[Signal]) -> Signal:
    async with asyncio.timeout(10):
        return await anext(events)


def test_feed_tells_of_changes_only() -> None:
    source = Source()

    async def scenario() -> None:
        feed = ChangeFeed(source, INTERVAL)
        first, second = feed.listen(QUIET), feed.listen(QUIET)
        assert await following(first) is Signal.CHANGED
        assert await following(second) is Signal.CHANGED
        assert await following(first) is Signal.QUIET
        source.value = "b"
        for events in (first, second):
            while await following(events) is not Signal.CHANGED:
                pass
        feed.close()
        for events in (first, second):
            with pytest.raises(StopAsyncIteration):
                await following(events)
        reads = source.reads
        await asyncio.sleep(INTERVAL * 5)
        assert source.reads == reads, "it went on polling without listeners"

    asyncio.run(scenario())


def test_feed_stays_open_while_reading_fails() -> None:
    source = Source()
    source.failing = True

    async def scenario() -> None:
        feed = ChangeFeed(source, INTERVAL)
        events = feed.listen(QUIET)
        assert await following(events) is Signal.CHANGED
        assert await following(events) is Signal.QUIET
        source.failing = False
        assert await following(events) is Signal.CHANGED
        source.failing = True
        assert await following(events) is Signal.QUIET
        feed.close()

    asyncio.run(scenario())


def test_server_sent_events() -> None:
    async def scenario() -> list[bytes]:
        feed = ChangeFeed(Source(), INTERVAL)
        body = server_sent_events(feed, quiet_after=QUIET)
        sent = [await anext(body), await anext(body)]
        feed.close()
        return sent + [each async for each in body]

    assert asyncio.run(scenario()) == [b"event: changed\ndata: \n\n", b": quiet\n\n"]


def test_fingerprint_follows_the_design_library(
    database: Secret, tmp_path: Path
) -> None:
    factory = Factory(database, tmp_path)
    read = Fingerprint(factory.open_store, lambda: WorkerState.RUNNING, lambda: "")
    seen = [read()]

    def changed() -> None:
        current = read()
        assert current not in seen
        seen.append(current)

    with factory.open_store() as store:
        entry = store.design_library.add(
            NewDesignEntry(design_id="paper", status="ready")
        )
    changed()
    with factory.open_store() as store:
        store.design_library.mark_ready("paper", "Paper")
    changed()
    with factory.open_store() as store:
        store.design_library.add_picture(
            NewDesignPicture(
                entry_id=entry.id,
                kind="reference",
                file_name="a.png",
                position=1,
                source="https://example.com/a",
            )
        )
    changed()
    with factory.open_store() as store:
        store.design_library.replace_stills(entry, ["still-1.jpg"])
    changed()
