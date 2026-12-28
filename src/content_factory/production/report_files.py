"""Gathers what a run used and writes `report.json` and `report.txt`."""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from content_factory.agent_run import RECORDS_FILE
from content_factory.errors import VoiceError
from content_factory.files import write_atomically
from content_factory.production.episode import EpisodePaths
from content_factory.production.run_report import build_report, report_text
from content_factory.production.state import RunState
from content_factory.voice import spent_credits


def _attempts(data_dir: Path, run_id: str) -> list[dict[str, Any]]:
    """This run's lines of the agent records. Older lines have no `run`."""
    try:
        content = (data_dir / RECORDS_FILE).read_bytes()
    except FileNotFoundError:
        return []
    attempts = []
    for line in content.split(b"\n"):
        try:
            record = json.loads(line)
        except ValueError:  # empty, or cut off when a process was killed
            continue
        if isinstance(record, dict) and record.get("run") == run_id:
            attempts.append(record)
    return attempts


def _credits(paths: EpisodePaths, state: RunState) -> dict[str, Any]:
    try:
        spent = spent_credits(
            paths.data_dir,
            paths.lines,
            set(state.voice_rows),
            datetime.fromisoformat(state.started_at),
        )
    except VoiceError as error:  # unknown is not zero
        return {"credits": None, "estimated_credits": None, "problem": str(error)}
    return {"credits": spent.credits, "estimated_credits": spent.estimated}


def _size(folder: Path) -> int:
    # os.walk does not follow links to folders.
    return sum(
        os.lstat(os.path.join(root, name)).st_size
        for root, _, names in os.walk(folder)
        for name in names
    )


def report_path(paths: EpisodePaths) -> Path:
    return paths.run / "report.txt"


def write_report(paths: EpisodePaths, state: RunState) -> Path:
    report = build_report(
        state,
        _attempts(paths.data_dir, state.run_id),
        elevenlabs=_credits(paths, state),
        serial_bytes=_size(paths.serial),
        video_bytes=paths.video.stat().st_size if paths.video.is_file() else None,
    )
    write_atomically(
        paths.run / "report.json", (json.dumps(report, indent=2) + "\n").encode()
    )
    text = report_path(paths)
    write_atomically(text, report_text(report).encode(errors="backslashreplace"))
    return text
