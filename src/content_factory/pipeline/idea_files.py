"""Ideas as files in `DATA_DIR/memory/ideas`."""

import os
from pathlib import Path

from content_factory.files import write_temporary
from content_factory.pipeline.ports import IdeaConflict


class IdeaFiles:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def save(self, slug: str, text: str) -> str:
        name = f"memory/ideas/{slug}.md"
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
