"""The owner starts a design job; the pipeline worker runs it."""

from collections.abc import Callable
from dataclasses import asdict, replace
from typing import Any, Protocol

from content_factory.analysis.errors import RefusedResult
from content_factory.analysis.idea_document import read_brief
from content_factory.analysis.proposals import DesignBrief, design_brief
from content_factory.design_jobs import rules
from content_factory.design_jobs.ports import DesignNames
from content_factory.design_jobs.unseen import holds_unseen
from content_factory.design_library.errors import UnknownDesign
from content_factory.design_library.library import LibraryDesign
from content_factory.pipeline.intake import is_slug
from content_factory.pipeline.ports import Clock
from content_factory.storage.records import DesignJob, NewDesignJob
from content_factory.storage.repositories import OpenStore

# The text of an idea by its path in DATA_DIR, or None when it is missing.
ReadIdea = Callable[[str], str | None]


class UnknownIdea(Exception):
    """There is no idea with this slug."""


class NotStartable(Exception):
    """No job can be started for the idea. The message says why."""


class LibraryDesigns(Protocol):
    def find(self, design_id: str) -> LibraryDesign | None: ...


class DesignRequests:
    def __init__(
        self,
        open_store: OpenStore,
        read_idea: ReadIdea,
        names: DesignNames,
        clock: Clock,
    ) -> None:
        self._open_store = open_store
        self._read_idea = read_idea
        self._names = names
        self._clock = clock

    def start(self, slug: str) -> tuple[DesignJob, bool]:
        """The idea's job and whether it is new.

        Raises `UnknownIdea` and `NotStartable`.
        """
        if not is_slug(slug):
            raise UnknownIdea
        with self._open_store() as store:
            existing = store.design_jobs.latest(slug)
            idea = store.ideas.get_by_slug(slug)
            others = [
                job.name
                for job in store.design_jobs.list_all()
                if job.status != "rejected"
            ]
            others += [each.design_id for each in store.design_library.list_all()]
        if existing is not None and existing.status != "rejected":
            return existing, False
        if idea is None:
            raise UnknownIdea
        if idea.status != "inbox":
            raise NotStartable("the idea has left the inbox")
        text = self._read_idea(idea.path)
        brief = None if text is None else read_brief(text)
        if brief is None:
            raise NotStartable("the idea has no usable design brief")
        if any(holds_unseen(written) for written in _texts(brief)):
            raise NotStartable("the design brief holds an invisible character")
        job = NewDesignJob(
            idea_slug=slug,
            name=self._names.free_name(rules.design_name(brief.look), others),
            brief=asdict(brief),
            requested_at=self._clock(),
        )
        with self._open_store() as store:
            store.serials.lock_starts()
            current = store.ideas.get_by_slug(slug)
            assert current is not None
            if current.status != "inbox":
                raise NotStartable("the idea has left the inbox")
            made = store.design_jobs.request(job)
            if made is not None:
                return made, True
            # Another request made it in the same moment.
            found = store.design_jobs.latest(slug)
        assert found is not None
        return found, False


def _texts(brief: DesignBrief) -> list[str]:
    references = [(each.address, each.note) for each in brief.references]
    return [
        brief.look,
        brief.colours,
        brief.lettering,
        brief.motion,
        *(text for reference in references for text in reference),
    ]


class LibraryBuilds:
    """Starts the design job of a proposed design, one for all who refer to it."""

    def __init__(
        self, open_store: OpenStore, designs: LibraryDesigns, clock: Clock
    ) -> None:
        self._open_store = open_store
        self._designs = designs
        self._clock = clock

    def start(self, design_id: str) -> tuple[DesignJob, bool]:
        """The design's unfinished job and whether it is new.

        Raises `UnknownDesign` and `NotStartable`.
        """
        design = self._designs.find(design_id)
        if design is None:
            raise UnknownDesign("there is no such design")
        with self._open_store() as store:
            store.design_library.lock()
            existing = store.design_jobs.open_for_design(design_id)
            if existing is not None:
                return existing, False
            entry = store.design_library.get(design_id)
            if entry is None or not design.is_unbuilt or entry.status == "archived":
                raise NotStartable("only a proposed design can be built")
            if not design.pictures:
                raise NotStartable("a design without a picture cannot be built")
            made = store.design_jobs.request(
                NewDesignJob(
                    design_id=design_id,
                    name=design_id,
                    brief=_usable_brief(entry.brief),
                    requested_at=self._clock(),
                )
            )
            assert made is not None  # none is open, and the lock is held
            store.design_library.save(replace(entry, status="being_made"))
        return made, True


def _usable_brief(stored: Any) -> Any:
    try:
        brief = design_brief(stored, min_references=0)
    except (RefusedResult, KeyError, TypeError):
        raise NotStartable("the design has no usable brief") from None
    if any(holds_unseen(written) for written in _texts(brief)):
        raise NotStartable("the design brief holds an invisible character")
    return asdict(brief)
