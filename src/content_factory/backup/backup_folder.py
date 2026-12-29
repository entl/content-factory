"""BACKUP_DIR: the backups in it, and the lock on changing them."""

import logging
import os
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from content_factory.backup import rules
from content_factory.backup.archive import (
    Archive,
    ArchiveWriter,
    Damaged,
    open_archive,
)
from content_factory.backup.database import DatabaseState
from content_factory.errors import BackupError
from content_factory.files import is_link
from content_factory.locking import Locked, file_lock

_LOCK = ".content-factory-backup.lock"
_log = logging.getLogger(__name__)


class Busy(BackupError):
    """Another process is backing up or restoring."""


@dataclass(frozen=True)
class Backup:
    path: Path
    created_at: datetime
    size: int


class BackupFolder:
    """`checkpoint` may raise to stop a long read or write between blocks."""

    def __init__(
        self, path: Path, checkpoint: Callable[[], None] = lambda: None
    ) -> None:
        self._path = path
        self._checkpoint = checkpoint
        # Reading a whole backup takes long, and the daily check asks each minute.
        self._checked: dict[tuple[str, int, int], datetime | None] = {}

    def require(self) -> None:
        # Never created: an unplugged drive must not become a folder on this disk.
        if not self._path.is_dir():
            raise BackupError("the folder in BACKUP_DIR does not exist")

    @contextmanager
    def lock(self) -> Iterator[None]:
        """Be the only one to back up, restore or remove. Raises `Busy`."""
        self.require()
        try:
            with file_lock(self._path / _LOCK):
                yield
        except Locked:
            raise Busy("another backup or restore is already running") from None

    def _file_names(self) -> list[str]:
        """The names of the regular files, in the order of their names."""
        if not self._path.is_dir():
            return []
        return sorted(
            path.name
            for path in self._path.iterdir()
            if not is_link(path) and path.is_file()
        )

    def _archive_names(self) -> list[str]:
        """The files named as backups, the newest first."""
        return [
            name for name in reversed(self._file_names()) if rules.is_archive_name(name)
        ]

    def _created_at(self, name: str) -> datetime | None:
        """When the backup was made, or None when the file is not a whole one."""
        status = (self._path / name).stat()
        key = (name, status.st_size, status.st_mtime_ns)
        if key not in self._checked:
            try:
                with open_archive(self._path / name, self._checkpoint) as archive:
                    self._checked[key] = archive.manifest.created_at
            except Damaged:
                self._checked[key] = None
        return self._checked[key]

    def _good(self) -> Iterator[Backup]:
        """The good backups, the newest name first; each is checked when reached."""
        for name in self._archive_names():
            created_at = self._created_at(name)
            if created_at is not None:
                path = self._path / name
                yield Backup(path, created_at, path.stat().st_size)

    def good_backups(self) -> list[Backup]:
        return list(self._good())

    def newest_good(self, not_after: datetime | None = None) -> Backup | None:
        return next(
            (
                backup
                for backup in self._good()
                if not_after is None or backup.created_at <= not_after
            ),
            None,
        )

    def choose(self, name: str | None) -> str:
        """The named backup, or the newest one, whether it is whole or not."""
        names = self._archive_names()
        if name is None:
            if not names:
                raise BackupError("there is no backup in BACKUP_DIR")
            return names[0]
        if name not in names:
            raise BackupError("there is no backup of that name in BACKUP_DIR")
        return name

    @contextmanager
    def open(self, name: str) -> Iterator[Archive]:
        try:
            with open_archive(self._path / name, self._checkpoint) as archive:
                yield archive
        except Damaged as damage:
            raise BackupError(f"the backup {name} is damaged: {damage}") from None

    def add(
        self,
        created_at: datetime,
        fill: Callable[[ArchiveWriter], DatabaseState],
    ) -> Backup:
        """Make a backup. It has its name only once it was read back whole."""
        name = rules.archive_name(created_at)
        final = self._path / name
        partial = self._path / rules.partial_name(name)
        if final.exists():
            raise BackupError("there is already a backup of this very moment")
        try:
            # Only the owner's account may read it, where the system has modes.
            descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, "wb") as file:
                with closing(ArchiveWriter(file, self._checkpoint)) as writer:
                    written = writer.finish(created_at, fill(writer))
                file.flush()
                os.fsync(file.fileno())
            with open_archive(partial, self._checkpoint) as archive:
                if archive.manifest != written:
                    raise Damaged("it does not list what was written")
            os.rename(partial, final)
        except Damaged as damage:
            raise BackupError(f"the written backup is damaged: {damage}") from None
        finally:
            partial.unlink(missing_ok=True)
        return Backup(final, created_at, final.stat().st_size)

    def remove_old(self, just_made: Backup) -> None:
        """Delete surplus good backups and what a crash left. Call under `lock`."""
        surplus = rules.removable(
            [backup.path.name for backup in self._good()], just_made.path.name
        )
        partials = [name for name in self._file_names() if rules.is_partial_name(name)]
        for name in (*surplus, *partials):
            try:
                (self._path / name).unlink()
            except OSError as error:
                # The new backup is made; the next one tries this file again.
                _log.warning("an old backup was not deleted: %s", error.strerror)
