"""Wires the `telegram-bot` command."""

import logging
import threading
import time
from functools import partial

from content_factory.decisions import DecisionService
from content_factory.errors import TelegramBotError
from content_factory.locking import Locked, file_lock
from content_factory.publish_confirmation import StorePublishConfirmation
from content_factory.settings import (
    DATA_DIR,
    DATABASE_URL,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_OWNER_ID,
    is_set,
    load_settings,
)
from content_factory.storage.postgres import open_store
from content_factory.telegram.bot import TelegramBot
from content_factory.telegram.https_client import HttpsTelegramClient

LOCK_FILE = "telegram-bot.lock"


class _InterruptibleEvent(threading.Event):
    """An event whose waits Ctrl+C can end, also on Windows."""

    def wait(self, timeout: float | None = None) -> bool:
        deadline = None if timeout is None else time.monotonic() + timeout
        while not self.is_set():
            left = 0.5 if deadline is None else min(deadline - time.monotonic(), 0.5)
            if left <= 0:
                break
            super().wait(left)
        return self.is_set()


def run_telegram_bot() -> None:
    """Run until Ctrl+C. Without a token there is nothing to do."""
    if not is_set(TELEGRAM_BOT_TOKEN):
        print("Telegram bot is off: TELEGRAM_BOT_TOKEN is not set.")
        return
    settings = load_settings(
        TELEGRAM_BOT_TOKEN, TELEGRAM_OWNER_ID, DATABASE_URL, DATA_DIR
    )
    data_dir = settings[DATA_DIR]
    open_database = partial(open_store, settings[DATABASE_URL])
    with open_database():
        pass  # fails here, not later, if it cannot be reached or is not migrated
    data_dir.mkdir(parents=True, exist_ok=True)
    bot = TelegramBot(
        HttpsTelegramClient(settings[TELEGRAM_BOT_TOKEN]),
        open_database,
        DecisionService(open_database, data_dir, []),
        StorePublishConfirmation(open_database),
        data_dir,
        settings[TELEGRAM_OWNER_ID],
    )
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
    try:
        with file_lock(data_dir / LOCK_FILE):
            print("The Telegram bot is running. Press Ctrl+C to stop it.", flush=True)
            try:
                bot.run(_InterruptibleEvent())
            except KeyboardInterrupt:
                print("The Telegram bot stopped.")
    except Locked:
        raise TelegramBotError(
            "another Telegram bot is running on this DATA_DIR"
        ) from None
