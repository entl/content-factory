"""What the bot needs from Telegram, and how a request can fail."""

from dataclasses import dataclass
from typing import Literal, Protocol

FileKind = Literal["photo", "video", "document"]


@dataclass(frozen=True)
class Button:
    label: str
    data: str  # what a tap sends back


@dataclass(frozen=True)
class Buttons:
    """Rows of buttons under the message."""

    rows: tuple[tuple[Button, ...], ...]


@dataclass(frozen=True)
class AskForReply:
    """Makes the owner's app start a reply to the message."""


Markup = Buttons | AskForReply


class TelegramError(Exception):
    """A failed request. The message holds no token, address or description."""

    def __init__(self, method: str, detail: str) -> None:
        super().__init__(f"{method}: {detail}")


class Unreachable(TelegramError):
    """No connection could be made, so nothing was sent."""


class Broken(TelegramError):
    """The connection was lost, timed out or got a server error."""


class TooManyRequests(TelegramError):
    def __init__(self, method: str, retry_after: int) -> None:
        super().__init__(method, "HTTP 429")
        self.retry_after = retry_after


class TokenRefused(TelegramError):
    pass


class Conflict(TelegramError):
    """Another program or a webhook gets this bot's updates."""


class Rejected(TelegramError):
    """Telegram refused this particular request."""

    def __init__(self, method: str, status: int) -> None:
        super().__init__(method, f"HTTP {status}")
        self.status = status


OPEN_THE_BOT = "The owner must open the bot and press Start."


class Stopped(Exception):
    """The bot was told to stop in the middle of its work."""


class TelegramClient(Protocol):
    """Every method raises TelegramError when it fails."""

    @property
    def bot_id(self) -> str: ...

    def get_updates(self, offset: int | None) -> list[object]:
        """Wait a while for updates; `offset` confirms those before it."""
        ...

    def send_message(
        self, chat_id: int, text: str, markup: Markup | None = None
    ) -> int:
        """The new message's id."""
        ...

    def send_file(
        self, chat_id: int, kind: FileKind, name: str, content: bytes, caption: str
    ) -> int:
        """The new message's id."""
        ...

    def edit_message(self, chat_id: int, message_id: int, text: str) -> None:
        """Replace the text and remove the buttons."""
        ...

    def answer_tap(self, tap_id: str, text: str) -> None: ...
