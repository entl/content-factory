"""Writes an episode's `run/render-progress.json` (docs/episode-files.md)."""

import contextlib
import json
import threading
import time
from datetime import UTC, datetime
from types import TracebackType
from typing import Literal, Self

from content_factory.files import write_atomically
from content_factory.production.episode import EpisodePaths
from content_factory.production.render_command import log_tail

REFRESH_SECONDS = 1.0

_State = Literal["waiting", "running", "succeeded", "failed"]


class RenderProgress:
    """The progress of one render, kept up to date while the block runs.

    A block left without `finished(True)` ends as `failed`. Writing is best
    effort: an `OSError` never reaches the render.
    """

    def __init__(self, paths: EpisodePaths, name: str) -> None:
        self._file = paths.render_progress
        self._log = paths.render_log(name)
        self._name = name
        self._succeeded = False
        # Until then the log is not this render's.
        self._has_run = False
        self._state: _State = "waiting"
        self._started_at = datetime.now(UTC)
        self._since = time.monotonic()
        self._changing = threading.Lock()
        self._over = threading.Event()
        self._refresher = threading.Thread(target=self._refresh, daemon=True)

    def __enter__(self) -> Self:
        self._become("waiting")
        self._refresher.start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._over.set()
        self._refresher.join()
        self._become("succeeded" if self._succeeded else "failed")

    def running(self) -> None:
        # An earlier attempt of the same name may have left its log.
        with contextlib.suppress(OSError):
            self._log.unlink(missing_ok=True)
        self._has_run = True
        self._become("running")

    def finished(self, succeeded: bool) -> None:
        self._succeeded = succeeded

    def _become(self, state: _State) -> None:
        with self._changing:
            self._state = state
            self._started_at = datetime.now(UTC)
            self._since = time.monotonic()
            self._write()

    def _refresh(self) -> None:
        while not self._over.wait(REFRESH_SECONDS):
            with self._changing:
                self._write()

    def _write(self) -> None:
        output = ""
        if self._has_run:
            with contextlib.suppress(OSError):  # not there yet, or held open
                output = log_tail(self._log)
        progress = {
            "render": self._name,
            "state": self._state,
            "started_at": self._started_at.isoformat(),
            "updated_at": datetime.now(UTC).isoformat(),
            "seconds": round(time.monotonic() - self._since, 3),
            "output": output,
        }
        with contextlib.suppress(OSError):
            write_atomically(self._file, (json.dumps(progress) + "\n").encode())
