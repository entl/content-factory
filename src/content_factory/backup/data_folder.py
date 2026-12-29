"""DATA_DIR as backup and restore see it. Links are never followed."""

import os
from collections import Counter
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path

from content_factory.backup import rules
from content_factory.errors import BackupError
from content_factory.files import (
    Obstructed,
    check_destination,
    is_link,
    write_atomically,
)

_LINKS = "links"
_FOLDERS = "installed or generated folders"


@dataclass(frozen=True)
class Listing:
    files: tuple[str, ...]  # paths in DATA_DIR, with `/`
    left_out: Counter[str]  # how many of each kind


def _entries(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except FileNotFoundError:  # gone since it was listed
        return []


class DataFolder:
    def __init__(self, root: Path, factory_files: Collection[str]) -> None:
        """`factory_files` are the paths, with `/`, that do not count as data."""
        self._root = root
        self._factory_files = frozenset(factory_files)

    def require(self) -> None:
        if not self._root.is_dir():
            raise BackupError("the folder in DATA_DIR does not exist")

    def listing(self) -> Listing:
        """The files a backup holds."""
        files: list[str] = []
        left_out: Counter[str] = Counter()
        for name in (*rules.TOP_FOLDERS, *("/".join(p) for p in rules.TOP_FILES)):
            path = self._root
            # Skipping a linked top entry would leave out everything in it.
            for part in name.split("/"):
                path /= part
                if is_link(path):
                    raise BackupError(
                        f"{name} in DATA_DIR goes through a link, which is not followed"
                    )
            if name in rules.TOP_FOLDERS:
                if path.exists() and not path.is_dir():
                    raise BackupError(f"{name} in DATA_DIR is not a folder")
                self._collect(path, (name,), files, left_out)
            elif path.is_file():
                files.append(name)
        return Listing(tuple(files), left_out)

    def _collect(
        self,
        folder: Path,
        parts: tuple[str, ...],
        files: list[str],
        left_out: Counter[str],
    ) -> None:
        for path in _entries(folder):
            inner = (*parts, path.name)
            if is_link(path):
                left_out[_LINKS] += 1
            elif path.is_dir():
                if rules.is_skipped_folder(inner):
                    left_out[_FOLDERS] += 1
                else:
                    self._collect(path, inner, files, left_out)
            elif reason := rules.reason_to_leave_out(inner):
                left_out[reason] += 1
            elif path.is_file():
                name = "/".join(inner)
                if not rules.is_safe_name(name):
                    raise BackupError(f"a file's name could not be restored: {name}")
                files.append(name)

    def read(self, name: str) -> bytes | None:
        """What a backup holds of the file, or None when it is gone."""
        path = self._root / name
        if is_link(path):
            return None
        try:
            content = path.read_bytes()
        except FileNotFoundError:
            return None
        return rules.held_content(name.split("/"), content)

    def holds_data(self) -> bool:
        return any(name not in self._factory_files for name in self._all(self._root))

    def _all(self, folder: Path) -> Iterator[str]:
        """Every file and link below `folder`."""
        for path in _entries(folder):
            if path.is_dir() and not is_link(path):
                yield from self._all(path)
                continue
            name = path.relative_to(self._root).as_posix()
            parts = name.split("/")
            # A run's lock, `serials/.<slug>.lock`, has no one name.
            if not (
                parts[0] == "serials"
                and rules.reason_to_leave_out(parts) == "lock files"
            ):
                yield name

    def check_writable(self, name: str) -> None:
        try:
            check_destination(self._root, self._root / name)
        except Obstructed as obstruction:
            raise BackupError(str(obstruction)) from None

    def write(self, name: str, content: bytes) -> None:
        self.check_writable(name)
        write_atomically(self._root / name, content)

    def delete(self, name: str) -> None:
        self.check_writable(name)
        os.unlink(self._root / name)
