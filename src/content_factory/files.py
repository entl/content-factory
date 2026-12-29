"""Writing a file so that it is never left half-written."""

import os
import re
import uuid
from pathlib import Path

_TEMPORARY = re.compile(r"\.[0-9a-f]{32}\.tmp")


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


def is_temporary(path: Path) -> bool:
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
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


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
