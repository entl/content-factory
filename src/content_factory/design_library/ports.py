"""What the design library and its stills need from outside."""

from pathlib import Path
from typing import Protocol

from content_factory.production.designs import DesignSurvey
from content_factory.production.episode import Design
from content_factory.storage.records import PictureKind


class UsableDesigns(Protocol):
    def survey(self) -> DesignSurvey: ...


class PictureFiles(Protocol):
    def can_show(self, design_id: str, kind: PictureKind, file_name: str) -> bool:
        """Whether the file is there and may be shown."""
        ...

    def path(self, design_id: str, kind: PictureKind, file_name: str) -> Path: ...

    def delete(self, design_id: str, kind: PictureKind, file_name: str) -> None: ...

    def write(
        self, design_id: str, kind: PictureKind, file_name: str, content: bytes
    ) -> None:
        """Never leaves the file half-written. Raises `OSError`."""
        ...


class NoStills(Exception):
    """A source is there but gives no stills. The message says why."""


class StillSource(Protocol):
    def stills(self, design: Design) -> list[bytes] | None:
        """None when the design has no such source. Raises `NoStills`."""
        ...
