"""What the sound service needs from a source of free sounds."""

from dataclasses import dataclass
from typing import Protocol


class FreeSoundsError(Exception):
    """The source could not be used. The message never holds a key."""


@dataclass(frozen=True)
class FreeSound:
    number: int  # the source's own ID
    content: bytes  # MP3
    url: str  # built from the ID, never text of the source


class FreeSounds(Protocol):
    def find(self, query: str, seconds: float) -> FreeSound | None:
        """A CC0 sound for the query, or None when there is none.

        Raises `FreeSoundsError`.
        """
        ...
