"""Wires the `backup` and `restore` commands and the daily backup of `serve`."""

import logging
import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from content_factory.backup.backup_folder import BackupFolder, Busy
from content_factory.backup.daily import (
    DailyBackup,
    NoBackupFolder,
    ScheduledBackups,
    Stopped,
)
from content_factory.backup.data_folder import DataFolder
from content_factory.backup.notice_adapters import (
    NOTICE_FILE,
    LoggedNotices,
    NoNotices,
    NoticeFile,
    TelegramNotices,
)
from content_factory.backup.notices import Notices, NoticeSender, Problem
from content_factory.backup.restore import Restorer
from content_factory.backup.take import BackupTaker
from content_factory.errors import BackupError, TelegramBotError
from content_factory.ledger import LEDGER_FOLDER
from content_factory.locking import Locked, file_lock
from content_factory.pipeline.pipeline import LOCK_FILE as PIPELINE_LOCK
from content_factory.production.exclusive import RENDER_LOCK
from content_factory.settings import (
    BACKUP_DIR,
    DATA_DIR,
    DATABASE_URL,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_OWNER_ID,
    Secret,
    SettingsError,
    is_set,
    load_settings,
)
from content_factory.storage.database_copy import PostgresDatabase
from content_factory.telegram.command import LOCK_FILE as BOT_LOCK
from content_factory.telegram.https_client import HttpsTelegramClient

# Each lock of the factory and who holds it.
_FACTORY_LOCKS = {
    PIPELINE_LOCK: "the pipeline",
    RENDER_LOCK: "a render",
    BOT_LOCK: "the Telegram bot",
    f"{LEDGER_FOLDER}/lock": "a voice or sound purchase",
}
_LEFT_BEHIND = (
    "What happened after the backup is not in it: check ElevenLabs and TikTok "
    "before starting the factory, and ignore Telegram messages sent since. "
    "See docs/backup.md."
)
_log = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def _data_folder(data_dir: Path) -> DataFolder:
    return DataFolder(data_dir, [*_FACTORY_LOCKS, NOTICE_FILE])


def _telegram() -> NoticeSender | None:
    """The sender of the Telegram settings, or None when they are not usable."""
    if not (is_set(TELEGRAM_BOT_TOKEN) and is_set(TELEGRAM_OWNER_ID)):
        return None
    try:
        settings = load_settings(TELEGRAM_BOT_TOKEN, TELEGRAM_OWNER_ID)
        client = HttpsTelegramClient(settings[TELEGRAM_BOT_TOKEN])
    except (SettingsError, TelegramBotError) as error:
        _log.warning("backup notices cannot go to Telegram: %s", error)
        return None
    return TelegramNotices(client, settings[TELEGRAM_OWNER_ID])


def _newest_time(folder: BackupFolder, not_after: datetime) -> datetime | None:
    newest = folder.newest_good(not_after)
    return None if newest is None else newest.created_at


def run_backup() -> None:
    settings = load_settings(DATA_DIR, DATABASE_URL, BACKUP_DIR)
    data_dir = settings[DATA_DIR]
    folder = BackupFolder(settings[BACKUP_DIR])
    notices = Notices(_telegram() or NoNotices(), NoticeFile(data_dir), _now)
    taker = BackupTaker(
        folder,
        _data_folder(data_dir),
        PostgresDatabase(settings[DATABASE_URL]),
        _now,
    )
    try:
        taken = taker.take()
    except Busy:
        raise
    except Exception:
        try:
            last_good = _newest_time(folder, _now())
        except OSError:
            last_good = None
        notices.report(Problem.FAILED, last_good)
        raise
    notices.clear()
    print(f"Backup: {taken.backup.path}")
    print(f"Size: {taken.backup.size} bytes")
    _print_left_out(taken.left_out)


def _print_left_out(left_out: Counter[str]) -> None:
    listed = ", ".join(f"{count} {kind}" for kind, count in sorted(left_out.items()))
    print(f"Skipped: {listed or 'nothing'}")


def list_backups() -> None:
    backups = BackupFolder(load_settings(BACKUP_DIR)[BACKUP_DIR])
    backups.require()
    good = backups.good_backups()
    if not good:
        print("There is no good backup.")
    for backup in good:
        print(f"{backup.path.name}  {backup.created_at:%Y-%m-%d %H:%M:%S} UTC")


@contextmanager
def _factory_stopped(data_dir: Path) -> Iterator[None]:
    """Hold every lock of the factory, so that nothing works meanwhile."""
    data = _data_folder(data_dir)
    serials = data_dir / "serials"
    locks = dict(_FACTORY_LOCKS)
    for path in serials.glob(".*.lock"):
        locks[f"serials/{path.name}"] = "a production run"
    with ExitStack() as held:
        for name, holder in locks.items():
            data.check_writable(name)
            (data_dir / name).parent.mkdir(parents=True, exist_ok=True)
            try:
                held.enter_context(file_lock(data_dir / name))
            except Locked:
                raise BackupError(f"{holder} is running; stop it first") from None
        yield


def run_restore(name: str | None, *, overwrite: bool) -> None:
    settings = load_settings(DATA_DIR, DATABASE_URL, BACKUP_DIR)
    data_dir = settings[DATA_DIR]
    restorer = Restorer(
        BackupFolder(settings[BACKUP_DIR]),
        _data_folder(data_dir),
        PostgresDatabase(settings[DATABASE_URL]),
        partial(_factory_stopped, data_dir),
    )
    made = restorer.restore(
        name, overwrite=overwrite, announce=lambda chosen: print(f"Using: {chosen}")
    )
    print(f"Restored the backup of {made:%Y-%m-%d %H:%M} UTC.")
    print(_LEFT_BEHIND)


def owner_notices() -> NoticeSender:
    """To Telegram, or to the log when its settings are not usable."""
    return _telegram() or LoggedNotices()


def daily_backup(
    data_dir: Path, database_url: Secret, sender: NoticeSender
) -> DailyBackup:
    """What `serve` runs beside the web server. An invalid BACKUP_DIR raises."""
    notices = Notices(sender, NoticeFile(data_dir), _now)
    stop = threading.Event()
    if not is_set(BACKUP_DIR):
        return DailyBackup(NoBackupFolder(notices), stop)

    def checkpoint() -> None:
        if stop.is_set():
            raise Stopped

    folder = BackupFolder(load_settings(BACKUP_DIR)[BACKUP_DIR], checkpoint)
    taker = BackupTaker(
        folder, _data_folder(data_dir), PostgresDatabase(database_url), _now
    )
    scheduled = ScheduledBackups(
        taker.take, partial(_newest_time, folder), notices, _now
    )
    return DailyBackup(scheduled, stop)
