"""Waiting out Telegram's rate limit, whatever the request."""

import logging
import threading
from collections.abc import Callable

from content_factory.telegram.client import (
    FileKind,
    Markup,
    Stopped,
    TelegramClient,
    TooManyRequests,
)

_log = logging.getLogger(__name__)


class RateLimited:
    """A client that repeats a refused request after the time Telegram gives."""

    def __init__(self, client: TelegramClient, stop: threading.Event) -> None:
        self._client = client
        self._stop = stop

    @property
    def bot_id(self) -> str:
        return self._client.bot_id

    def get_updates(self, offset: int | None) -> list[object]:
        return self._patiently(lambda: self._client.get_updates(offset))

    def send_message(
        self, chat_id: int, text: str, markup: Markup | None = None
    ) -> int:
        return self._patiently(lambda: self._client.send_message(chat_id, text, markup))

    def send_file(
        self, chat_id: int, kind: FileKind, name: str, content: bytes, caption: str
    ) -> int:
        return self._patiently(
            lambda: self._client.send_file(chat_id, kind, name, content, caption)
        )

    def edit_message(self, chat_id: int, message_id: int, text: str) -> None:
        self._patiently(lambda: self._client.edit_message(chat_id, message_id, text))

    def answer_tap(self, tap_id: str, text: str) -> None:
        self._patiently(lambda: self._client.answer_tap(tap_id, text))

    def _patiently[Result](self, request: Callable[[], Result]) -> Result:
        while True:
            try:
                return request()
            except TooManyRequests as error:
                _log.warning(
                    "Telegram: %s, waiting %d seconds", error, error.retry_after
                )
                if self._stop.wait(error.retry_after):
                    raise Stopped from None
