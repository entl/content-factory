"""Telling the owner that there is no backup, without telling it over and over."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Protocol

_REPEAT_AFTER = timedelta(hours=24)
_RESEND_AFTER = timedelta(minutes=5)
_log = logging.getLogger(__name__)


class Problem(StrEnum):
    """The fixed wording; nothing else about a problem is ever sent."""

    FAILED = "a backup failed."
    NOT_SET = "no backups are made, because BACKUP_DIR is not set."


class NotSent(Exception):
    """The notice did not go out."""


class NoticeSender(Protocol):
    def send(self, text: str) -> None:
        """Raises NotSent."""
        ...


class NoticeRecord(Protocol):
    """When the last notice went out, kept across runs."""

    def sent_at(self) -> datetime | None: ...

    def record(self, sent_at: datetime) -> None:
        """Raises OSError."""
        ...

    def clear(self) -> None:
        """Raises OSError."""
        ...


def _text(problem: Problem, last_good: datetime | None) -> str:
    last = (
        "There is no good backup."
        if last_good is None
        else f"Last good backup: {last_good.astimezone(UTC):%Y-%m-%d %H:%M} UTC."
    )
    return f"Content factory: {problem} {last}"


class Notices:
    def __init__(
        self,
        sender: NoticeSender,
        record: NoticeRecord,
        clock: Callable[[], datetime],
    ) -> None:
        self._sender = sender
        self._record = record
        self._clock = clock
        self._refused_at: datetime | None = None
        self._unrecorded: datetime | None = None  # sent, but not written down

    def report(self, problem: Problem, last_good: datetime | None) -> None:
        """Send a notice unless one went out, or failed to, a short while ago."""
        now = self._clock()
        if self._within(self._record.sent_at() or self._unrecorded, now, _REPEAT_AFTER):
            return
        if self._within(self._refused_at, now, _RESEND_AFTER):
            return
        try:
            self._sender.send(_text(problem, last_good))
        except NotSent:
            self._refused_at = now
            return
        try:
            self._record.record(now)
        except OSError as error:
            self._unrecorded = now
            _log.warning("the time of the notice was not saved: %s", error.strerror)

    def clear(self) -> None:
        """A good backup ends the problem: the next one is reported at once."""
        self._refused_at = self._unrecorded = None
        try:
            self._record.clear()
        except OSError as error:
            _log.warning("the backup notice was not cleared: %s", error.strerror)

    @staticmethod
    def _within(since: datetime | None, now: datetime, span: timedelta) -> bool:
        # A time after now, from a clock that was set back, holds nothing up.
        return since is not None and since <= now < since + span
