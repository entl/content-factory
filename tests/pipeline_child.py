"""One process of the pipeline that a test can end without any cleanup.

`python pipeline_child.py <database> <folder> [<action> <point> [<episode>]]`
submits the idea, runs, approves the vision and runs again. At the point it
exits (`exit`) or stays (`hang`). Points are `start:<call>` and `end:<call>` of a
fake, `saved:<step>` after a step run's result is committed, `asked:` after a
decision is committed, and `before:idea` and `written:idea` around the idea's
file.
"""

import os
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any

from pipeline_fakes import SLUG, Factory, KeptConnections

from content_factory.files import write_atomically
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store
from content_factory.storage.repositories import OpenStore, Store

EXITED = 77
# The step run that must be saved before the process ends at the other's point.
_AFTER = {"start:animate": "sfx", "start:sfx": "animation"}


class Point:
    def __init__(self, database: Secret, folder: Path, args: list[str]) -> None:
        self.database = database
        self.folder = folder
        self.action, self.name, self.episode = [*args, "", "", ""][:3]

    def reached(self, name: str, episode: str = "") -> None:
        if name != self.name or (self.episode and episode != self.episode):
            return
        if other := _AFTER.get(name):
            _wait_for_saved(self.database, other, episode)
        if self.action == "hang":
            write_atomically(self.folder / "hanging", str(os.getpid()).encode())
            time.sleep(120)
        os._exit(EXITED)


def _wait_for_saved(database: Secret, step: str, episode: str) -> None:
    number = int(episode.removeprefix("ep-"))
    while True:
        with open_store(database) as store:
            serial = store.serials.get_by_slug(SLUG)
            assert serial is not None
            found = store.episodes.get(serial.id, number)
            assert found is not None
            runs = store.step_runs.list_for_episode(found.id)
        if any(run.step == step and run.finished_at for run in runs):
            return
        time.sleep(0.05)


def watched(database: Secret, point: Point) -> OpenStore:
    """A store that reports what it committed."""
    stores = KeptConnections(database)

    @contextmanager
    def opener() -> Iterator[Store]:
        committed: list[str] = []
        with stores() as store:

            def noting(method: Callable[..., Any], name: Callable[[Any], str]) -> Any:
                def call(*args: Any) -> Any:
                    result = method(*args)
                    committed.append(name(result))
                    return result

                return call

            saved = noting(store.step_runs.finish, lambda run: f"saved:{run.step}")
            asked = noting(store.decisions.open, lambda decision: "asked:")
            store.step_runs.finish = saved  # type: ignore[method-assign]
            store.decisions.open = asked  # type: ignore[method-assign]
            yield store
        for name in committed:
            point.reached(name)

    return opener


class WatchedIdeas(IdeaFiles):
    def __init__(self, data_dir: Path, point: Point) -> None:
        super().__init__(data_dir)
        self._point = point

    def save(self, slug: str, text: str) -> str:
        self._point.reached("before:idea")
        path = super().save(slug, text)
        self._point.reached("written:idea")
        return path


def main(address: str, folder: str, *args: str) -> None:
    database = Secret(address)
    point = Point(database, Path(folder), list(args))
    factory = Factory(database, Path(folder), open_store_with=watched(database, point))
    factory.world.hook = point.reached
    pipeline = partial(factory.pipeline, inbox=WatchedIdeas(factory.data_dir, point))
    pipeline().submit(SLUG, f"an idea about a {SLUG}")
    pipeline().run()
    if factory.open_decisions():
        factory.answer()
        pipeline().run()


if __name__ == "__main__":
    main(*sys.argv[1:])
