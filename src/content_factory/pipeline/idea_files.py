"""Ideas as files in `DATA_DIR/memory/ideas`."""

import os
from pathlib import Path

from content_factory.errors import MaterialError
from content_factory.files import write_temporary
from content_factory.material import path_in_data_dir
from content_factory.pipeline.ports import IdeaConflict


def _name(slug: str) -> str:
    return f"memory/ideas/{slug}.md"


class IdeaFiles:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def holds(self, slug: str, text: str) -> bool:
        try:
            return (self._data_dir / _name(slug)).read_bytes() == text.encode()
        except FileNotFoundError:
            return False

    def read(self, path: str) -> str | None:
        """The text of the idea saved at `path`, or None when the file is gone."""
        try:
            resolved = path_in_data_dir(path, self._data_dir)
            return (self._data_dir / resolved).read_text(
                encoding="utf-8", errors="replace"
            )
        except (MaterialError, FileNotFoundError):
            return None

    def save(self, slug: str, text: str) -> str:
        name = _name(slug)
        path = self._data_dir / name
        content = text.encode()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = write_temporary(path, content)
        try:
            # A link fails when the name exists, where replacing would overwrite.
            os.link(temporary, path)
        except FileExistsError:
            if path.read_bytes() != content:
                raise IdeaConflict(f"another idea is saved as {name}") from None
        finally:
            temporary.unlink(missing_ok=True)
        return name
