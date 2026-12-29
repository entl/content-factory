"""The video, sound and image files of an episode."""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from content_factory.api.inputs import is_episode_number, is_slug
from content_factory.errors import MaterialError
from content_factory.material import path_in_data_dir
from content_factory.production.episode import EpisodePaths
from content_factory.storage.repositories import OpenStore

# No HTML or SVG: they could run scripts on the service's own origin.
_CONTENT_TYPES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
# Run state and reports, and installed packages.
_HIDDEN_FOLDERS = frozenset({"run", "node_modules"})


@dataclass(frozen=True)
class MediaFile:
    path: str  # within the episode's folder, with `/`
    size: int
    content_type: str


@dataclass(frozen=True)
class ServedFile:
    path: Path
    content_type: str


class MediaLibrary:
    def __init__(self, open_store: OpenStore, data_dir: Path) -> None:
        self._open_store = open_store
        self._data_dir = data_dir

    def files(self, slug: str, number: int) -> list[MediaFile] | None:
        """In path order, or None when there is no such episode. Follows no link."""
        folder = self._folder(slug, number)
        if folder is None:
            return None
        found = []
        for file in _files_below(folder):
            content_type = _CONTENT_TYPES.get(file.suffix.lower())
            if content_type is None:
                continue
            try:
                size = file.stat().st_size
            except FileNotFoundError:  # a render replaces its files
                continue
            path = file.relative_to(folder).as_posix()
            found.append(MediaFile(path, size, content_type))
        return sorted(found, key=lambda each: each.path)

    def find(self, slug: str, number: int, path: str) -> ServedFile | None:
        """The file to serve, or None for every reason not to."""
        folder = self._folder(slug, number)
        if folder is None or not _is_plain(path):
            return None
        root = self._data_dir.resolve()
        try:
            within = path_in_data_dir(
                f"{folder.relative_to(root).as_posix()}/{path}", self._data_dir
            )
            file = root / within
            if not file.is_relative_to(folder) or not file.is_file():
                return None
        except (MaterialError, OSError):
            return None
        # Checked on the resolved path: Windows accepts other spellings of a name.
        parts = file.relative_to(folder).parts
        content_type = _CONTENT_TYPES.get(file.suffix.lower())
        if content_type is None or _is_hidden(parts[:-1]):
            return None
        return ServedFile(file, content_type)

    def _folder(self, slug: str, number: int) -> Path | None:
        """The folder of an episode in the database, unless it is a link."""
        if not (is_slug(slug) and is_episode_number(number)):
            return None
        with self._open_store() as store:
            serial = store.serials.get_by_slug(slug)
            if serial is None or store.episodes.get(serial.id, number) is None:
                return None
        root = self._data_dir.resolve()
        folder = EpisodePaths(root, slug, f"ep-{number:02d}").episode
        try:
            linked = folder.resolve() != folder
        except (OSError, RuntimeError):  # RuntimeError: a symlink loop
            return None
        return None if linked else folder


def _is_plain(path: str) -> bool:
    """A path downwards, written one way only."""
    # A colon names a drive or, on Windows, another data stream of a file.
    if any(character in path for character in "\\:\0"):
        return False
    return all(segment not in ("", ".", "..") for segment in path.split("/"))


def _is_hidden(folders: tuple[str, ...]) -> bool:
    return any(folder.casefold() in _HIDDEN_FOLDERS for folder in folders)


def _files_below(folder: Path) -> Iterator[Path]:
    try:
        entries = list(os.scandir(folder))
    except (FileNotFoundError, NotADirectoryError):
        return
    for entry in entries:
        # A junction is not a symlink to `os.walk`, which would follow it.
        if entry.is_symlink() or entry.is_junction():
            continue
        if entry.is_dir():
            if not _is_hidden((entry.name,)):
                yield from _files_below(Path(entry.path))
        elif entry.is_file():
            yield Path(entry.path)
