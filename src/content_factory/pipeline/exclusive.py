"""One render at a time."""

import threading

from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import Renderer, RenderResult


class ExclusiveRenderer:
    """A `Renderer` that waits for its turn; renderers that share it never overlap."""

    def __init__(self, renderer: Renderer, turn: threading.Lock) -> None:
        self._renderer = renderer
        self._turn = turn

    def render(self, paths: EpisodePaths, design: Design, name: str) -> RenderResult:
        with self._turn:
            return self._renderer.render(paths, design, name)

    def discard(self, paths: EpisodePaths, name: str) -> None:
        self._renderer.discard(paths, name)
