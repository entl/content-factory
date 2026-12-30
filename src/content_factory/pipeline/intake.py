"""How an idea gets into the inbox, submitted or found as a file."""

import logging
import re
from dataclasses import dataclass

from content_factory.errors import StorageError
from content_factory.pipeline.outcome import Outcome
from content_factory.pipeline.ports import IdeaConflict, IdeaInbox
from content_factory.storage.records import Idea, IdeaOrigin, NewIdea, NewStepRun
from content_factory.storage.repositories import OpenStore

_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")
_log = logging.getLogger(__name__)


def is_slug(text: str) -> bool:
    return _SLUG.fullmatch(text) is not None


@dataclass(frozen=True)
class Submitted:
    idea: Idea
    added: bool  # False: it was in the inbox already


class IdeaIntake:
    def __init__(self, open_store: OpenStore, inbox: IdeaInbox) -> None:
        self._open_store = open_store
        self._inbox = inbox

    def submit(self, slug: str, text: str) -> Submitted:
        """Put an idea in the inbox; submitting it again changes nothing.

        Raises `IdeaConflict` when another idea has the slug.
        """
        if not is_slug(slug):
            raise ValueError(
                "a slug is lowercase letters, digits and hyphens, "
                "starting with a letter or digit"
            )
        if not text.strip():
            raise ValueError("the idea is blank")
        known = self._find(slug)
        if known is not None:
            # Never written again: the file is the only record of the idea's text.
            if not self._inbox.holds(slug, text):
                raise IdeaConflict(
                    f"idea {slug} is already submitted, and its file does not hold "
                    "this text"
                )
            return Submitted(known, added=False)
        return self.register(slug, self._inbox.save(slug, text))

    def register(self, slug: str, path: str, origin: IdeaOrigin = "owner") -> Submitted:
        """Add the saved idea to the inbox, unless it is there already."""
        try:
            with self._open_store() as store:
                found = store.ideas.get_by_slug(slug)
                if found is not None:
                    return Submitted(found, added=False)
                idea = store.ideas.add(NewIdea(slug=slug, path=path, origin=origin))
                run = store.step_runs.start(
                    NewStepRun(step="idea", round=1, idea_id=idea.id)
                )
                store.step_runs.finish(run.id, "succeeded", Outcome().to_json())
                return Submitted(idea, added=True)
        except StorageError:
            # Another process may have added it between the read and the insert.
            known = self._find(slug)
            if known is None:
                raise
            return Submitted(known, added=False)

    def _find(self, slug: str) -> Idea | None:
        with self._open_store() as store:
            return store.ideas.get_by_slug(slug)

    def pick_up(self) -> None:
        """Register the idea files the inbox does not know yet, oldest first."""
        scan = self._inbox.scan()
        for skipped in scan.skipped:
            _log.warning("skipped idea file %s: it %s", skipped.name, skipped.reason)
        if not scan.ideas:
            return
        with self._open_store() as store:
            known = {idea.slug for idea in store.ideas.list_all()}
            # An analysis registers its own ideas. Taken here before it has, one
            # would count as the owner's.
            known |= store.analyses.kept_idea_slugs()
        for found in scan.ideas:
            if found.slug not in known:
                self.register(found.slug, found.path)
