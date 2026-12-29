"""The sound plan of an episode: asked once for the same inputs, checked, saved."""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Protocol

from content_factory.files import write_atomically
from content_factory.lines import Row
from content_factory.pipeline.ports import EpisodeBrief
from content_factory.pipeline.sfx_plan import Cue, FindCue, LibraryCue, MadeCue
from content_factory.pipeline.sound_library import (
    SoundLibrary,
    made_file,
    sound_problem,
)
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import InvalidAgentResult, StepFailed

_KINDS: dict[str, type[Cue]] = {
    "library": LibraryCue,
    "made": MadeCue,
    "find": FindCue,
}


class CuePlanner(Protocol):
    def plan_sfx(self, brief: EpisodeBrief) -> Sequence[Cue]: ...


class SfxPlanner:
    def __init__(self, planner: CuePlanner, library: SoundLibrary) -> None:
        self._planner = planner
        self._library = library

    def plan(self, brief: EpisodeBrief, cues: Sequence[Row]) -> Sequence[Cue]:
        """One checked entry for each cue row."""
        paths = brief.paths
        inputs = _inputs(paths, brief.feedback)
        saved = _saved(paths, inputs)
        # A file it names may be gone or changed; then a new plan is made.
        if saved is not None and self._problem(paths, saved, cues) is None:
            return saved
        entries = self._planner.plan_sfx(brief)
        problem = self._problem(paths, entries, cues)
        if problem is not None:
            raise InvalidAgentResult(f"the sound plan is refused: {problem}")
        _save(paths, inputs, entries)
        return entries

    def _problem(
        self, paths: EpisodePaths, entries: Sequence[Cue], cues: Sequence[Row]
    ) -> str | None:
        if sorted(entry.row for entry in entries) != [cue.line for cue in cues]:
            listed = ", ".join(f"rows[{cue.line}]" for cue in cues)
            return f"it needs exactly one entry for each of {listed}"
        for entry in entries:
            problem = self._entry_problem(paths, entry)
            if problem is not None:
                return problem
        return None

    def _entry_problem(self, paths: EpisodePaths, entry: Cue) -> str | None:
        if isinstance(entry, FindCue):
            return entry.problem()
        if isinstance(entry, LibraryCue):
            path = self._library.file(entry.file)
            wanted = "a regular file directly in the sound library"
        else:
            path = made_file(paths.episode, entry.file)
            wanted = "a regular file inside the episode folder"
        if path is None:
            return f"rows[{entry.row}]: {entry.file!r} is not {wanted}"
        problem = sound_problem(path.read_bytes(), path.suffix)
        return None if problem is None else f"rows[{entry.row}]: {entry.file} {problem}"


def _plan_file(paths: EpisodePaths) -> Path:
    return paths.run / "sfx-plan.json"


def _inputs(paths: EpisodePaths, feedback: str) -> str:
    try:
        timed = (paths.public / "lines_timed.json").read_bytes()
    except FileNotFoundError:
        raise StepFailed("public/lines_timed.json is missing") from None
    identity = json.dumps([hashlib.sha256(timed).hexdigest(), feedback])
    return hashlib.sha256(identity.encode()).hexdigest()


def _saved(paths: EpisodePaths, inputs: str) -> tuple[Cue, ...] | None:
    try:
        content = _plan_file(paths).read_bytes()
    except FileNotFoundError:
        return None
    document = json.loads(content)
    if document["inputs"] != inputs:
        return None
    return tuple(_KINDS[each.pop("kind")](**each) for each in document["entries"])


def _save(paths: EpisodePaths, inputs: str, entries: Sequence[Cue]) -> None:
    kinds = {cue: kind for kind, cue in _KINDS.items()}
    document = {
        "inputs": inputs,
        "entries": [{"kind": kinds[type(each)], **asdict(each)} for each in entries],
    }
    content = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    write_atomically(_plan_file(paths), content.encode())
