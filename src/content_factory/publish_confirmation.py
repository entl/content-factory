"""The owner's word that a draft was published (docs/spec.md section 5)."""

from dataclasses import dataclass
from typing import Protocol

from content_factory.errors import StorageError
from content_factory.storage.repositories import OpenStore, Store


@dataclass(frozen=True)
class Draft:
    publication_id: int
    platform: str
    serial_slug: str
    episode_number: int


class PublishConfirmation(Protocol):
    def list_unconfirmed(self) -> list[Draft]: ...

    def confirm(self, publication_id: int) -> None:
        """Confirming again changes nothing."""
        ...


def describe_draft(store: Store, publication_id: int) -> Draft:
    publication = store.publications.get(publication_id)
    if publication is None:
        raise StorageError(f"there is no publication {publication_id}")
    episode = store.episodes.get_by_id(publication.episode_id)
    assert episode is not None  # a foreign key
    serial = store.serials.get_by_id(episode.serial_id)
    assert serial is not None  # a foreign key
    return Draft(publication_id, publication.platform, serial.slug, episode.number)


class StorePublishConfirmation:
    def __init__(self, open_store: OpenStore) -> None:
        self._open_store = open_store

    def list_unconfirmed(self) -> list[Draft]:
        with self._open_store() as store:
            return [
                describe_draft(store, publication.id)
                for publication in store.publications.list_unpublished()
            ]

    def confirm(self, publication_id: int) -> None:
        with self._open_store() as store:
            publication = store.publications.get(publication_id)
            # The episode may have moved on since the first confirmation.
            if publication is not None and publication.published_at is not None:
                return
            confirmed = store.publications.confirm_published(publication_id)
            store.episodes.change_status(confirmed.episode_id, "published")
