"""Taking one backup."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from content_factory.backup.archive import ArchiveWriter
from content_factory.backup.backup_folder import Backup, BackupFolder
from content_factory.backup.data_folder import DataFolder
from content_factory.backup.database import Database, DatabaseState


@dataclass(frozen=True)
class Taken:
    backup: Backup
    left_out: Counter[str]  # how many of each kind


class BackupTaker:
    """No factory lock is held, so the factory goes on working meanwhile."""

    def __init__(
        self,
        folder: BackupFolder,
        data: DataFolder,
        database: Database,
        clock: Callable[[], datetime],
    ) -> None:
        self._folder = folder
        self._data = data
        self._database = database
        self._clock = clock

    def take(self) -> Taken:
        left_out: Counter[str] = Counter()

        def fill(writer: ArchiveWriter) -> DatabaseState:
            # Before the files: they are then never older than the rows that say
            # a step is finished.
            state = self._database.copy_out(writer.table)
            listing = self._data.listing()
            left_out.update(listing.left_out)
            for name in listing.files:
                content = self._data.read(name)
                if content is None:
                    left_out["files gone while copying"] += 1
                else:
                    writer.add_file(name, content)
            return state

        with self._folder.lock():
            self._data.require()
            backup = self._folder.add(self._clock(), fill)
            self._folder.remove_old(backup)
        return Taken(backup, left_out)
