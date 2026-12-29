"""The video, sound and image files of an episode."""

import os
from dataclasses import dataclass
from pathlib import Path

from content_factory.api.file_rules import (
    MEDIA_TYPES,
    ServedFile,
    is_hidden_folder,
    is_redirected,
    walk,
)
from content_factory.api.inputs import is_episode_number, is_slug
from content_factory.api.plain_paths import is_plain
from content_factory.errors import MaterialError
from content_factory.material import path_in_data_dir
from content_factory.production.episode import EpisodePaths
from content_factory.storage.repositories import OpenStore


@dataclass(frozen=True)
class MediaFile:
    path: str  # within the episode's folder, with `/`
    size: int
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
        for file in walk(folder, _hides):
            if file is None:
                continue
            content_type = MEDIA_TYPES.get(file.suffix.lower())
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
        if folder is None or not is_plain(path):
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
        content_type = MEDIA_TYPES.get(file.suffix.lower())
        if content_type is None or any(map(is_hidden_folder, parts[:-1])):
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
        return None if is_redirected(folder) else folder


def _hides(entry: os.DirEntry[str]) -> bool:
    return entry.is_dir() and is_hidden_folder(entry.name)
