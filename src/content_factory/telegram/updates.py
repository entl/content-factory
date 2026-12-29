"""What Telegram reports, reduced to what the owner did.

Nothing else is allowed to reach the rest of the bot: this is the only check of
who is answering.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Tap:
    tap_id: str
    message_id: int
    data: str


@dataclass(frozen=True)
class Message:
    text: str | None
    reply_to: int | None  # the message id it replies to


class MalformedUpdate(Exception):
    pass


def update_id(update: object) -> int | None:
    number = update.get("update_id") if isinstance(update, dict) else None
    return number if isinstance(number, int) else None


class OwnerUpdates:
    def __init__(self, owner_id: int) -> None:
        self._owner_id = owner_id

    def read(self, update: object) -> Tap | Message | None:
        """None for anything but the owner in their private chat with the bot."""
        if not isinstance(update, dict):
            raise MalformedUpdate
        tap = update.get("callback_query")
        if tap is not None:
            return self._tap(tap)
        message = update.get("message")
        if message is not None:
            return self._message(message)
        raise MalformedUpdate

    def _tap(self, tap: Any) -> Tap | None:
        if not isinstance(tap, dict):
            raise MalformedUpdate
        message = tap.get("message")
        if not (isinstance(message, dict) and self._from_owner(tap, message)):
            return None
        tap_id, message_id = tap.get("id"), message.get("message_id")
        data = tap.get("data")
        if not (isinstance(tap_id, str) and isinstance(message_id, int)):
            raise MalformedUpdate
        return Tap(tap_id, message_id, data if isinstance(data, str) else "")

    def _message(self, message: Any) -> Message | None:
        if not isinstance(message, dict):
            raise MalformedUpdate
        if not self._from_owner(message, message):
            return None
        text = message.get("text")
        reply = message.get("reply_to_message")
        reply_to = reply.get("message_id") if isinstance(reply, dict) else None
        return Message(
            text if isinstance(text, str) else None,
            reply_to if isinstance(reply_to, int) else None,
        )

    def _from_owner(self, sent: dict[str, Any], message: dict[str, Any]) -> bool:
        sender, chat = sent.get("from"), message.get("chat")
        return (
            isinstance(sender, dict)
            and isinstance(chat, dict)
            and sender.get("id") == self._owner_id
            and chat.get("id") == self._owner_id
            and chat.get("type") == "private"
        )
