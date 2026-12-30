"""What the collection needs from outside."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from content_factory.collection.items import Collection, Item, PreviousCollection


class SourceError(Exception):
    """Why a source gave nothing. The message is logged, so it never holds a key
    or any text of an answer.
    """


class UnusableCollection(Exception):
    """A saved collection that cannot be read back."""


@dataclass(frozen=True)
class Failure:
    """The last attempt to collect a source, which gave nothing."""

    at: datetime
    reason: str  # as it is logged


class Failures(Protocol):
    def failure(self, source: str) -> Failure | None:
        """None when the last attempt did not fail, or none was made."""
        ...


class Source(Protocol):
    name: str  # also the name of its folder
    attribution: str
    shows_growth: bool

    def missing_setting(self) -> str | None:
        """The setting without which it cannot collect, if that one is missing."""
        ...

    def collect(
        self,
        previous: PreviousCollection | None,
        checkpoint: Callable[[], None],
    ) -> Sequence[Item]:
        """Call `checkpoint` before each request. Raises `SourceError`."""
        ...


class Fetch(Protocol):
    def get(self, path: str, headers: Mapping[str, str] | None = None) -> bytes:
        """The body of the answer of one fixed host. Raises `SourceError`."""
        ...


class CollectionStore(Protocol):
    def newest_time(self, source: str, not_after: datetime) -> datetime | None: ...

    def newest(self, source: str, not_after: datetime) -> PreviousCollection | None:
        """Raises `UnusableCollection`."""
        ...

    def save(self, collection: Collection) -> None: ...

    def delete_expired(self, now: datetime) -> Sequence[str]:
        """Delete what is too old; says what could not be deleted, and why."""
        ...
