"""The lock of a serial's folder, beside it: one process works on it at a time."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from content_factory.locking import file_lock
from content_factory.production.episode import EpisodePaths


def serial_lock_file(paths: EpisodePaths) -> Path:
    # Beside the serial folder, so that whoever is refused leaves that untouched.
    return paths.serial.parent / f".{paths.slug}.lock"


@contextmanager
def serial_lock(paths: EpisodePaths) -> Iterator[None]:
    """Hold the only lock of the episode's serial, or raise `Locked` at once."""
    lock = serial_lock_file(paths)
    lock.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(lock):
        yield
