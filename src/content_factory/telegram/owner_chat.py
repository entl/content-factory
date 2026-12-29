"""The owner's private chat. Every message about an item is recorded at once."""

import threading

from content_factory.storage.records import BotChat, TelegramMessage
from content_factory.storage.repositories import OpenStore
from content_factory.telegram.client import (
    Buttons,
    FileKind,
    Markup,
    Stopped,
    TelegramClient,
)
from content_factory.telegram.items import Item, message_about


class OwnerChat:
    """Raises Stopped instead of sending once the bot is told to stop."""

    def __init__(
        self,
        client: TelegramClient,
        open_store: OpenStore,
        owner_id: int,
        stop: threading.Event,
    ) -> None:
        self._client = client
        self._open_store = open_store
        self._stop = stop
        # A private chat has its user's id.
        self.key = BotChat(client.bot_id, owner_id)

    def say(self, text: str) -> None:
        """A message nothing needs to remember."""
        self._client.send_message(self._chat_id(), text)

    def send(self, item: Item, text: str, markup: Markup | None = None) -> None:
        message_id = self._client.send_message(self._chat_id(), text, markup)
        self._record(item, message_id, has_buttons=False)

    def send_with_buttons(self, item: Item, text: str, buttons: Buttons) -> None:
        message_id = self._client.send_message(self._chat_id(), text, buttons)
        self._record(item, message_id, has_buttons=True)

    def send_file(
        self, item: Item, kind: FileKind, name: str, content: bytes, caption: str
    ) -> None:
        message_id = self._client.send_file(
            self._chat_id(), kind, name, content, caption
        )
        self._record(item, message_id, has_buttons=False)

    def edit(self, message_id: int, text: str) -> None:
        self._client.edit_message(self._chat_id(), message_id, text)

    def find(self, message_id: int) -> TelegramMessage | None:
        with self._open_store() as store:
            return store.telegram_messages.find(self.key, message_id)

    def _chat_id(self) -> int:
        if self._stop.is_set():
            raise Stopped
        return self.key.chat_id

    def _record(self, item: Item, message_id: int, *, has_buttons: bool) -> None:
        message = message_about(item, self.key, message_id, has_buttons=has_buttons)
        with self._open_store() as store:
            store.telegram_messages.record(message)
