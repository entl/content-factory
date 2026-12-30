"""The ideas in the database and in their files."""

from content_factory.analysis.idea_rules import KeptIdea, KnownIdea
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.storage.repositories import OpenStore


class StoredIdeas:
    def __init__(
        self, open_store: OpenStore, files: IdeaFiles, intake: IdeaIntake
    ) -> None:
        self._open_store = open_store
        self._files = files
        self._intake = intake

    def ideas(self) -> tuple[KnownIdea, ...]:
        with self._open_store() as store:
            ideas = store.ideas.list_all()
            serials = {each.id: each.status for each in store.serials.list_all()}
        return tuple(
            KnownIdea(
                idea.slug,
                idea.origin,
                idea.status,
                None if idea.serial_id is None else serials[idea.serial_id],
                self._files.read(idea.path),
            )
            for idea in ideas
        )

    def is_taken(self, slug: str) -> bool:
        with self._open_store() as store:
            known = store.ideas.get_by_slug(slug)
        return known is not None or self._files.exists(slug)

    def save(self, idea: KeptIdea) -> None:
        """The file first: no step may start on an idea without it."""
        path = self._files.save(idea.slug, idea.text)
        self._intake.register(idea.slug, path, origin="researcher")
