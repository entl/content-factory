"""Waits between retries, and says once what is wrong."""

import logging

from content_factory.errors import StorageError
from content_factory.telegram.client import Conflict, TelegramError

LONGEST_WAIT_SECONDS = 30

_log = logging.getLogger(__name__)


def _problem(error: TelegramError | StorageError) -> str:
    if isinstance(error, StorageError):
        return "Database error"
    if isinstance(error, Conflict):
        return "Another program or a webhook is using this bot"
    return "Lost the connection to Telegram"


class Outage:
    def __init__(self) -> None:
        self._problem: str | None = None
        self._wait = 0

    def failed(self, error: TelegramError | StorageError) -> int:
        """How long to wait before the next try."""
        problem = _problem(error)
        if problem != self._problem:
            self._problem = problem
            # A StorageError is shown by type only.
            detail = (
                type(error).__name__ if isinstance(error, StorageError) else str(error)
            )
            _log.warning("%s (%s). Retrying.", problem, detail)
        self._wait = min(self._wait * 2 or 1, LONGEST_WAIT_SECONDS)
        return self._wait

    def over(self) -> None:
        if self._problem is not None:
            _log.warning("Working again after: %s.", self._problem)
        self._problem = None
        self._wait = 0
