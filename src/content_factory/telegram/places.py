"""Reads a decision's serial and episode for its messages."""

from content_factory.storage.records import Decision
from content_factory.storage.repositories import Store
from content_factory.telegram.texts import Place


def place_of(store: Store, decision: Decision) -> Place:
    serial = decision.serial_id and store.serials.get_by_id(decision.serial_id)
    episode = decision.episode_id and store.episodes.get_by_id(decision.episode_id)
    return Place(serial.slug if serial else None, episode.number if episode else None)
