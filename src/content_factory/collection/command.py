"""Wires the daily collection of `serve`."""

import logging
import threading
import time
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from content_factory.background import BackgroundLoop, checkpoint_of
from content_factory.collection import google_trends, hacker_news, youtube
from content_factory.collection.fetch import HttpsHost
from content_factory.collection.ports import Source
from content_factory.collection.schedule import ScheduledCollection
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


def daily_collection(data_dir: Path) -> BackgroundLoop:
    """What `serve` runs beside the web server."""
    # `serve` shows warnings only; what was collected is to be seen as well.
    logging.getLogger(__package__).setLevel(logging.INFO)
    stop = threading.Event()
    scheduled = ScheduledCollection(
        sources(),
        DiskCollectionStore(data_dir),
        partial(datetime.now, UTC),
        checkpoint_of(stop),
    )
    return BackgroundLoop(scheduled, stop, "collection")
