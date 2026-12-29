"""What becomes of serials, episodes and ideas as work finishes or is dropped.

Every function changes one store, so that its changes are saved together with
whatever else that store's transaction holds.
"""

from datetime import datetime

from content_factory.storage.records import (
    NewEpisode,
    NewPublication,
    Serial,
)
from content_factory.storage.repositories import Store

PLATFORM = "tiktok"


def start_production(store: Store, serial: Serial, episodes: int) -> None:
    """Does nothing when production has started already."""
    if serial.status != "vision":
        return
    store.serials.change_status(serial.id, "production")
    for number in range(1, episodes + 1):
        store.episodes.add(
            NewEpisode(serial_id=serial.id, number=number, status="pending")
        )


def record_draft(
    store: Store,
    serial: Serial,
    episode_id: int,
    post_id: str | None,
    sent_at: datetime,
) -> None:
    if not store.publications.get_for_episode(episode_id):
        store.publications.record_draft(
            NewPublication(
                episode_id=episode_id,
                platform=PLATFORM,
                postiz_post_id=post_id,
                draft_sent_at=sent_at,
            )
        )
    # The owner may have confirmed it since: an answer is replayed after a crash.
    episode = store.episodes.get_by_id(episode_id)
    assert episode is not None
    if episode.status != "published":
        store.episodes.change_status(episode_id, "draft_sent")
    _close_if_complete(store, serial.id)


def drop_from(store: Store, serial: Serial, number: int) -> None:
    """Drop that episode and every later one that is not sent; 0 drops the serial."""
    if number == 0:
        store.serials.change_status(serial.id, "dropped")
        return
    for episode in store.episodes.list_for_serial(serial.id):
        if episode.number >= number and episode.status not in (
            "draft_sent",
            "published",
        ):
            store.episodes.change_status(episode.id, "dropped")
    _close_if_complete(store, serial.id)


def _close_if_complete(store: Store, serial_id: int) -> None:
    """End a serial that has nothing left to make or send."""
    statuses = {each.status for each in store.episodes.list_for_serial(serial_id)}
    kept = statuses - {"dropped"}
    if not kept:
        store.serials.change_status(serial_id, "dropped")
    elif kept <= {"draft_sent", "published"}:
        store.serials.change_status(serial_id, "finished")
