"""Taking a new idea from the owner."""

from content_factory.api.inputs import clean_text
from content_factory.pipeline.intake import IdeaIntake, Submitted
from content_factory.production.episode import serial_slug
from content_factory.storage.repositories import OpenStore


class IdeaPosting:
    def __init__(self, open_store: OpenStore, intake: IdeaIntake) -> None:
        self._open_store = open_store
        self._intake = intake

    def post(self, text: str) -> Submitted:
        """The same idea, also with other whitespace, is taken once.

        Raises `InvalidInput`, and `IdeaConflict`.
        """
        text = clean_text(text, "the idea")
        # The suffix keeps it apart from `measure-episode`'s folders in `serials/`.
        slug = f"{serial_slug(text)}-p"
        with self._open_store() as store:
            known = store.ideas.get_by_slug(slug)
        if known is not None:
            return Submitted(known, added=False)
        return self._intake.submit(slug, text)
