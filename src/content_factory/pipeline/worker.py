"""Runs the pipeline again and again until told to stop."""

import logging
import threading
from datetime import datetime
from typing import Protocol

from content_factory.errors import StorageError
from content_factory.pipeline.pipeline import PipelineBusy

PAUSE_SECONDS = 5.0

_log = logging.getLogger(__name__)


class Runnable(Protocol):
    def run(self) -> datetime | None: ...


def work(
    pipeline: Runnable, stop: threading.Event, pause: float = PAUSE_SECONDS
) -> None:
    """Each run picks up the ideas and answers any process saved since the last.

    A failure that may pass is tried again; any other ends the loop.
    """
    while not stop.is_set():
        try:
            pipeline.run()
        except (PipelineBusy, StorageError) as error:
            _log.warning("the pipeline will be run again: %s", type(error).__name__)
        stop.wait(pause)
