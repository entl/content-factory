"""How an idea gets into the inbox, submitted or found as a file."""

import logging
import re

from content_factory.errors import StorageError
from content_factory.pipeline.outcome import Outcome
from content_factory.pipeline.ports import IdeaInbox
from content_factory.storage.records import NewIdea, NewStepRun
from content_factory.storage.repositories import OpenStore

_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")
_log = logging.getLogger(__name__)


def is_slug(text: str) -> bool:
    return _SLUG.fullmatch(text) is not None


class IdeaIntake:
    def __init__(self, open_store: OpenStore, inbox: IdeaInbox) -> None:
        self._open_store = open_store
        self._inbox = inbox

    def is_known(self, slug: str) -> bool:
        with self._open_store() as store:
            return store.ideas.get_by_slug(slug) is not None

    def register(self, slug: str, path: str) -> None:
        """Add the saved idea to the inbox, unless it is there already."""
        try:
            with self._open_store() as store:
                if store.ideas.get_by_slug(slug) is not None:
                    return
                idea = store.ideas.add(NewIdea(slug=slug, path=path))
                run = store.step_runs.start(
                    NewStepRun(step="idea", round=1, idea_id=idea.id)
                )
                store.step_runs.finish(run.id, "succeeded", Outcome().to_json())
        except StorageError:
            # Another process may have added it between the read and the insert.
            if not self.is_known(slug):
                raise

    def pick_up(self) -> None:
        """Register the idea files the inbox does not know yet, oldest first."""
        scan = self._inbox.scan()
        for skipped in scan.skipped:
            _log.warning("skipped idea file %s: it %s", skipped.name, skipped.reason)
        if not scan.ideas:
            return
        with self._open_store() as store:
            known = {idea.slug for idea in store.ideas.list_all()}
        for found in scan.ideas:
            if found.slug not in known:
                self.register(found.slug, found.path)
