"""Fetches updates and confirms each one only after it was handled."""

import logging
import threading

from content_factory.errors import StorageError
from content_factory.telegram.answers import Answers
from content_factory.telegram.client import (
    OPEN_THE_BOT,
    Rejected,
    Stopped,
    TelegramClient,
    TokenRefused,
)
from content_factory.telegram.updates import OwnerUpdates, update_id

_log = logging.getLogger(__name__)


class Inbox:
    def __init__(
        self,
        client: TelegramClient,
        reader: OwnerUpdates,
        answers: Answers,
        stop: threading.Event,
    ) -> None:
        self._client = client
        self._reader = reader
        self._answers = answers
        self._stop = stop
        # Not saved: Telegram keeps what was never confirmed.
        self._offset: int | None = None

    def receive(self) -> None:
        for update in self._client.get_updates(self._offset):
            if self._stop.is_set():
                return
            self._handle(update)
            number = update_id(update)
            if number is not None:
                self._offset = number + 1

    def _handle(self, update: object) -> None:
        try:
            read = self._reader.read(update)
            if read is not None:
                self._answers.handle(read)
        except (Stopped, TokenRefused, StorageError):
            raise  # left unconfirmed, so it comes again
        except Rejected as error:
            # 403 is about the chat; a 400 may only be a tap that expired.
            hint = f" {OPEN_THE_BOT}" if error.status == 403 else ""
            _log.warning("Skipped an update (%s).%s", error, hint)
        except Exception as error:  # noqa: BLE001 - one must not block later ones
            _log.warning("Skipped an update: %s", type(error).__name__)
