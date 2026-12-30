"""The demo video of a kit and its stills.

The demo goes the way production renders: through the command of `render.json`.
"""

from dataclasses import dataclass
from pathlib import Path

from content_factory import ffmpeg
from content_factory.design_jobs.ports import UnusableKit
from content_factory.design_jobs.workshop import DiskWorkshop
from content_factory.files import is_link
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import Renderer, RenderNotStarted

STILLS = 6
_WIDTH, _HEIGHT, _FRAME_RATE = 1080, 1920, 30
_NAME = "demo"


@dataclass(frozen=True)
class DemoPaths(EpisodePaths):
    """The demo episode, which lies in the job's folder and not in a serial."""

    folder: Path

    @property
    def serial(self) -> Path:
        return self.folder.parent

    @property
    def episode(self) -> Path:
        return self.folder


class RenderedDemo:
    def __init__(
        self, data_dir: Path, workshop: DiskWorkshop, renderer: Renderer
    ) -> None:
        self._data_dir = data_dir
        self._workshop = workshop
        self._renderer = renderer

    def film(self, job_id: int, design: Design) -> None:
        folder = self._workshop.demo_folder(job_id)
        if is_link(folder):
            raise UnusableKit("demo/ is a link")
        paths = DemoPaths(self._data_dir, str(job_id), _NAME, folder)
        try:
            result = self._renderer.render(paths, design, _NAME)
        except RenderNotStarted as error:
            raise UnusableKit(str(error)) from None
        if not result.succeeded:
            raise UnusableKit(result.feedback)
        self._keep_stills(paths.video, self._workshop.stills_folder(job_id))

    def _keep_stills(self, video: Path, folder: Path) -> None:
        tools = ffmpeg.find_tools()
        try:
            probe = ffmpeg.probe(tools, "mov", video)
            stream = probe.video
            if stream is None:
                raise UnusableKit("the demo has no picture")
            _check_form(stream)
            # From the middle of each of equal parts.
            stills = [
                ffmpeg.extract_frame(
                    tools, video, stream, probe.duration * (part + 0.5) / STILLS
                )
                for part in range(STILLS)
            ]
        except ffmpeg.MediaError as error:
            raise UnusableKit(f"the demo video cannot be read: {error}") from None
        folder.mkdir(exist_ok=True)
        for number, still in enumerate(stills, start=1):
            (folder / f"still-{number}.jpg").write_bytes(still)


def _check_form(stream: ffmpeg.Stream) -> None:
    size = (stream.width, stream.height)
    rate = stream.frame_rate or 0
    if size != (_WIDTH, _HEIGHT) or abs(rate - _FRAME_RATE) > 0.01:
        raise UnusableKit(
            f"the demo video is {stream.width}x{stream.height} at {rate:g} fps, "
            f"not {_WIDTH}x{_HEIGHT} at {_FRAME_RATE} fps"
        )
