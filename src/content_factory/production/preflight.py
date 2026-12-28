"""Everything that can be checked for free before an agent starts."""

import json
from pathlib import Path

from content_factory import ffmpeg
from content_factory.production.episode import Design, EpisodePaths


class NotReady(Exception):
    """Something a run needs is missing. The message names all of it."""


def _render_command(path: Path) -> tuple[str, ...]:
    """Raises ValueError saying what is wrong with `render.json`."""
    try:
        document = json.loads(path.read_bytes().decode("utf-8-sig"))
    except FileNotFoundError:
        raise ValueError("is missing") from None
    except (ValueError, RecursionError):
        raise ValueError("is not valid UTF-8 JSON") from None
    command = document.get("command") if isinstance(document, dict) else None
    if not (
        isinstance(command, list)
        and command
        and all(isinstance(argument, str) for argument in command)
        and command[0].strip()
    ):
        raise ValueError('must hold {"command": ["<program>", "<argument>", ...]}')
    return tuple(command)


def load_design(paths: EpisodePaths, design_id: str) -> Design:
    """The design, once it, the content policy and the video tools are there."""
    folder = paths.data_dir / "designs" / design_id
    problems = []
    command: tuple[str, ...] = ()
    if not (folder / "DESIGN.md").is_file():
        problems.append(f"{folder / 'DESIGN.md'} is missing")
    if not (folder / "kit").is_dir():
        problems.append(f"{folder / 'kit'} is missing")
    try:
        command = _render_command(folder / "render.json")
    except ValueError as error:
        problems.append(f"{folder / 'render.json'} {error}")
    if not paths.policy.is_file():
        problems.append(f"{paths.policy} is missing")
    try:
        ffmpeg.find_tools()
    except ffmpeg.ToolMissingError as error:
        problems.append(str(error))  # names ffmpeg or ffprobe
    if problems:
        raise NotReady("; ".join(problems))
    return Design(folder, command)
