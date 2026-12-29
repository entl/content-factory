"""Which files below a folder may be shown, and as what.

Shared by everything the API serves from `DATA_DIR`.
"""

import os
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

# No HTML or SVG: they could run scripts on the service's own origin.
MEDIA_TYPES = {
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
class ServedFile:
    path: Path
    content_type: str


def is_hidden_folder(name: str) -> bool:
    return name.casefold() in _HIDDEN_FOLDERS


def is_redirected(path: Path) -> bool:
    """Whether a resolved folder's path now goes through a link, or nowhere."""
    try:
        return path.resolve() != path
    except (OSError, RuntimeError):  # RuntimeError: a symlink loop
        return True


def walk(
    folder: Path, hides: Callable[[os.DirEntry[str]], bool]
) -> Iterator[Path | None]:
    """One item for every entry looked at: a file that may be shown, or None.

    Nearest to the top first, then by name. Follows no link.
    """
    waiting = deque([folder])
    while waiting:
        try:
            with os.scandir(waiting.popleft()) as found:
                entries = sorted(found, key=lambda each: each.name)
        except (FileNotFoundError, NotADirectoryError):
            continue
        for entry in entries:
            # A junction is not a symlink, but leads elsewhere just the same.
            shown = not (entry.is_symlink() or entry.is_junction() or hides(entry))
            if shown and entry.is_dir():
                waiting.append(Path(entry.path))
            yield Path(entry.path) if shown and entry.is_file() else None
