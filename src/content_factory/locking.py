"""A lock between processes. The OS frees it if the holder dies."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


class Locked(Exception):
    """Another holder has the lock."""


@contextmanager
def file_lock(path: Path) -> Iterator[None]:
    """Hold the only lock on `path`, or raise `Locked` at once."""
    with open(path, "ab") as file:
        try:
            if sys.platform == "win32":
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Locked(path) from None
        yield
