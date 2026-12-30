"""Which serials are open, what is paused and when a new one may start.

See docs/spec.md section 6. No pause is stored: it is worked out each time from
the open escalations and the waits for a design, so answering a question or
ending a wait is enough to resume.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from content_factory.errors import SerialLimitError
from content_factory.storage.records import (
    DEFAULT_CHANNEL,
    Decision,
    Episode,
    NewSerial,
    Serial,
    SerialStatus,
)
from content_factory.storage.repositories import OpenStore, Store

MAX_OPEN_SERIALS = 2
_OPEN_STATUSES: frozenset[SerialStatus] = frozenset({"vision", "production"})


@dataclass(frozen=True)
class OpenSerial:
    serial: Serial
    paused: bool


class Serials:
    def __init__(self, open_store: OpenStore) -> None:
        self._open_store = open_store

    def paused_episodes(self, serial_id: int) -> list[Episode]:
        """In number order."""
        with self._open_store() as store:
            # Before the episodes, so that every escalated one is among them.
            decisions = store.decisions.list_open_for_serial(serial_id)
            episodes = store.episodes.list_for_serial(serial_id)
        return paused_among(episodes, decisions)

    def open_serials(self) -> list[OpenSerial]:
        """Oldest first. Work goes to the first one that is not paused."""
        with self._open_store() as store:
            return _open_serials(store)

    def may_start(self) -> bool:
        """Whether `start` would accept another serial now."""
        with self._open_store() as store:
            return _refusal(_open_serials(store)) is None

    def start(
        self,
        slug: str,
        *,
        design_id: str | None = None,
        channel_id: str = DEFAULT_CHANNEL,
        also: Callable[[Store, Serial], None] | None = None,
    ) -> Serial:
        """`also` saves what belongs to the start, in the same transaction."""
        with self._open_store() as store:
            # Before the read, so that two starts cannot both find room.
            store.serials.lock_starts()
            refusal = _refusal(_open_serials(store))
            if refusal is not None:
                raise SerialLimitError(refusal)
            serial = store.serials.add(
                NewSerial(
                    slug=slug,
                    status="vision",
                    design_id=design_id,
                    channel_id=channel_id,
                )
            )
            if also is not None:
                also(store, serial)
            return serial


def _refusal(opened: list[OpenSerial]) -> str | None:
    """Why no new serial may start, or None when one may."""
    if len(opened) >= MAX_OPEN_SERIALS:
        return f"{len(opened)} serials are already open"
    if opened and not opened[0].paused:
        return f"serial {opened[0].serial.slug} is open and not paused"
    return None


def paused_among(
    episodes: Sequence[Episode], open_decisions: Sequence[Decision]
) -> list[Episode]:
    """The paused ones of a serial's episodes, given its open decisions."""
    escalations = _escalations(open_decisions)
    if not escalations:
        return []
    numbers = {episode.id: episode.number for episode in episodes}
    first_paused = min(
        # An escalation on the whole serial starts before every episode.
        0 if each.episode_id is None else numbers[each.episode_id]
        for each in escalations
    )
    return [episode for episode in episodes if episode.number >= first_paused]


def _escalations(decisions: Sequence[Decision]) -> list[Decision]:
    return [decision for decision in decisions if decision.kind == "escalation"]


def _open_serials(store: Store) -> list[OpenSerial]:
    """A serial that waits for its design counts as paused."""
    waiting = {each.serial_id for each in store.design_ties.list_waiting()}
    return [
        OpenSerial(
            serial,
            paused=serial.id in waiting
            or bool(_escalations(store.decisions.list_open_for_serial(serial.id))),
        )
        for serial in store.serials.list_all()
        if serial.status in _OPEN_STATUSES
    ]
