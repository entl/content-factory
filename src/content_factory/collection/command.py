"""Wires the daily collection of `serve`."""

import logging
import threading
import time
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from content_factory.background import BackgroundLoop, checkpoint_of
from content_factory.collection import google_trends, hacker_news, youtube
from content_factory.collection.fetch import HttpsHost
from content_factory.collection.ports import Source
from content_factory.collection.schedule import ScheduledCollection
from content_factory.collection.status import CollectionStatus
from content_factory.collection.store import DiskCollectionStore
from content_factory.settings import YOUTUBE_API_KEY, Secret, is_set, load_settings


def sources() -> list[Source]:
    """Every source that is collected; a new one gets an entry here."""
    return [
        hacker_news.HackerNews(HttpsHost(hacker_news.HOST), time.sleep),
        google_trends.GoogleTrends(HttpsHost(google_trends.HOST)),
        youtube.YouTube(HttpsHost(youtube.HOST), _youtube_key()),
    ]


def _youtube_key() -> Secret | None:
    if not is_set(YOUTUBE_API_KEY):
        return None
    return load_settings(YOUTUBE_API_KEY)[YOUTUBE_API_KEY]


@dataclass(frozen=True)
class Collection:
    """The collection of one `serve`: what runs it and what says where it stands."""

    status: CollectionStatus
    running: AbstractContextManager[object]  # collects while its block is open


def daily_collection(data_dir: Path) -> Collection:
    """What `serve` runs beside the web server."""
    # `serve` shows warnings only; what was collected is to be seen as well.
    logging.getLogger(__package__).setLevel(logging.INFO)
    stop = threading.Event()
    collected = sources()
    store = DiskCollectionStore(data_dir)
    clock = partial(datetime.now, UTC)
    scheduled = ScheduledCollection(collected, store, clock, checkpoint_of(stop))
    return Collection(
        CollectionStatus(collected, store, clock, scheduled),
        BackgroundLoop(scheduled, stop, "collection"),
    )


def no_collection(data_dir: Path) -> Collection:
    """For a `serve` that collects nothing; what was saved before is still told."""
    status = CollectionStatus(
        sources(), DiskCollectionStore(data_dir), partial(datetime.now, UTC), None
    )
    return Collection(status, nullcontext())
