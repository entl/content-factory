"""The saved state of a run, in the episode's run folder, and the run's lock."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict

from content_factory.files import write_atomically
from content_factory.locking import Locked, file_lock
from content_factory.production.episode import EpisodePaths
from content_factory.production.state import (
    CheckRecord,
    Outcome,
    Render,
    RunState,
    Stage,
    Wait,
)

_STATE_FILE = "state.json"


class RunRefused(Exception):
    """The run cannot be opened. Nothing in it was changed."""


@contextmanager
def run_lock(paths: EpisodePaths) -> Iterator[None]:
    """Be the only process that works on this run."""
    serials = paths.serial.parent
    serials.mkdir(parents=True, exist_ok=True)
    # Beside the serial folder, so that a refused run leaves that untouched.
    try:
        with file_lock(serials / f".{paths.slug}.lock"):
            yield
    except Locked:
        raise RunRefused(
            "another process is working on this run; try again when it ends"
        ) from None


class FileRunStore:
    def __init__(self, paths: EpisodePaths) -> None:
        self._paths = paths
        self._file = paths.run / _STATE_FILE

    def load(self) -> RunState | None:
        """The saved state, or None when this idea has no serial folder yet."""
        try:
            content = self._file.read_bytes()
        except FileNotFoundError:
            if self._paths.serial.exists():
                raise RunRefused(
                    f"{self._paths.serial} exists but has no run state. "
                    "Move or delete it to start over."
                ) from None
            return None
        try:
            data = json.loads(content)
            data["stage"] = Stage(data["stage"])
            if data["outcome"] is not None:
                data["outcome"] = Outcome(data["outcome"])
            data["renders"] = [Render(**item) for item in data["renders"]]
            data["waits"] = [Wait(**item) for item in data["waits"]]
            data["checks"] = [CheckRecord(**item) for item in data["checks"]]
            return RunState(**data)
        except (ValueError, KeyError, TypeError):
            raise RunRefused(f"the run state cannot be read: {self._file}") from None

    def save(self, state: RunState) -> None:
        content = json.dumps(asdict(state), ensure_ascii=False, indent=2) + "\n"
        write_atomically(self._file, content.encode(errors="surrogatepass"))
