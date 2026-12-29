"""The pipeline worker as a child process.

`Pipeline.run` cannot be cancelled, so only ending its process stops it at once;
the pipeline resumes a step that was cut off.
"""

import logging
import math
import os
import subprocess
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from types import TracebackType
from typing import IO, Self

from content_factory import process_tree
from content_factory.api.views import WorkerState

_log = logging.getLogger(__name__)


class WorkerProcess:
    """Runs from entering its block until it is left. It is not restarted."""

    def __init__(
        self,
        command: Sequence[str] | None,
        *,
        cwd: Path,
        output: IO[bytes],
        on_ended: Callable[[], None],
    ) -> None:
        """`command` is None when there is no worker to run.

        `on_ended` is called, from another thread, when the worker ends by itself.
        """
        self._command = command
        self._cwd = cwd
        self._output = output
        self._on_ended = on_ended
        self._stop = threading.Event()
        self._supervisor: threading.Thread | None = None

    def state(self) -> WorkerState:
        if self._command is None:
            return WorkerState.NOT_CONNECTED
        if self._supervisor is not None and self._supervisor.is_alive():
            return WorkerState.RUNNING
        return WorkerState.STOPPED

    def __enter__(self) -> Self:
        if self._command is not None:
            self._supervisor = threading.Thread(
                target=self._supervise, args=(self._command,)
            )
            self._supervisor.start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """End the worker and every process it started."""
        self._stop.set()
        if self._supervisor is not None:
            self._supervisor.join()

    def _supervise(self, command: Sequence[str]) -> None:
        try:
            process_tree.run(
                command,
                cwd=self._cwd,
                env=os.environ,
                stdin=subprocess.DEVNULL,
                stdout=self._output,
                stderr=self._output,
                deadline=math.inf,
                stop=self._stop,
            )
        except OSError as error:
            _log.error("the worker could not be run: %s", type(error).__name__)
        if not self._stop.is_set():
            self._on_ended()
