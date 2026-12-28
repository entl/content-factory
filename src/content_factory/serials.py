"""Which serials are open, what is paused and when a new one may start.

See docs/spec.md section 6. No pause is stored: it is worked out from the open
escalations each time, so answering one is enough to resume.
"""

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
            escalations = _open_escalations(store, serial_id)
            episodes = store.episodes.list_for_serial(serial_id)
        if not escalations:
            return []
        numbers = {episode.id: episode.number for episode in episodes}
        first_paused = min(
            # An escalation on the whole serial starts before every episode.
            0 if each.episode_id is None else numbers[each.episode_id]
            for each in escalations
        )
        return [episode for episode in episodes if episode.number >= first_paused]

    def open_serials(self) -> list[OpenSerial]:
        """Oldest first. Work goes to the first one that is not paused."""
        with self._open_store() as store:
            return _open_serials(store)

    def start(
        self,
        slug: str,
        *,
        design_id: str | None = None,
        channel_id: str = DEFAULT_CHANNEL,
    ) -> Serial:
        with self._open_store() as store:
            # Before the read, so that two starts cannot both find room.
            store.serials.lock_starts()
            opened = _open_serials(store)
            if len(opened) >= MAX_OPEN_SERIALS:
                raise SerialLimitError(f"{len(opened)} serials are already open")
            if opened and not opened[0].paused:
                raise SerialLimitError(
                    f"serial {opened[0].serial.slug} is open and not paused"
                )
            return store.serials.add(
                NewSerial(
                    slug=slug,
                    status="vision",
                    design_id=design_id,
                    channel_id=channel_id,
                )
            )


def _open_escalations(store: Store, serial_id: int) -> list[Decision]:
    return [
        decision
        for decision in store.decisions.list_open_for_serial(serial_id)
        if decision.kind == "escalation"
    ]


def _open_serials(store: Store) -> list[OpenSerial]:
    return [
        OpenSerial(serial, paused=bool(_open_escalations(store, serial.id)))
        for serial in store.serials.list_all()
        if serial.status in _OPEN_STATUSES
    ]
