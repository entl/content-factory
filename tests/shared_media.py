"""Media files that the workers of one test run make once and share."""

import contextlib
import os
from collections.abc import Callable
from pathlib import Path


class SharedMedia:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(exist_ok=True)
        self._folder = folder

    def file(self, name: str, render: Callable[[Path], None]) -> Path:
        """The file `name`, which `render` writes if no worker has yet.

        The file appears under its name only when complete, and is never
        replaced, so another worker can be reading it at any time.
        """
        path = self._folder / name
        if not path.exists():
            # Ends like `name`: ffmpeg picks the format from the suffix.
            draft = self._folder / f"{os.getpid()}-{name}"
            render(draft)
            # Unlike a rename, a link does the same on every system when another
            # worker got there first: it fails and changes nothing.
            with contextlib.suppress(FileExistsError):
                path.hardlink_to(draft)
        return path
