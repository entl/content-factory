"""The serial's bible as a file beside its vision."""

from pathlib import Path

from content_factory.files import create_atomically
from content_factory.pipeline.vision_document import VisionDocument
from content_factory.production.episode import EpisodePaths


class Bibles:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def keep(self, slug: str, episodes: int, design_id: str) -> None:
        # Only the serial's paths are used.
        paths = EpisodePaths(self._data_dir, slug, "ep-01")
        vision = VisionDocument.read(paths.vision, episodes, design_id)
        create_atomically(paths.bible, vision.bible(slug).encode())
