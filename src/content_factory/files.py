"""Writing a file so that it is never left half-written."""

import os
import re
import time
import uuid
from pathlib import Path, PurePath

_TEMPORARY = re.compile(r"\.[0-9a-f]{32}\.tmp")
# Windows refuses to replace a file that a reader, a backup say, has open.
_REPLACE_WAITS = (0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8)
# Folders with these names hold installed or generated files.
SKIPPED_FOLDERS = frozenset(
    {"node_modules", ".git", "out", "dist", "build", ".cache", "__pycache__"}
)


class Obstructed(Exception):
    """A link, or a file or folder in the way, where a file is to be written."""


def is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def check_destination(root: Path, path: Path) -> None:
    """Refuse a link, or a file or folder in the way, on the way to `path`."""
    current = root
    for part in path.relative_to(root).parts:
        if current.exists() and not current.is_dir():
            raise Obstructed(f"a file is where a folder must go: {current}")
        current /= part
        if is_link(current):
            raise Obstructed(f"will not write through a link: {current}")
    if current.is_dir():
        raise Obstructed(f"a folder is where a file must go: {current}")


class UnusableText(ValueError):
    """Why a file gives no text. The message never holds any of its content."""


def read_text(path: Path) -> str:
    """The file's text, without a byte order mark; blank text is unusable."""
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        raise UnusableText("is missing") from None
    except OSError:
        raise UnusableText("cannot be read") from None
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UnusableText("is not UTF-8 text") from None
    if not text.strip():
        raise UnusableText("is blank")
    return text


def is_temporary(path: PurePath) -> bool:
    """Whether `write_temporary` made it: an interrupted write leaves one behind."""
    return _TEMPORARY.fullmatch(path.name) is not None


def write_temporary(path: Path, content: bytes) -> Path:
    """Write `content` to disk beside `path`; replacing `path` with it is atomic."""
    temporary = path.with_name(f".{uuid.uuid4().hex}.tmp")
    try:
        with open(temporary, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return temporary


def write_atomically(path: Path, content: bytes) -> None:
    """Replace `path` in one step, creating its folder when needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = write_temporary(path, content)
    try:
        replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def replace_file(source: Path, target: Path) -> None:
    """Move `source` over `target` in one step, waiting a moment for its readers."""
    for wait in _REPLACE_WAITS:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(source, target)


def create_atomically(path: Path, content: bytes) -> bool:
    """Make `path` in one step; False when it exists, and it is then left alone."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = write_temporary(path, content)
    try:
        # A link fails when the name exists, where replacing would overwrite.
        os.link(temporary, path)
    except FileExistsError:
        return False
    finally:
        temporary.unlink(missing_ok=True)
    return True
