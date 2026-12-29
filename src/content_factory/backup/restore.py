"""Putting a backup back into DATA_DIR and the database."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime

from content_factory.backup.archive import Archive
from content_factory.backup.backup_folder import BackupFolder
from content_factory.backup.data_folder import DataFolder
from content_factory.backup.database import Database
from content_factory.errors import BackupError


class Restorer:
    def __init__(
        self,
        folder: BackupFolder,
        data: DataFolder,
        database: Database,
        factory_stopped: Callable[[], AbstractContextManager[None]],
    ) -> None:
        """`factory_stopped` holds the factory's locks, or raises BackupError."""
        self._folder = folder
        self._data = data
        self._database = database
        self._factory_stopped = factory_stopped

    def restore(
        self, name: str | None, *, overwrite: bool, announce: Callable[[str], None]
    ) -> datetime:
        """Restore the named or newest backup and return when it was made."""
        with self._folder.lock():
            chosen = self._folder.choose(name)
            announce(chosen)
            with self._folder.open(chosen) as archive:
                self._check_versions(archive)
                with self._factory_stopped():
                    self._check_targets(overwrite)
                    self._apply(archive)
                return archive.manifest.created_at

    def _check_versions(self, archive: Archive) -> None:
        state = archive.manifest.database
        if (
            not set(state.migrations) <= self._database.known_migrations()
            or state.saver_version > self._database.known_saver_version()
        ):
            raise BackupError(
                "the backup was made by a newer version of the factory; update first"
            )

    def _check_targets(self, overwrite: bool) -> None:
        target = self._database.inspect()
        if target.is_foreign:
            raise BackupError(
                "the database at DATABASE_URL holds tables that are not the factory's"
            )
        if overwrite:
            return
        holding = [
            label
            for label, holds in (
                ("the folder in DATA_DIR holds files", self._data.holds_data()),
                ("the database at DATABASE_URL holds rows", target.has_rows),
            )
            if holds
        ]
        if holding:
            raise BackupError(
                f"{' and '.join(holding)}; use --overwrite to replace what is there"
            )

    def _apply(self, archive: Archive) -> None:
        """Everything that can refuse is checked before the first change."""
        kept = archive.file_names()
        surplus = sorted(set(self._data.listing().files) - set(kept))
        for name in (*kept, *surplus):
            self._data.check_writable(name)
        try:
            self._database.restore(archive.manifest.database, archive.table_blocks)
            # Deleted first, so that a name that differs only in case stays.
            for name in surplus:
                self._data.delete(name)
            for name in kept:
                self._data.write(name, archive.read_file(name))
        # Whatever it was, Ctrl+C included, the owner has to hear of it.
        except BaseException as error:  # noqa: BLE001
            reason = str(error) if isinstance(error, Exception) else "interrupted"
            raise BackupError(
                f"the restore is incomplete ({reason}). Do not start the factory. "
                "Run the same command with --overwrite to start it again."
            ) from None
