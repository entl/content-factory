"""The daily backup that runs while `serve` does."""

import logging
import threading
from collections.abc import Callable
from datetime import datetime

from content_factory.background import BackgroundLoop, Check, Stopped
from content_factory.backup import rules
from content_factory.backup.backup_folder import Busy
from content_factory.backup.notices import Notices, Problem

_log = logging.getLogger(__name__)


class ScheduledBackups:
    def __init__(
        self,
        take: Callable[[], object],
        newest_good: Callable[[datetime], datetime | None],
        notices: Notices,
        clock: Callable[[], datetime],
    ) -> None:
        """`newest_good` gives the latest time, not after the given one, at which
        a good backup was made.
        """
        self._take = take
        self._newest_good = newest_good
        self._notices = notices
        self._clock = clock
        self._failed_at: datetime | None = None

    def run(self) -> None:
        now = self._clock()
        newest = self._look_for_newest(now)
        if self._failed_at and newest and newest > self._failed_at:
            self._succeeded()  # somebody's `backup` command
        if rules.is_due(now, newest, self._failed_at):
            try:
                self._take()
            except Busy:
                return
            except Stopped:
                raise
            # Whatever it was, `serve` goes on and the owner is told.
            except Exception as error:  # noqa: BLE001
                self._failed_at = now
                _log.warning("the backup failed: %s", error)
            else:
                self._succeeded()
        if self._failed_at:
            self._notices.report(Problem.FAILED, newest)

    def _succeeded(self) -> None:
        self._failed_at = None
        self._notices.clear()

    def _look_for_newest(self, now: datetime) -> datetime | None:
        try:
            return self._newest_good(now)
        except OSError:  # a folder that cannot be read; the backup says why
            return None


class NoBackupFolder:
    def __init__(self, notices: Notices) -> None:
        self._notices = notices

    def run(self) -> None:
        self._notices.report(Problem.NOT_SET, None)


class DailyBackup(BackgroundLoop):
    def __init__(self, check: Check, stop: threading.Event) -> None:
        super().__init__(check, stop, "backup")
