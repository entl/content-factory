"""The serial's bible as a file beside its vision."""

from pathlib import Path

from content_factory.files import (
    UnusableText,
    create_atomically,
    read_text,
    write_atomically,
)
from content_factory.pipeline.role_inputs import required_text
from content_factory.pipeline.vision_document import VisionDocument
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import StepFailed


def read_section(path: Path) -> str:
    """An episode's bible section, trimmed. Raises `UnusableText`."""
    text = read_text(path)
    # A heading of its own could pose as another episode's section.
    if any(line.lstrip().startswith("#") for line in text.splitlines()):
        raise UnusableText("has a heading: no line may start with #")
    return text.strip()


def _separator(before: bytes) -> bytes:
    """What leaves one blank line between `before` and the next block."""
    if before.endswith((b"\n\n", b"\n\r\n")):
        return b""
    return b"\n" if before.endswith(b"\n") else b"\n\n"


class Bibles:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def check(self, slug: str, episodes: int, design_id: str) -> None:
        self._vision(slug, episodes, design_id)

    def keep(self, slug: str, episodes: int, written_for: str, design_id: str) -> None:
        vision = self._vision(slug, episodes, written_for)
        paths = self._paths(slug)
        create_atomically(paths.bible, vision.bible(slug, design_id).encode())

    def _vision(self, slug: str, episodes: int, design_id: str) -> VisionDocument:
        return VisionDocument.read(self._paths(slug).vision, episodes, design_id)

    def _paths(self, slug: str) -> EpisodePaths:
        # Only the serial's paths are used.
        return EpisodePaths(self._data_dir, slug, "ep-01")

    def add_episode(self, paths: EpisodePaths, number: int) -> None:
        heading = f"## Established in episode {number}"
        if heading in required_text(paths.bible, self._data_dir).splitlines():
            return
        try:
            section = read_section(paths.bible_section)
        except UnusableText as error:
            name = paths.bible_section.relative_to(self._data_dir).as_posix()
            raise StepFailed(f"{name} {error}") from None
        before = paths.bible.read_bytes()
        block = f"{heading}\n\n{section}\n".encode()
        write_atomically(paths.bible, before + _separator(before) + block)
