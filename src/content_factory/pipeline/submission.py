"""Putting an idea into the inbox."""

import re
from dataclasses import dataclass

from content_factory.pipeline.outcome import Outcome
from content_factory.pipeline.ports import IdeaConflict, IdeaInbox
from content_factory.storage.records import Idea, NewIdea, NewStepRun
from content_factory.storage.repositories import OpenStore

_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")


def is_slug(text: str) -> bool:
    return _SLUG.fullmatch(text) is not None


@dataclass(frozen=True)
class Submitted:
    idea: Idea
    added: bool  # False: it was in the inbox already


class IdeaSubmission:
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
        with self._open_store() as store:
            known = store.ideas.get_by_slug(slug)
        if known is not None:
            # Never written again: the file is the only record of the idea's text.
            if not self._inbox.holds(slug, text):
                raise IdeaConflict(
                    f"idea {slug} is already submitted, and its file does not hold "
                    "this text"
                )
            return Submitted(known, added=False)
        path = self._inbox.save(slug, text)
        with self._open_store() as store:
            found = store.ideas.get_by_slug(slug)
            if found is not None:
                return Submitted(found, added=False)
            idea = store.ideas.add(NewIdea(slug=slug, path=path))
            run = store.step_runs.start(
                NewStepRun(step="idea", round=1, idea_id=idea.id)
            )
            store.step_runs.finish(run.id, "succeeded", Outcome().to_json())
        return Submitted(idea, added=True)
