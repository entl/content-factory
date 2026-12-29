"""The drafts the owner has not confirmed, as the API reads and confirms them."""

from content_factory.api.inputs import is_id
from content_factory.publish_confirmation import Draft, PublishConfirmation
from content_factory.storage.repositories import OpenStore


class OwnerPublications:
    """Who asks is not checked here: see `content_factory.api.access`."""

    def __init__(
        self, open_store: OpenStore, confirmation: PublishConfirmation
    ) -> None:
        self._open_store = open_store
        self._confirmation = confirmation

    def list_unconfirmed(self) -> list[Draft]:
        return self._confirmation.list_unconfirmed()

    def confirm(self, publication_id: int) -> bool:
        """False when there is no such publication."""
        if not is_id(publication_id):
            return False
        # The confirmation reports an unknown id as a failure of the storage.
        with self._open_store() as store:
            if store.publications.get(publication_id) is None:
                return False
        self._confirmation.confirm(publication_id)
        return True
