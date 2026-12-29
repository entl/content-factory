"""Reads from the store what the cleanup rules decide on."""

from collections import defaultdict
from datetime import datetime

from content_factory.cleanup.rules import Candidate
from content_factory.storage.repositories import OpenStore


def read_candidates(open_store: OpenStore) -> list[Candidate]:
    """Every episode. Raises `StorageError` when the database cannot be read."""
    with open_store() as store:
        slugs = {serial.id: serial.slug for serial in store.serials.list_all()}
        episodes = store.episodes.list_all()
        confirmations: defaultdict[int, list[datetime | None]] = defaultdict(list)
        for publication in store.publications.list_all():
            confirmations[publication.episode_id].append(publication.published_at)
    return [
        Candidate(
            slugs[episode.serial_id],
            episode.number,
            episode.status,
            tuple(confirmations[episode.id]),
        )
        for episode in episodes
    ]
