"""Ideas as files in `DATA_DIR/memory/ideas`."""

import os
import stat
from pathlib import Path

from content_factory.errors import MaterialError
from content_factory.files import (
    UnusableText,
    create_atomically,
    is_temporary,
    read_text,
)
from content_factory.material import path_in_data_dir
from content_factory.pipeline.intake import is_slug
from content_factory.pipeline.ports import (
    FoundIdea,
    IdeaConflict,
    IdeaScan,
    SkippedFile,
)

_FOLDER = "memory/ideas"


def _name(slug: str) -> str:
    return f"{_FOLDER}/{slug}.md"


class IdeaFiles:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def exists(self, slug: str) -> bool:
        """Whether anything is at the path of this idea's file."""
        return os.path.lexists(self._data_dir / _name(slug))

    def holds(self, slug: str, text: str) -> bool:
        try:
            return (self._data_dir / _name(slug)).read_bytes() == text.encode()
        except FileNotFoundError:
            return False

    def read(self, path: str) -> str | None:
        """The text of the idea saved at `path`, or None when it gives none."""
        try:
            resolved = path_in_data_dir(path, self._data_dir)
            return read_text(self._data_dir / resolved)
        except (MaterialError, UnusableText):
            return None

    def save(self, slug: str, text: str) -> str:
        name = _name(slug)
        path = self._data_dir / name
        content = text.encode()
        if not create_atomically(path, content) and path.read_bytes() != content:
            raise IdeaConflict(f"another idea is saved as {name}")
        return name

    def scan(self) -> IdeaScan:
        """Only reads: an idea file is never written to, renamed or deleted."""
        folder = self._data_dir / _FOLDER
        found: list[tuple[int, str]] = []
        skipped: list[SkippedFile] = []
        for path in sorted(folder.iterdir()) if folder.is_dir() else []:
            if is_temporary(path):
                continue
            try:
                status = path.lstat()
                if stat.S_ISDIR(status.st_mode):
                    continue
                _check_usable(path, status.st_mode)
            except UnusableText as error:
                skipped.append(SkippedFile(path.name, str(error)))
            except OSError:
                skipped.append(SkippedFile(path.name, "cannot be read"))
            else:
                found.append((status.st_mtime_ns, path.stem))
        ideas = tuple(FoundIdea(slug, _name(slug)) for _, slug in sorted(found))
        return IdeaScan(ideas, tuple(skipped))


def _check_usable(path: Path, mode: int) -> None:
    """Raises `UnusableText` saying why the file is no idea."""
    if not stat.S_ISREG(mode):
        raise UnusableText("is a link or not a regular file")
    if path.suffix != ".md" or not is_slug(path.stem):
        raise UnusableText("is not named <slug>.md")
    read_text(path)
