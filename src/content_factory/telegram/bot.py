"""The bot: rounds of sending what is due and handling what the owner did."""

import threading
import time
from collections.abc import Callable
from pathlib import Path

from content_factory.decisions import DecisionService
from content_factory.errors import StorageError, TelegramBotError
from content_factory.publish_confirmation import PublishConfirmation
from content_factory.storage.repositories import OpenStore
from content_factory.telegram.answers import Answers
from content_factory.telegram.client import (
    Stopped,
    TelegramClient,
    TelegramError,
    TokenRefused,
)
from content_factory.telegram.inbox import Inbox
from content_factory.telegram.material_files import MaterialFiles
from content_factory.telegram.material_sender import MaterialSender
from content_factory.telegram.outage import Outage
from content_factory.telegram.outbox import Outbox, Postponed
from content_factory.telegram.owner_chat import OwnerChat
from content_factory.telegram.rate_limit import RateLimited
from content_factory.telegram.updates import OwnerUpdates


class TelegramBot:
    def __init__(
        self,
        client: TelegramClient,
        open_store: OpenStore,
        decisions: DecisionService,
        publications: PublishConfirmation,
        data_dir: Path,
        owner_id: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._open_store = open_store
        self._decisions = decisions
        self._publications = publications
        self._files = MaterialFiles(data_dir)
        self._owner_id = owner_id
        self._clock = clock

    def run(self, stop: threading.Event) -> None:
        """Block until `stop` is set. Works in any thread.

        Raises TelegramBotError when Telegram refuses the token.
        """
        client = RateLimited(self._client, stop)
        chat = OwnerChat(client, self._open_store, self._owner_id, stop)
        outbox = Outbox(
            chat,
            MaterialSender(self._files, chat, stop),
            self._open_store,
            self._publications,
            Postponed(self._clock),
            stop,
        )
        answers = Answers(
            client, chat, self._open_store, self._decisions, self._publications
        )
        inbox = Inbox(client, OwnerUpdates(self._owner_id), answers, stop)
        outage = Outage()
        while not stop.is_set():
            try:
                broken = outbox.flush()
                inbox.receive()
                if broken is not None:
                    raise broken
                outage.over()
            except Stopped:
                return
            except TokenRefused as error:
                raise TelegramBotError(
                    f"Telegram refused TELEGRAM_BOT_TOKEN ({error}). "
                    "Check it in .env or the environment."
                ) from None
            except (TelegramError, StorageError) as error:
                stop.wait(outage.failed(error))
