"""When `serve` cleans up: at its start, then daily."""

import logging
from collections.abc import Callable
from datetime import datetime

from content_factory.background import Stopped
from content_factory.cleanup.cleaner import Report
from content_factory.cleanup.rules import RETRY_AFTER, RUN_EVERY

_log = logging.getLogger(__name__)


class ScheduledCleanup:
    def __init__(
        self, clean: Callable[[], Report], clock: Callable[[], datetime]
    ) -> None:
        self._clean = clean
        self._clock = clock
        self._next: datetime | None = None

    def run(self) -> None:
        now = self._clock()
        if self._next and now < self._next:
            return
        try:
            report = self._clean()
        except Stopped:
            raise
        # Whatever it was, `serve` goes on and the cleanup is tried again.
        except Exception as error:  # noqa: BLE001
            self._next = now + RETRY_AFTER
            _log.warning("the cleanup failed: %s", error)
            return
        self._next = now + RUN_EVERY
        for left in report.left_alone:
            _log.warning(
                "cleanup left %s %s alone: %s",
                left.episode.slug,
                left.episode.episode_id,
                left.reason,
            )
        for failed in report.failed:
            _log.warning("cleanup: %s: %s", failed.path, failed.reason)
