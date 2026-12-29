"""An episode's folder on disk. No link below DATA_DIR is followed or deleted."""

import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from content_factory.cleanup.rules import INTERMEDIATE, FoundFile
from content_factory.files import is_link
from content_factory.production.episode import EpisodePaths
from content_factory.production.serial_lock import serial_lock, serial_lock_file


class DiskEpisodeFolder:
    def __init__(self, paths: EpisodePaths) -> None:
        self._paths = paths

    def reason_to_leave(self) -> str | None:
        out = self._paths.video.parent
        if link := self._link_on_the_way(out):
            return f"{self._name(link)} is a link"
        if not self._paths.episode.is_dir():
            return "its folder does not exist"
        return self._video_problem()

    def _video_problem(self) -> str | None:
        video = self._paths.video
        name = video.relative_to(self._paths.episode).as_posix()
        if is_link(video):
            return f"{name} is not a regular file"
        try:
            found = video.lstat()
        except FileNotFoundError:
            return f"{name} is missing"
        if not stat.S_ISREG(found.st_mode):
            return f"{name} is not a regular file"
        return f"{name} is empty" if found.st_size == 0 else None

    def intermediate_files(self) -> list[FoundFile]:
        return list(self._find())

    def _find(self) -> Iterator[FoundFile]:
        for kind in INTERMEDIATE:
            folder = self._paths.episode.joinpath(*kind.folder)
            if self._link_on_the_way(folder) or not folder.is_dir():
                continue
            for path in sorted(folder.iterdir()):
                if not kind.name.fullmatch(path.name) or is_link(path):
                    continue
                found = path.lstat()
                if stat.S_ISREG(found.st_mode):
                    yield FoundFile(self._name(path), found.st_size)

    @contextmanager
    def lock(self) -> Iterator[None]:
        lock = serial_lock_file(self._paths)
        if is_link(lock):
            raise OSError(f"{self._name(lock)} is a link")
        with serial_lock(self._paths):
            yield

    def delete(self, file: FoundFile) -> bool:
        path = self._paths.data_dir / file.path
        # Looked at again: a folder may have been replaced since the listing.
        if link := self._link_on_the_way(path):
            raise OSError(f"{self._name(link)} is a link")
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                raise OSError("it is no longer a regular file")
            path.unlink()
        except FileNotFoundError:
            return False
        return True

    def _link_on_the_way(self, path: Path) -> Path | None:
        """The first link below DATA_DIR on the way to `path`, `path` included."""
        current = self._paths.data_dir
        for part in path.relative_to(current).parts:
            current /= part
            if is_link(current):
                return current
        return None

    def _name(self, path: Path) -> str:
        return path.relative_to(self._paths.data_dir).as_posix()
