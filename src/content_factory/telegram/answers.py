"""Acts on the owner's taps and texts."""

from content_factory.decisions import DecisionService
from content_factory.publish_confirmation import PublishConfirmation
from content_factory.storage.records import Answer, Decision, Verdict
from content_factory.storage.repositories import OpenStore
from content_factory.telegram import texts
from content_factory.telegram.client import AskForReply, TelegramClient
from content_factory.telegram.items import (
    DecisionItem,
    DraftItem,
    item_of,
    read_button_data,
)
from content_factory.telegram.owner_chat import OwnerChat
from content_factory.telegram.places import place_of
from content_factory.telegram.updates import Message, Tap


class Answers:
    def __init__(
        self,
        client: TelegramClient,
        chat: OwnerChat,
        open_store: OpenStore,
        decisions: DecisionService,
        publications: PublishConfirmation,
    ) -> None:
        self._client = client
        self._chat = chat
        self._open_store = open_store
        self._decisions = decisions
        self._publications = publications

    def handle(self, update: Tap | Message) -> None:
        if isinstance(update, Tap):
            # Answering the tap comes last: it expires, and must not undo or
            # hold back what the tap asked for.
            self._client.answer_tap(update.tap_id, self._tapped(update))
        else:
            self._written(update)

    def _tapped(self, tap: Tap) -> str:
        """Do what the button says and return what to show the owner."""
        button = read_button_data(tap.data)
        record = self._chat.find(tap.message_id)
        if button is None or record is None or item_of(record) != button[1]:
            return texts.OUT_OF_DATE
        action, item = button
        if isinstance(item, DraftItem):
            self._publications.confirm(item.id)
            return texts.CONFIRMED
        match action:
            case "approve":
                return self._answer(item, "approve")
            case "reject":
                return self._answer(item, "reject")
        return self._ask_for_changes(item)

    def _written(self, message: Message) -> None:
        record = None
        if message.reply_to is not None:
            record = self._chat.find(message.reply_to)
        if record is None or record.decision_id is None:
            if message.text is not None:
                self._chat.say(texts.HINT)
            return
        # The database cannot hold a NUL, and would refuse it for ever.
        instructions = (message.text or "").replace("\0", "").strip()
        if not instructions:
            self._chat.say(texts.TEXT_ONLY)
            return
        item = DecisionItem(record.decision_id)
        self._chat.say(self._answer(item, "request_changes", instructions))

    def _answer(
        self, item: DecisionItem, verdict: Verdict, instructions: str | None = None
    ) -> str:
        result = self._decisions.answer(
            item.id,
            Answer(answer=verdict, answered_via="telegram", instructions=instructions),
        )
        if result.recorded:
            return texts.saved(result.decision)
        return texts.already_decided(result.decision)

    def _ask_for_changes(self, item: DecisionItem) -> str:
        with self._open_store() as store:
            decision: Decision | None = store.decisions.get(item.id)
            assert decision is not None  # the message refers to it
            place = place_of(store, decision)
        if decision.answer is not None:
            return texts.already_decided(decision)
        self._chat.send(item, texts.ask_for_changes(decision, place), AskForReply())
        return texts.ASKED_FOR_CHANGES
