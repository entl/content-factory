"""The sound plan of an episode: asked once for the same inputs, checked, saved."""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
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
        inputs = _Inputs.of(paths, brief.feedback)
        saved = _saved(paths)
        # A file it names may be gone or changed; then a new plan is made.
        if (
            saved is not None
            and saved.inputs == inputs
            and self._problem(paths, saved.entries, cues) is None
        ):
            return saved.entries
        return self._checked(paths, inputs, self._planner.plan_sfx(brief), cues)

    def plan_again(self, brief: EpisodeBrief, cues: Sequence[Row]) -> Sequence[Cue]:
        """For a run that buys a request again: the plan that request came from.

        The feedback may by now be meant for another step, and a reworded prompt
        would be a sound that nobody approved.
        """
        paths = brief.paths
        inputs = _Inputs.of(paths, brief.feedback)
        saved = _saved(paths)
        if saved is None or saved.inputs.timings != inputs.timings:
            return self.plan(brief, cues)
        if self._problem(paths, saved.entries, cues) is None:
            return saved.entries
        # A local file is gone. New entries replace only those without a prompt.
        kept = {each.row: each for each in saved.entries if isinstance(each, FindCue)}
        entries = [kept.get(each.row, each) for each in self._planner.plan_sfx(brief)]
        return self._checked(paths, inputs, entries, cues)

    def _checked(
        self,
        paths: EpisodePaths,
        inputs: "_Inputs",
        entries: Sequence[Cue],
        cues: Sequence[Row],
    ) -> Sequence[Cue]:
        problem = self._problem(paths, entries, cues)
        if problem is not None:
            raise InvalidAgentResult(f"the sound plan is refused: {problem}")
        _save(paths, _Plan(inputs, tuple(entries)))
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


@dataclass(frozen=True)
class _Inputs:
    """What a plan was made from."""

    timings: str  # a hash of lines_timed.json
    feedback: str

    @classmethod
    def of(cls, paths: EpisodePaths, feedback: str) -> "_Inputs":
        try:
            timed = (paths.public / "lines_timed.json").read_bytes()
        except FileNotFoundError:
            raise StepFailed("public/lines_timed.json is missing") from None
        return cls(hashlib.sha256(timed).hexdigest(), feedback)


@dataclass(frozen=True)
class _Plan:
    inputs: _Inputs
    entries: tuple[Cue, ...]


def _saved(paths: EpisodePaths) -> _Plan | None:
    try:
        content = _plan_file(paths).read_bytes()
    except FileNotFoundError:
        return None
    document = json.loads(content)
    entries = tuple(_KINDS[each.pop("kind")](**each) for each in document["entries"])
    return _Plan(_Inputs(**document["inputs"]), entries)


def _save(paths: EpisodePaths, plan: _Plan) -> None:
    kinds = {cue: kind for kind, cue in _KINDS.items()}
    document = {
        "inputs": asdict(plan.inputs),
        "entries": [
            {"kind": kinds[type(each)], **asdict(each)} for each in plan.entries
        ],
    }
    content = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    write_atomically(_plan_file(paths), content.encode())
