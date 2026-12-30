"""What the database says the owner still has to be told."""

import logging
import threading
from collections.abc import Callable, Hashable
from datetime import timedelta
from functools import partial

from content_factory.decisions import REPEAT_AFTER
from content_factory.design_jobs.rules import has_ended
from content_factory.errors import StorageError
from content_factory.publish_confirmation import (
    Draft,
    PublishConfirmation,
    describe_draft,
)
from content_factory.storage.records import TelegramMessage
from content_factory.storage.repositories import OpenStore
from content_factory.telegram import texts
from content_factory.telegram.client import (
    OPEN_THE_BOT,
    Broken,
    Button,
    Buttons,
    Rejected,
    Stopped,
    TokenRefused,
    Unreachable,
)
from content_factory.telegram.items import (
    DecisionItem,
    DraftItem,
    Item,
    WaitItem,
    button_data,
    item_of,
)
from content_factory.telegram.material_sender import MaterialSender
from content_factory.telegram.owner_chat import OwnerChat
from content_factory.telegram.places import place_of

RETRY_REFUSED_AFTER = timedelta(minutes=5)

_log = logging.getLogger(__name__)


class Postponed:
    """Items that wait before they are tried again."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._until: dict[Hashable, float] = {}

    def add(self, key: Hashable) -> None:
        self._until[key] = self._clock() + RETRY_REFUSED_AFTER.total_seconds()

    def __contains__(self, key: Hashable) -> bool:
        return self._clock() < self._until.get(key, 0.0)


class Outbox:
    def __init__(
        self,
        chat: OwnerChat,
        material: MaterialSender,
        open_store: OpenStore,
        publications: PublishConfirmation,
        postponed: Postponed,
        stop: threading.Event,
    ) -> None:
        self._chat = chat
        self._material = material
        self._open_store = open_store
        self._publications = publications
        self._postponed = postponed
        self._stop = stop
        self._broken: Broken | None = None

    def flush(self) -> Broken | None:
        """Send and edit all that is due.

        One item's lost connection or server error does not hold back the others;
        the last such error is returned so that the bot waits before going on.
        """
        self._broken = None
        self._settle()
        self._send_decisions()
        self._send_drafts()
        self._send_waits()
        return self._broken

    def _settle(self) -> None:
        with self._open_store() as store:
            outdated = store.telegram_messages.list_outdated(self._chat.key)
        for message in outdated:
            self._attempt(("edit", message.id), partial(self._edit, message))

    def _send_decisions(self) -> None:
        with self._open_store() as store:
            due = store.telegram_messages.list_decisions_to_send(
                self._chat.key, REPEAT_AFTER
            )
        for decision in due:
            item = DecisionItem(decision.id)
            self._attempt(item, partial(self._send_decision, item))

    def _send_drafts(self) -> None:
        with self._open_store() as store:
            sent = store.telegram_messages.publications_with_buttons(self._chat.key)
        for draft in self._publications.list_unconfirmed():
            if draft.publication_id not in sent:
                item = DraftItem(draft.publication_id)
                self._attempt(item, partial(self._send_draft, item, draft))

    def _send_waits(self) -> None:
        with self._open_store() as store:
            told = store.telegram_messages.told_waits(self._chat.key)
            waiting = store.design_ties.list_waiting()
        for wait in waiting:
            # A job that has ended ends the wait: there is nothing left to tell.
            if wait.tie_id not in told and not has_ended(wait.job_status):
                item = WaitItem(wait.tie_id)
                text = texts.design_wait(wait)
                self._attempt(item, partial(self._chat.send, item, text))

    def _attempt(self, key: Hashable, action: Callable[[], None]) -> None:
        if self._stop.is_set():
            raise Stopped
        if key in self._postponed:
            return
        try:
            action()
        except Rejected as error:
            _log.warning(
                "Telegram refused a message to the owner (%s). %s "
                "Trying again in 5 minutes or later.",
                error,
                OPEN_THE_BOT,
            )
            self._postponed.add(key)
        except Broken as error:
            self._broken = error
        except (Unreachable, TokenRefused, Stopped, StorageError):
            raise
        except Exception as error:  # noqa: BLE001 - one item must not stop the rest
            # Only the type: a message could hold the address with the token.
            _log.error("Sending failed: %s", type(error).__name__)
            self._postponed.add(key)

    def _send_decision(self, item: DecisionItem) -> None:
        # Read again: it may have been answered while others were sent.
        with self._open_store() as store:
            decision = store.decisions.get(item.id)
            if decision is None or decision.answer is not None:
                return
            place = place_of(store, decision)
        not_sent = texts.NotSent()
        if decision.material is not None:
            not_sent = self._material.send(item, decision.material)
        messages = texts.decision_messages(decision, place, not_sent)
        for text in messages.before:
            self._chat.send(item, text)
        self._chat.send_with_buttons(
            item, messages.with_buttons, _decision_buttons(item)
        )

    def _send_draft(self, item: Item, draft: Draft) -> None:
        published = Button("Published", button_data("published", item))
        buttons = Buttons(((published,),))
        self._chat.send_with_buttons(item, texts.unconfirmed_draft(draft), buttons)

    def _edit(self, message: TelegramMessage) -> None:
        try:
            self._chat.edit(message.message_id, self._settled_text(item_of(message)))
        except Rejected as error:
            # 400: the message was deleted or already reads like this.
            if error.status != 400:
                raise
        with self._open_store() as store:
            store.telegram_messages.mark_settled(message.id)

    def _settled_text(self, item: Item) -> str:
        with self._open_store() as store:
            if isinstance(item, DraftItem):
                return texts.confirmed_draft(describe_draft(store, item.id))
            decision = store.decisions.get(item.id)
            assert decision is not None  # the message refers to it
            return texts.settled_decision(decision, place_of(store, decision))


def _decision_buttons(item: DecisionItem) -> Buttons:
    verdicts = (
        Button("Approve", button_data("approve", item)),
        Button("Reject", button_data("reject", item)),
    )
    changes = Button("Request changes", button_data("changes", item))
    return Buttons((verdicts, (changes,)))
