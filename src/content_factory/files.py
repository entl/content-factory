"""Writing a file so that it is never left half-written."""

import os
import uuid
from pathlib import Path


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
