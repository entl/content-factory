"""Renders with the command the design names in its `render.json`."""

import os
import re
import subprocess
import time
from enum import StrEnum
from pathlib import Path

from content_factory import process_tree
from content_factory.environment import filtered_environment
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import RenderNotStarted, RenderResult

RENDER_SECONDS = 3600.0
_LOG_TAIL = 2000  # characters of the log that go into the feedback
_PLACEHOLDER = re.compile(r"\{(design|episode|name|mode)\}")


class RenderMode(StrEnum):
    SILENT = "silent"  # the animation alone
    FINAL = "final"  # with sound


def log_tail(log: Path) -> str:
    """The last characters of a render's log."""
    with log.open("rb") as file:
        # A character takes at most 4 bytes, so the rest need not be read.
        file.seek(max(0, file.seek(0, os.SEEK_END) - 4 * _LOG_TAIL))
        return file.read().decode("utf-8", errors="replace")[-_LOG_TAIL:]


class CommandRenderer:
    def __init__(self, mode: RenderMode, time_limit: float = RENDER_SECONDS) -> None:
        self._mode = mode
        self._time_limit = time_limit

    def render(self, paths: EpisodePaths, design: Design, name: str) -> RenderResult:
        values = {
            "design": str(design.folder),
            "episode": str(paths.episode),
            "name": name,
            "mode": self._mode.value,
        }
        command = [
            _PLACEHOLDER.sub(lambda found: values[found[1]], argument)
            for argument in design.render_command
        ]
        output = paths.episode / "out" / f"{name}.mp4"
        output.parent.mkdir(parents=True, exist_ok=True)
        paths.run.mkdir(parents=True, exist_ok=True)
        log = paths.render_log(name)
        try:
            with log.open("wb") as file:
                try:
                    code = process_tree.run(
                        command,
                        cwd=paths.episode,
                        env=filtered_environment(),
                        stdin=subprocess.DEVNULL,
                        stdout=file,
                        stderr=subprocess.STDOUT,
                        deadline=time.monotonic() + self._time_limit,
                    )
                except (OSError, ValueError) as error:  # ValueError: a null byte
                    raise RenderNotStarted(
                        f"could not start the render program {command[0]!r}: {error}"
                    ) from None
            if code == 0 and output.is_file():
                os.replace(output, paths.video)
                return RenderResult(True)
        finally:
            self.discard(paths, name)
        if code is None:
            why = f"took longer than {self._time_limit:g} seconds"
        elif code:
            why = f"exited with code {code}"
        else:
            why = f"did not create out/{name}.mp4"
        return RenderResult(
            False, f"The render {why}. The end of {log}:\n{log_tail(log)}"
        )

    def discard(self, paths: EpisodePaths, name: str) -> None:
        (paths.episode / "out" / f"{name}.mp4").unlink(missing_ok=True)
