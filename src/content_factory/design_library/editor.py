"""The changes of the library by the owner and the researcher.

Each is checked and made under the library's lock, so that two at once cannot
both take a name, and no design is archived while a job for it starts.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from content_factory.design_jobs.ports import DesignNames
from content_factory.design_jobs.rules import design_name
from content_factory.design_library import rules
from content_factory.design_library.errors import (
    NameTaken,
    RefusedChange,
    UnknownDesign,
)
from content_factory.design_library.images import picture_suffix
from content_factory.design_library.ports import PictureFiles, UsableDesigns
from content_factory.storage.records import (
    DesignEntry,
    DesignPicture,
    IdeaOrigin,
    NewDesignEntry,
    NewDesignPicture,
)
from content_factory.storage.repositories import OpenStore, Store


@dataclass(frozen=True)
class NewProposal:
    """A proposed design before it has an id."""

    name: str
    description: str
    brief: Any  # a design brief as JSON
    origin: IdeaOrigin


class LibraryEditor:
    def __init__(
        self,
        open_store: OpenStore,
        folders: UsableDesigns,
        files: PictureFiles,
        names: DesignNames,
    ) -> None:
        self._open_store = open_store
        self._folders = folders
        self._files = files
        self._names = names

    # Names and proposals

    def rename(self, design_id: str, name: str, description: str | None) -> None:
        """Raises `UnknownDesign` and `NameTaken`."""
        usable = self._usable()
        with self._open_store() as store:
            store.design_library.lock()
            entry = self._entry(store, design_id, usable)
            self._check_name(store, name, usable, design_id)
            store.design_library.save(
                replace(entry, name=name, description=description)
            )

    def new_design_id(self, name: str, reserved: Sequence[str]) -> str:
        """An id that no design, entry, job or `reserved` has."""
        with self._open_store() as store:
            return self._free_id(store, name, reserved)

    def propose(self, proposal: NewProposal) -> str:
        """Add the proposed design and return its id. Raises `NameTaken`."""
        usable = self._usable()
        with self._open_store() as store:
            store.design_library.lock()
            design_id = self._free_id(store, proposal.name, ())
            self._add(store, design_id, proposal, usable)
        return design_id

    def save_proposed(self, design_id: str, proposal: NewProposal) -> None:
        """Add it under an id chosen before. Adding it again changes nothing.

        Raises `NameTaken`.
        """
        usable = self._usable()
        with self._open_store() as store:
            store.design_library.lock()
            if store.design_library.get(design_id) is None:
                self._add(store, design_id, proposal, usable)

    # Pictures

    def add_picture(
        self,
        design_id: str,
        content: bytes,
        *,
        source: str | None = None,
        stem: str | None = None,
    ) -> None:
        """Add a reference picture; one with a `stem` that is there stays as it is.

        Raises `UnknownDesign`, `InvalidDesign` and `RefusedChange`.
        """
        file_name = f"{stem or uuid.uuid4().hex}{picture_suffix(content)}"
        usable = self._usable()
        with self._open_store() as store:
            store.design_library.lock()
            entry = self._entry(store, design_id, usable)
            references = [
                each
                for each in self._pictures(store, entry)
                if each.kind == "reference"
            ]
            if any(each.file_name == file_name for each in references):
                return
            if len(references) >= rules.MAX_REFERENCE_PICTURES:
                raise RefusedChange(
                    "a design has at most "
                    f"{rules.MAX_REFERENCE_PICTURES} reference pictures"
                )
            picture = NewDesignPicture(
                entry_id=entry.id,
                kind="reference",
                file_name=file_name,
                position=max((each.position for each in references), default=0) + 1,
                source=source,
            )
            self._write(design_id, picture, content)
            store.design_library.add_picture(picture)

    def replace_picture(self, design_id: str, picture_id: str, content: bytes) -> None:
        """Put the upload where the picture is, under a new id.

        Raises `UnknownDesign`, `InvalidDesign` and `RefusedChange`.
        """
        file_name = f"{uuid.uuid4().hex}{picture_suffix(content)}"
        usable = self._usable()
        with self._open_store() as store:
            store.design_library.lock()
            entry = self._entry(store, design_id, usable)
            old = next(
                (
                    each
                    for each in self._pictures(store, entry)
                    if str(each.id) == picture_id
                ),
                None,
            )
            if old is None:
                raise UnknownDesign("there is no such picture")
            new = NewDesignPicture(
                entry_id=entry.id,
                kind=old.kind,
                file_name=file_name,
                position=old.position,
            )
            self._write(design_id, new, content)
            store.design_library.remove_picture(old.id)
            store.design_library.add_picture(new)
        self._files.delete(design_id, old.kind, old.file_name)

    # Archive

    def archive(self, design_id: str) -> None:
        """Raises `UnknownDesign` and `RefusedChange`."""
        usable = self._usable()
        with self._open_store() as store:
            store.design_library.lock()
            entry = self._entry(store, design_id, usable)
            being_made = store.design_jobs.open_for_design(design_id) is not None
            if being_made or (entry.status == "being_made" and not usable):
                raise RefusedChange("the design is being made")
            waiting = store.design_ties.list_waiting()
            if any(each.design_name == design_id for each in waiting):
                raise RefusedChange("a serial waits for the design")
            store.design_library.save(replace(entry, status="archived"))

    def restore(self, design_id: str) -> None:
        """Raises `UnknownDesign`."""
        usable = self._usable()
        with self._open_store() as store:
            store.design_library.lock()
            entry = self._entry(store, design_id, usable)
            if entry.status == "archived":
                status = rules.restored_status(
                    has_brief=entry.brief is not None, usable=design_id in usable
                )
                store.design_library.save(replace(entry, status=status))

    # Shared

    def _usable(self) -> set[str]:
        return {each.folder.name for each in self._folders.survey().available}

    def _entry(self, store: Store, design_id: str, usable: set[str]) -> DesignEntry:
        """The listed design's entry; a hand-placed design gets one."""
        entry = store.design_library.get(design_id)
        if entry is None:
            if design_id not in usable:
                raise UnknownDesign("there is no such design")
            return store.design_library.ensure(
                NewDesignEntry(design_id=design_id, status="ready")
            )
        if rules.shown_status(entry.status, usable=design_id in usable) is None:
            raise UnknownDesign("there is no such design")
        return entry

    def _check_name(
        self, store: Store, name: str, usable: set[str], own_id: str | None
    ) -> None:
        entries = {e.design_id: e for e in store.design_library.list_all()}
        others = [
            entries[each].name or each if each in entries else each
            for each in entries.keys() | usable
            if each != own_id
        ]
        if rules.is_name_taken(name, others):
            raise NameTaken(f"another design has the name {name}")

    def _free_id(self, store: Store, name: str, reserved: Sequence[str]) -> str:
        taken = [each.design_id for each in store.design_library.list_all()]
        taken += [
            job.name for job in store.design_jobs.list_all() if job.status != "rejected"
        ]
        return self._names.free_name(design_name(name), [*taken, *reserved])

    def _add(
        self,
        store: Store,
        design_id: str,
        proposal: NewProposal,
        usable: set[str],
    ) -> None:
        self._check_name(store, proposal.name, usable, None)
        store.design_library.add(
            NewDesignEntry(
                design_id=design_id,
                status="proposed",
                name=proposal.name,
                description=proposal.description,
                brief=proposal.brief,
                origin=proposal.origin,
            )
        )

    def _pictures(self, store: Store, entry: DesignEntry) -> list[DesignPicture]:
        return [
            each
            for each in store.design_library.list_pictures()
            if each.entry_id == entry.id
        ]

    def _write(self, design_id: str, picture: NewDesignPicture, content: bytes) -> None:
        """The file first, so that no row points to one that is not whole."""
        try:
            self._files.write(design_id, picture.kind, picture.file_name, content)
        except OSError as error:
            raise RefusedChange(
                f"the picture cannot be saved: {error.strerror}"
            ) from None
