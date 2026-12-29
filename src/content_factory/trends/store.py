"""The trend files in `DATA_DIR/memory/trends`, faded ones in `archive/`."""

import os
import stat
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from enum import Enum, auto
from pathlib import Path, PurePosixPath

from content_factory.files import (
    Obstructed,
    UnusableText,
    check_destination,
    is_link,
    is_temporary,
    read_text,
    replace_file,
    write_atomically,
)
from content_factory.locking import Locked, file_lock
from content_factory.trends.batch import Place, TrendWrite
from content_factory.trends.document import parse, render
from content_factory.trends.errors import (
    InvalidTrend,
    TrendAlreadyArchived,
    TrendExists,
    TrendNotActive,
    TrendNotFading,
    TrendsBusy,
    UnusableTrendFile,
)
from content_factory.trends.identity import file_name
from content_factory.trends.merge import TrendUpdate, returned, updated
from content_factory.trends.model import SkippedTrend, Stage, Trend, TrendListing

LOCK_FILE = "trends.lock"
_ACTIVE = PurePosixPath("memory/trends")
_ARCHIVE = _ACTIVE / "archive"


class Added(Enum):
    NEW = auto()
    RETURNED = auto()  # it was in the archive


class TrendStore:
    """Changes hold one lock. A damaged file or a link is never touched."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def listing(self) -> TrendListing:
        """Reads without the lock."""
        active, skipped = self._scan(_ACTIVE)
        archived, skipped_in_archive = self._scan(_ARCHIVE)
        for name in sorted(active.keys() & archived.keys()):
            del archived[name]
            reason = "the same trend is active, and that one counts"
            skipped_in_archive.append(SkippedTrend(name, True, reason))
        return TrendListing(
            tuple(active.values()),
            tuple(archived.values()),
            (*skipped, *skipped_in_archive),
        )

    def add(self, trend: Trend) -> Added:
        name = trend.file_name
        with self._changing():
            active = self._load(_ACTIVE, name)
            archived = self._load(_ARCHIVE, name)
            if active is not None:
                raise TrendExists(f"{_ACTIVE / name} is already active")
            if archived is None:
                self._write(name, trend)
                return Added.NEW
            merged = returned(archived, trend)
            # Moved first: if writing then fails, the trend is in one place only,
            # still fading and so hidden from roles.
            self._move(_ARCHIVE / name, _ACTIVE / name)
            self._write(name, merged)
            return Added.RETURNED

    def update(self, name: str, changes: TrendUpdate) -> Trend:
        with self._changing():
            stored = file_name(name)
            trend = updated(self._active(stored), changes)
            self._write(stored, trend)
            return trend

    def archive(self, name: str) -> None:
        stored = file_name(name)
        with self._changing():
            if self._active(stored).stage != Stage.FADING:
                raise TrendNotFading(f"{_ACTIVE / stored} is not fading")
            if self._load(_ARCHIVE, stored) is not None:
                raise TrendAlreadyArchived(f"{_ARCHIVE / stored} already exists")
            self._move(_ACTIVE / stored, _ARCHIVE / stored)

    def check(self, writes: Sequence[TrendWrite]) -> None:
        """Refuse new writes that need a damaged file or a taken archive path."""
        for write in writes:
            self._check_files(write)
            name = write.trend.file_name
            if write.place is Place.ARCHIVED and self._load(_ARCHIVE, name):
                raise TrendAlreadyArchived(f"{_ARCHIVE / name} already exists")

    @contextmanager
    def changing(self) -> Iterator[Callable[[Sequence[TrendWrite]], None]]:
        """Hold the lock and give the way to write several trends as a whole."""
        with self._changing():
            yield self._write_all

    def _write_all(self, writes: Sequence[TrendWrite]) -> None:
        """Also finishes writes that were cut off: every file is checked first."""
        for write in writes:
            self._check_files(write)
        for write in writes:
            name = write.trend.file_name
            archived = self._data_dir / _ARCHIVE / name
            if write.place is Place.RETURNED and os.path.lexists(archived):
                self._move(_ARCHIVE / name, _ACTIVE / name)
            self._write(name, write.trend)
            if write.place is Place.ARCHIVED:
                self._move(_ACTIVE / name, _ARCHIVE / name)

    def _check_files(self, write: TrendWrite) -> None:
        name = write.trend.file_name
        self._load(_ACTIVE, name)
        # An update in place leaves the archive alone, whatever is in it.
        if write.place is not Place.UPDATED:
            self._load(_ARCHIVE, name)

    @contextmanager
    def _changing(self) -> Iterator[None]:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        try:
            with file_lock(self._data_dir / LOCK_FILE):
                yield
        except Locked:
            raise TrendsBusy(
                f"another process is changing the trends in {self._data_dir}"
            ) from None

    def _active(self, name: str) -> Trend:
        trend = self._load(_ACTIVE, name)
        if trend is None:
            raise TrendNotActive(f"{_ACTIVE / name} does not exist")
        return trend

    def _load(self, folder: PurePosixPath, name: str) -> Trend | None:
        """The trend an operation needs, or None when nothing is at its path."""
        path = self._data_dir / folder / name
        try:
            check_destination(self._data_dir, path)
            return _read(path) if os.path.lexists(path) else None
        except (Obstructed, InvalidTrend) as error:
            raise UnusableTrendFile(f"{folder / name}: {error}") from None

    def _write(self, name: str, trend: Trend) -> None:
        path = self._data_dir / _ACTIVE / name
        write_atomically(path, render(trend).encode())

    def _move(self, source: PurePosixPath, target: PurePosixPath) -> None:
        destination = self._data_dir / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        replace_file(self._data_dir / source, destination)

    def _scan(
        self, folder: PurePosixPath
    ) -> tuple[dict[str, Trend], list[SkippedTrend]]:
        """The good trends by file name, and what was left out and why."""
        found: dict[str, Trend] = {}
        archived = folder == _ARCHIVE

        def skipped(name: str, reason: str) -> SkippedTrend:
            return SkippedTrend(name, archived, reason)

        # The folder and those between it and DATA_DIR.
        if any(is_link(self._data_dir / part) for part in _way_to(folder)):
            return found, [skipped(folder.name, "it is reached through a link")]
        try:
            paths = sorted((self._data_dir / folder).iterdir())
        except FileNotFoundError:
            return found, []
        except OSError:
            return found, [skipped(folder.name, "it cannot be read")]
        left_out = []
        for path in paths:
            if is_temporary(path) or (not archived and path.name == _ARCHIVE.name):
                continue
            try:
                found[path.name] = _read(path)
            except InvalidTrend as error:
                # A file that has gone since the folder was listed is no damage.
                if os.path.lexists(path):
                    left_out.append(skipped(path.name, str(error)))
        return found, left_out


def _way_to(folder: PurePosixPath) -> tuple[PurePosixPath, ...]:
    return (folder, *folder.parents[:-1])


def _read(path: Path) -> Trend:
    """Raises `InvalidTrend` saying why the file is no trend."""
    try:
        if is_link(path) or not stat.S_ISREG(path.lstat().st_mode):
            raise InvalidTrend("it is a link or not a regular file")
        trend = parse(read_text(path))
    except UnusableText as error:
        raise InvalidTrend(f"it {error}") from None
    except OSError:
        raise InvalidTrend("it cannot be read") from None
    if trend.file_name != path.name:
        raise InvalidTrend("its title does not match the file name")
    return trend
