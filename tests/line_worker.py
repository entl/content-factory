"""The pipeline worker on the real wiring: `python line_worker.py <folder>`.

The pipeline comes from `build_pipeline`, as the worker of `serve` gets it, and
reads its settings from the environment. Faked are only the outside edges:
`claude` (`line_claude.py`), the connections to ElevenLabs and Freesound, the
clock and sleep. The render command is the design's, and Telegram and Postiz are
the test's own. Every ElevenLabs request adds a line to
`<folder>/elevenlabs.jsonl`. The time is kept in `<folder>/clock`, so that it
goes on after a restart, and is moved to whatever the pipeline waits for.
"""

import json
import socket
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline_fakes import Lines
from sound_fakes import Eleven, ElevenConnection, Sounds

from content_factory import agent_run, elevenlabs, freesound
from content_factory.files import write_atomically
from content_factory.pipeline.command import build_pipeline
from content_factory.pipeline.pipeline import Pipeline
from content_factory.pipeline.worker import work

START = datetime(2030, 1, 1, 12, tzinfo=UTC)


def _loopback_only() -> None:
    connect = socket.socket.connect

    def guarded(sock: socket.socket, address: Any) -> None:
        assert address[0] == "127.0.0.1", "a test tried to use the network"
        connect(sock, address)

    socket.socket.connect = guarded  # type: ignore[method-assign, assignment]


def _fake_elevenlabs(log: Lines) -> None:
    fake = Eleven()

    def connection(host: str, **kwargs: Any) -> ElevenConnection:
        made = fake(host, **kwargs)
        send = made.request

        def request(
            method: str, path: str, body: bytes, headers: dict[str, str]
        ) -> None:
            log.add({"path": path.partition("?")[0], "text": json.loads(body)["text"]})
            send(method, path, body, headers)

        made.request = request  # type: ignore[method-assign]
        return made

    elevenlabs.HTTPSConnection = connection  # type: ignore[attr-defined, assignment]


class FileClock:
    def __init__(self, path: Path) -> None:
        self._path = path

    def __call__(self) -> datetime:
        if not self._path.exists():
            return START
        return datetime.fromisoformat(self._path.read_text())

    def move_to(self, instant: datetime) -> None:
        write_atomically(self._path, instant.isoformat().encode())

    def sleep(self, seconds: float) -> None:
        self.move_to(self() + timedelta(seconds=seconds))


class MovingOn:
    """A run of the pipeline that leaves the clock at what it waits for."""

    def __init__(self, pipeline: Pipeline, clock: FileClock) -> None:
        self._pipeline = pipeline
        self._clock = clock

    def run(self) -> datetime | None:
        resume = self._pipeline.run()
        if resume is not None:
            self._clock.move_to(resume)
        return resume


def main(folder: Path) -> None:
    _loopback_only()
    claude = Path(__file__).with_name("line_claude.py")
    agent_run.CLAUDE = (sys.executable, str(claude), str(folder))
    _fake_elevenlabs(Lines(folder / "elevenlabs.jsonl"))
    freesound.HTTPSConnection = Sounds()  # type: ignore[attr-defined, assignment]
    clock = FileClock(folder / "clock")
    pipeline = build_pipeline(clock=clock, sleep=clock.sleep)
    work(MovingOn(pipeline, clock), threading.Event(), pause=0.1)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
