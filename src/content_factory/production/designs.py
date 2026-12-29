"""The designs in `DATA_DIR/designs` and what each needs to be usable."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from content_factory.production.episode import Design
from content_factory.production.ports import StepFailed

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
ID_RULE = "use letters, digits, - and _, starting with a letter or digit"


def is_design_id(text: str) -> bool:
    return _ID.fullmatch(text) is not None


class IncompleteDesign(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def read_design(folder: Path) -> Design:
    """Raises `IncompleteDesign` naming everything the folder lacks."""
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
    if problems:
        raise IncompleteDesign(problems)
    return Design(folder, command)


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


@dataclass(frozen=True)
class DesignSurvey:
    available: tuple[Design, ...]  # by id, which is the folder's name
    problems: tuple[str, ...]  # why the other folders are not available


class DesignFolders:
    def __init__(self, data_dir: Path) -> None:
        self._root = data_dir / "designs"

    def survey(self) -> DesignSurvey:
        available: list[Design] = []
        problems: list[str] = []
        folders = self._root.iterdir() if self._root.is_dir() else iter(())
        for folder in sorted(each for each in folders if each.is_dir()):
            try:
                available.append(self.design(folder.name))
            except StepFailed as error:
                problems.append(str(error))
        return DesignSurvey(tuple(available), tuple(problems))

    def design(self, design_id: str) -> Design:
        """Raises `StepFailed` saying why the design is not available."""
        if not is_design_id(design_id):
            raise StepFailed(f"{design_id!r} is not a design id: {ID_RULE}")
        try:
            return read_design(self._root / design_id)
        except IncompleteDesign as error:
            raise StepFailed(f"design {design_id} is not available: {error}") from None
