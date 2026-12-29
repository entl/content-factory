"""DATA_DIR/cleanup.jsonl: what each cleanup deleted. Only appended to."""

import json
import os
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from content_factory.cleanup.rules import DueEpisode, FailedFile, FoundFile
from content_factory.files import is_link

RECORD_FILE = "cleanup.jsonl"


class CleanupRecord:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / RECORD_FILE

    def started(
        self, at: datetime, episode: DueEpisode, files: Sequence[FoundFile]
    ) -> None:
        self._append(
            "started", at, episode, {"files": [asdict(file) for file in files]}
        )

    def finished(
        self,
        at: datetime,
        episode: DueEpisode,
        deleted: Sequence[FoundFile],
        failed: Sequence[FailedFile],
    ) -> None:
        self._append(
            "finished",
            at,
            episode,
            {
                "deleted": [asdict(file) for file in deleted],
                "failed": [asdict(file) for file in failed],
            },
        )

    def _append(
        self,
        event: str,
        at: datetime,
        episode: DueEpisode,
        details: dict[str, object],
    ) -> None:
        if is_link(self._path):
            raise OSError(f"{RECORD_FILE} is a link")
        entry = {
            "event": event,
            "time": at.astimezone(UTC).isoformat(),
            "slug": episode.slug,
            "episode": episode.episode_id,
            **details,
        }
        line = json.dumps(entry).encode() + b"\n"
        with open(self._path, "a+b") as file:
            if file.seek(0, os.SEEK_END):
                file.seek(-1, os.SEEK_END)
                # A write that was cut off must not take this entry with it.
                if file.read(1) != b"\n":
                    line = b"\n" + line
            file.write(line)
            file.flush()
            os.fsync(file.fileno())
