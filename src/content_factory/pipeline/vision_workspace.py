"""Where the director writes a vision, which depends on who wrote the idea.

For the owner's idea it works in the serial folder. A researcher's idea holds
text influenced by web pages and nobody has approved anything yet, so there the
director only reads copies, and the pipeline saves what it returns.
"""

import tempfile
from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from content_factory.files import is_link, write_atomically
from content_factory.pipeline.role_inputs import role_for_idea
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import InvalidAgentResult
from content_factory.production.roles import DIRECTOR, Role
from content_factory.storage.records import IdeaOrigin


@dataclass(frozen=True)
class DirectorFiles:
    """Where the run starts and where the files its task names are."""

    folder: Path
    policy: Path
    playbook: Path
    voice_list: Path
    designs: Mapping[str, Path]  # the instructions of each design, by id


class VisionWorkspace(Protocol):
    @property
    def role(self) -> Role: ...

    @property
    def result_fields(self) -> Mapping[str, dict[str, Any]]:
        """What the result holds besides the director's decision."""
        ...

    def files(
        self, paths: EpisodePaths, designs: tuple[Design, ...]
    ) -> AbstractContextManager[DirectorFiles]: ...

    def handover(self, paths: EpisodePaths, files: DirectorFiles) -> list[str]:
        """The task's lines on how to hand over the vision."""
        ...

    def save(self, paths: EpisodePaths, result: Mapping[str, Any]) -> None:
        """Keep the finished vision, unless the director has written it itself."""
        ...


@dataclass(frozen=True)
class _SerialFolder:
    role: Role

    @property
    def result_fields(self) -> Mapping[str, dict[str, Any]]:
        return {}

    @contextmanager
    def files(
        self, paths: EpisodePaths, designs: tuple[Design, ...]
    ) -> Iterator[DirectorFiles]:
        yield DirectorFiles(
            paths.serial,
            paths.policy,
            paths.playbook,
            paths.voice_list,
            {design.folder.name: design.instructions for design in designs},
        )

    def handover(self, paths: EpisodePaths, files: DirectorFiles) -> list[str]:
        return [f"Write it to: {paths.vision}"]

    def save(self, paths: EpisodePaths, result: Mapping[str, Any]) -> None:
        pass


@dataclass(frozen=True)
class _CopiedFolder:
    """A new temporary folder that holds all the director may read."""

    role: Role

    @property
    def result_fields(self) -> Mapping[str, dict[str, Any]]:
        return {"vision": {"type": "string"}}

    @contextmanager
    def files(
        self, paths: EpisodePaths, designs: tuple[Design, ...]
    ) -> Iterator[DirectorFiles]:
        with tempfile.TemporaryDirectory(prefix="content-factory-vision-") as made:
            folder = Path(made).resolve()
            files = DirectorFiles(
                folder,
                folder / "policy.md",
                folder / "playbook",
                folder / "voices.json",
                {
                    design.folder.name: folder / "designs" / f"{design.folder.name}.md"
                    for design in designs
                },
            )
            _copy(paths.policy, files.policy)
            _copy_tree(paths.playbook, files.playbook)
            _copy(paths.voice_list, files.voice_list)
            (folder / "designs").mkdir()
            for design in designs:
                _copy(design.instructions, files.designs[design.folder.name])
            _copy(paths.vision, folder / paths.vision.name)
            yield files

    def handover(self, paths: EpisodePaths, files: DirectorFiles) -> list[str]:
        lines = [
            (
                "You cannot write files. Instead of writing `vision.md`, return its "
                "whole text in `vision`."
            )
        ]
        current = files.folder / paths.vision.name
        if current.is_file():
            lines.append(f"The vision as it is now: {current}")
        return lines

    def save(self, paths: EpisodePaths, result: Mapping[str, Any]) -> None:
        try:
            content = result["vision"].encode()
        except UnicodeEncodeError:
            raise InvalidAgentResult("the vision is not UTF-8 text") from None
        write_atomically(paths.vision, content)


def workspace_for(origin: IdeaOrigin) -> VisionWorkspace:
    role = role_for_idea(DIRECTOR, origin)
    return _CopiedFolder(role) if role.folder_only else _SerialFolder(role)


def _copy(source: Path, target: Path) -> None:
    """A missing file stays missing: the director finds out as it would in place."""
    if source.is_file():
        target.write_bytes(source.read_bytes())


def _copy_tree(source: Path, target: Path) -> None:
    """Links are not followed: they could lead to anything."""
    target.mkdir()
    if is_link(source) or not source.is_dir():
        return
    for entry in source.iterdir():
        if is_link(entry):
            continue
        if entry.is_dir():
            _copy_tree(entry, target / entry.name)
        else:
            _copy(entry, target / entry.name)
