"""The daily backup that runs while `serve` does."""

import logging
import threading
from collections.abc import Callable
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self

from content_factory.backup import rules
from content_factory.backup.backup_folder import Busy
from content_factory.backup.notices import Notices, Problem

CHECK_SECONDS = 60
# Longer waits are a hanging drive or notice, which must not keep `serve` open.
_STOP_SECONDS = 5
_log = logging.getLogger(__name__)


class Stopped(Exception):
    """`serve` is ending, in the middle of a backup."""


class Check(Protocol):
    def run(self) -> None:
        """Do what is due now."""
        ...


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


class DailyBackup:
    """Checks from entering its block until it is left."""

    def __init__(self, check: Check, stop: threading.Event) -> None:
        """Setting `stop` must make a running check raise `Stopped`."""
        self._check = check
        self._stop = stop
        self._thread = threading.Thread(target=self._repeat, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._stop.set()
        self._thread.join(_STOP_SECONDS)

    def _repeat(self) -> None:
        while not self._stop.is_set():
            try:
                self._check.run()
            except Stopped:
                return
            # The thread must live on to try again.
            except Exception as error:  # noqa: BLE001
                _log.warning("the backup check failed: %s", type(error).__name__)
            self._stop.wait(CHECK_SECONDS)
