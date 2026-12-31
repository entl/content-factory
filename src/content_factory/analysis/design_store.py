"""The design library as an analysis reads and extends it."""

import logging
from collections.abc import Sequence

from content_factory.analysis.idea_rules import KeptDesign
from content_factory.analysis.ports import KnownDesign
from content_factory.analysis.thumbnails import Thumbnails, video_address, video_id
from content_factory.design_library.editor import LibraryEditor, NewProposal
from content_factory.design_library.errors import (
    InvalidDesign,
    RefusedChange,
    UnknownDesign,
)
from content_factory.design_library.library import DesignLibrary
from content_factory.storage.repositories import OpenStore

_log = logging.getLogger(__name__)


class StoredDesigns:
    def __init__(
        self,
        open_store: OpenStore,
        library: DesignLibrary,
        editor: LibraryEditor,
        thumbnails: Thumbnails,
    ) -> None:
        self._open_store = open_store
        self._library = library
        self._editor = editor
        self._thumbnails = thumbnails

    def known(self) -> tuple[KnownDesign, ...]:
        return tuple(
            KnownDesign(
                design.design_id,
                design.name,
                design.description,
                design.status,
                tuple(picture.path for picture in design.pictures),
            )
            for design in self._library.designs()
        )

    def names_in_use(self) -> frozenset[str]:
        with self._open_store() as store:
            entries = store.design_library.list_all()
        stored = {each.name or each.design_id for each in entries}
        return frozenset(stored | {design.name for design in self.known()})

    def proposed_waiting(self) -> int:
        """The researcher's proposals that are not being made, built or archived."""
        with self._open_store() as store:
            entries = store.design_library.list_all()
        return sum(
            each.status == "proposed" and each.origin == "researcher"
            for each in entries
        )

    def new_id(self, name: str, reserved: Sequence[str]) -> str:
        return self._editor.new_design_id(name, reserved)

    def save(self, design: KeptDesign) -> None:
        """Saving it again changes nothing. A failed thumbnail leaves it out."""
        proposal = NewProposal(
            design.name, design.description, design.brief, "researcher"
        )
        try:
            self._editor.save_proposed(design.design_id, proposal)
        except RefusedChange as error:  # the owner took the name meanwhile
            _log.warning("a proposed design is left out: %s", error)
            return
        references = design.brief["references"]
        videos = dict.fromkeys(video_id(each["address"]) for each in references)
        for video in videos:
            if video is not None:
                self._add_thumbnail(design.design_id, video)

    def _add_thumbnail(self, design_id: str, video: str) -> None:
        content = self._thumbnails.fetch(video)
        if content is None:
            return
        try:
            self._editor.add_picture(
                design_id,
                content,
                source=video_address(video),
                stem=f"youtube-{video}",
            )
        except (InvalidDesign, RefusedChange, UnknownDesign) as error:
            _log.warning("a reference picture was not saved: %s", error)
