"""Media files that the tests of one test run make once and share."""

from collections.abc import Callable
from pathlib import Path


class SharedMedia:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def file(self, name: str, render: Callable[[Path], None]) -> Path:
        """The file `name`, which `render` writes if it is not there yet.

        The file appears under its name only when complete.
        """
        path = self._folder / name
        if not path.exists():
            # Ends like `name`: ffmpeg picks the format from the suffix.
            draft = self._folder / f"draft-{name}"
            render(draft)
            draft.rename(path)
        return path
