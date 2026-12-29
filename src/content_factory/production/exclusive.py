"""One render at a time per `DATA_DIR`, between threads and between processes."""

import contextlib
import time
from collections.abc import Iterator
from pathlib import Path

from content_factory.locking import Locked, file_lock
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import Renderer, RenderResult
from content_factory.production.render_progress import RenderProgress

RENDER_LOCK = "render.lock"
_RETRY_SECONDS = 0.1


class ExclusiveRenderer:
    """A `Renderer` that waits for its turn and reports how far it is."""

    def __init__(self, renderer: Renderer) -> None:
        self._renderer = renderer

    def render(self, paths: EpisodePaths, design: Design, name: str) -> RenderResult:
        with RenderProgress(paths, name) as progress:
            with _turn(paths.data_dir):
                progress.running()
                result = self._renderer.render(paths, design, name)
            progress.finished(result.succeeded)
        return result

    def discard(self, paths: EpisodePaths, name: str) -> None:
        self._renderer.discard(paths, name)


@contextlib.contextmanager
def _turn(data_dir: Path) -> Iterator[None]:
    """Wait, without limit, until no other render holds the lock."""
    data_dir.mkdir(parents=True, exist_ok=True)
    with contextlib.ExitStack() as held:
        while True:
            try:
                held.enter_context(file_lock(data_dir / RENDER_LOCK))
                break
            except Locked:
                time.sleep(_RETRY_SECONDS)
        yield
