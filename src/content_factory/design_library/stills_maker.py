"""Gives every ready design that has no still its stills."""

from collections.abc import Callable, Sequence

from content_factory.design_library.library import DesignLibrary, LibraryDesign
from content_factory.design_library.ports import NoStills, StillSource, UsableDesigns
from content_factory.files import Obstructed
from content_factory.production.episode import Design


class StillsMaker:
    def __init__(
        self,
        library: DesignLibrary,
        folders: UsableDesigns,
        sources: Sequence[StillSource],
        report: Callable[[str], None],
    ) -> None:
        """The first source a design has is the one its stills come from."""
        self._library = library
        self._folders = folders
        self._sources = sources
        self._report = report

    def run(self) -> bool:
        """Report a line for each design handled; False when any failed."""
        designs = {each.folder.name: each for each in self._folders.survey().available}
        succeeded = True
        for each in self._library.designs():
            if _lacks_stills(each) and each.design_id in designs:
                succeeded &= self._make(designs[each.design_id])
        return succeeded

    def _make(self, design: Design) -> bool:
        design_id = design.folder.name
        try:
            stills = self._first_stills(design)
            if stills is not None:
                self._library.save_stills(design_id, stills)
        except (NoStills, Obstructed, OSError) as error:
            # The reason may hold the end of a render's log, which has many lines.
            self._report(f"{design_id}: failed: {' '.join(str(error).split())}")
            return False
        found = "no source found" if stills is None else "stills made"
        self._report(f"{design_id}: {found}")
        return True

    def _first_stills(self, design: Design) -> list[bytes] | None:
        for source in self._sources:
            stills = source.stills(design)
            if stills is not None:
                return stills
        return None


def _lacks_stills(design: LibraryDesign) -> bool:
    return design.status == "ready" and not any(
        each.kind == "still" for each in design.pictures
    )
