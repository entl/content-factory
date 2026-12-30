"""What a message is about, and what its buttons send back."""

from dataclasses import dataclass
from typing import Literal

from content_factory.storage.records import BotChat, NewTelegramMessage

Action = Literal["approve", "reject", "changes", "published"]


@dataclass(frozen=True)
class DecisionItem:
    id: int


@dataclass(frozen=True)
class DraftItem:
    id: int  # the publication's


@dataclass(frozen=True)
class WaitItem:
    """A serial's wait for a design, told in a message without buttons."""

    id: int  # the design tie's


Item = DecisionItem | DraftItem | WaitItem


def message_about(
    item: Item, chat: BotChat, message_id: int, *, has_buttons: bool
) -> NewTelegramMessage:
    return NewTelegramMessage(
        bot_id=chat.bot_id,
        chat_id=chat.chat_id,
        message_id=message_id,
        has_buttons=has_buttons,
        decision_id=item.id if isinstance(item, DecisionItem) else None,
        publication_id=item.id if isinstance(item, DraftItem) else None,
        design_tie_id=item.id if isinstance(item, WaitItem) else None,
    )


def item_of(message: NewTelegramMessage) -> Item:
    if message.decision_id is not None:
        return DecisionItem(message.decision_id)
    if message.publication_id is not None:
        return DraftItem(message.publication_id)
    assert message.design_tie_id is not None  # the table allows nothing else
    return WaitItem(message.design_tie_id)


def button_data(action: Action, item: Item) -> str:
    return f"{action}:{item.id}"


def read_button_data(data: str) -> tuple[Action, DecisionItem | DraftItem] | None:
    action, _, number = data.partition(":")
    if not (number.isascii() and number.isdigit() and len(number) < 19):
        return None
    match action:
        case "approve" | "reject" | "changes":
            return action, DecisionItem(int(number))
        case "published":
            return action, DraftItem(int(number))
    return None
