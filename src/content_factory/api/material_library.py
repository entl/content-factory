"""The files of a decision's material, as they are now.

Every read checks again: what was safe when the decision was opened need not be.
"""

import os
from collections.abc import Callable
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Literal

from content_factory.api.file_rules import (
    MEDIA_TYPES,
    ServedFile,
    is_hidden_folder,
    is_redirected,
    walk,
)
from content_factory.api.plain_paths import is_plain
from content_factory.storage.records import Decision

ENTRY_LIMIT = 1_000

_TEXT = "text/plain; charset=utf-8"
_CONTENT_TYPES = MEDIA_TYPES | {".md": _TEXT, ".txt": _TEXT}

MaterialState = Literal["none", "missing", "empty", "found"]


@dataclass(frozen=True)
class MaterialFile:
    path: str  # within the material folder, or the name of the material file
    size: int
    content_type: str | None  # None: of a type that is not served


@dataclass(frozen=True)
class MaterialListing:
    state: MaterialState
    files: list[MaterialFile]
    truncated: bool = False  # the folder holds more than was looked at


@dataclass(frozen=True)
class _Material:
    listing: MaterialListing
    folder: Path  # what the listed paths are relative to


class MaterialLibrary:
    def __init__(
        self, decision: Callable[[int], Decision | None], data_dir: Path
    ) -> None:
        self._decision = decision
        self._data_dir = data_dir

    def listing(self, decision_id: int) -> MaterialListing | None:
        """None when there is no such decision."""
        material = self._material(decision_id)
        return None if material is None else material.listing

    def find(self, decision_id: int, path: str) -> ServedFile | None:
        """A file of the listing to serve, or None for every reason not to."""
        material = self._material(decision_id)
        if material is None:
            return None
        for file in material.listing.files:
            if file.path == path and file.content_type is not None:
                return ServedFile(material.folder / path, file.content_type)
        return None

    def _material(self, decision_id: int) -> _Material | None:
        decision = self._decision(decision_id)
        if decision is None:
            return None
        root = self._data_dir.resolve()
        if decision.material is None:
            return _Material(MaterialListing("none", []), root)
        missing = _Material(MaterialListing("missing", []), root)
        names = decision.material.split("/")
        if not is_plain(decision.material) or any(map(_is_hidden, names)):
            return missing
        target = root.joinpath(*names)
        if is_redirected(target):
            return missing
        if target.is_dir():
            return _Material(_folder_listing(target), target)
        if target.is_file():
            return _Material(_file_listing(target), target.parent)
        return missing


def _is_hidden(name: str) -> bool:
    return name.startswith(".") or is_hidden_folder(name)


def _hides(entry: os.DirEntry[str]) -> bool:
    return _is_hidden(entry.name)


def _file_listing(file: Path) -> MaterialListing:
    described = _described(file, file.parent)
    if described is None:
        return MaterialListing("missing", [])
    if described.size == 0:
        return MaterialListing("empty", [])
    return MaterialListing("found", [described])


def _folder_listing(folder: Path) -> MaterialListing:
    looked_at = list(islice(walk(folder, _hides), ENTRY_LIMIT + 1))
    files = [
        described
        for file in looked_at[:ENTRY_LIMIT]
        if file is not None and (described := _described(file, folder)) is not None
    ]
    files.sort(key=lambda each: each.path)
    state: MaterialState = "found" if files else "empty"
    return MaterialListing(state, files, truncated=len(looked_at) > ENTRY_LIMIT)


def _described(file: Path, folder: Path) -> MaterialFile | None:
    try:
        size = file.stat().st_size
    except FileNotFoundError:  # a render replaces its files
        return None
    content_type = _CONTENT_TYPES.get(file.suffix.lower())
    return MaterialFile(file.relative_to(folder).as_posix(), size, content_type)
