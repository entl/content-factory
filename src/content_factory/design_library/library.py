"""The design library: the stored entries and the usable design folders as one.

Reading it writes nothing, so a design placed by hand needs no registration.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from content_factory.design_library.ports import PictureFiles, UsableDesigns
from content_factory.design_library.rules import UNBUILT, shown_status
from content_factory.production.designs import DesignSurvey
from content_factory.storage.records import (
    DesignEntry,
    DesignEntryStatus,
    DesignPicture,
    IdeaOrigin,
    NewDesignEntry,
    PictureKind,
)
from content_factory.storage.repositories import OpenStore


@dataclass(frozen=True)
class LibraryPicture:
    id: int
    kind: PictureKind
    source: str | None
    path: Path


@dataclass(frozen=True)
class LibraryDesign:
    design_id: str
    name: str
    description: str | None
    status: DesignEntryStatus
    pictures: tuple[LibraryPicture, ...]
    brief: Any = None  # as stored, as JSON
    origin: IdeaOrigin | None = None
    usable: bool = False  # its folder holds a design episodes can be made in

    @property
    def is_unbuilt(self) -> bool:
        return self.status in UNBUILT


class DesignLibrary:
    def __init__(
        self, open_store: OpenStore, folders: UsableDesigns, files: PictureFiles
    ) -> None:
        self._open_store = open_store
        self._folders = folders
        self._files = files

    def find(self, design_id: str) -> LibraryDesign | None:
        """The listed design with the id."""
        return next((d for d in self.designs() if d.design_id == design_id), None)

    def reference_pictures(self, design_id: str) -> tuple[Path, ...]:
        design = self.find(design_id)
        if design is None:
            return ()
        return tuple(p.path for p in design.pictures if p.kind == "reference")

    def designs(self) -> list[LibraryDesign]:
        """The listed ones, by name, ignoring case."""
        usable = {each.folder.name for each in self._folders.survey().available}
        with self._open_store() as store:
            entries = {each.design_id: each for each in store.design_library.list_all()}
            pictures = store.design_library.list_pictures()
        listed = [
            design
            for design_id in usable | entries.keys()
            if (
                design := self._design(
                    design_id, entries.get(design_id), design_id in usable, pictures
                )
            )
            is not None
        ]
        return sorted(listed, key=lambda each: (each.name.casefold(), each.design_id))

    def _design(
        self,
        design_id: str,
        entry: DesignEntry | None,
        usable: bool,
        pictures: Sequence[DesignPicture],
    ) -> LibraryDesign | None:
        status = shown_status(None if entry is None else entry.status, usable=usable)
        if status is None:
            return None
        if entry is None:
            return LibraryDesign(design_id, design_id, None, status, (), usable=usable)
        shown = tuple(
            LibraryPicture(
                each.id,
                each.kind,
                each.source,
                self._files.path(design_id, each.kind, each.file_name),
            )
            for each in pictures
            if each.entry_id == entry.id
            and self._files.can_show(design_id, each.kind, each.file_name)
        )
        name = entry.name or design_id
        return LibraryDesign(
            design_id,
            name,
            entry.description,
            status,
            shown,
            entry.brief,
            entry.origin,
            usable,
        )

    def add_published(
        self, design_id: str, description: str, stills: Sequence[Path]
    ) -> None:
        """A design that a design job published, with the stills the owner saw.

        Raises `OSError`; adding it again is safe.
        """
        names = self._write_stills(design_id, [each.read_bytes() for each in stills])
        with self._open_store() as store:
            entry = store.design_library.mark_ready(design_id, description)
            # Without the kept stills there is nothing to replace others with.
            if names:
                store.design_library.replace_stills(entry, names)

    def save_stills(self, design_id: str, stills: Sequence[bytes]) -> None:
        """Replace the stills of a ready design; its references stay."""
        names = self._write_stills(design_id, stills)
        with self._open_store() as store:
            entry = store.design_library.ensure(
                NewDesignEntry(design_id=design_id, status="ready")
            )
            store.design_library.replace_stills(entry, names)

    def _write_stills(self, design_id: str, stills: Sequence[bytes]) -> list[str]:
        # The files first, so that no row points to one that is not whole.
        names = [f"still-{number}.jpg" for number in range(1, len(stills) + 1)]
        for name, content in zip(names, stills, strict=True):
            self._files.write(design_id, "still", name, content)
        return names


class OfferedDesigns:
    """The usable designs a new vision may name: all but the archived ones."""

    def __init__(self, folders: UsableDesigns, open_store: OpenStore) -> None:
        self._folders = folders
        self._open_store = open_store

    def survey(self) -> DesignSurvey:
        survey = self._folders.survey()
        with self._open_store() as store:
            entries = store.design_library.list_all()
        archived = {each.design_id for each in entries if each.status == "archived"}
        available = tuple(
            each for each in survey.available if each.folder.name not in archived
        )
        return DesignSurvey(available, survey.problems)
