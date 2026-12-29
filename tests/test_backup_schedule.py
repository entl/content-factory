"""The daily backup: when it is taken, what is removed and who is told."""

import shutil
import threading
import zipfile
from pathlib import Path

import pytest
from backup_fakes import Clock, NoDatabase, changed_byte, write_files
from fake_telegram import OWNER, TOKEN, FakeTelegram

from content_factory.backup.backup_folder import BackupFolder
from content_factory.backup.daily import (
    DailyBackup,
    NoBackupFolder,
    ScheduledBackups,
)
from content_factory.backup.data_folder import DataFolder
from content_factory.backup.notice_adapters import NoticeFile, TelegramNotices
from content_factory.backup.notices import Notices
from content_factory.backup.take import BackupTaker
from content_factory.settings import Secret
from content_factory.telegram.https_client import HttpsTelegramClient

PASSWORD = "Sup3rSecretPassw0rd"


class Factory:
    def __init__(self, tmp_path: Path) -> None:
        self.data = tmp_path / "data"
        write_files(self.data, {"voices.json": b"[]"})
        self.backups = tmp_path / "backups"
        self.backups.mkdir()
        self.clock = Clock()
        self.folder = BackupFolder(self.backups)
        self.taker = BackupTaker(
            self.folder, DataFolder(self.data, []), NoDatabase(), self.clock
        )
        self.attempts = 0
        self.broken = False

    def take(self) -> None:
        self.attempts += 1
        if self.broken:
            raise OSError(f"password {PASSWORD} in secret-file.md")
        self.taker.take()

    def notices(self) -> Notices:
        client = HttpsTelegramClient(Secret(TOKEN))
        return Notices(
            TelegramNotices(client, OWNER), NoticeFile(self.data), self.clock
        )

    def schedule(self) -> ScheduledBackups:
        def newest(not_after):  # type: ignore[no-untyped-def]
            found = self.folder.newest_good(not_after)
            return found and found.created_at

        return ScheduledBackups(self.take, newest, self.notices(), self.clock)

    def good(self) -> list[str]:
        return [each.path.name for each in self.folder.good_backups()]


@pytest.fixture
def factory(tmp_path: Path, telegram: FakeTelegram) -> Factory:
    return Factory(tmp_path)


def test_when_a_backup_is_taken(factory: Factory) -> None:
    schedule = factory.schedule()
    schedule.run()
    assert factory.attempts == 1
    factory.clock.advance(hours=23)
    schedule.run()
    assert factory.attempts == 1
    factory.clock.advance(hours=1, seconds=1)
    schedule.run()
    assert factory.attempts == 2


def test_a_failure_is_tried_again_after_an_hour(factory: Factory) -> None:
    factory.broken = True
    schedule = factory.schedule()
    schedule.run()
    factory.clock.advance(minutes=59)
    schedule.run()
    assert factory.attempts == 1
    factory.clock.advance(minutes=1)
    schedule.run()
    assert factory.attempts == 2


def test_a_backup_from_the_future_does_not_count(factory: Factory) -> None:
    factory.clock.advance(days=30)
    factory.taker.take()
    factory.clock.advance(days=-30)
    factory.schedule().run()
    assert factory.attempts == 1


def test_the_first_check_is_soon_after_start() -> None:
    checked = threading.Event()

    class Check:
        def run(self) -> None:
            checked.set()

    with DailyBackup(Check(), threading.Event()):
        assert checked.wait(5)


def test_notices(factory: Factory, telegram: FakeTelegram) -> None:
    def sent() -> list[str]:
        return [message.text for message in telegram.messages.values()]

    factory.broken = True
    schedule = factory.schedule()
    schedule.run()
    assert sent() == ["Content factory: a backup failed. There is no good backup."]
    for _ in range(3):
        factory.clock.advance(hours=1)
        schedule.run()
    factory.schedule().run()  # `serve` started again
    assert len(sent()) == 1
    factory.clock.advance(hours=22)
    schedule.run()
    assert len(sent()) == 2
    assert PASSWORD not in "".join(sent())
    assert "secret-file" not in "".join(sent())

    factory.broken = False
    factory.clock.advance(hours=1)
    schedule.run()
    factory.broken = True
    factory.clock.advance(hours=25)
    schedule.run()
    assert len(sent()) == 3
    assert "Last good backup: 2030-01-02" in sent()[-1]


def test_no_folder_is_reported(factory: Factory, telegram: FakeTelegram) -> None:
    check = NoBackupFolder(factory.notices())
    check.run()
    check.run()
    (message,) = telegram.messages.values()
    assert "BACKUP_DIR is not set" in message.text


def test_a_failed_send_is_tried_again(factory: Factory, telegram: FakeTelegram) -> None:
    telegram.offline = True
    check = NoBackupFolder(factory.notices())
    check.run()
    telegram.offline = False
    factory.clock.advance(minutes=4)
    check.run()
    assert not telegram.messages
    factory.clock.advance(minutes=1)
    check.run()
    assert len(telegram.messages) == 1


def test_an_unreadable_notice_file_counts_as_none(
    factory: Factory, telegram: FakeTelegram
) -> None:
    (factory.data / "backup-notice.json").write_bytes(b"not json")
    NoBackupFolder(factory.notices()).run()
    assert len(telegram.messages) == 1


def test_only_old_good_backups_are_removed(factory: Factory) -> None:
    for _ in range(14):
        factory.taker.take()
        factory.clock.advance(days=1)
    oldest = factory.backups / factory.good()[-1]
    # Two more good ones than are kept, a damaged one older than all of them.
    for number in (1, 2):
        name = f"content-factory-backup-2029010{number}T000000000000Z.zip"
        shutil.copy(oldest, factory.backups / name)
    damaged = factory.backups / "content-factory-backup-20280101T000000000000Z.zip"
    shutil.copy(oldest, damaged)
    with changed_byte(damaged, b"files/voices.json"):
        content = damaged.read_bytes()
    damaged.write_bytes(content)
    (factory.backups / "notes.txt").write_bytes(b"mine")
    with zipfile.ZipFile(factory.backups / "holiday.zip", "w") as archive:
        archive.writestr("a", "b")
    before = factory.good()
    assert len(before) == 16

    new = factory.taker.take().backup.path.name

    assert factory.good() == [new, *before[:13]]
    assert damaged.exists()
    assert (factory.backups / "notes.txt").exists()
    assert (factory.backups / "holiday.zip").exists()


def test_the_new_backup_is_kept_whatever_the_clock_says(factory: Factory) -> None:
    factory.clock.advance(days=100)
    for _ in range(15):
        factory.taker.take()
    factory.clock.advance(days=-100)

    new = factory.taker.take().backup.path.name

    assert len(factory.good()) == 14
    assert new in factory.good()


def test_stopping_interrupts_a_backup(factory: Factory) -> None:
    stop = threading.Event()
    stop.set()

    class Halt(Exception):
        pass

    def checkpoint() -> None:
        if stop.is_set():
            raise Halt

    folder = BackupFolder(factory.backups, checkpoint)
    taker = BackupTaker(
        folder, DataFolder(factory.data, []), NoDatabase(), factory.clock
    )
    with pytest.raises(Halt):
        taker.take()
    assert [path.suffix for path in factory.backups.iterdir()] == [".lock"]
