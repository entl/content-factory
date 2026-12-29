"""The zip file of one backup: writing it, checking it and reading it."""

import hashlib
import zipfile
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import IO

from content_factory.backup import manifest, rules
from content_factory.backup.database import DatabaseState
from content_factory.backup.manifest import Digest, Manifest

_BLOCK = 1024 * 1024
_FILES = "files/"
_UNREADABLE = (
    zipfile.BadZipFile,
    zlib.error,
    OSError,
    EOFError,
    ValueError,
    KeyError,
    NotImplementedError,
    RuntimeError,  # an encrypted entry
)


class Damaged(Exception):
    """The file is not a whole backup. The message says what is wrong with it."""


def _table_entry(table: str) -> str:
    return f"database/{table}.copy"


class ArchiveWriter:
    """Fills an open file; `checkpoint` may raise to stop between blocks."""

    def __init__(self, file: IO[bytes], checkpoint: Callable[[], None]) -> None:
        self._zip = zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED)
        self._checkpoint = checkpoint
        self._entries: dict[str, Digest] = {}

    def close(self) -> None:
        """Needed before the file is closed, also when writing stopped midway."""
        self._zip.close()

    @contextmanager
    def _entry(self, name: str) -> Iterator[Callable[[bytes], None]]:
        digest = hashlib.sha256()
        size = 0
        with self._zip.open(name, "w", force_zip64=True) as entry:

            def write(block: bytes) -> None:
                nonlocal size
                self._checkpoint()
                entry.write(block)
                digest.update(block)
                size += len(block)

            yield write
        self._entries[name] = Digest(size, digest.hexdigest())

    @contextmanager
    def table(self, name: str) -> Iterator[Callable[[bytes], None]]:
        with self._entry(_table_entry(name)) as write:
            yield write

    def add_file(self, name: str, content: bytes) -> None:
        """`name` is the file's path in DATA_DIR, with `/`."""
        self._checkpoint()
        with self._entry(_FILES + name) as write:
            for start in range(0, len(content), _BLOCK):
                write(content[start : start + _BLOCK])

    def finish(self, created_at: datetime, database: DatabaseState) -> Manifest:
        written = Manifest(created_at, self._entries, database)
        self._zip.writestr(manifest.ENTRY, written.to_json())
        self.close()
        return written


class Archive:
    """An open backup whose every entry has been read and found as listed."""

    def __init__(self, zip_file: zipfile.ZipFile, listed: Manifest) -> None:
        self._zip = zip_file
        self.manifest = listed

    def file_names(self) -> list[str]:
        """The paths in DATA_DIR of the files it holds, with `/`."""
        return [
            name.removeprefix(_FILES)
            for name in self.manifest.entries
            if name.startswith(_FILES)
        ]

    def read_file(self, name: str) -> bytes:
        return self._zip.read(_FILES + name)

    def table_blocks(self, table: str) -> Iterator[bytes]:
        with self._zip.open(_table_entry(table)) as entry:
            while block := entry.read(_BLOCK):
                yield block


@contextmanager
def open_archive(
    path: Path, checkpoint: Callable[[], None] = lambda: None
) -> Iterator[Archive]:
    """Raises Damaged when anything in it is not as the manifest says."""
    try:
        zip_file = zipfile.ZipFile(path)
    except _UNREADABLE:
        raise Damaged("it is not a readable zip file") from None
    with zip_file:
        try:
            listed = _check(zip_file, checkpoint)
        except _UNREADABLE:
            raise Damaged("its content cannot be read") from None
        yield Archive(zip_file, listed)


def _check(zip_file: zipfile.ZipFile, checkpoint: Callable[[], None]) -> Manifest:
    listed = Manifest.from_json(zip_file.read(manifest.ENTRY))
    infos = zip_file.infolist()
    _check_names([info.orig_filename for info in infos], listed)
    for info in infos:
        if info.orig_filename == manifest.ENTRY:
            continue
        digest = hashlib.sha256()
        size = 0
        with zip_file.open(info) as entry:
            while block := entry.read(_BLOCK):
                checkpoint()
                digest.update(block)
                size += len(block)
        if Digest(size, digest.hexdigest()) != listed.entries[info.orig_filename]:
            raise Damaged("an entry differs from what the backup lists")
    return listed


def _check_names(names: list[str], listed: Manifest) -> None:
    """Every name is one a backup can hold, and they are the listed ones."""
    tables = {_table_entry(table.name) for table in listed.database.tables}
    for name in names:
        if name in (manifest.ENTRY, *tables):
            continue
        path = name.removeprefix(_FILES)
        if not (
            name.startswith(_FILES)
            and rules.is_safe_name(path)
            and rules.is_covered(path.split("/"))
        ):
            raise Damaged("it has an entry that no backup holds")
    folded = [name.casefold() for name in names]
    if len(set(folded)) != len(folded):
        raise Damaged("it has two entries with one name")
    folders = {
        "/".join(parts[:end])
        for parts in (name.split("/") for name in folded)
        for end in range(1, len(parts))
    }
    if folders & set(folded):
        raise Damaged("it has an entry that is both a file and a folder")
    if set(names) != {manifest.ENTRY, *listed.entries} or not tables <= set(names):
        raise Damaged("its entries are not the ones the backup lists")
