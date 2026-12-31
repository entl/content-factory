"""The design of the library a researcher's idea refers to.

The owner's ideas are never held to one: the director chooses for them.
"""

from typing import Protocol

from content_factory.analysis.idea_document import read_design_reference
from content_factory.design_jobs.asking import ReadIdea
from content_factory.design_library.library import LibraryDesign
from content_factory.storage.records import Idea


class LibraryDesigns(Protocol):
    def find(self, design_id: str) -> LibraryDesign | None: ...


class IdeaDesigns:
    def __init__(self, read_idea: ReadIdea, library: LibraryDesigns) -> None:
        self._read_idea = read_idea
        self._library = library

    def suggested(self, idea: Idea) -> str | None:
        """The design the researcher named for the idea."""
        if idea.origin != "researcher":
            return None
        text = self._read_idea(idea.path)
        return None if text is None else read_design_reference(text)

    def proposed(self, idea: Idea) -> LibraryDesign | None:
        """The named design, while it is not built."""
        design_id = self.suggested(idea)
        design = None if design_id is None else self._library.find(design_id)
        return design if design is not None and design.is_unbuilt else None

    def awaiting_image(self, idea: Idea) -> str | None:
        """The design that keeps the idea in the inbox until it has a picture."""
        design = self.proposed(idea)
        return None if design is None or design.pictures else design.design_id
