"""Where the stills of a ready design can come from."""

import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from content_factory import ffmpeg
from content_factory.design_library.ports import NoStills
from content_factory.files import is_link
from content_factory.production.episode import DemoPaths, Design, EpisodePaths
from content_factory.production.ports import Renderer, RenderNotStarted
from content_factory.stills import extract_stills
from content_factory.storage.records import Episode
from content_factory.storage.repositories import OpenStore

_DEMO = "demo"
_FINISHED = ("approved", "draft_sent", "published")


class DemoStills:
    """From a render of the demo in the kit, on a copy so that the kit stays."""

    def __init__(self, data_dir: Path, renderer: Renderer) -> None:
        self._data_dir = data_dir
        self._renderer = renderer

    def stills(self, design: Design) -> list[bytes] | None:
        demo = design.kit / _DEMO
        if is_link(demo):
            raise NoStills("kit/demo is a link")
        if not demo.is_dir():
            return None
        if _holds_a_link(demo):
            raise NoStills("kit/demo holds a link")
        with tempfile.TemporaryDirectory(prefix="content-factory-stills-") as folder:
            copy = Path(folder).resolve() / _DEMO
            shutil.copytree(demo, copy)
            paths = DemoPaths(self._data_dir, design.folder.name, _DEMO, copy)
            try:
                result = self._renderer.render(paths, design, _DEMO)
            except RenderNotStarted as error:
                raise NoStills(str(error)) from None
            if not result.succeeded:
                raise NoStills(result.feedback)
            return _stills_of(paths.video)


class EpisodeStills:
    """From the video of the newest finished episode made with the design."""

    def __init__(self, data_dir: Path, open_store: OpenStore) -> None:
        self._data_dir = data_dir
        self._open_store = open_store

    def stills(self, design: Design) -> list[bytes] | None:
        video = self._newest_video(design.folder.name)
        return None if video is None else _stills_of(video)

    def _newest_video(self, design_id: str) -> Path | None:
        with self._open_store() as store:
            slugs = {
                serial.id: serial.slug
                for serial in store.serials.list_all()
                if serial.design_id == design_id
            }
            episodes = [
                episode
                for episode in store.episodes.list_all()
                if episode.serial_id in slugs and episode.status in _FINISHED
            ]
        for episode in sorted(episodes, key=_age, reverse=True):
            video = self._video(slugs[episode.serial_id], episode)
            if video.is_file():
                return video
        return None

    def _video(self, slug: str, episode: Episode) -> Path:
        return EpisodePaths(self._data_dir, slug, f"ep-{episode.number:02d}").video


def _age(episode: Episode) -> tuple[datetime, int]:
    return episode.created_at, episode.id


def _holds_a_link(folder: Path) -> bool:
    # Not os.walk, which goes through junctions.
    with os.scandir(folder) as entries:
        return any(
            entry.is_symlink()
            or entry.is_junction()
            or (entry.is_dir() and _holds_a_link(Path(entry.path)))
            for entry in entries
        )


def _stills_of(video: Path) -> list[bytes]:
    try:
        tools = ffmpeg.find_tools()
        probe = ffmpeg.probe(tools, "mov", video)
        if probe.video is None:
            raise NoStills(f"{video.name} has no picture")
        return extract_stills(tools, video, probe.video, probe.duration)
    except (ffmpeg.MediaError, ffmpeg.ToolMissingError) as error:
        raise NoStills(f"{video.name} cannot be read: {error}") from None
